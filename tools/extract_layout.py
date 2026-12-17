#!/usr/bin/env python3
"""One-off: turn the Figma-export HTML+CSS into layout.json (no web at runtime)."""
import json, re, sys
from html.parser import HTMLParser
from pathlib import Path

src = Path(sys.argv[1]); out = Path(sys.argv[2])
css = (src / "css/main.css").read_text()
rules = {}
for m in re.finditer(r"\.([\w-]+)\s*\{([^}]*)\}", css):
    props = {}
    body = re.sub(r"/\*.*?\*/", "", m.group(2), flags=re.S)
    for p in body.split(";"):
        if ":" in p:
            k, v = p.split(":", 1); props.setdefault(k.strip(), v.strip())
    rules.setdefault(m.group(1), {}).update(props)

def px(v, d=None):
    return float(re.match(r"-?[\d.]+", v).group()) if v else d
def color(v):
    m = re.match(r"rgba?\(([^)]*)\)", v)
    if m:
        p = [float(x) for x in m.group(1).split(",")]
        return [int(p[0]), int(p[1]), int(p[2]), round(p[3] if len(p) > 3 else 1, 3)]
    if v.startswith("#"):
        h = v[1:]; return [int(h[i:i+2], 16) for i in (0, 2, 4)] + [1]
    return None

class P(HTMLParser):
    def __init__(s):
        super().__init__(); s.items = []; s.cur = None; s.ids = []
    def handle_starttag(s, tag, attrs):
        a = dict(attrs); cls = (a.get("class") or "").split(); i = a.get("id")
        if tag == "a": s.ids.append(i or " ".join(cls))
        if tag in ("div", "span"):
            if not any(c in rules for c in cls): return
            s.items.append({"tag": tag, "cls": [c for c in cls if c in rules], "id": i,
                            "link": s.ids[-1] if s.ids else None, "text": ""})
            s.cur = s.items[-1] if tag == "span" else None
    def handle_endtag(s, tag):
        if tag == "a" and s.ids: s.ids.pop()
        if tag == "span": s.cur = None
    def handle_data(s, d):
        if s.cur is not None: s.cur["text"] += d
    def handle_startendtag(s, tag, attrs):
        if tag == "br" and s.cur is not None: s.cur["text"] += "\n"
    def handle_starttag_br(s): pass
_orig = P.handle_starttag
def hs(s, tag, attrs):
    if tag == "br":
        if s.cur is not None: s.cur["text"] += "\n"
        return
    _orig(s, tag, attrs)
P.handle_starttag = hs

p = P(); p.feed((src / "index.html").read_text())
res = []
for it in p.items:
    st = {}
    for c in it["cls"]: st.update(rules[c])
    d = {"cls": it["cls"][0], "link": it["link"], "x": px(st.get("left"), 0), "y": px(st.get("top"), 0),
         "op": float(st.get("opacity", 1))}
    bw = 0
    if "border" in st:
        m = re.match(r"([\d.]+)px solid (.*)", st["border"]); bw = float(m.group(1))
        d["border"] = [bw, color(m.group(2))]
    d["w"] = px(st.get("width"), 0)
    d["h"] = px(st.get("height"), 2 * bw)
    bg = st.get("background", "")
    if bg.startswith("url"):
        d["img"] = re.search(r"images/(\w+\.png)", bg).group(1)
    elif bg: d["bg"] = color(bg)
    if "box-shadow" in st:
        m = re.match(r"(-?[\d.]+)px (-?[\d.]+)px [\d.]+px (.*)", st["box-shadow"])
        d["shadow"] = [float(m.group(1)), float(m.group(2)), color(m.group(3))]
    if it["tag"] == "span":
        d["text"] = it["text"].strip() if "\n" not in it["text"] else it["text"].strip()
        d["color"] = color(st.get("color", "rgba(0,0,0,1)")); d["size"] = px(st["font-size"])
        d["align"] = st.get("text-align", "left")
        m = re.search(r"rotate\((-?\d+)deg\)", st.get("transform", ""))
        d["rot"] = int(m.group(1)) if m else 0
        d["id"] = it["id"]
    if it["cls"][0].startswith("v87_") and it["cls"][0] != "v87_25":
        d["x"] += 203; d["y"] += 253
    res.append(d)
out.write_text(json.dumps(res, indent=0))
print(len(res), "items")
