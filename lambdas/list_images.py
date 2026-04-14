# GET /images — list/search images
# Filters: tag (exact match in list), filename (substring), description (substring)
# All string filters are case-insensitive.

import decimal
import json

from boto3.dynamodb.conditions import Attr

from lambdas.aws_clients import get_dynamodb_table
from lambdas.config import DYNAMODB_TABLE, get_logger

logger = get_logger(__name__)


def _to_python(obj):
    # DynamoDB returns numbers as Decimal — json.dumps chokes on those.
    if isinstance(obj, decimal.Decimal):
        return int(obj) if obj % 1 == 0 else float(obj)
    if isinstance(obj, dict):
        return {k: _to_python(v) for k, v in obj.items()}
    if isinstance(obj, list):
        return [_to_python(v) for v in obj]
    return obj


def _response(status_code, body):
    return {
        "statusCode": status_code,
        "headers": {"Content-Type": "application/json"},
        "body": json.dumps(body),
    }


def handler(event, context):
    params = event.get("queryStringParameters") or {}

    tag_filter = params.get("tag")
    filename_filter = params.get("filename")
    description_filter = params.get("description")

    table = get_dynamodb_table(DYNAMODB_TABLE)

    try:
        scan_kwargs = {}
        # Tag matching can go through DynamoDB — it's an exact element check.
        if tag_filter:
            scan_kwargs["FilterExpression"] = Attr("tags").contains(tag_filter)

        items = []
        resp = table.scan(**scan_kwargs)
        items.extend(resp.get("Items", []))

        while "LastEvaluatedKey" in resp:
            scan_kwargs["ExclusiveStartKey"] = resp["LastEvaluatedKey"]
            resp = table.scan(**scan_kwargs)
            items.extend(resp.get("Items", []))

    except Exception:
        logger.exception("list: DynamoDB scan failed")
        return _response(500, {"error": "Failed to list images"})

    # DynamoDB `contains` on a String attribute is case-sensitive, so we do
    # filename/description filtering in Python where we can use .lower().
    if filename_filter:
        needle = filename_filter.lower()
        items = [i for i in items if needle in i.get("filename", "").lower()]

    if description_filter:
        needle = description_filter.lower()
        items = [i for i in items if needle in i.get("description", "").lower()]

    items = _to_python(items)
    logger.info(
        "list: returned %d items (tag=%s filename=%s description=%s)",
        len(items), tag_filter, filename_filter, description_filter,
    )
    return _response(200, {"count": len(items), "images": items})
