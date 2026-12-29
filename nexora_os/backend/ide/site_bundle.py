"""Build portable, script-free multi-page projects from the verified site template."""

from collections import OrderedDict
from contextlib import contextmanager
from hashlib import sha256
from html import escape
from backend.ide import site_plan
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import re
import secrets
import stat
import threading
from zipfile import ZipFile, ZIP_DEFLATED

PAGES = {"index.html": "Home", "overview.html": "Overview", "about.html": "About"}
POLICY = "default-src 'none'; style-src 'unsafe-inline'; base-uri 'none'; form-action 'none'; frame-ancestors 'self'"
_cache = OrderedDict()
_lock = threading.Lock()


def layout_names(layout):
    if not layout:
        return PAGES
    names = site_plan.labels("|".join(layout["names"]))
    if list(names) != list(layout["names"]) or set(layout["copy"]) != set(
        site_plan.extras(names)
    ):
        raise ValueError("Invalid page list")
    return {site_plan.filename(label): label for label in names}


def split(source, layout=None):
    head, nav, hero, overview, about, footer = re.split(
        r"(?=<nav |<header>|<main>|<section id=\"about\"|<footer>)", source
    )
    brand = nav.split("<b>")[1].split("</b>")[0]
    bodies = [
        hero.replace('href="#overview"', 'href="overview.html"'),
        overview.replace("<h2>At a glance</h2>", "<h1>At a glance</h1>") + "</main>",
        "<main>" + about.replace("<h2>", "<h1>", 1).replace("</h2>", "</h1>", 1),
    ]
    names = layout_names(layout)
    if layout:
        home = bodies[0].replace('href="overview.html"', f'href="{list(names)[1]}"')
        faq = about[about.index("<details>") : about.index("</details>") + 10]
        about_page = bodies[2].replace(faq, "")
        sections = []
        if "overview.html" not in names:
            sections.append(overview.removeprefix("<main>"))
        if "about.html" not in names:
            sections.append(about.replace(faq, "").removesuffix("</main>"))
        if sections:
            home += "<main>" + "".join(sections) + "</main>"
        faq_page = next(
            (key for key, val in names.items() if val == "FAQ"),
            "about.html" if "about.html" in names else list(names)[-1],
        )
        bodies = []
        for filename, label in names.items():
            if label == "Home":
                content = home
            elif label == "Overview":
                content = (
                    overview.replace("<h2>At a glance</h2>", "<h1>Overview</h1>")
                    + "</main>"
                )
            elif label == "About":
                content = about_page
            else:
                copy = escape(layout["copy"].get(label, ""))
                paragraph = f"<p>{copy}</p>" if copy else ""
                content = f"<main><section><h1>{escape(label)}</h1>{paragraph}</section></main>"
            if filename == faq_page:
                content = content.replace(
                    "</section></main>", faq + "</section></main>", 1
                )
            bodies.append(content)
    custom_style = (
        ""
        if not layout
        else """<style>
main{flex-direction:column}main>section{width:100%}nav b{font:600 1.5rem Georgia}
nav{border-bottom:1px solid #8885}footer{border-top:1px solid #8885}
main>section:has(h1){display:grid;grid-template-columns:minmax(0,1fr) minmax(0,1fr);
column-gap:6vw;align-content:center;padding-block:10vh}
main>section h1{font-size:clamp(48px,6vw,92px)}
main>section:has(h1)>p{margin:0;font:400 clamp(21px,2.4vw,34px)/1.45 Georgia}
main>section:has(h1)>.grid{grid-column:1/-1}
@media(max-width:760px){main>section:has(h1){display:block}nav div{row-gap:9px}nav b{max-width:100%}}
</style>"""
    )
    pages = {}
    for (name, raw), body in zip(names.items(), bodies, strict=True):
        label = escape(raw)
        links = "".join(
            f'<a href="{key}">{text}</a>'
            if key != name
            else f'<strong aria-current="page">{text}</strong>'
            for key, text in ((key, escape(value)) for key, value in names.items())
        )
        top = head.replace("<title>", f"<title>{label} · ", 1).replace(
            "</head>",
            """<style>
body{min-height:100vh;display:flex;flex-direction:column}header,main,main>section{flex:1}
main{display:flex}nav div{display:flex;flex-wrap:wrap;gap:14px}nav a{margin:0}
nav strong{border-bottom:2px solid currentColor}footer{margin-top:auto}
</style></head>""",
        )
        pages[name] = (
            top.replace("</head>", custom_style + "</head>")
            + f'<nav id="home"><b>{brand}</b><div>{links}</div></nav>'
            + body
            + footer
        ).encode()
    return pages


def digest(pages):
    return sha256(
        json.dumps(
            {name: sha256(data).hexdigest() for name, data in pages.items()},
            sort_keys=True,
        ).encode()
    ).hexdigest()


def read(folder, names=PAGES):
    pages = {}
    for name in names:
        path = folder / name
        info = path.lstat()
        if (
            not stat.S_ISREG(info.st_mode)
            or info.st_size > 250000
            or getattr(info, "st_file_attributes", 0)
            & stat.FILE_ATTRIBUTE_REPARSE_POINT
        ):
            raise OSError("Unexpected website file")
        pages[name] = path.read_bytes()
    return pages


def archive_digest(folder):
    path = folder / "site.zip"
    info = path.lstat()
    if (
        not stat.S_ISREG(info.st_mode)
        or info.st_size > 800000
        or getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT
    ):
        raise OSError("Unexpected website archive")
    return sha256(path.read_bytes()).hexdigest()


def register(folder, data, report):
    layout = report.get("layout")
    pages = read(folder, layout_names(layout))
    if (
        pages["index.html"] != data
        or pages != split(report["source"], layout)
        or digest(pages) != report["sha256"]
        or archive_digest(folder) != report["archive_sha256"]
    ):
        raise OSError("Website changed since verification")
    with _lock:
        for token, old in list(_cache.items()):
            if old == pages:
                _cache.move_to_end(token)
                return token
        token = secrets.token_hex(24)
        _cache[token] = pages
        if len(_cache) > 24:
            _cache.popitem(last=False)
        return token


def snapshot(token, name):
    with _lock:
        return _cache.get(token, {}).get(name)


@contextmanager
def serve(pages):
    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            data = pages.get(self.path[1:])
            if data is None:
                self.send_error(404)
                return
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Security-Policy", POLICY)
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def log_message(self, *args):
            pass

    with ThreadingHTTPServer(("127.0.0.1", 0), Handler) as http:
        thread = threading.Thread(target=http.serve_forever, args=(0.05,), daemon=True)
        thread.start()
        try:
            yield f"http://127.0.0.1:{http.server_port}/"
        finally:
            http.shutdown()
            thread.join()


def exercise(page, base, pages, width, height, stop, names):
    page.set_viewport_size({"width": width, "height": height})
    links = 0
    faq_count = 0
    for name, label in names.items():
        stop()
        url = base + name
        response = page.goto(url)
        if (
            not response
            or response.body() != pages[name]
            or not page.title().startswith(label)
        ):
            raise OSError("Browser readback mismatch")
        if (
            not page.locator("h1").is_visible()
            or not page.locator("h1").inner_text().strip()
        ):
            raise OSError("Missing heading")
        if page.evaluate("document.documentElement.scrollWidth>innerWidth+1"):
            raise OSError("Horizontal overflow")
        targets = page.locator("a").evaluate_all(
            "nodes=>nodes.map(a=>a.getAttribute('href'))"
        )
        if set(targets) != set(names) - {name} | {"#home"} or len(targets) != (
            len(names) + int(name == "index.html")
        ):
            raise OSError("Unexpected navigation")
        for i, target in enumerate(targets):
            stop()
            page.locator("a").nth(i).click()
            expected = base + target if target in names else url + target
            page.wait_for_url(expected)
            if target in names:
                if page.locator('[aria-current="page"]').inner_text() != names[target]:
                    raise OSError("Wrong destination")
                page.goto(url)
            links += 1
        if page.locator("details").count():
            faq_count += 1
            summary = page.locator("summary")
            summary.click()
            if not page.locator("details[open] p").is_visible():
                raise OSError("FAQ did not open")
            summary.click()
            if page.locator("details[open]").count():
                raise OSError("FAQ did not close")
    if faq_count != 1:
        raise OSError("Expected one working FAQ")
    return dict(
        width=width,
        height=height,
        links=links,
        faq=True,
        fits=True,
        heading=True,
        pages=list(pages),
    )


def build(folder, source, stop, layout=None):
    from playwright.sync_api import Error, sync_playwright

    names = layout_names(layout)
    pages = split(source, layout)
    for name, data in pages.items():
        stop()
        with (folder / name).open("xb") as f:
            f.write(data)
    if read(folder, names) != pages:
        raise OSError("Project write failed")
    checks = []
    try:
        with serve(pages) as base, sync_playwright() as pw:
            for channel in ("msedge", "chrome"):
                try:
                    browser = pw.chromium.launch(
                        channel=channel,
                        headless=True,
                        chromium_sandbox=True,
                        timeout=12000,
                    )
                    break
                except Error:
                    continue
            else:
                raise OSError("No supported browser")
            try:
                context = browser.new_context(
                    service_workers="block",
                    accept_downloads=False,
                    java_script_enabled=False,
                )
                context.route(
                    "**/*",
                    lambda route: route.continue_()
                    if route.request.url in {base + n for n in pages}
                    else route.abort(),
                )
                page = context.new_page()
                page.set_default_timeout(4000)
                for width, height in ((390, 844), (1366, 850)):
                    checks.append(
                        exercise(page, base, pages, width, height, stop, names)
                    )
            finally:
                browser.close()
    except Error as exc:
        raise OSError("Browser verification failed") from exc
    stop()
    if read(folder, names) != pages:
        raise OSError("Page changed during checks")
    with ZipFile(folder / "site.zip", "x", compression=ZIP_DEFLATED) as archive:
        for name, data in pages.items():
            archive.writestr(name, data)
    with ZipFile(folder / "site.zip") as archive:
        if {name: archive.read(name) for name in archive.namelist()} != pages:
            raise OSError("Archive verification failed")
    report = {
        "passed": True,
        "checks": checks,
        "sha256": digest(pages),
        "archive_sha256": archive_digest(folder),
        "files": {k: sha256(v).hexdigest() for k, v in pages.items()},
    }
    with (folder / "verification.json").open("x", encoding="utf8") as f:
        json.dump(report, f, indent=2)
    return dict(report, source=source, layout=layout)
