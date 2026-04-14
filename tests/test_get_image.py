import base64
import json

from lambdas.upload_image import handler as upload_handler
from lambdas.get_image import handler as get_handler

SAMPLE_B64 = base64.b64encode(b"img-data").decode()


def _upload(filename="photo.jpg"):
    event = {
        "body": json.dumps({
            "filename": filename,
            "image_data": SAMPLE_B64,
            "tags": ["test"],
            "description": "test image",
        })
    }
    resp = upload_handler(event, None)
    return json.loads(resp["body"])["image"]


# ── Success ──────────────────────────────────────────────────────────────

class TestGetSuccess:
    def test_get_existing_image(self, aws):
        image = _upload()
        resp = get_handler(
            {"pathParameters": {"image_id": image["image_id"]}}, None
        )
        assert resp["statusCode"] == 200
        body = json.loads(resp["body"])
        assert body["image"]["filename"] == "photo.jpg"
        assert body["image"]["description"] == "test image"
        assert "download_url" in body

    def test_download_url_is_present(self, aws):
        image = _upload()
        resp = get_handler(
            {"pathParameters": {"image_id": image["image_id"]}}, None
        )
        body = json.loads(resp["body"])
        assert body["download_url"].startswith("https://")


# ── Errors ───────────────────────────────────────────────────────────────

class TestGetErrors:
    def test_image_not_found(self, aws):
        resp = get_handler(
            {"pathParameters": {"image_id": "nonexistent-id"}}, None
        )
        assert resp["statusCode"] == 404
        assert "not found" in json.loads(resp["body"])["error"]

    def test_missing_path_parameter(self, aws):
        resp = get_handler({"pathParameters": None}, None)
        assert resp["statusCode"] == 400

    def test_empty_path_parameters(self, aws):
        resp = get_handler({"pathParameters": {}}, None)
        assert resp["statusCode"] == 400
