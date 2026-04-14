# DELETE /images/{image_id}
# Removes the S3 object first, then the DynamoDB record.

import json

from lambdas.aws_clients import get_s3_client, get_dynamodb_table
from lambdas.config import S3_BUCKET, DYNAMODB_TABLE, get_logger

logger = get_logger(__name__)


def _response(status_code, body):
    return {
        "statusCode": status_code,
        "headers": {"Content-Type": "application/json"},
        "body": json.dumps(body),
    }


def handler(event, context):
    path_params = event.get("pathParameters") or {}
    image_id = path_params.get("image_id")

    if not image_id:
        logger.warning("delete: missing image_id path parameter")
        return _response(400, {"error": "image_id path parameter is required"})

    table = get_dynamodb_table(DYNAMODB_TABLE)

    try:
        result = table.get_item(Key={"image_id": image_id})
    except Exception:
        logger.exception("delete: DynamoDB get_item failed for image_id=%s", image_id)
        return _response(500, {"error": "DynamoDB read failed"})

    item = result.get("Item")
    if not item:
        logger.info("delete: image_id=%s not found", image_id)
        return _response(404, {"error": f"Image {image_id} not found"})

    s3 = get_s3_client()
    try:
        s3.delete_object(Bucket=S3_BUCKET, Key=item["s3_key"])
    except Exception:
        logger.exception("delete: S3 delete_object failed for key=%s", item["s3_key"])
        return _response(500, {"error": "S3 deletion failed"})

    try:
        table.delete_item(Key={"image_id": image_id})
    except Exception:
        logger.exception("delete: DynamoDB delete_item failed for image_id=%s", image_id)
        return _response(500, {"error": "DynamoDB deletion failed"})

    logger.info("delete: removed image_id=%s", image_id)
    return _response(200, {"message": f"Image {image_id} deleted"})
