import base64
import json

from lambdas.upload_image import handler as upload_handler
from lambdas.list_images import handler as list_handler

SAMPLE_B64 = base64.b64encode(b"img").decode()


def _upload(filename, tags=None, description=""):
    event = {
        "body": json.dumps({
            "filename": filename,
            "image_data": SAMPLE_B64,
            "tags": tags or [],
            "description": description,
        })
    }
    resp = upload_handler(event, None)
    return json.loads(resp["body"])["image"]


def _list(params=None):
    return list_handler({"queryStringParameters": params}, None)


# ── List all ─────────────────────────────────────────────────────────────

class TestListAll:
    def test_empty_table(self, aws):
        resp = _list()
        assert resp["statusCode"] == 200
        body = json.loads(resp["body"])
        assert body["count"] == 0
        assert body["images"] == []

    def test_returns_all_images(self, aws):
        _upload("a.png")
        _upload("b.png")
        _upload("c.png")

        body = json.loads(_list()["body"])
        assert body["count"] == 3


# ── Filter by tag ─────────────────────────────────────────────────────────

class TestFilterByTag:
    def test_filter_tag_match(self, aws):
        _upload("sun.jpg", tags=["nature", "sunset"])
        _upload("city.jpg", tags=["urban"])
        _upload("forest.jpg", tags=["nature", "green"])

        body = json.loads(_list({"tag": "nature"})["body"])
        assert body["count"] == 2
        assert {i["filename"] for i in body["images"]} == {"sun.jpg", "forest.jpg"}

    def test_filter_tag_no_match(self, aws):
        _upload("sun.jpg", tags=["nature"])

        body = json.loads(_list({"tag": "food"})["body"])
        assert body["count"] == 0


# ── Filter by filename ───────────────────────────────────────────────────

class TestFilterByFilename:
    def test_filter_filename_substring(self, aws):
        _upload("beach_photo.jpg")
        _upload("mountain.jpg")
        _upload("beach_sunset.png")

        body = json.loads(_list({"filename": "beach"})["body"])
        assert body["count"] == 2

    def test_filter_filename_case_insensitive(self, aws):
        _upload("Beach_Photo.jpg")
        _upload("mountain.jpg")

        body = json.loads(_list({"filename": "beach"})["body"])
        assert body["count"] == 1
        assert body["images"][0]["filename"] == "Beach_Photo.jpg"

    def test_filter_filename_no_match(self, aws):
        _upload("test.jpg")

        body = json.loads(_list({"filename": "zzz"})["body"])
        assert body["count"] == 0


# ── Filter by description ────────────────────────────────────────────────

class TestFilterByDescription:
    def test_filter_description_substring(self, aws):
        _upload("a.jpg", description="Taken at golden hour")
        _upload("b.jpg", description="Night sky photo")

        body = json.loads(_list({"description": "golden"})["body"])
        assert body["count"] == 1
        assert body["images"][0]["filename"] == "a.jpg"

    def test_filter_description_case_insensitive(self, aws):
        _upload("a.jpg", description="Golden Hour shot")
        _upload("b.jpg", description="Night sky")

        body = json.loads(_list({"description": "golden"})["body"])
        assert body["count"] == 1

    def test_filter_description_no_match(self, aws):
        _upload("a.jpg", description="rainy day")

        body = json.loads(_list({"description": "sunshine"})["body"])
        assert body["count"] == 0


# ── Combined filters ─────────────────────────────────────────────────────

class TestCombinedFilters:
    def test_tag_and_filename(self, aws):
        _upload("beach_photo.jpg", tags=["nature"])
        _upload("beach_selfie.jpg", tags=["people"])
        _upload("mountain.jpg", tags=["nature"])

        body = json.loads(_list({"tag": "nature", "filename": "beach"})["body"])
        assert body["count"] == 1
        assert body["images"][0]["filename"] == "beach_photo.jpg"
