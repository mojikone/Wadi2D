"""W116: a web viewer of a finished run, the prototype (his request of 2026-12-08: the depth animation streaming in a browser
as it does in QGIS, and the 2 m maximum depth).

The browser asks for a view and a time; the engine's own drawing process answers (the same ``FrameRenderer`` the QGIS
slider uses: its buffer per view, its 2 m drawing on aligned cells, its slider pack). What goes over the wire is the
depth itself, in millimetres packed into a PNG's red and green bytes, alpha clear where dry; the browser colours it, so
the threshold and the colours change at once without asking again, and it buffers every frame of the view, as a video
player does.

    python server.py <run folder> [--port 8765] [--backend auto|gpu|cpu]

Then open http://127.0.0.1:8790/ . It listens on this PC only (8765 is the sewer app's).
"""

from __future__ import annotations

import argparse
import io
import os
import threading
import time
from pathlib import Path

import numpy as np
import rasterio
from fastapi import FastAPI
from fastapi.responses import FileResponse, JSONResponse, Response
from PIL import Image
from rasterio.enums import Resampling
from rasterio.windows import from_bounds

from wadi2d.products.pixels import to_host
from wadi2d.render.renderer import FrameRenderer
from wadi2d.render.run_source import open_run
from wadi2d.render.view import View

HERE = Path(__file__).resolve().parent
MAX_FILES = {"depth": "pixel_depth.tif", "speed": "pixel_speed.tif", "hazard": "pixel_hazard.tif"}
SCALE = {"depth": 100.0, "speed": 100.0, "hazard": 1.0}
"""Values to the 16 bits sent: depth and speed in centimetres (to 655 m, 655 m/s), hazard its class. Centimetres send a
2 m frame of W1D T1 in 93 kB where millimetres took 223 kB; a value under the cursor is read exact from the engine."""

MAX_KEPT = 64
max_cache: dict = {}
ACCESS_TEAM = "https://keyvanlu-m.cloudflareaccess.com"
"""His Cloudflare Zero Trust team (the sewer app's): a request through the tunnel must carry a token it signed."""
ACCESS_AUD = os.environ.get("WADI2D_ACCESS_AUD", "c6fd6a245028a6e08ef2819c58e08b8191054c4f98a4aff4fb1cee7a664ff567")
"""His Access application for wadi2d.omanfp.com (made 2026-12-08; its tag is in every sign-in redirect, not a secret):
only its tokens are taken, not those of his other applications."""
jwks = None
app = FastAPI()


def _refused(reason: str) -> Response:
    return Response(f"Sign in through Cloudflare Access first ({reason}).", status_code=403, media_type="text/plain")


@app.middleware("http")
async def access_gate(request, call_next):
    """On this PC (no Cloudflare headers) open; through the tunnel only with a valid Access token of his team. The
    tunnel is reachable before his Access application exists: then nobody gets a token and every request is refused."""
    global jwks
    import jwt

    host = request.client.host if request.client else ""
    if "cf-ray" not in request.headers and host in ("127.0.0.1", "::1"):
        return await call_next(request)
    token = request.headers.get("cf-access-jwt-assertion") or request.cookies.get("CF_Authorization")
    if not token:
        return _refused("no Access token")
    try:
        if jwks is None:
            jwks = jwt.PyJWKClient(f"{ACCESS_TEAM}/cdn-cgi/access/certs", cache_keys=True)
        key = jwks.get_signing_key_from_jwt(token).key
        claims = jwt.decode(token, key, algorithms=["RS256"], issuer=ACCESS_TEAM, audience=ACCESS_AUD or None,
                            options={"verify_aud": bool(ACCESS_AUD)})  # fmt: skip
    except Exception as error:  # any fault in the token is a refusal
        return _refused(type(error).__name__)
    if not ACCESS_AUD:
        print(f"access: aud {claims.get('aud')} for {claims.get('email', '?')}", flush=True)
    return await call_next(request)
state: dict = {}
lock = threading.Lock()


def pack(values: np.ndarray, field: str) -> bytes:
    """(h, w) float32, NaN dry, to a PNG: the value in red (high byte) and green (low byte), alpha 0 where dry."""
    values = np.asarray(values, np.float32)
    dry = ~np.isfinite(values)
    code = np.clip(np.rint(np.nan_to_num(values) * SCALE[field]), 1, 65535).astype(np.uint16)
    rgba = np.zeros(values.shape + (4,), np.uint8)
    rgba[..., 0] = code >> 8
    rgba[..., 1] = code & 255
    rgba[..., 3] = np.where(dry, 0, 255)
    out = io.BytesIO()
    Image.fromarray(rgba, "RGBA").save(out, format="PNG", compress_level=6)  # 19 ms for 1366 x 768
    return out.getvalue()


def view_of(xmin: float, ymin: float, xmax: float, ymax: float, w: int, h: int) -> View:
    return View.of((xmin, ymin, xmax, ymax), int(w), int(h))


@app.get("/api/info")
def info() -> JSONResponse:
    source = state["source"]
    names = source.names
    return JSONResponse({
        "run": source.run.name,
        "crs": source.crs,
        "extent": list(source.extent()),
        "frames_s": [float(t) for t in source.times],
        "frames": len(names),
        "dx": source.dx,
        "note": source.note,
        "backend": state["renderer"].backend,
        "max_fields": [name for name, f in MAX_FILES.items() if (source.run / "pixels" / f).is_file()],
    })  # fmt: skip


@app.get("/api/frame")
def frame(
    t: float, xmin: float, ymin: float, xmax: float, ymax: float, w: int, h: int,
    field: str = "depth", exact: int = 1,
) -> Response:  # fmt: skip
    """One saved map over a view: exact waits for its own frame at full detail; otherwise the nearest drawn."""
    renderer = state["renderer"]
    start = time.perf_counter()
    drawn = renderer.draw(t, view_of(xmin, ymin, xmax, ymax, w, h), field, None if exact else 0.05)
    drew = time.perf_counter() - start
    body = pack(to_host(drawn.values), field)
    headers = {
        "X-Frame": str(drawn.frame), "X-Detail": drawn.detail, "X-Pixel-M": f"{drawn.pixel_m:g}",
        "X-Pending": str(drawn.pending), "X-Draw-Ms": f"{drew * 1000:.1f}",
        "X-Total-Ms": f"{(time.perf_counter() - start) * 1000:.1f}", "Cache-Control": "no-store",
        "Access-Control-Expose-Headers": "X-Frame, X-Detail, X-Pixel-M, X-Pending, X-Draw-Ms, X-Total-Ms",
    }  # fmt: skip
    return Response(body, media_type="image/png", headers=headers)


@app.get("/api/max")
def maximum(
    xmin: float, ymin: float, xmax: float, ymax: float, w: int, h: int, field: str = "depth"
) -> Response:  # fmt: skip
    """The raster of record over a view, read at the screen's size: GDAL takes its reduced copies when zoomed out. It
    never changes, so the last views asked for are kept ready."""
    start = time.perf_counter()
    key = (field, round(xmin, 2), round(ymin, 2), round(xmax, 2), round(ymax, 2), w, h)
    held = max_cache.get(key)
    if held is not None:
        body, pixel = held
        return Response(body, media_type="image/png", headers={
            "X-Pixel-M": f"{pixel:g}", "X-Total-Ms": f"{(time.perf_counter() - start) * 1000:.1f}", "Cache-Control": "no-store",
            "Access-Control-Expose-Headers": "X-Pixel-M, X-Total-Ms"})  # fmt: skip
    path = state["source"].run / "pixels" / MAX_FILES[field]
    values = np.full((h, w), np.nan, np.float32)
    with lock:
        src = state.get(("max", field))
        if src is None:  # opened once (setdefault opened the raster on every request: 1.3 to 1.8 s each)
            src = state[("max", field)] = rasterio.open(path)
        left, bottom, right, top = src.bounds
        cx0, cy0, cx1, cy1 = max(xmin, left), max(ymin, bottom), min(xmax, right), min(ymax, top)
        if cx1 > cx0 and cy1 > cy0:  # the part of the view the raster covers, read alone: a boundless read went
            # through a warped copy, slow and blind to the raster's reduced copies (2.8 s at 1:39,000)
            sx, sy = w / (xmax - xmin), h / (ymax - ymin)
            c0, c1 = int(round((cx0 - xmin) * sx)), int(round((cx1 - xmin) * sx))
            r0, r1 = int(round((ymax - cy1) * sy)), int(round((ymax - cy0) * sy))
            if c1 > c0 and r1 > r0:
                window = from_bounds(cx0, cy0, cx1, cy1, src.transform)
                part = src.read(1, window=window, out_shape=(r1 - r0, c1 - c0), resampling=Resampling.nearest)
                part = part.astype(np.float32)
                part[(part == src.nodata) | (part <= -9000)] = np.nan
                values[r0:r1, c0:c1] = part
    if field == "hazard":
        values[values <= 0] = np.nan
    pixel = src.res[0]
    body = pack(values, field)
    max_cache[key] = (body, pixel)
    while len(max_cache) > MAX_KEPT:
        max_cache.pop(next(iter(max_cache)))
    headers = {"X-Pixel-M": f"{pixel:g}", "X-Total-Ms": f"{(time.perf_counter() - start) * 1000:.1f}",
               "Cache-Control": "no-store", "Access-Control-Expose-Headers": "X-Pixel-M, X-Total-Ms"}  # fmt: skip
    return Response(body, media_type="image/png", headers=headers)


@app.get("/api/point")
def point(t: float, x: float, y: float) -> JSONResponse:
    return JSONResponse(state["renderer"].point(t, x, y))


@app.get("/api/stats")
def stats() -> JSONResponse:
    renderer = state["renderer"]
    buffer = renderer.buffer
    return JSONResponse({
        "buffered": 0 if buffer is None else len(buffer.final),
        "frames": len(state["source"].names),
        "buffer_mb": 0.0 if buffer is None else round(buffer.held / 1024**2, 1),
    })  # fmt: skip


@app.get("/")
def page() -> FileResponse:
    return FileResponse(HERE / "index.html", headers={"Cache-Control": "no-store"})


def main() -> None:
    import uvicorn

    parser = argparse.ArgumentParser()
    parser.add_argument("run")
    parser.add_argument("--port", type=int, default=8790)  # 8765 is the sewer app's
    parser.add_argument("--backend", default="auto", choices=("auto", "gpu", "cpu"))
    parser.add_argument("--host", default="127.0.0.1")
    args = parser.parse_args()
    source = open_run(Path(args.run))
    state["source"] = source
    state["renderer"] = FrameRenderer(source, args.backend)
    print(f"ready: {source.run.name}, {len(source.names)} frames, drawn on {state['renderer'].backend}", flush=True)
    uvicorn.run(app, host=args.host, port=args.port, log_level="warning")


if __name__ == "__main__":
    main()
