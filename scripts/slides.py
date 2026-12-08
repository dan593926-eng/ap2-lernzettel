#!/usr/bin/env python3
"""Render step-by-step slides (PNG) from compact specs.

Usage: python3 -I slides.py SPEC.py OUTDIR
SPEC.py defines TOPICS = [{"key": "raid", "slides": [slide, ...]}, ...]

slide = {
  "title": "Schritt 1: ...",          # headline inside the picture
  "cap":   "short caption",             # becomes 'Schritt n/N: cap' (alt text → shown under the slide)
  "h": 200,                             # height of the drawing area
  "els": [ ... ],                       # drawing elements, coordinates inside the drawing area (0..760 × 0..h)
  "left":  ("Was passiert?", "Text …"), # explanation box (auto-wrapped)
  "right": ("Was tut der Admin?", "Text …", "acc"),   # optional second box, colour optional
}
elements:
  {"b": [x, y, w, h], "c": "bad", "l": ["Bold first line", "more", ...], "fs": 13}  box (lines wrap)
  {"a": [x1, y1, x2, y2], "c": "edge", "l": "label", "d": 1, "two": 1}             arrow (dashed, both ends)
  {"t": [x, y], "l": "text", "c": "ink", "fs": 13, "b": 1, "an": "middle"}         free text
  {"r": [x, y, w, h], "c": "ok"}                                                    tinted band
  {"p": "M0 0L10 10", "c": "acc", "w": 3, "d": 1}                                   path
"""
import html, os, runpy, subprocess, sys, tempfile, textwrap

C = {"ink": "#1f1f1d", "quiet": "#6b6a66", "edge": "#a9a59b", "acc": "#2f6fdb", "bad": "#d1453b",
     "ok": "#2e9e5b", "warn": "#d98a1c", "violet": "#7b5cd6", "grey": "#8a877f"}
W = 760


def col(c):
    return C.get(c or "edge", c or C["edge"])


def esc(x):
    return html.escape(str(x), quote=True)


def wrap(text, width):
    out = []
    for part in str(text).split("\n"):
        out += textwrap.wrap(part, width) or [""]
    return out


def el_svg(e, oy):
    s = []
    if "r" in e:
        x, y, w, h = e["r"]
        s.append(f'<rect x="{x}" y="{y+oy}" width="{w}" height="{h}" fill="{col(e.get("c"))}" fill-opacity="{e.get("o", 0.12)}"/>')
    if "p" in e:
        dash = ' stroke-dasharray="5 4"' if e.get("d") else ""
        s.append(f'<path transform="translate(0 {oy})" d="{e["p"]}" fill="none" stroke="{col(e.get("c"))}" '
                 f'stroke-width="{e.get("w", 2)}" stroke-linecap="round" stroke-linejoin="round"{dash}/>')
    if "a" in e:
        x1, y1, x2, y2 = e["a"]
        c = col(e.get("c", "edge"))
        mid = "m" + c.strip("#")
        dash = ' stroke-dasharray="5 4"' if e.get("d") else ""
        start = f' marker-start="url(#{mid})"' if e.get("two") else ""
        s.append(f'<line x1="{x1}" y1="{y1+oy}" x2="{x2}" y2="{y2+oy}" stroke="{c}" stroke-width="{e.get("w", 1.6)}"'
                 f' marker-end="url(#{mid})"{start}{dash}/>')
        if e.get("l"):
            lx, ly = e.get("lp", ((x1 + x2) / 2, (y1 + y2) / 2 - 8))
            s.append(f'<text x="{lx}" y="{ly+oy}" text-anchor="middle" font-size="12" fill="{C["quiet"]}">{esc(e["l"])}</text>')
    if isinstance(e.get("b"), list):
        x, y, w, h = e["b"]
        c = e.get("c")
        fill = col(c) if c else "none"
        sw = 2 if c else 1.25
        s.append(f'<rect x="{x}" y="{y+oy}" width="{w}" height="{h}" rx="8" fill="{fill}" fill-opacity="{0.12 if c else 0}" '
                 f'stroke="{col(c) if c else C["edge"]}" stroke-width="{sw}"/>')
        fs = e.get("fs", 13)
        per = max(6, int((w - 16) / (fs * 0.56)))
        lines = []
        for i, l in enumerate(e.get("l", [])):
            for j, ww in enumerate(wrap(l, per)):
                lines.append((ww, i == 0 and not e.get("nb")))
        lh = fs + 5
        y0 = y + h / 2 - (len(lines) - 1) * lh / 2 + fs / 3
        for k, (txt, bold) in enumerate(lines):
            s.append(f'<text x="{x + w / 2}" y="{y0 + k * lh + oy}" text-anchor="middle" font-size="{fs}" '
                     f'font-weight="{600 if bold else 400}" fill="{C["ink"]}">{esc(txt)}</text>')
    if "t" in e:
        x, y = e["t"]
        fs = e.get("fs", 13)
        lines = e["l"].split("\n")
        for k, l in enumerate(lines):
            s.append(f'<text x="{x}" y="{y + oy + k * (fs + 5)}" text-anchor="{e.get("an", "start")}" font-size="{fs}" '
                     f'font-weight="{600 if e.get("b") == 1 else 400}" fill="{col(e.get("c", "ink"))}">{esc(l)}</text>')
    return "".join(s)


def ebox(x, y, w, title, text, c):
    lines = wrap(text, int((w - 32) / 7.2))
    h = 44 + 20 * len(lines) + 6
    cc = col(c) if c else None
    r = (f'<rect x="{x}" y="{y}" width="{w}" height="{{H}}" rx="10" fill="{cc or "none"}" fill-opacity="{0.08 if cc else 0}" '
         f'stroke="{cc or C["edge"]}" stroke-width="{2 if cc else 1.25}"/>'
         f'<text x="{x + 16}" y="{y + 27}" font-size="13.5" font-weight="700" fill="{C["ink"]}">{esc(title)}</text>')
    for k, l in enumerate(lines):
        r += f'<text x="{x + 16}" y="{y + 52 + 20 * k}" font-size="13.5" fill="{C["ink"]}">{esc(l)}</text>'
    return r, h


def slide_svg(sl):
    oy = 56
    body = "".join(el_svg(e, oy) for e in sl.get("els", []))
    y = oy + sl.get("h", 200) + 16
    boxes = [b for b in (sl.get("left"), sl.get("right")) if b]
    parts, hs = [], []
    if len(boxes) == 2:
        for i, b in enumerate(boxes):
            p, h = ebox(24 + i * 368, y, 344, b[0], b[1], b[2] if len(b) > 2 else None); parts.append(p); hs.append(h)
    elif boxes:
        b = boxes[0]; p, h = ebox(24, y, 712, b[0], b[1], b[2] if len(b) > 2 else None); parts.append(p); hs.append(h)
    bh = max(hs) if hs else 0
    total = y + bh + 20
    markers = "".join(f'<marker id="m{v.strip("#")}" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" '
                      f'orient="auto-start-reverse"><path d="M0 0L10 5L0 10z" fill="{v}"/></marker>' for v in C.values())
    svg = (f'<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{total}" viewBox="0 0 {W} {total}" '
           f'font-family="Inter, DejaVu Sans, sans-serif"><rect width="{W}" height="{total}" fill="#ffffff"/>'
           f'<defs>{markers}</defs><text x="24" y="34" font-size="16" font-weight="700" fill="{C["ink"]}">{esc(sl["title"])}</text>'
           f'{body}{"".join(p.replace("{H}", str(bh)) for p in parts)}</svg>')
    return svg, total


def main():
    spec, outdir = sys.argv[1], sys.argv[2]
    os.makedirs(outdir, exist_ok=True)
    topics = runpy.run_path(spec)["TOPICS"]
    for t in topics:
        n = len(t["slides"])
        for i, sl in enumerate(t["slides"], 1):
            svg, h = slide_svg(sl)
            with tempfile.NamedTemporaryFile("w", suffix=".html", delete=False, encoding="utf-8") as f:
                f.write(f'<!DOCTYPE html><html><body style="margin:0;background:#fff">{svg}</body></html>')
                tmp = f.name
            out = os.path.join(outdir, f'{t["key"]}-{i}.png')
            subprocess.run(["google-chrome", "--headless=new", "--no-sandbox", "--disable-gpu", "--hide-scrollbars",
                            "--force-device-scale-factor=2", f"--window-size={W},{h}", f"--screenshot={out}",
                            "file://" + tmp], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=60)
            os.unlink(tmp)
            with open(out + ".alt", "w", encoding="utf-8") as f:
                f.write(f'Schritt {i}/{n}: {sl["cap"]}')
            print(out)


if __name__ == "__main__":
    main()
