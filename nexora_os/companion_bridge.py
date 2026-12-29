"""Optional loopback-only companion. Forward just this port over a private tunnel."""
import asyncio
import secrets
import time
from pathlib import Path

import uvicorn
from fastapi import FastAPI, Request
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from starlette.middleware.trustedhost import TrustedHostMiddleware

from backend.presence import routes

DIST = Path(__file__).resolve().parent / "frontend/dist"


def create_bridge(code, *, registered=False):
    app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)
    expires = time.monotonic() + 3600
    app.include_router(routes(remote=True, registered=registered))

    @app.middleware("http")
    async def guard(request: Request, call_next):
        if request.method=="POST":
            # A closed socket with unread POST data can reset the connection on
            # Windows before the browser receives a 401 or 404 response.
            size=request.headers.get("content-length","")
            if not size.isdecimal() or int(size)>65536 or "transfer-encoding" in request.headers:
                return JSONResponse({"detail":"Expected a small JSON message."},413)
            try:
                await asyncio.wait_for(request.body(),timeout=5)
            except asyncio.TimeoutError:
                return JSONResponse({"detail":"Incomplete message."},408)
        if request.url.path.startswith("/api/"):
            token = request.headers.get("authorization", "")
            if (time.monotonic() >= expires or not secrets.compare_digest(
                    token.encode(), ("Bearer " + code).encode())):
                return JSONResponse({"detail": "Check the pairing key or restart the bridge."}, 401)
        response = await call_next(request)
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["Cache-Control"] = "no-store"
        return response

    app.add_middleware(TrustedHostMiddleware, allowed_hosts=["localhost", "127.0.0.1"])
    app.mount("/assets", StaticFiles(directory=DIST / "assets", check_dir=False))

    @app.get("/aeris-man.glb")
    def male_model():
        return FileResponse(DIST / "aeris-man.glb")

    @app.get("/aeris-mira.vrm")
    def model():
        return FileResponse(DIST / "aeris-mira.vrm")

    @app.get("/")
    def home():
        return FileResponse(DIST / "companion.html")

    return app


if __name__ == "__main__":
    if not (DIST / "companion.html").exists():
        raise SystemExit("Build the frontend with Launch Aeris.cmd first.")
    key = secrets.token_urlsafe(24)
    print("Private companion key (valid one hour):", key)
    print("Forward only 127.0.0.1:8765. Press Ctrl+C to revoke access.")
    uvicorn.run(create_bridge(key), host="127.0.0.1", port=8765, proxy_headers=False)
