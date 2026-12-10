#!/usr/bin/env bash
# One-shot sync from two saved Claude_Docs.export results (html, docx) → build, encrypt, commit, push.
# Usage: scripts/sync.sh HTML_RESULT.json DOCX_RESULT.json [PASSWORD_FILE]
set -euo pipefail
cd "$(dirname "$0")/.."
PW="${3:-/mnt/project-files/github-site/.site-password}"
R=$(python3 -I scripts/decode_export.py "$1" /tmp/lz.html)
python3 -I scripts/decode_export.py "$2" /tmp/lz.docx >/dev/null
[ -z "${FORCE:-}" ] && [ "$R" = "$(cat .last-rev 2>/dev/null)" ] && { echo "rev $R already published"; exit 0; }
python3 -I scripts/cache_blobs.py /tmp/lz.html /tmp/lz.docx
python3 -I scripts/build.py /tmp/lz.html /tmp/lz.docx /tmp/plain.html
grep -q 'id="k-weitere-themen"' /tmp/plain.html && echo "WARN: topics in 'Weitere Themen' – extend scripts/categories.json"
scripts/encrypt.sh /tmp/plain.html "$PW"
if grep -q 'Lernzettel</h1>' index.html; then echo "ERROR: plaintext in index.html"; git checkout index.html; exit 1; fi
echo "$R" > .last-rev
git add -A
git -c user.name="dan593926-eng" -c user.email="236474303+dan593926-eng@users.noreply.github.com" commit -q -m "${MSG:-Sync Lernzettel rev $R}"
git -c push.negotiate=true push 2>&1 | tail -1
echo "published rev $R"
