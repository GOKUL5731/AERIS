"""Local records app. Python 3.10+, standard library only."""
import argparse
from datetime import date
import hmac
import json
import re
import secrets
import sqlite3
import threading
import webbrowser
from contextlib import closing
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

PUBLIC = {"/": ("index.html", "text/html"), "/main.js": ("main.js", "text/javascript"),
          "/style.css": ("style.css", "text/css")}
CSP = ("default-src 'none'; style-src 'self'; script-src 'self'; connect-src 'self'; "
       "img-src 'self' data:; frame-ancestors 'none'; base-uri 'none'; form-action 'none'")


def validate(data, spec):
    fields = spec['fields']
    values = data.get("values")
    if not isinstance(values, list) or len(values) != len(fields):
        raise ValueError
    if not all(isinstance(value, str) and value.isprintable() and len(value) <= 150 for value in values):
        raise ValueError
    values = [v.strip() for v in values]
    if not all(values[:2]) or data.get("status") not in spec["states"]:
        raise ValueError
    for field, value in zip(fields, values):
        if value and "email" in field.casefold() and not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", value):
            raise ValueError
    return values[0].casefold(), json.dumps(values), data["status"]


class SlotConflict(Exception):
    pass


def checked_write(db, data, spec, current=None):
    record = validate(data, spec)
    if spec.get("kind") != "booking":
        return record
    _, _, resource, day, start, end, *_ = json.loads(record[1])
    if not resource or date.fromisoformat(day).isoformat() != day:
        raise ValueError
    if not all(re.fullmatch(r"(?:[01][0-9]|2[0-3]):[0-5][0-9]", t) for t in (start, end)) or end <= start:
        raise ValueError
    if record[2] != "Cancelled":
        # Hold the writer lock from availability check through commit.
        db.execute("BEGIN IMMEDIATE")
        def normalize(value):
            return " ".join(value.casefold().split())
        for ident, raw in db.execute("SELECT id,content FROM records WHERE state!='Cancelled'"):
            if ident == current:
                continue
            other, when, left, right = json.loads(raw)[2:6]
            if when == day and start < right and left < end and normalize(resource) == normalize(other):
                raise SlotConflict(f"Already booked from {left} to {right}. Choose another time or resource.")
    return record


class Request(BaseHTTPRequestHandler):
    timeout = 5

    def log_message(self, *args):
        pass

    def send(self, status, data, mime="application/json"):
        raw = data if isinstance(data, bytes) else json.dumps(data).encode()
        self.send_response(status)
        for name, value in (
            ("Cache-Control", "no-store"), ("X-Content-Type-Options", "nosniff"),
            ("Content-Security-Policy", CSP), ("Referrer-Policy", "no-referrer"),
            ("Content-Type", mime+"; charset=utf-8"), ("Content-Length", str(len(raw)))):
            self.send_header(name, value)
        self.end_headers()
        self.wfile.write(raw)

    def dispatch(self):
        self.server.guard()
        if self.headers.get("Host") != self.server.host:
            return self.send(403, "Unexpected address")
        if self.command == "GET" and self.path in PUBLIC:
            filename, mime = PUBLIC[self.path]
            return self.send(200, self.server.assets[filename], mime)
        if self.path not in ("/api/records", "/api/ready"):
            return self.send(404, "Unknown resource")
        if self.headers.get("Origin", self.server.origin) != self.server.origin:
            return self.send(403, "Wrong origin")
        if not hmac.compare_digest(self.headers.get("Authorization", "").encode(), self.server.auth):
            return self.send(401, "Open the current link in the launcher.")
        if self.path == "/api/ready":
            if self.command != "POST":
                return self.send(405, "POST required")
            self.server.ready(self.headers.get("X-Launch", ""))
            return self.send(200, {})
        try:
            with closing(sqlite3.connect(self.server.database)) as db, db:
                if self.command == "GET":
                    rows = db.execute("SELECT id, content, state, revision FROM records ORDER BY id DESC")
                    return self.send(200, {"project": self.server.spec, "records": [
                        {"id": i, "values": json.loads(content), "status": state, "revision": rev}
                        for i, content, state, rev in rows]})
                length = int(self.headers.get("Content-Length", "-1"))
                if not 0 < length <= 20000 or self.headers.get_content_type() != "application/json":
                    return self.send(400, "Invalid request")
                data = json.loads(self.rfile.read(length))
                self.server.guard()
                if not isinstance(data, dict):
                    raise ValueError
                if self.command == "POST":
                    cursor = db.execute("INSERT INTO records(code,content,state) VALUES (?,?,?)", checked_write(db, data, self.server.spec))
                    db.commit()
                    return self.send(201, {"id": cursor.lastrowid})
                identity = data.get("id"), data.get("revision")
                if not all(type(v) is int and 0 < v < 2**63 for v in identity):
                    raise ValueError
                if self.command == "PUT":
                    cursor = db.execute("UPDATE records SET code=?,content=?,state=?,revision=revision+1 "
                                        "WHERE id=? AND revision=?", (*checked_write(db, data, self.server.spec, identity[0]), *identity))
                else:
                    cursor = db.execute("DELETE FROM records WHERE id=? AND revision=?", identity)
                if not cursor.rowcount:
                    return self.send(409, "Record changed in another tab. Refresh and retry.")
                db.commit()
                return self.send(200, {"id": identity[0]})
        except SlotConflict as conflict:
            return self.send(409, str(conflict))
        except (ValueError, TypeError):
            if self.server.spec.get("kind") == "booking":
                return self.send(422, "Check the booking fields. End time must follow start time on the same day.")
            return self.send(422, "Check required fields, email and status.")
        except sqlite3.IntegrityError:
            return self.send(409, self.server.spec["fields"][0]+" already exists.")
        except sqlite3.Error:
            return self.send(503, "Storage unavailable. Check your database and retry.")

    do_GET = do_POST = do_PUT = do_DELETE = dispatch


def create_server(database, assets, guard=lambda: None, ready=lambda token: None):
    spec = json.loads(assets["project.json"])
    with closing(sqlite3.connect(database)) as db:
        db.executescript(assets["schema.sql"].decode("utf8"))
    server = ThreadingHTTPServer(("127.0.0.1", 0), Request)
    server.database = database
    server.spec = spec
    server.assets = assets
    server.guard = guard
    server.ready = ready
    server.host = f"127.0.0.1:{server.server_port}"
    server.origin = "http://"+server.host
    server.ticket = secrets.token_urlsafe(32)
    server.auth = ("Bearer "+server.ticket).encode()
    return server
