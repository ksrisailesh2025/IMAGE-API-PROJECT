# GET /images/{image_id}
# Returns metadata + a pre-signed S3 URL the client can use to download the file.

import decimal
import json

from lambdas.aws_clients import get_s3_client, get_dynamodb_table
from lambdas.config import S3_BUCKET, DYNAMODB_TABLE, get_logger

logger = get_logger(__name__)

PRESIGNED_URL_EXPIRY = 3600  # 1 hour


class _DecimalEncoder(json.JSONEncoder):
    def default(self, obj):
        if isinstance(obj, decimal.Decimal):
            return int(obj) if obj % 1 == 0 else float(obj)
        return super().default(obj)


def _response(status_code, body):
    return {
        "statusCode": status_code,
        "headers": {"Content-Type": "application/json"},
        "body": json.dumps(body, cls=_DecimalEncoder),
    }


def handler(event, context):
    path_params = event.get("pathParameters") or {}
    image_id = path_params.get("image_id")

    if not image_id:
        logger.warning("get: missing image_id path parameter")
        return _response(400, {"error": "image_id path parameter is required"})

    table = get_dynamodb_table(DYNAMODB_TABLE)

    try:
        result = table.get_item(Key={"image_id": image_id})
    except Exception:
        logger.exception("get: DynamoDB get_item failed for image_id=%s", image_id)
        return _response(500, {"error": "DynamoDB read failed"})

    item = result.get("Item")
    if not item:
        logger.info("get: image_id=%s not found", image_id)
        return _response(404, {"error": f"Image {image_id} not found"})

    s3 = get_s3_client()
    try:
        download_url = s3.generate_presigned_url(
            "get_object",
            Params={"Bucket": S3_BUCKET, "Key": item["s3_key"]},
            ExpiresIn=PRESIGNED_URL_EXPIRY,
        )
    except Exception:
        logger.exception("get: generate_presigned_url failed for key=%s", item["s3_key"])
        return _response(500, {"error": "Failed to generate download URL"})

    logger.info("get: returned image_id=%s", image_id)
    return _response(200, {"image": item, "download_url": download_url})
