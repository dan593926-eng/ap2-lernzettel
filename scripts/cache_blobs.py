#!/usr/bin/env python3
"""Save every picture of the DOCX export that belongs to an uploaded image
(<img src="blob/ID">) into the blob cache as ID.<ext>.

The DOCX export has a size cap and leaves out pictures past it. Pictures saved
once stay in the cache, so later builds still have them.
Usage: python3 -I cache_blobs.py LZ.html LZ.docx [CACHE_DIR]
"""
import html, os, re, sys, zipfile

src_html, src_docx = sys.argv[1:3]
cache = sys.argv[3] if len(sys.argv) > 3 else os.environ.get("BLOBCACHE", "/mnt/project-files/github-site/blobcache")
os.makedirs(cache, exist_ok=True)
body = open(src_html, encoding="utf-8").read()
z = zipfile.ZipFile(src_docx)
doc = z.read("word/document.xml").decode("utf-8")
rels = z.read("word/_rels/document.xml.rels").decode("utf-8")
rmap = {re.search(r'Id="([^"]+)"', t).group(1): re.search(r'Target="([^"]+)"', t).group(1)
        for t in re.findall(r"<Relationship\b[^>]*>", rels)}
media = []
for dm in re.finditer(r"<w:drawing>.*?</w:drawing>", doc, re.S):
    d = re.search(r'<wp:docPr[^>]*descr="([^"]*)"', dm.group(0))
    r = re.search(r'r:embed="([^"]+)"', dm.group(0))
    if r: media.append((html.unescape(d.group(1)) if d else "", rmap[r.group(1)]))


def norm(x):
    return " ".join(html.unescape(re.sub("<[^>]+>", "", x)).split())


k = saved = 0
for m in re.finditer(r'<figure data-embed="[^"]*">.*?</figure>|<img src="blob/[^"]*"[^>]*>', body, re.S):
    s = m.group(0)
    if s.startswith("<figure"):
        c = re.search(r"<figcaption>(.*?)</figcaption>", s, re.S); key = norm(c.group(1) if c else ""); bid = None
    else:
        a = re.search(r'alt="([^"]*)"', s); key = norm(a.group(1) if a else "")
        bid = re.search(r'src="blob/([^"]+)"', s).group(1)
    if k < len(media) and norm(media[k][0]) == key:
        if bid:
            name = media[k][1]; ext = name.rsplit(".", 1)[-1].lower()
            if not any(os.path.exists(os.path.join(cache, f"{bid}.{e}")) for e in ("png", "jpg", "jpeg", "gif", "webp")):
                open(os.path.join(cache, f"{bid}.{ext}"), "wb").write(z.read("word/" + name.lstrip("/").replace("word/", "")))
                saved += 1
        k += 1
print(f"cache: {saved} new pictures saved to {cache} ({k}/{len(media)} DOCX pictures matched)")
