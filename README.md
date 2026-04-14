# image-api

Serverless image store built on API Gateway + Lambda + S3 + DynamoDB, running locally via LocalStack.

Four endpoints: upload, list (with filters), get (returns a pre-signed download URL), delete.

---

## Stack

```
API Gateway
  POST   /images            → upload-image   Lambda  → S3 + DynamoDB
  GET    /images            → list-images    Lambda  ← DynamoDB scan
  GET    /images/{image_id} → get-image      Lambda  ← DynamoDB + S3 presign
  DELETE /images/{image_id} → delete-image   Lambda  → S3 + DynamoDB
```

---

## Local setup

You need Docker, the AWS CLI v2, Python 3.7+, `zip`, and `jq` (for the
upload helper). On macOS: `brew install awscli jq`.

```bash
# one-time: create a venv and install deps
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements-dev.txt

# start LocalStack (use `docker compose` on Docker v2, `docker-compose` on v1)
docker compose up -d

# provision bucket, table, lambdas, API Gateway
bash scripts/setup_resources.sh
```

The setup script writes the generated API Gateway URL to
`scripts/.base_url` so it survives across re-runs. Export it once:

```bash
export BASE_URL="$(cat scripts/.base_url)"
```

Re-running `setup_resources.sh` is safe — every resource is
check-then-create, and the API Gateway is reused, so `BASE_URL` stays
stable.

---

## API

### Upload — `POST /images`

Body is JSON. `filename` and `image_data` (base64) are required.

The easy way — use the helper script. It handles cross-platform base64
encoding and writes the JSON to a temp file so you don't run into
`argument list too long` for anything bigger than a thumbnail:

```bash
scripts/upload_image.sh cats.jpg "Two cats on a sofa" "pets,cats"
```

The manual way, for small payloads only (large base64 blobs will exceed
your shell's argument limit on both macOS and Linux):

```bash
# macOS/Linux portable: pipe through `tr -d '\n'` to strip line wraps
IMAGE_B64=$(base64 < small.jpg | tr -d '\n')

jq -n \
  --arg fn "small.jpg" \
  --arg ct "image/jpeg" \
  --arg img "$IMAGE_B64" \
  '{filename:$fn, content_type:$ct, description:"", tags:[], image_data:$img}' \
  > /tmp/payload.json

curl -sS -X POST "$BASE_URL/images" \
  -H "Content-Type: application/json" \
  --data-binary @/tmp/payload.json
```

Response `201`:
```json
{
  "message": "Image uploaded successfully",
  "image": {
    "image_id": "a1b2c3...",
    "filename": "photo.jpg",
    "s3_key": "images/a1b2c3.../photo.jpg",
    "content_type": "image/jpeg",
    "description": "Sunset at the beach",
    "tags": ["nature", "sunset"],
    "size_bytes": 204800,
    "created_at": "2026-04-14T10:30:00+00:00"
  }
}
```

---

### List — `GET /images`

Optional query params (combinable, all case-insensitive for string fields):

| Param         | Behaviour                                  |
|---------------|--------------------------------------------|
| `tag`         | images whose `tags` list contains this value |
| `filename`    | images whose filename contains this substring |
| `description` | images whose description contains this substring |

```bash
curl "$BASE_URL/images"
curl "$BASE_URL/images?tag=sunset"
curl "$BASE_URL/images?filename=beach"
curl "$BASE_URL/images?tag=nature&filename=beach"
```

Response `200`:
```json
{ "count": 2, "images": [ ... ] }
```

---

### Get / Download — `GET /images/{image_id}`

Returns metadata plus a 1-hour pre-signed S3 URL.

```bash
curl "$BASE_URL/images/a1b2c3..."

# pipe directly to download
curl -o out.jpg "$(curl -s $BASE_URL/images/a1b2c3... | python3 -c 'import sys,json; print(json.load(sys.stdin)["download_url"])')"
```

---

### Delete — `DELETE /images/{image_id}`

Removes the S3 object, then the DynamoDB record.

```bash
curl -X DELETE "$BASE_URL/images/a1b2c3..."
```

---

## Running tests

Tests use **moto** to mock S3 and DynamoDB in-process — no LocalStack needed.

```bash
pytest tests/ -v

# with coverage
pytest tests/ -v --cov=lambdas --cov-report=term-missing
```

---

## Scalability

The service is designed to handle many concurrent users without any shared
state between requests:

- **Lambda** scales horizontally per request — each upload/list/get/delete
  runs in its own execution environment, no locks, no connection pools to
  exhaust. The handlers hold no in-memory state between invocations.
- **DynamoDB** is provisioned with `PAY_PER_REQUEST` (on-demand) billing, so
  throughput auto-scales with traffic. The schema uses `image_id` as the
  partition key, which spreads writes evenly across partitions.
- **S3** handles object storage directly. Downloads go through pre-signed
  URLs, so the image binary never flows back through Lambda — clients hit S3
  directly. That keeps Lambda memory + duration (and therefore cost) flat
  regardless of file size.
- **API Gateway** fronts everything and absorbs burst traffic.

The one known bottleneck is the list endpoint: it does a DynamoDB `Scan`,
which is O(table size). Acceptable at the scale of this assignment; in
production you'd add a GSI on `tags` or push metadata into a search index
(OpenSearch) and query that instead.

## Notes

- **Uploads are base64 over JSON.** API Gateway's 10 MB payload cap means this works for normal photos. For anything larger, switch to pre-signed PUT URLs so the client uploads straight to S3.
- **Tag filter is case-sensitive** (it's an exact list membership check on the DynamoDB side). Filename and description filters are case-insensitive (handled in Python after the scan).
- **Pre-signed URLs expire in 1 hour.** Adjust `PRESIGNED_URL_EXPIRY` in `get_image.py` if needed.
- **List response is not paginated.** Internally the handler follows `LastEvaluatedKey`, but the API returns everything in one payload. Fine for this assignment; a real build would expose a `next_token` in the response.

---

## Troubleshooting

A few things I hit while iterating on this:

- **`docker-compose: command not found`** — Docker Desktop 2.x ships
  `docker compose` (v2, space) not `docker-compose` (v1, hyphen). Both
  work with the `docker-compose.yml` in this repo; use whichever your
  install has.
- **`Unable to locate credentials`** — LocalStack accepts anything, but
  the AWS CLI still needs *something*. `setup_resources.sh` exports
  `AWS_ACCESS_KEY_ID=test` / `AWS_SECRET_ACCESS_KEY=test` if your env
  doesn't already have them.
- **LocalStack starts in Pro mode and dies** — usually a stale
  `LOCALSTACK_AUTH_TOKEN` in your shell. `unset LOCALSTACK_AUTH_TOKEN`
  and restart. The compose file blanks both `LOCALSTACK_AUTH_TOKEN` and
  `LOCALSTACK_API_KEY` and disables persistence so the state can't go
  stale between runs.
- **`Permission denied: /var/task/lambdas/upload_image.py`** — the zip
  preserved the file's owner-only mode. The setup script now runs
  `chmod -R a+rX lambdas/` before packaging to prevent this.
- **`zsh: argument list too long: curl`** — base64-encoded image is
  too big for an inline shell argument. Use `scripts/upload_image.sh`
  or write the payload to a file and pass `--data-binary @payload.json`.
- **`502 Internal server error` from API Gateway** — the Lambda threw.
  Get the real error from LocalStack's logs:
  ```bash
  docker logs image-api-localstack --tail 100
  ```
  The handlers log to stderr with `exception()` on every failure path,
  so the traceback is in there.
- **BASE_URL changed after re-running setup** — it shouldn't anymore.
  The script reuses an existing `ImageAPI` REST API and writes the URL
  to `scripts/.base_url`. If you get a stale 404, re-export:
  `export BASE_URL="$(cat scripts/.base_url)"`.

## Teardown

```bash
docker compose down
```

No volumes to clean up — `PERSISTENCE=0` is set in compose so LocalStack
state disappears when the container stops.
