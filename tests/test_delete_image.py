import base64
import json

import boto3

from lambdas.upload_image import handler as upload_handler
from lambdas.list_images import handler as list_handler
from lambdas.delete_image import handler as delete_handler

SAMPLE_B64 = base64.b64encode(b"img-data").decode()


def _upload(filename="photo.jpg"):
    event = {
        "body": json.dumps({
            "filename": filename,
            "image_data": SAMPLE_B64,
            "tags": ["test"],
        })
    }
    resp = upload_handler(event, None)
    return json.loads(resp["body"])["image"]


# ── Success ──────────────────────────────────────────────────────────────

class TestDeleteSuccess:
    def test_delete_existing_image(self, aws):
        image = _upload()
        resp = delete_handler(
            {"pathParameters": {"image_id": image["image_id"]}}, None
        )
        assert resp["statusCode"] == 200
        assert "deleted" in json.loads(resp["body"])["message"]

    def test_image_removed_from_dynamo_after_delete(self, aws):
        image = _upload()
        delete_handler(
            {"pathParameters": {"image_id": image["image_id"]}}, None
        )
        # Verify it's gone from the listing
        resp = list_handler({"queryStringParameters": None}, None)
        body = json.loads(resp["body"])
        assert body["count"] == 0

    def test_image_removed_from_s3_after_delete(self, aws):
        image = _upload()
        s3_key = image["s3_key"]

        delete_handler(
            {"pathParameters": {"image_id": image["image_id"]}}, None
        )

        s3 = boto3.client("s3", region_name="us-east-1")
        # Listing the key should return nothing
        objs = s3.list_objects_v2(Bucket="image-store", Prefix=s3_key)
        assert objs.get("KeyCount", 0) == 0

    def test_delete_only_target_image(self, aws):
        img1 = _upload("keep.jpg")
        img2 = _upload("remove.jpg")

        delete_handler(
            {"pathParameters": {"image_id": img2["image_id"]}}, None
        )

        resp = list_handler({"queryStringParameters": None}, None)
        body = json.loads(resp["body"])
        assert body["count"] == 1
        assert body["images"][0]["filename"] == "keep.jpg"


# ── Errors ───────────────────────────────────────────────────────────────

class TestDeleteErrors:
    def test_delete_nonexistent_image(self, aws):
        resp = delete_handler(
            {"pathParameters": {"image_id": "does-not-exist"}}, None
        )
        assert resp["statusCode"] == 404

    def test_missing_path_parameter(self, aws):
        resp = delete_handler({"pathParameters": None}, None)
        assert resp["statusCode"] == 400

    def test_empty_path_parameters(self, aws):
        resp = delete_handler({"pathParameters": {}}, None)
        assert resp["statusCode"] == 400
