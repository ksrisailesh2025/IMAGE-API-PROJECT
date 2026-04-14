# POST /images
# Expects JSON body with filename, image_data (base64), and optional metadata.
# Stores the binary in S3 and a metadata record in DynamoDB.

import base64
import json
import uuid
from datetime import datetime, timezone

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
    try:
        body = json.loads(event.get("body", "{}"))
    except (json.JSONDecodeError, TypeError):
        logger.warning("upload: invalid JSON body")
        return _response(400, {"error": "Invalid JSON body"})

    filename = body.get("filename")
    image_data_b64 = body.get("image_data")
    if not filename or not image_data_b64:
        logger.warning("upload: missing required fields")
        return _response(400, {"error": "filename and image_data are required"})

    content_type = body.get("content_type", "application/octet-stream")
    description = body.get("description", "")
    tags = body.get("tags", [])

    try:
        image_bytes = base64.b64decode(image_data_b64)
    except Exception:
        logger.warning("upload: image_data is not valid base64")
        return _response(400, {"error": "image_data must be valid base64"})

    image_id = str(uuid.uuid4())
    s3_key = f"images/{image_id}/{filename}"
    created_at = datetime.now(timezone.utc).isoformat()

    s3 = get_s3_client()
    try:
        s3.put_object(
            Bucket=S3_BUCKET,
            Key=s3_key,
            Body=image_bytes,
            ContentType=content_type,
        )
    except Exception:
        logger.exception("upload: S3 put_object failed for key=%s", s3_key)
        return _response(500, {"error": "S3 upload failed"})

    table = get_dynamodb_table(DYNAMODB_TABLE)
    item = {
        "image_id": image_id,
        "filename": filename,
        "s3_key": s3_key,
        "content_type": content_type,
        "description": description,
        "tags": tags,
        "size_bytes": len(image_bytes),
        "created_at": created_at,
    }
    try:
        table.put_item(Item=item)
    except Exception:
        logger.exception("upload: DynamoDB put_item failed, cleaning up S3 object")
        # best-effort cleanup — don't leave orphaned S3 objects
        try:
            s3.delete_object(Bucket=S3_BUCKET, Key=s3_key)
        except Exception:
            logger.exception("upload: S3 cleanup also failed for key=%s", s3_key)
        return _response(500, {"error": "DynamoDB write failed"})

    logger.info("upload: stored image_id=%s size=%d", image_id, len(image_bytes))
    return _response(201, {"message": "Image uploaded successfully", "image": item})
