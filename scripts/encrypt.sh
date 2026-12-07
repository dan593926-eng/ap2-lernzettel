#!/usr/bin/env bash
# Encrypt the built page with StatiCrypt (AES-256, password checked in the browser).
# Usage: scripts/encrypt.sh PLAIN.html PASSWORD_FILE
# Writes ./index.html. The salt lives in .staticrypt.json so "Angemeldet bleiben" survives updates.
set -euo pipefail
PLAIN="$1"; PWFILE="$2"
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
TMP="$(mktemp -d)"
cp "$PLAIN" "$TMP/index.html"
cd "$ROOT"
npx --yes staticrypt@3.5.4 "$TMP/index.html" -d "$TMP/out" \
  --password "$(cat "$PWFILE")" --short --remember 30 \
  --config .staticrypt.json \
  --template-title "AP2 Lernzettel" \
  --template-instructions "Bitte Passwort eingeben." \
  --template-button "Öffnen" \
  --template-placeholder "Passwort" \
  --template-remember "Angemeldet bleiben (30 Tage)" \
  --template-error "Falsches Passwort" \
  --template-color-primary "#2f6fdb" --template-color-secondary "#f4f4f1" >/dev/null
cp "$TMP/out/index.html" "$ROOT/index.html"
rm -rf "$TMP"
echo "OK: index.html encrypted ($(du -k "$ROOT/index.html" | cut -f1) KiB)"
