#!/usr/bin/env bash
# Provisions all LocalStack resources needed for the image API.
#
# Safe to re-run — every create falls back to "already exists, skipping",
# and the API Gateway is reused across runs so BASE_URL stays stable.
#
# Usage:
#   docker compose up -d          # or docker-compose up -d
#   bash scripts/setup_resources.sh

set -euo pipefail

ENDPOINT="http://localhost:4566"
REGION="us-east-1"
ACCOUNT_ID="000000000000"
BUCKET="image-store"
TABLE="images"
ROLE_ARN="arn:aws:iam::${ACCOUNT_ID}:role/lambda-role"
LAMBDA_ZIP="/tmp/image_api_lambdas.zip"

PROJECT_ROOT="$(cd "$(dirname "$0")/.." && pwd)"
BASE_URL_FILE="${PROJECT_ROOT}/scripts/.base_url"

# --- prerequisites -------------------------------------------------------------
die() { echo "error: $*" >&2; exit 1; }

command -v docker >/dev/null 2>&1 || die "docker is not installed or not on PATH"
docker info >/dev/null 2>&1 || die "docker daemon is not running — start Docker Desktop / dockerd"
command -v aws >/dev/null 2>&1 || die "aws CLI is not installed"
command -v zip >/dev/null 2>&1 || die "zip is not installed"

# LocalStack accepts any credentials, but the AWS CLI refuses to run without
# *some* value. Set dummy creds only if the caller hasn't already set real ones.
export AWS_ACCESS_KEY_ID="${AWS_ACCESS_KEY_ID:-test}"
export AWS_SECRET_ACCESS_KEY="${AWS_SECRET_ACCESS_KEY:-test}"
export AWS_DEFAULT_REGION="${AWS_DEFAULT_REGION:-$REGION}"

AWS="aws --endpoint-url=${ENDPOINT} --region ${REGION}"

# --- wait for LocalStack to be ready -------------------------------------------
echo "Waiting for LocalStack..."
for i in $(seq 1 30); do
  if curl -sf "${ENDPOINT}/_localstack/health" 2>/dev/null | grep -q '"s3": "available"'; then
    echo "  LocalStack is up."
    break
  fi
  if [ "$i" -eq 30 ]; then
    echo ""
    echo "LocalStack did not become ready in 60s. Check:" >&2
    echo "  docker ps                       (is the container running?)" >&2
    echo "  docker logs image-api-localstack (any license/Pro errors?)" >&2
    exit 1
  fi
  sleep 2
done

# --- S3 ------------------------------------------------------------------------
echo "[1/5] S3 bucket: ${BUCKET}"
if ${AWS} s3api head-bucket --bucket "${BUCKET}" 2>/dev/null; then
  echo "  already exists, skipping"
else
  ${AWS} s3 mb "s3://${BUCKET}" >/dev/null
  echo "  created"
fi

# --- DynamoDB ------------------------------------------------------------------
echo "[2/5] DynamoDB table: ${TABLE}"
if ${AWS} dynamodb describe-table --table-name "${TABLE}" >/dev/null 2>&1; then
  echo "  already exists, skipping"
else
  ${AWS} dynamodb create-table \
    --table-name "${TABLE}" \
    --attribute-definitions AttributeName=image_id,AttributeType=S \
    --key-schema AttributeName=image_id,KeyType=HASH \
    --billing-mode PAY_PER_REQUEST >/dev/null
  echo "  created"
fi

# --- IAM role (LocalStack requires one, it doesn't enforce it) -----------------
echo "[3/5] IAM execution role"
if ${AWS} iam get-role --role-name lambda-role >/dev/null 2>&1; then
  echo "  already exists, skipping"
else
  ${AWS} iam create-role \
    --role-name lambda-role \
    --assume-role-policy-document \
      '{"Version":"2012-10-17","Statement":[{"Effect":"Allow","Principal":{"Service":"lambda.amazonaws.com"},"Action":"sts:AssumeRole"}]}' \
    >/dev/null
  echo "  created"
fi

# --- Package lambdas -----------------------------------------------------------
echo "[4/5] Packaging lambdas -> ${LAMBDA_ZIP}"
cd "${PROJECT_ROOT}"
rm -f "${LAMBDA_ZIP}"
# Ensure every file is world-readable before zipping. Without this, files
# created by certain editors/umasks end up as mode 600 inside the zip and
# Lambda blows up at runtime with "Permission denied: /var/task/lambdas/..."
chmod -R a+rX lambdas/
zip -r9q "${LAMBDA_ZIP}" lambdas/
echo "  packaged ($(du -h "${LAMBDA_ZIP}" | cut -f1))"

# --- Lambda functions ----------------------------------------------------------
echo "[5/5] Lambda functions"

create_or_update_lambda() {
  local name=$1
  local handler=$2

  if ${AWS} lambda get-function --function-name "${name}" >/dev/null 2>&1; then
    ${AWS} lambda update-function-code \
      --function-name "${name}" \
      --zip-file "fileb://${LAMBDA_ZIP}" >/dev/null
    echo "  updated ${name}"
  else
    ${AWS} lambda create-function \
      --function-name "${name}" \
      --runtime python3.9 \
      --handler "${handler}" \
      --role "${ROLE_ARN}" \
      --zip-file "fileb://${LAMBDA_ZIP}" \
      --environment "Variables={IS_LOCAL=true,LOCALSTACK_ENDPOINT=http://host.docker.internal:4566,S3_BUCKET=${BUCKET},DYNAMODB_TABLE=${TABLE},LOG_LEVEL=INFO}" \
      --timeout 30 >/dev/null
    echo "  created ${name}"
  fi
}

create_or_update_lambda "upload-image"  "lambdas.upload_image.handler"
create_or_update_lambda "list-images"   "lambdas.list_images.handler"
create_or_update_lambda "get-image"     "lambdas.get_image.handler"
create_or_update_lambda "delete-image"  "lambdas.delete_image.handler"

# --- API Gateway ---------------------------------------------------------------
# Reuse an existing ImageAPI if one's already been provisioned — otherwise
# every re-run creates a new API and invalidates the previous BASE_URL.
API_ID=$(${AWS} apigateway get-rest-apis \
  --query "items[?name=='ImageAPI'].id" --output text 2>/dev/null | tr -d '[:space:]')

if [ -z "${API_ID}" ]; then
  echo "API Gateway: creating"
  API_ID=$(${AWS} apigateway create-rest-api \
    --name "ImageAPI" \
    --query 'id' --output text)
else
  echo "API Gateway: reusing existing (${API_ID})"
fi

ROOT_ID=$(${AWS} apigateway get-resources \
  --rest-api-id "${API_ID}" \
  --query 'items[?path==`/`].id' --output text)

get_or_create_resource() {
  local parent=$1
  local path_part=$2
  local full_path=$3

  local id
  id=$(${AWS} apigateway get-resources \
    --rest-api-id "${API_ID}" \
    --query "items[?path=='${full_path}'].id" --output text 2>/dev/null | tr -d '[:space:]')

  if [ -z "${id}" ]; then
    id=$(${AWS} apigateway create-resource \
      --rest-api-id "${API_ID}" \
      --parent-id "${parent}" \
      --path-part "${path_part}" \
      --query 'id' --output text)
  fi
  echo "${id}"
}

IMAGES_ID=$(get_or_create_resource "${ROOT_ID}" "images" "/images")
IMAGE_ID_RES=$(get_or_create_resource "${IMAGES_ID}" "{image_id}" "/images/{image_id}")

wire_method() {
  local resource_id=$1
  local method=$2
  local lambda=$3
  local lambda_arn="arn:aws:lambda:${REGION}:${ACCOUNT_ID}:function:${lambda}"

  ${AWS} apigateway put-method \
    --rest-api-id "${API_ID}" \
    --resource-id "${resource_id}" \
    --http-method "${method}" \
    --authorization-type "NONE" >/dev/null 2>&1 || true

  ${AWS} apigateway put-integration \
    --rest-api-id "${API_ID}" \
    --resource-id "${resource_id}" \
    --http-method "${method}" \
    --type AWS_PROXY \
    --integration-http-method POST \
    --uri "arn:aws:apigateway:${REGION}:lambda:path/2015-03-31/functions/${lambda_arn}/invocations" \
    >/dev/null 2>&1 || true
}

wire_method "${IMAGES_ID}"    "POST"   "upload-image"
wire_method "${IMAGES_ID}"    "GET"    "list-images"
wire_method "${IMAGE_ID_RES}" "GET"    "get-image"
wire_method "${IMAGE_ID_RES}" "DELETE" "delete-image"

${AWS} apigateway create-deployment \
  --rest-api-id "${API_ID}" \
  --stage-name "dev" >/dev/null

BASE_URL="${ENDPOINT}/restapis/${API_ID}/dev/_user_request_"
echo "${BASE_URL}" > "${BASE_URL_FILE}"

echo ""
echo "============================================"
echo "  Ready."
echo "============================================"
echo ""
echo "BASE_URL written to: ${BASE_URL_FILE}"
echo ""
echo "  export BASE_URL=\"\$(cat ${BASE_URL_FILE})\""
echo ""
echo "Endpoints:"
echo "  POST   \$BASE_URL/images"
echo "  GET    \$BASE_URL/images[?tag=X&filename=Y&description=Z]"
echo "  GET    \$BASE_URL/images/{image_id}"
echo "  DELETE \$BASE_URL/images/{image_id}"
