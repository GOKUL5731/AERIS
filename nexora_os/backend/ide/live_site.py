"""Use a local model for copy and a trusted renderer for markup and interactions."""

from html import escape
import json
import re

FIELDS = {
    "headline": 74,
    "intro": 190,
    "about": 320,
    "focus": 52,
    "detail": 170,
    "method": 52,
    "process": 170,
    "benefit": 52,
    "result": 170,
    "question": 100,
    "answer": 200,
}


def copy_for(subject, generate, extra=None):
    limits = dict(FIELDS)
    if extra:
        for i, label in enumerate(extra):
            limits[f"page_{i}"] = 360
            subject += (
                f" Write page_{i} as a short, specific paragraph for the {label} page."
            )
        subject += " For missing contact details or dates use clear placeholders. Do not invent real names, prices or addresses."
    spec = {
        "type": "object",
        "properties": {
            name: {"type": "string", "minLength": 3, "maxLength": limit}
            for name, limit in limits.items()
        },
        "required": list(limits),
        "additionalProperties": False,
    }
    data = json.loads(generate(subject, spec))
    c = validate(data, limits)
    if extra:
        for i, label in enumerate(extra):
            extra[label] = data[f"page_{i}"].strip()
    return c


def validate(data, limits=FIELDS):
    if not isinstance(data, dict) or set(data) != set(limits):
        raise ValueError("Incomplete website content.")
    for name, limit in limits.items():
        value = data[name]
        if (
            not isinstance(value, str)
            or not 3 <= len(value.strip()) <= limit
            or not value.isprintable()
        ):
            raise ValueError("Invalid website copy.")
    return {k: escape(v.strip()) for k, v in data.items()}


def render(subject, generate, extra=None):
    c = copy_for(subject, generate, extra)
    named = re.search(r"\b(?:called|named)\s+(.{1,65})$", subject, re.I)
    title = escape(named[1].strip(" \"'") if named else subject)
    cards = "".join(
        f"<article><small>0{i}</small><h3>{c[a]}</h3><p>{c[b]}</p></article>"
        for i, (a, b) in enumerate(
            [("focus", "detail"), ("method", "process"), ("benefit", "result")], 1
        )
    )
    return f"""<!doctype html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'">
<title>{title}</title><style>
*{{box-sizing:border-box}}body{{margin:0;background:#f4f1e7;color:#102e2a;font:17px/1.6 system-ui;overflow-wrap:anywhere}}
nav,footer,section,header{{padding:32px 7vw}}nav,footer{{display:flex;align-items:center;justify-content:space-between;gap:18px;flex-wrap:wrap}}
nav b{{max-width:60%}}a{{color:inherit;text-underline-offset:5px}}nav a{{margin-right:16px}}
header{{position:relative;overflow:hidden;isolation:isolate;background:#103b34;color:#fffdf5;padding-block:10vh}}
header:after{{content:'';position:absolute;right:-12%;bottom:-46%;width:55vw;aspect-ratio:1;border-radius:50%;background:repeating-radial-gradient(circle,#fac678 0 2px,transparent 3px 24px);z-index:-1;opacity:.45}}
h1,h2{{font:500 clamp(44px,6vw,100px)/1.06 Georgia;letter-spacing:-.04em;margin:0 0 24px;max-width:17ch}}
h2{{font-size:clamp(36px,4vw,64px)}}p{{max-width:58ch}}header p{{font-size:1.18em;max-width:45ch}}
header a{{display:inline-block;background:#f9ca7c;color:#142e2a;text-decoration:none;border-radius:30px;padding:13px 24px;margin-top:20px}}
section{{padding-block:64px}}.grid{{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(250px,100%),1fr));gap:24px}}
article{{border-top:1px solid #417165;padding:22px 0}}small{{color:#386d58;font-weight:700}}
h3{{font-size:24px;line-height:1.25;margin:15px 0}}#about{{background:#e2e8d6}}summary{{cursor:pointer;font-weight:bold}}
details{{padding-block:23px;border-block:1px solid #8fa08d;margin-top:32px}}
</style></head><body><nav id="home"><b>{title}</b><div><a href="#overview">Overview</a><a href="#about">About</a></div></nav>
<header><h1>{c["headline"]}</h1><p>{c["intro"]}</p><a href="#overview">Explore ↓</a></header>
<main><section id="overview"><h2>At a glance</h2><div class="grid">{cards}</div></section>
<section id="about"><h2>About {title}</h2><p>{c["about"]}</p>
<details><summary>{c["question"]}</summary><p>{c["answer"]}</p></details></section></main>
<footer><b>{title}</b><a href="#home">Back to top ↑</a></footer></body></html>"""
