#!/usr/bin/env python3
"""Decode a saved Claude_Docs.export tool result (JSON array) into the file. Prints the doc rev.
Usage: python3 -I decode_export.py RESULT.json OUT_FILE"""
import base64, json, sys
d = json.load(open(sys.argv[1], encoding="utf-8"))
for part in d:
    t = part.get("text", "")
    if t.startswith("{") and "bytes_b64" in t:
        j = json.loads(t)
        open(sys.argv[2], "wb").write(base64.b64decode(j["data"]["bytes_b64"]))
        print(j.get("rev")); break
else:
    sys.exit("no export payload found")
