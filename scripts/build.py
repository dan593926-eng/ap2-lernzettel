#!/usr/bin/env python3
"""Build the Lernzettel site from the Claude Doc exports.

Inputs:  the doc's HTML export (text) and its DOCX export (rendered diagrams + pictures, in document order).
Output:  one self-contained HTML file (all images inlined), not yet encrypted.

Site features
  * one topic per screen (hash routing: #<topic-id>), prev/next, sidebar grouped by scripts/categories.json
  * step-by-step slides: consecutive pictures whose caption starts with "Schritt 1/4", "Schritt 2/4" …
    become one swipeable slideshow with a progress bar
  * practice questions: a paragraph starting with bold "Frage" followed by a blockquote → the blockquote
    is hidden behind "Antwort zeigen"

Usage: python3 -I build.py LZ.html LZ.docx OUT.html
"""
import base64, datetime, html, io, json, os, re, sys, zipfile

src_html, src_docx, out = sys.argv[1:4]
body = open(src_html, encoding="utf-8").read()
HERE = os.path.dirname(os.path.abspath(__file__))

# --- images from the DOCX, in document order -------------------------------
z = zipfile.ZipFile(src_docx)
doc = z.read("word/document.xml").decode("utf-8")
rels = z.read("word/_rels/document.xml.rels").decode("utf-8")
rmap = {}
for m in re.finditer(r"<Relationship\b[^>]*>", rels):
    tag = m.group(0)
    i = re.search(r'Id="([^"]+)"', tag); t = re.search(r'Target="([^"]+)"', tag)
    if i and t: rmap[i.group(1)] = t.group(1)
media = []  # (descr, target) for every picture in the DOCX, in document order
for dm in re.finditer(r"<w:drawing>.*?</w:drawing>", doc, re.S):
    d = re.search(r'<wp:docPr[^>]*descr="([^"]*)"', dm.group(0))
    r = re.search(r'r:embed="([^"]+)"', dm.group(0))
    if r: media.append((html.unescape(d.group(1)) if d else "", rmap[r.group(1)]))

# Local copies of uploaded slide images (blob id -> PNG). The DOCX export has a
# size cap and leaves out pictures past it, so these are taken from the cache.
CACHE = os.environ.get("BLOBCACHE", "/mnt/project-files/github-site/blobcache")


def image(name, path=None):
    """Return (data-uri, width, height); converts to WebP when smaller."""
    if path:
        data = open(path, "rb").read(); ext = path.rsplit(".", 1)[-1].lower()
    else:
        data = z.read("word/" + name.lstrip("/").replace("word/", ""))
        ext = name.rsplit(".", 1)[-1].lower()
    w = h = None
    try:
        from PIL import Image
        im = Image.open(io.BytesIO(data))
        if im.width > 1100:
            im = im.resize((1100, round(im.height * 1100 / im.width)), Image.LANCZOS)
        w, h = im.size
        buf = io.BytesIO(); im.save(buf, "WEBP", quality=82, method=6)
        if buf.tell() < len(data): data, ext = buf.getvalue(), "webp"
    except Exception:
        pass
    mime = {"png": "image/png", "jpg": "image/jpeg", "jpeg": "image/jpeg", "gif": "image/gif",
            "svg": "image/svg+xml", "webp": "image/webp"}.get(ext, "image/png")
    return f"data:{mime};base64," + base64.b64encode(data).decode(), w, h


def strip_tags(x):
    return html.unescape(re.sub("<[^>]+>", "", x)).strip()


slots = list(re.finditer(r'<figure data-embed="[^"]*">.*?</figure>|<img src="blob/[^"]*"[^>]*>', body, re.S))
def norm(x):
    return " ".join(strip_tags(x).split())


parts, last, k, fromcache = [], 0, 0, 0
for m in slots:
    parts.append(body[last:m.start()])
    s = m.group(0)
    if s.startswith("<figure"):
        cap = re.search(r"<figcaption>(.*?)</figcaption>", s, re.S); cap = cap.group(1) if cap else ""
        bid = None
    else:
        a = re.search(r'alt="([^"]*)"', s); cap = a.group(1) if a else ""
        bid = re.search(r'src="blob/([^"]+)"', s).group(1)
    key = norm(cap)
    hit = k < len(media) and norm(media[k][0]) == key
    cpath = next((os.path.join(CACHE, f"{bid}.{e}") for e in ("png", "jpg", "jpeg", "gif", "webp")
                  if bid and os.path.exists(os.path.join(CACHE, f"{bid}.{e}"))), None)
    if cpath:
        uri, w, h = image(None, cpath); fromcache += 1
        if hit: k += 1
    elif hit:
        uri, w, h = image(media[k][1]); k += 1
    else:
        got = media[k][0] if k < len(media) else "(end of DOCX)"
        sys.exit(f"ERROR: picture '{key[:70]}' is not in the DOCX (next there: '{got[:70]}') and not in {CACHE}.")
    dims = f' width="{w}" height="{h}"' if w else ""
    parts.append(f'<figure class="pic"><img src="{uri}"{dims} alt="{html.escape(strip_tags(cap), quote=True)}">'
                 f'<figcaption>{cap}</figcaption></figure>')
    last = m.end()
if k != len(media):
    sys.exit(f"ERROR: {len(media) - k} DOCX pictures were not matched; order is off.")
parts.append(body[last:])
body = "".join(parts)
body = re.sub(r'<p>\s*(<figure class="pic">.*?</figure>)\s*</p>', r'\1', body, flags=re.S)

# --- step slideshows ----------------------------------------------------------
STEP = re.compile(r"^\s*Schritt\s+(\d+)\s*(?:/|von)\s*(\d+)\s*[:·.\-–]?\s*(.*)$", re.I | re.S)


def make_steps(sec):
    figs = list(re.finditer(r'<figure class="pic">.*?</figure>', sec, re.S))
    groups, cur = [], []
    for f in figs:
        cap = re.search(r"<figcaption>(.*?)</figcaption>", f.group(0), re.S).group(1)
        if STEP.match(strip_tags(cap)):
            if cur and sec[cur[-1].end():f.start()].strip() == "":
                cur.append(f); continue
            if len(cur) > 1: groups.append(cur)
            cur = [f]
        else:
            if len(cur) > 1: groups.append(cur)
            cur = []
    if len(cur) > 1: groups.append(cur)
    for g in reversed(groups):
        slides = []
        for k, f in enumerate(g):
            s = f.group(0)
            cap = re.search(r"<figcaption>(.*?)</figcaption>", s, re.S).group(1)
            mm = STEP.match(strip_tags(cap))
            text = html.escape(mm.group(3)) if mm else cap
            img = re.search(r"<img[^>]*>", s).group(0)
            slides.append(f'<div class="slide"{" hidden" if k else ""}>{img}<p class="stxt">'
                          f'<b>Schritt {k + 1} von {len(g)}</b> {text}</p></div>')
        widget = (f'<div class="steps" data-n="{len(g)}"><div class="sbar"><i style="width:{100 / len(g):.1f}%"></i></div>'
                  f'{"".join(slides)}<div class="sctl"><button class="sprev" disabled>← Zurück</button>'
                  f'<span class="scount">1 / {len(g)}</span><button class="snext">Weiter →</button></div></div>')
        sec = sec[:g[0].start()] + widget + sec[g[-1].end():]
    return sec


# --- practice questions: hide the answer -------------------------------------
def make_questions(sec):
    return re.sub(r'(<p><strong>Frage\b.*?</p>)\s*(<blockquote>.*?</blockquote>)',
                  r'\1<details class="ans"><summary>Antwort zeigen</summary>\2</details>', sec, flags=re.S)


# --- split into topics and group them ---------------------------------------
body = re.sub(r'\s*·\s*<span data-atom="mention"[^>]*>.*?</span>', "", body, count=1)
title_m = re.search(r"<h1[^>]*>(.*?)</h1>", body, re.S)
title = strip_tags(title_m.group(1)) if title_m else "Lernzettel"
body = re.sub(r"<table>", '<div class="tw"><table>', body)
body = re.sub(r"</table>", "</table></div>", body)

cfg = json.load(open(os.path.join(HERE, "categories.json"), encoding="utf-8"))
h2 = list(re.finditer(r'<h2 id="([^"]+)">(.*?)</h2>', body, re.S))
pre = body[:h2[0].start()] if h2 else body
pre = re.sub(r"<h1[^>]*>.*?</h1>", "", pre, count=1, flags=re.S)
pre = re.sub(r"<p>\s*<time[^>]*>.*?</time>\s*</p>", "", pre, count=1, flags=re.S)
topics = []
for i, m in enumerate(h2):
    end = h2[i + 1].start() if i + 1 < len(h2) else len(body)
    topics.append({"id": m.group(1), "title": m.group(2), "html": body[m.end():end]})
cats = [{"name": c["name"], "patterns": c["patterns"], "items": []} for c in cfg["categories"]]
cats.append({"name": cfg["fallback"], "patterns": [], "items": []})
for t in topics:
    plain = strip_tags(t["title"])
    for c in cats:
        if not c["patterns"] or any(re.search(p, plain, re.I) for p in c["patterns"]):
            c["items"].append(t); break
cats = [c for c in cats if c["items"]]


def slug(x):
    return "k-" + re.sub(r"[^a-z0-9]+", "-", x.lower()).strip("-")


order = []  # flat reading order
for n, c in enumerate(cats, 1):
    c["n"], c["slug"] = n, slug(c["name"])
    for j, t in enumerate(c["items"], 1):
        t["no"], t["cat"] = f"{n}.{j}", c
        order.append(t)

articles, nav = [], []
for idx, t in enumerate(order):
    sec = make_questions(make_steps(t["html"]))
    sec = re.sub(r"<(/?)h([3-5])\b", lambda m: f"<{m.group(1)}h{int(m.group(2)) + 1}", sec)
    prv = order[idx - 1] if idx else None
    nxt = order[idx + 1] if idx + 1 < len(order) else None
    pn = '<div class="pn">' + (
        f'<a class="prev" href="#{prv["id"]}"><small>← {prv["no"]}</small>{prv["title"]}</a>' if prv else "<span></span>") + (
        f'<a class="next" href="#{nxt["id"]}"><small>{nxt["no"]} →</small>{nxt["title"]}</a>' if nxt else "<span></span>") + "</div>"
    articles.append(
        f'<article class="topic" id="{t["id"]}" hidden><p class="crumb"><a href="#{t["cat"]["slug"]}">{t["cat"]["n"]}. '
        f'{html.escape(t["cat"]["name"])}</a> · Thema {idx + 1} von {len(order)}</p>'
        f'<h2><span class="no">{t["no"]}</span> {t["title"]}</h2>{sec}{pn}</article>')

cat_pages, home_cards = [], []
for c in cats:
    lis = "".join(f'<li><a href="#{t["id"]}"><span class="no">{t["no"]}</span> {t["title"]}</a></li>' for t in c["items"])
    nav.append(f'<details data-cat="{c["slug"]}"><summary><a href="#{c["slug"]}">{c["n"]}. {html.escape(c["name"])}</a>'
               f' <small>({len(c["items"])})</small></summary><ul>{lis}</ul></details>')
    cat_pages.append(f'<article class="topic catpage" id="{c["slug"]}" hidden><p class="crumb"><a href="#">Übersicht</a></p>'
                     f'<h2><span class="no">{c["n"]}.</span> {html.escape(c["name"])}</h2><ol class="tlist">{lis}</ol></article>')
    home_cards.append(f'<a class="card" href="#{c["slug"]}"><b>{c["n"]}. {html.escape(c["name"])}</b>'
                      f'<span>{len(c["items"])} Themen</span></a>')

synced = datetime.datetime.now(datetime.timezone(datetime.timedelta(hours=1))).strftime("%d.%m.%Y %H:%M")
home = (f'<article class="topic" id="home"><h1>{html.escape(title)}</h1>'
        f'<p class="meta">Zuletzt synchronisiert: {synced} (MEZ) · {len(order)} Themen</p>'
        f'<div class="cards">{"".join(home_cards)}</div>{pre}</article>')

CSS = """
:root{--bg:#fbfbf9;--fg:#1f1f1d;--mut:#6b6a66;--line:#e3e1db;--acc:#2f6fdb;--card:#fff;--code:#f1f0ec;--soft:#eaf1fd}
@media (prefers-color-scheme:dark){:root{--bg:#1b1b1a;--fg:#ecebe7;--mut:#a4a29c;--line:#3a3936;--acc:#7aa7ff;--card:#232321;--code:#2c2b29;--soft:#22304a} .pic img,.slide img{background:#fff}}
*{box-sizing:border-box}
body{margin:0;background:var(--bg);color:var(--fg);font:16px/1.6 system-ui,-apple-system,"Segoe UI",Roboto,sans-serif}
.wrap{display:grid;grid-template-columns:300px minmax(0,1fr);max-width:1300px;margin:0 auto}
nav{position:sticky;top:0;height:100vh;overflow:auto;padding:16px 14px 40px;border-right:1px solid var(--line);font-size:14px}
nav .home{display:block;font-weight:700;margin:0 0 10px;color:var(--fg);text-decoration:none}
nav input{width:100%;padding:7px 10px;border:1px solid var(--line);border-radius:8px;background:var(--card);color:var(--fg);margin-bottom:8px}
nav ul{margin:2px 0 8px;padding-left:12px;list-style:none} nav li{margin:2px 0}
nav li a{display:block;padding:3px 6px;border-radius:6px;color:var(--fg);text-decoration:none}
nav li a:hover{background:var(--code)} nav li a.on{background:var(--soft);color:var(--acc);font-weight:600}
nav details{margin:3px 0} nav summary{cursor:pointer;font-weight:600;padding:4px 0} nav summary a{color:var(--fg);text-decoration:none}
nav summary small{color:var(--mut);font-weight:400}
.no{color:var(--mut);font-variant-numeric:tabular-nums;margin-right:3px}
main{padding:22px 40px 80px;max-width:920px;min-width:0}
h1{font-size:30px;margin:6px 0 4px} h2{font-size:26px;margin:4px 0 16px;line-height:1.3} h3{font-size:19px} h4{font-size:17px}
a{color:var(--acc)} .meta,.crumb{color:var(--mut);font-size:14px;margin:0 0 6px} .crumb a{color:var(--mut)}
.cards{display:grid;grid-template-columns:repeat(auto-fill,minmax(210px,1fr));gap:12px;margin:18px 0 28px}
.card{display:block;padding:14px;border:1px solid var(--line);border-radius:12px;background:var(--card);color:var(--fg);text-decoration:none}
.card:hover{border-color:var(--acc)} .card span{display:block;color:var(--mut);font-size:13px}
.tlist{font-size:17px;line-height:2} .tlist a{text-decoration:none}
.tw{overflow-x:auto;margin:12px 0}
table{border-collapse:collapse;width:100%;font-size:14.5px;background:var(--card)}
th,td{border:1px solid var(--line);padding:6px 9px;text-align:left;vertical-align:top} th{background:var(--code)}
td p,th p,li p{margin:0}
blockquote{margin:12px 0;padding:8px 14px;border-left:4px solid var(--acc);background:var(--card);border-radius:0 8px 8px 0}
blockquote p{margin:4px 0}
code{background:var(--code);padding:1px 5px;border-radius:4px;font-size:.92em}
pre{background:var(--code);padding:12px;border-radius:8px;overflow:auto} pre code{padding:0;background:none}
.pic{margin:18px 0} .pic img,.slide img{max-width:100%;height:auto;border:1px solid var(--line);border-radius:10px;display:block}
.pic figcaption{color:var(--mut);font-size:13px;margin-top:4px}
.steps{margin:20px 0;padding:14px;border:1px solid var(--line);border-radius:14px;background:var(--card);user-select:none}
.sbar{height:6px;background:var(--code);border-radius:3px;overflow:hidden;margin-bottom:12px} .sbar i{display:block;height:100%;background:var(--acc);transition:width .25s}
.stxt{margin:10px 2px 4px;font-size:15.5px} .stxt b{color:var(--acc);margin-right:4px}
.sctl{display:flex;align-items:center;justify-content:space-between;gap:10px;margin-top:8px}
.sctl button{padding:8px 16px;border-radius:10px;border:1px solid var(--line);background:var(--bg);color:var(--fg);font-size:15px;cursor:pointer}
.sctl button.snext{background:var(--acc);border-color:var(--acc);color:#fff} .sctl button:disabled{opacity:.35;cursor:default}
.scount{color:var(--mut);font-variant-numeric:tabular-nums}
details.ans{margin:8px 0 16px} details.ans>summary{display:inline-block;cursor:pointer;padding:6px 14px;border-radius:999px;background:var(--soft);color:var(--acc);font-weight:600;font-size:14px;list-style:none}
details.ans>summary::-webkit-details-marker{display:none} details.ans[open]>summary{margin-bottom:4px}
.pn{display:grid;grid-template-columns:1fr 1fr;gap:12px;margin-top:48px;padding-top:16px;border-top:1px solid var(--line)}
.pn a{display:block;padding:12px 14px;border:1px solid var(--line);border-radius:12px;text-decoration:none;color:var(--fg);background:var(--card);font-size:15px}
.pn a:hover{border-color:var(--acc)} .pn small{display:block;color:var(--acc);font-weight:600} .pn .next{text-align:right}
#menu{display:none}
#sres .cnt,#sres .none{color:var(--mut);font-size:13px;margin:4px 2px 8px}
#sres .hit{border-bottom:1px solid var(--line);padding:6px 0 8px}
#sres a{display:block;text-decoration:none;color:var(--fg);border-radius:6px;padding:3px 6px}
#sres a:hover{background:var(--code)} #sres .ht{font-weight:600} #sres .sn{font-size:12.5px;color:var(--mut);line-height:1.45}
#sres mark,.flash{background:#ffe58a;color:#1f1f1d;border-radius:3px}
.flash{animation:fl 2.4s ease-out forwards} @keyframes fl{0%,60%{background:#ffe58a}100%{background:transparent}}
@media (max-width:860px){.wrap{display:block} nav{position:fixed;inset:44px 0 0 0;height:auto;z-index:9;background:var(--bg);display:none;border:0}
 nav.open{display:block} #menu{display:block;position:sticky;top:0;z-index:10;width:100%;padding:11px 14px;border:0;border-bottom:1px solid var(--line);background:var(--card);color:var(--fg);font-size:15px;text-align:left}
 main{padding:16px} h2{font-size:22px} .pn{grid-template-columns:1fr}}
"""

JS = r"""
const nav=document.querySelector('nav');
function route(){
  let id=decodeURIComponent(location.hash.slice(1))||'home';
  let el=document.getElementById(id);
  if(!el||!el.classList.contains('topic')){el=document.getElementById('home');id='home'}
  document.querySelectorAll('article.topic').forEach(a=>a.hidden=a!==el);
  document.querySelectorAll('nav li a').forEach(a=>{const on=a.getAttribute('href')==='#'+id;a.classList.toggle('on',on);
    if(on){const d=a.closest('details');if(d)d.open=true;a.scrollIntoView({block:'nearest'})}});
  const c=el.querySelector('.crumb a');document.title=(el.querySelector('h2')||{}).textContent||'AP2 Lernzettel';
  nav.classList.remove('open');window.scrollTo(0,0);
}
window.addEventListener('hashchange',route);
document.getElementById('menu').onclick=()=>nav.classList.toggle('open');

/* ---------- Suche: Groß/klein egal, Umlaute egal, Tippfehler ok, Volltext mit Sprung zur Stelle ---------- */
const norm=s=>s.toLowerCase().replace(/ä/g,'ae').replace(/ö/g,'oe').replace(/ü/g,'ue').replace(/ß/g,'ss')
  .normalize('NFD').replace(/[̀-ͯ]/g,'').replace(/[^a-z0-9]+/g,' ').trim();
const toks=s=>norm(s).split(' ').filter(Boolean);
let IDX=null,VOC=null;
function buildIdx(){
  IDX=[];VOC=new Map();
  document.querySelectorAll('article.topic:not(.catpage):not(#home)').forEach(a=>{
    const h=a.querySelector('h2'),title=h?h.textContent:'';
    const add=(el,text,kind)=>{text=text.replace(/\s+/g,' ').trim();if(!text)return;
      const id=IDX.length,tk=toks(text);IDX.push({a,el,text,kind,title,tk});
      tk.forEach(t=>{if(!VOC.has(t))VOC.set(t,new Set());VOC.get(t).add(id)})};
    add(h,title,'t');
    a.querySelectorAll('h3,h4,h5,h6,p,li,tr,pre,figcaption').forEach(el=>{
      if(el.closest('.pn,.crumb'))return;
      if(el.tagName==='P'&&el.closest('li,td,th,blockquote'))return;
      if(el.tagName==='LI'&&el.querySelector('li'))return;
      add(el,el.tagName==='TR'?[...el.cells].map(c=>c.textContent.trim()).join(' · '):el.textContent,/^H/.test(el.tagName)?'h':'x')});
    a.querySelectorAll('blockquote').forEach(el=>{if(!el.closest('details.ans'))add(el,el.textContent,'x')});
    a.querySelectorAll('details.ans').forEach(el=>add(el,el.textContent.replace('Antwort zeigen',''),'x'));
  });
}
function lev(a,b,max){ // Damerau-Levenshtein (OSA) mit Abbruch
  const n=a.length,m=b.length;if(Math.abs(n-m)>max)return max+1;
  let pp=null,p=Array.from({length:m+1},(_,j)=>j);
  for(let i=1;i<=n;i++){const c=[i];let lo=i;
    for(let j=1;j<=m;j++){let v=Math.min(p[j]+1,c[j-1]+1,p[j-1]+(a[i-1]===b[j-1]?0:1));
      if(pp&&i>1&&j>1&&a[i-1]===b[j-2]&&a[i-2]===b[j-1])v=Math.min(v,pp[j-2]+1);c[j]=v;if(v<lo)lo=v}
    if(lo>max)return max+1;pp=p;p=c}
  return p[m];
}
function matchWord(w){ // -> Map(blockId -> score)
  const res=new Map(),put=(ids,sc)=>ids.forEach(id=>{if((res.get(id)||0)<sc)res.set(id,sc)});
  const max=w.length>=8?2:w.length>=4?1:0;
  for(const [t,ids] of VOC){
    let sc=0;
    if(t===w)sc=10;else if(t.startsWith(w))sc=8;else if(w.length>=3&&t.includes(w))sc=6;
    else if(max){const d=lev(w,t,max);if(d<=max)sc=5-d;
      else if(t.length>w.length){const d2=lev(w,t.slice(0,w.length),max);if(d2<=max)sc=4-d2}}
    if(sc)put(ids,sc);
  }
  return res;
}
function search(q){
  if(!IDX)buildIdx();
  const ws=[...new Set(toks(q))];if(!ws.length)return [];
  const maps=ws.map(matchWord);
  const blk=new Map();
  maps.forEach((m,k)=>m.forEach((sc,id)=>{const r=blk.get(id)||{s:0,k:0};r.s+=sc;r.k++;blk.set(id,r)}));
  // pro Thema: Titel + Abschnitte zusammen zählen
  const top=new Map(),byA=new Map();
  blk.forEach((r,id)=>{const a=IDX[id].a;if(!byA.has(a))byA.set(a,[]);byA.get(a).push([id,r])});
  blk.forEach((r,id)=>{const b=IDX[id];const tm=top.get(b.a)||{hits:new Map(),best:null};
    maps.forEach((m,k)=>{const sc=m.get(id);if(sc)tm.hits.set(k,Math.max(tm.hits.get(k)||0,sc))});
    let sc=r.s+(r.k===ws.length?20:0)+(b.kind==='t'?6:b.kind==='h'?3:0);
    if(!tm.best||sc>tm.best.sc)tm.best={sc,id};top.set(b.a,tm)});
  const out=[];
  top.forEach((tm,a)=>{if(tm.hits.size<Math.ceil(ws.length*0.67))return;
    let sc=[...tm.hits.values()].reduce((x,y)=>x+y,0)+tm.best.sc+(tm.hits.size===ws.length?30:0);
    // Bonus, wenn die Wörter im Titel stehen
    const full=(byA.get(a)||[]).filter(([,r])=>r.k===ws.length).length;sc+=Math.min(12,2*full);
    const tt=toks(IDX[tm.best.id].title).join(' ');ws.forEach(w=>{if(tt.includes(w))sc+=8;if(tt.startsWith(w))sc+=8});
    const own=(byA.get(a)||[]).filter(([id])=>id!==tm.best.id);const mk=Math.max(0,...own.map(([,r])=>r.k));
    const extra=own.filter(([,r])=>r.k===mk).sort((x,y)=>y[1].s-x[1].s).slice(0,2).map(([id])=>id);
    out.push({a,sc,id:tm.best.id,extra})});
  out.sort((x,y)=>y.sc-x.sc);
  return {ws,res:out.slice(0,25)};
}
const esc=s=>s.replace(/[&<>"]/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[c]));
function snippet(text,ws){
  // Fenster um den ersten Treffer, Treffer markieren (auch Tippfehler: Wort mit kleinstem Abstand)
  const words=text.split(/(\s+)/);const hit=words.map(x=>{const n=norm(x);if(!n)return false;
    return ws.some(w=>{if(n.includes(w))return true;const mx=w.length>=8?2:w.length>=4?1:0;return mx&&n.split(' ').some(t=>lev(w,t,mx)<=mx||lev(w,t.slice(0,w.length),mx)<=mx)})});
  let f=hit.indexOf(true);if(f<0)f=0;let s=Math.max(0,f-14),e=Math.min(words.length,f+30);
  return (s>0?'… ':'')+words.slice(s,e).map((x,i)=>hit[s+i]?'<mark>'+esc(x)+'</mark>':esc(x)).join('')+(e<words.length?' …':'');
}
const q=document.getElementById('q'),box=document.getElementById('sres'),tree=document.getElementById('tree');
let tmr=null;
function render(){
  const v=q.value.trim();
  if(!v){box.hidden=true;tree.hidden=false;box.innerHTML='';return}
  const r=search(v);tree.hidden=true;box.hidden=false;
  if(!r.res||!r.res.length){box.innerHTML='<p class="none">Nichts gefunden. Anderes Wort oder kürzer probieren.</p>';return}
  box.innerHTML='<p class="cnt">'+r.res.length+(r.res.length===25?'+':'')+' Themen gefunden</p>'+r.res.map(x=>{
    const b=IDX[x.id],h2=x.a.querySelector('h2'),no=(h2.querySelector('.no')||{}).textContent||'';
    const ttl=h2.textContent.replace(no,'').trim();
    const lines=[x.id,...x.extra].filter(id=>IDX[id].kind!=='t').map(id=>`<a class="sn" href="#" data-id="${id}">${snippet(IDX[id].text,r.ws)}</a>`).join('');
    return `<div class="hit"><a class="ht" href="#" data-id="${x.id}"><span class="no">${esc(no)}</span> ${esc(ttl)}</a>${lines}</div>`}).join('');
}
q.addEventListener('input',()=>{clearTimeout(tmr);tmr=setTimeout(render,120)});
q.addEventListener('keydown',e=>{if(e.key==='Enter'){const f=box.querySelector('a[data-id]');if(f)f.click()}if(e.key==='Escape'){q.value='';render()}});
box.addEventListener('click',e=>{const l=e.target.closest('a[data-id]');if(!l)return;e.preventDefault();jump(+l.dataset.id)});
function jump(id){
  const b=IDX[id],aid=b.a.id;
  if(location.hash.slice(1)!==aid){history.pushState(null,'','#'+aid)}route();
  if(b.kind==='t')return;
  const el=b.el;let d=el.closest('details');while(d){d.open=true;d=d.parentElement&&d.parentElement.closest('details')}
  const sl=el.closest('.slide');if(sl){const w=sl.closest('.steps');if(w&&w._go)w._go([...w.querySelectorAll('.slide')].indexOf(sl))}
  requestAnimationFrame(()=>{el.scrollIntoView({block:'center'});el.classList.remove('flash');void el.offsetWidth;el.classList.add('flash')});
}
document.querySelectorAll('.steps').forEach(w=>{
  const sl=[...w.querySelectorAll('.slide')],n=sl.length,bar=w.querySelector('.sbar i'),cnt=w.querySelector('.scount'),
        p=w.querySelector('.sprev'),nx=w.querySelector('.snext');let i=0;
  function go(k){i=Math.max(0,Math.min(n-1,k));sl.forEach((s,j)=>s.hidden=j!==i);bar.style.width=((i+1)/n*100)+'%';
    cnt.textContent=(i+1)+' / '+n;p.disabled=i===0;nx.textContent=i===n-1?'Fertig ✓':'Weiter →';nx.disabled=false;}
  w._go=go;p.onclick=()=>go(i-1);nx.onclick=()=>{if(i===n-1){w.classList.add('done');go(0)}else go(i+1)};
  let x0=null;w.addEventListener('touchstart',e=>x0=e.touches[0].clientX,{passive:true});
  w.addEventListener('touchend',e=>{if(x0===null)return;const dx=e.changedTouches[0].clientX-x0;if(Math.abs(dx)>40)go(i+(dx<0?1:-1));x0=null});
  w.tabIndex=0;w.addEventListener('keydown',e=>{if(e.key==='ArrowRight')go(i+1);if(e.key==='ArrowLeft')go(i-1)});
});
route();
"""

page = f"""<!DOCTYPE html>
<html lang="de"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta name="robots" content="noindex, nofollow">
<title>{html.escape(title)}</title>
<style>{CSS}</style></head><body>
<button id="menu">☰ Themen</button>
<div class="wrap"><nav><a class="home" href="#">AP2 Lernzettel</a><input id="q" type="search" placeholder="Suchen: Wort oder Begriff …" autocomplete="off"><div id="sres" hidden></div><div id="tree">{"".join(nav)}</div></nav>
<main>{home}{"".join(cat_pages)}{"".join(articles)}</main></div>
<script>{JS}</script>
</body></html>"""
open(out, "w", encoding="utf-8").write(page)
nsteps = page.count('class="steps"')
print(f"OK: {len(order)} topics in {len(cats)} categories, {len(slots)} images ({fromcache} from cache), {nsteps} slideshows, {len(page) // 1024} KiB -> {out}")
