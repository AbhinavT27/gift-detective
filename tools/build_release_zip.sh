#!/usr/bin/env bash
# Build download/gift-detective.zip for the Claude app upload.
# The folder inside must be named exactly "gift-detective" (= the skill name).
set -euo pipefail
cd "$(dirname "$0")/.."
rm -rf dist download/gift-detective.zip && mkdir -p dist/stage/gift-detective download
cp -r SKILL.md LICENSE README.md scripts samples references dist/stage/gift-detective/
find dist/stage -name '__pycache__' -prune -exec rm -rf {} +
(cd dist/stage && zip -qr ../../download/gift-detective.zip gift-detective)
rm -rf dist
echo "built download/gift-detective.zip"
