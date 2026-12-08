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
import os
import threading
import time
from collections import OrderedDict
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import maxtiles
import numpy as np
from fastapi import FastAPI
from fastapi.responses import FileResponse, JSONResponse, Response
from maxtiles import MAX_FILES, pack

from wadi2d.products.pixels import to_host
from wadi2d.render.renderer import FrameRenderer
from wadi2d.render.run_source import open_run
from wadi2d.render.view import View

HERE = Path(__file__).resolve().parent
"""Values to the 16 bits sent: depth and speed in centimetres (to 655 m, 655 m/s), hazard its class. Centimetres send a
2 m frame of W1D T1 in 93 kB where millimetres took 223 kB; a value under the cursor is read exact from the engine."""

TILE = 256
TILE_WORKERS = 2
TILES_KEPT = 4096
"""Tiles held in memory once served (about 10 kB each), for a second browser or a reload."""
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
tile_cache: OrderedDict = OrderedDict()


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
        "grid": grid(),
    })  # fmt: skip


def grid() -> dict:
    """The tile grid both layers share (W116): its origin the run's lattice corner, so a tile's pixels at the map pixel
    lie on the maps' own pixels; each level half the one before, from 512 m a pixel down to the map pixel."""
    source = state["source"]
    finest = state.get("map_pixel") or 2.0
    levels = []
    res = finest
    while res <= 512.0:
        levels.append(res)
        res *= 2.0
    return {"origin": [source.x0, source.y0], "resolutions": levels[::-1], "tile": TILE}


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


def read_max(
    field: str, xmin: float, ymin: float, xmax: float, ymax: float, w: int, h: int
) -> tuple[np.ndarray, float]:
    """The raster of record over an extent, read in this process (one thread at a time)."""
    with lock:
        return maxtiles.read_max(
            str(state["source"].run / "pixels" / MAX_FILES[field]), field, xmin, ymin, xmax, ymax, w, h
        )


@app.get("/api/max")
def maximum(
    xmin: float, ymin: float, xmax: float, ymax: float, w: int, h: int, field: str = "depth"
) -> Response:  # fmt: skip
    """The raster of record over a view, kept for the last views asked for."""
    start = time.perf_counter()
    key = (field, round(xmin, 2), round(ymin, 2), round(xmax, 2), round(ymax, 2), w, h)
    held = max_cache.get(key)
    if held is None:
        values, pixel = read_max(field, xmin, ymin, xmax, ymax, w, h)
        held = max_cache[key] = (pack(values, field), pixel)
        while len(max_cache) > MAX_KEPT:
            max_cache.pop(next(iter(max_cache)))
    body, pixel = held
    return Response(body, media_type="image/png", headers={
        "X-Pixel-M": f"{pixel:g}", "X-Total-Ms": f"{(time.perf_counter() - start) * 1000:.1f}", "Cache-Control": "no-store",
        "Access-Control-Expose-Headers": "X-Pixel-M, X-Total-Ms"})  # fmt: skip


@app.get("/api/max_tile")
def max_tile(z: int, x: int, y: int, field: str = "depth") -> Response:
    """One 256-pixel tile of the raster of record on the shared grid. It never changes: the browser keeps it."""
    g = grid()
    res = g["resolutions"][z]
    xmin = g["origin"][0] + x * TILE * res
    ymax = g["origin"][1] - y * TILE * res
    key = (field, z, x, y)
    held = tile_cache.get(key)
    if held is None:
        path = str(state["source"].run / "pixels" / MAX_FILES[field])
        held = state["tiles"].submit(maxtiles.tile, path, field, xmin, ymax, res, TILE).result()
        tile_cache[key] = held
        while len(tile_cache) > TILES_KEPT:
            tile_cache.popitem(last=False)
    body, pixel = held
    return Response(body, media_type="image/png", headers={
        "Cache-Control": "private, max-age=86400", "X-Pixel-M": f"{pixel:g}"})  # fmt: skip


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
        "map_pixel_failed": getattr(renderer.lattice, "failed", "") if renderer.lattice else "",
        "windows_failed": len(getattr(renderer.lattice, "window_failed", {}) or {}) if renderer.lattice else 0,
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
    renderer = state["renderer"]
    state["map_pixel"] = renderer.lattice.map_pixel if renderer.lattice else (
        renderer.store.pixel if renderer.store is not None else source.dx)  # fmt: skip
    state["tiles"] = ProcessPoolExecutor(TILE_WORKERS)
    for field, name in MAX_FILES.items():  # the workers started and the rasters opened before the first visit
        if (source.run / "pixels" / name).is_file():
            for _ in range(TILE_WORKERS):
                state["tiles"].submit(
                    maxtiles.tile, str(source.run / "pixels" / name), field, source.x0, source.y0, 512.0, 1
                )
    print(f"ready: {source.run.name}, {len(source.names)} frames, drawn on {state['renderer'].backend}", flush=True)
    uvicorn.run(app, host=args.host, port=args.port, log_level="warning")


if __name__ == "__main__":
    main()
