import base64
import json
from typing import Optional

from lambdas.upload_image import handler


def _make_event(body: Optional[dict] = None, raw_body: Optional[str] = None) -> dict:
    return {"body": raw_body or json.dumps(body or {})}


SAMPLE_IMAGE_B64 = base64.b64encode(b"fake-image-bytes").decode()


# ── Success ──────────────────────────────────────────────────────────────

class TestUploadSuccess:
    def test_upload_with_all_fields(self, aws):
        event = _make_event({
            "filename": "sunset.jpg",
            "content_type": "image/jpeg",
            "description": "A beautiful sunset",
            "tags": ["nature", "sunset"],
            "image_data": SAMPLE_IMAGE_B64,
        })
        resp = handler(event, None)
        assert resp["statusCode"] == 201
        body = json.loads(resp["body"])
        assert body["image"]["filename"] == "sunset.jpg"
        assert body["image"]["description"] == "A beautiful sunset"
        assert body["image"]["tags"] == ["nature", "sunset"]
        assert "image_id" in body["image"]
        assert body["image"]["size_bytes"] == len(b"fake-image-bytes")

    def test_upload_minimal_fields(self, aws):
        """Only filename and image_data are required."""
        event = _make_event({
            "filename": "min.png",
            "image_data": SAMPLE_IMAGE_B64,
        })
        resp = handler(event, None)
        assert resp["statusCode"] == 201
        body = json.loads(resp["body"])
        assert body["image"]["content_type"] == "application/octet-stream"
        assert body["image"]["description"] == ""
        assert body["image"]["tags"] == []

    def test_upload_stores_object_in_s3(self, aws):
        event = _make_event({
            "filename": "check.png",
            "image_data": SAMPLE_IMAGE_B64,
        })
        resp = handler(event, None)
        body = json.loads(resp["body"])
        s3_key = body["image"]["s3_key"]

        obj = aws["s3"].get_object(Bucket="image-store", Key=s3_key)
        assert obj["Body"].read() == b"fake-image-bytes"


# ── Validation errors ────────────────────────────────────────────────────

class TestUploadValidation:
    def test_missing_filename(self, aws):
        event = _make_event({"image_data": SAMPLE_IMAGE_B64})
        resp = handler(event, None)
        assert resp["statusCode"] == 400
        assert "filename" in json.loads(resp["body"])["error"]

    def test_missing_image_data(self, aws):
        event = _make_event({"filename": "test.jpg"})
        resp = handler(event, None)
        assert resp["statusCode"] == 400
        assert "image_data" in json.loads(resp["body"])["error"]

    def test_invalid_base64(self, aws):
        event = _make_event({
            "filename": "bad.jpg",
            "image_data": "not!valid!base64$$$",
        })
        resp = handler(event, None)
        assert resp["statusCode"] == 400
        assert "base64" in json.loads(resp["body"])["error"]

    def test_invalid_json_body(self, aws):
        event = _make_event(raw_body="not json at all")
        resp = handler(event, None)
        assert resp["statusCode"] == 400

    def test_empty_body(self, aws):
        event = {"body": None}
        resp = handler(event, None)
        assert resp["statusCode"] == 400
