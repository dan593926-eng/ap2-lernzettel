#!/usr/bin/env python3
"""Build the Lernzettel page from the Claude Doc exports.

Inputs:  the doc's HTML export (text) and its DOCX export (rendered diagrams + pictures, in document order).
Output:  one self-contained HTML file (all images inlined as base64), not yet encrypted.

Usage: python3 -I build.py LZ.html LZ.docx OUT.html
"""
import base64, datetime, html, re, sys, zipfile

src_html, src_docx, out = sys.argv[1:4]
body = open(src_html, encoding="utf-8").read()

# --- images from the DOCX, in document order -------------------------------
z = zipfile.ZipFile(src_docx)
doc = z.read("word/document.xml").decode("utf-8")
rels = z.read("word/_rels/document.xml.rels").decode("utf-8")
rmap = {}
for m in re.finditer(r"<Relationship\b[^>]*>", rels):
    tag = m.group(0)
    i = re.search(r'Id="([^"]+)"', tag); t = re.search(r'Target="([^"]+)"', tag)
    if i and t: rmap[i.group(1)] = t.group(1)
media = [rmap[r] for r in re.findall(r'r:embed="([^"]+)"', doc)]

def data_uri(name):
    data = z.read("word/" + name.lstrip("/").replace("word/", ""))
    ext = name.rsplit(".", 1)[-1].lower()
    try:  # shrink: WebP is ~4x smaller than PNG and works in every current browser
        import io
        from PIL import Image
        im = Image.open(io.BytesIO(data))
        buf = io.BytesIO(); im.save(buf, "WEBP", quality=88, method=6)
        if buf.tell() < len(data): data, ext = buf.getvalue(), "webp"
    except Exception:
        pass
    mime = {"png": "image/png", "jpg": "image/jpeg", "jpeg": "image/jpeg", "gif": "image/gif", "svg": "image/svg+xml", "webp": "image/webp"}.get(ext, "image/png")
    return f"data:{mime};base64," + base64.b64encode(data).decode()

slots = list(re.finditer(r'<figure data-embed="[^"]*">.*?</figure>|<img src="blob/[^"]*"[^>]*>', body, re.S))
if len(slots) != len(media):
    sys.exit(f"ERROR: {len(slots)} figures/images in HTML but {len(media)} images in DOCX; order cannot be matched safely.")

parts, last = [], 0
for m, name in zip(slots, media):
    parts.append(body[last:m.start()])
    s = m.group(0)
    if s.startswith("<figure"):
        cap = re.search(r"<figcaption>(.*?)</figcaption>", s, re.S)
        cap = cap.group(1) if cap else ""
    else:
        a = re.search(r'alt="([^"]*)"', s); cap = a.group(1) if a else ""
    parts.append(f'<figure class="pic"><img loading="lazy" src="{data_uri(name)}" alt="{html.escape(html.unescape(re.sub("<[^>]+>", "", cap)), quote=True)}"><figcaption>{cap}</figcaption></figure>')
    last = m.end()
parts.append(body[last:])
body = "".join(parts)

# --- byline: drop the mention chip, keep the date -------------------------
body = re.sub(r'\s*·\s*<span data-atom="mention"[^>]*>.*?</span>', "", body, count=1)
title_m = re.search(r"<h1[^>]*>(.*?)</h1>", body, re.S)
title = re.sub("<[^>]+>", "", title_m.group(1)) if title_m else "Lernzettel"

# --- group topics (h2) into categories, reorder, build TOC ------------------
import json, os
cfg = json.load(open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "categories.json"), encoding="utf-8"))
h2 = list(re.finditer(r'<h2 id="([^"]+)">(.*?)</h2>', body, re.S))
pre = body[:h2[0].start()] if h2 else body
topics = []
for i, m in enumerate(h2):
    end = h2[i + 1].start() if i + 1 < len(h2) else len(body)
    topics.append((m.group(1), m.group(2), body[m.start():end]))
cats = [(c["name"], c["patterns"], []) for c in cfg["categories"]] + [(cfg["fallback"], [], [])]
for t in topics:
    plain = html.unescape(re.sub("<[^>]+>", "", t[1]))
    for name, pats, lst in cats:
        if any(re.search(p, plain, re.I) for p in pats) or not pats:
            lst.append(t); break
def slug(x):
    return "k-" + re.sub(r"[^a-z0-9]+", "-", x.lower()).strip("-")
out_parts, toc_parts, n = [pre], [], 0
for name, pats, lst in cats:
    if not lst: continue
    n += 1
    out_parts.append(f'<h2 class="cat" id="{slug(name)}"><span>{n}.</span> {html.escape(name)}</h2>')
    items = []
    for j, (tid, ttl, sec) in enumerate(lst, 1):
        sec = re.sub(r"<(/?)h([3-5])\b", lambda m: f"<{m.group(1)}h{int(m.group(2))+1}", sec)
        sec = re.sub(r'^<h2 id="([^"]+)">', rf'<h3 id="\1"><span class="no">{n}.{j}</span> ', sec, count=1)
        sec = re.sub(r"</h2>", "</h3>", sec, count=1)
        out_parts.append(f'<section class="topic">{sec}</section>')
        items.append(f'<li><a href="#{tid}"><span class="no">{n}.{j}</span> {ttl}</a></li>')
    toc_parts.append(f'<details><summary><a href="#{slug(name)}">{n}. {html.escape(name)}</a> <small>({len(lst)})</small></summary><ul>{"".join(items)}</ul></details>')
body = "".join(out_parts)
toc = topics
toc_html = "".join(toc_parts)

# wrap tables so they scroll on phones
body = re.sub(r"<table>", '<div class="tw"><table>', body)
body = re.sub(r"</table>", "</table></div>", body)

synced = datetime.datetime.now(datetime.timezone(datetime.timedelta(hours=1))).strftime("%d.%m.%Y %H:%M")

page = f"""<!DOCTYPE html>
<html lang="de"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta name="robots" content="noindex, nofollow">
<title>{html.escape(title)}</title>
<style>
:root{{--bg:#fbfbf9;--fg:#1f1f1d;--mut:#6b6a66;--line:#e3e1db;--acc:#2f6fdb;--card:#fff;--code:#f1f0ec}}
@media (prefers-color-scheme:dark){{:root{{--bg:#1b1b1a;--fg:#ecebe7;--mut:#a4a29c;--line:#3a3936;--acc:#7aa7ff;--card:#232321;--code:#2c2b29}} .pic img{{background:#fff}}}}
*{{box-sizing:border-box}}
html{{scroll-behavior:smooth;scroll-padding-top:12px}}
body{{margin:0;background:var(--bg);color:var(--fg);font:16px/1.6 system-ui,-apple-system,"Segoe UI",Roboto,sans-serif}}
.wrap{{display:grid;grid-template-columns:290px minmax(0,1fr);max-width:1280px;margin:0 auto}}
nav{{position:sticky;top:0;height:100vh;overflow:auto;padding:20px 16px;border-right:1px solid var(--line);font-size:14px}}
nav input{{width:100%;padding:7px 10px;border:1px solid var(--line);border-radius:8px;background:var(--card);color:var(--fg);margin-bottom:10px}}
nav ul{{margin:2px 0 8px;padding-left:14px;list-style:none}} nav li{{margin:3px 0}} nav details{{margin:4px 0}} nav summary{{cursor:pointer;font-weight:600;padding:3px 0}} nav summary small{{color:var(--mut);font-weight:400}} .no{{color:var(--mut);font-variant-numeric:tabular-nums;margin-right:2px}} nav a{{color:var(--fg);text-decoration:none}} nav a:hover{{color:var(--acc)}}
main{{padding:24px 40px 80px;max-width:900px}}
h1{{font-size:30px;margin:8px 0 4px}} h2{{font-size:22px;margin:48px 0 12px}} h2.cat{{font-size:25px;margin:64px 0 8px;padding:12px 16px;background:var(--acc);color:#fff;border-radius:10px}} h2.cat span{{opacity:.8}} h3{{font-size:20px;margin:36px 0 10px;padding-top:14px;border-top:1px solid var(--line)}} h4{{font-size:17px}}
a{{color:var(--acc)}}
.meta{{color:var(--mut);font-size:14px}}
.tw{{overflow-x:auto;margin:12px 0}}
table{{border-collapse:collapse;width:100%;font-size:14.5px;background:var(--card)}}
th,td{{border:1px solid var(--line);padding:6px 9px;text-align:left;vertical-align:top}} th{{background:var(--code)}}
td p,th p,li p{{margin:0}}
blockquote{{margin:12px 0;padding:8px 14px;border-left:4px solid var(--acc);background:var(--card);border-radius:0 8px 8px 0}}
blockquote p{{margin:4px 0}}
code{{background:var(--code);padding:1px 5px;border-radius:4px;font-size:.92em}}
pre{{background:var(--code);padding:12px;border-radius:8px;overflow:auto}} pre code{{padding:0;background:none}}
.pic{{margin:18px 0}} .pic img{{max-width:100%;height:auto;border:1px solid var(--line);border-radius:8px;display:block}}
.pic figcaption{{color:var(--mut);font-size:13px;margin-top:4px}}
#menu{{display:none}}
@media (max-width:860px){{.wrap{{display:block}} nav{{position:static;height:auto;border-right:0;border-bottom:1px solid var(--line);display:none}} nav.open{{display:block}}
 #menu{{display:block;position:sticky;top:0;z-index:5;width:100%;padding:10px;border:0;border-bottom:1px solid var(--line);background:var(--card);color:var(--fg);font-size:15px;text-align:left}} main{{padding:16px}}}}
</style></head><body>
<button id="menu" onclick="document.querySelector('nav').classList.toggle('open')">☰ Inhalt</button>
<div class="wrap"><nav><input id="q" type="search" placeholder="Thema suchen …">{toc_html}</nav>
<main>
<p class="meta">Zuletzt synchronisiert: {synced} (MEZ)</p>
{body}
</main></div>
<script>
document.getElementById('q').addEventListener('input',e=>{{const v=e.target.value.toLowerCase();document.querySelectorAll('nav details').forEach(d=>{{const c=d.querySelector('summary').textContent.toLowerCase().includes(v);let k=0;d.querySelectorAll('li').forEach(li=>{{const s=c||li.textContent.toLowerCase().includes(v);li.style.display=s?'':'none';if(s)k++}});d.style.display=k?'':'none';if(v)d.open=true}})}});
document.querySelectorAll('nav a').forEach(a=>a.addEventListener('click',()=>document.querySelector('nav').classList.remove('open')));
</script>
</body></html>"""
open(out, "w", encoding="utf-8").write(page)
print(f"OK: {len(toc)} topics, {len(media)} images, {len(page)//1024} KiB -> {out}")
