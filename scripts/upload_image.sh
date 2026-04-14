#!/usr/bin/env bash
# Upload a local image file to the running image-api.
#
# Why this exists: curl -d "...${BIG_BASE64}..." blows past the shell's
# argument-length limit on files larger than a few hundred KB, and macOS /
# GNU `base64` have different flags. This wraps both issues.
#
# Usage:
#   scripts/upload_image.sh path/to/photo.jpg [description] [tag1,tag2,...]
#
# Requires: jq, curl, base64, and BASE_URL set (or scripts/.base_url present).

set -euo pipefail

die() { echo "error: $*" >&2; exit 1; }

[ "$#" -ge 1 ] || die "usage: $0 <image-file> [description] [tag1,tag2]"

FILE="$1"
DESCRIPTION="${2:-}"
TAGS_CSV="${3:-}"

[ -f "$FILE" ] || die "file not found: $FILE"
command -v jq >/dev/null 2>&1 || die "jq is required (brew install jq / apt install jq)"

# Resolve BASE_URL from env or from the file setup_resources.sh wrote.
if [ -z "${BASE_URL:-}" ]; then
  BASE_URL_FILE="$(cd "$(dirname "$0")" && pwd)/.base_url"
  [ -f "$BASE_URL_FILE" ] || die "BASE_URL not set and $BASE_URL_FILE missing — run setup_resources.sh first"
  BASE_URL="$(cat "$BASE_URL_FILE")"
fi

# base64: macOS has `-i <file>`, GNU has `-w0`. Both accept stdin with no
# wrapping if we pipe through `tr -d '\n'`, so that's the portable path.
IMAGE_B64="$(base64 < "$FILE" | tr -d '\n')"

# Guess a content type from the extension. jpeg/png/gif/webp cover 99% of cases.
case "${FILE##*.}" in
  jpg|jpeg|JPG|JPEG) CONTENT_TYPE="image/jpeg" ;;
  png|PNG)           CONTENT_TYPE="image/png" ;;
  gif|GIF)           CONTENT_TYPE="image/gif" ;;
  webp|WEBP)         CONTENT_TYPE="image/webp" ;;
  *)                 CONTENT_TYPE="application/octet-stream" ;;
esac

# Build tags array
if [ -n "$TAGS_CSV" ]; then
  TAGS_JSON="$(echo "$TAGS_CSV" | jq -Rc 'split(",") | map(gsub("^\\s+|\\s+$"; ""))')"
else
  TAGS_JSON="[]"
fi

PAYLOAD_FILE="$(mktemp -t image_upload.XXXXXX.json)"
trap 'rm -f "$PAYLOAD_FILE"' EXIT

# jq builds the JSON safely — avoids shell-quoting disasters with the base64 blob.
jq -n \
  --arg filename "$(basename "$FILE")" \
  --arg content_type "$CONTENT_TYPE" \
  --arg description "$DESCRIPTION" \
  --argjson tags "$TAGS_JSON" \
  --arg image_data "$IMAGE_B64" \
  '{filename: $filename, content_type: $content_type, description: $description, tags: $tags, image_data: $image_data}' \
  > "$PAYLOAD_FILE"

echo "Uploading $(basename "$FILE") ($(du -h "$FILE" | cut -f1)) to $BASE_URL/images"
curl -sS -X POST "$BASE_URL/images" \
  -H "Content-Type: application/json" \
  --data-binary "@${PAYLOAD_FILE}" | jq .
