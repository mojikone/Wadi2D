"""W116: a web viewer of a finished run, the prototype (his request of 2026-12-08: the depth animation streaming in a browser
as it does in QGIS, and the 2 m maximum depth).

The browser asks for a view and a time; the engine's own drawing answers (the same ``FrameRenderer`` the QGIS slider
uses: its 2 m drawing on aligned cells, its slider pack), in several worker processes (``drawer.py``), each drawing its
share of the frames. A preview of every frame at the cells and coarser (``preview.py``, built once per run) gives a new
view all its frames in one request while the 2 m ones come. What goes over the wire is the depth itself, in centimetres
packed into a PNG's red and green bytes, alpha clear where dry; the browser colours it, so the threshold and the colours
change at once without asking again, and it holds every frame of the view, as a video player does.

    python server.py <run folder> [--port 8790] [--backend auto|gpu|cpu] [--workers 3]

Then open http://127.0.0.1:8790/ . It listens on this PC only (8765 is the sewer app's).
"""

from __future__ import annotations

import argparse
import json
import multiprocessing
import os
import tempfile
import threading
import time
from collections import OrderedDict
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import drawer
import maxtiles
import numpy as np
import preview
from fastapi import FastAPI, Request
from fastapi.responses import FileResponse, JSONResponse, Response
from maxtiles import MAX_FILES, pack

from wadi2d.render.run_source import open_run

HERE = Path(__file__).resolve().parent
"""Values to the 16 bits sent: depth and speed in centimetres (to 655 m, 655 m/s), hazard its class. Centimetres send a
2 m frame of W1D T1 in 93 kB where millimetres took 223 kB; a value under the cursor is read exact from the engine."""

TILE = 256
TILE_WORKERS = 2
DRAW_WORKERS = 3
"""Processes drawing frames, each with its own renderer and GPU context (about 1 to 3 GB of card each)."""
FRAMES_KEPT_BYTES = 1.5e9
"""Frames held in memory once drawn (a 2 m frame of W1D T1 100 to 900 kB), for a return, a second browser, a reload."""
PREVIEW_CAP = 150_000
"""Most cells a frame of a view's preview holds: a coarser level past it (a whole view 1.4 to 1.9 MB on W1D T1)."""
TILES_KEPT = 4096
"""Tiles held in memory once served (about 10 kB each), for a second browser or a reload."""
PART = 320
"""Side in pixels of a piece of the animation, kept by the browser by its place so a pan or a zoom asks only for pieces
not yet loaded (W116, his go of 2026-12-08 on fixed tiles: 640 m at 2 m on W1D T1). Tiles of 128 cells drawn whole were
tried first: four under a 2 m screen covered six times its area, and a new view took 76 s and 395 MB."""
UNDER_CELLS = 128
"""Side in cells of a preview tile under the pieces when zoomed in (one request holds 16 frames of it)."""
PREVIEW_SIDE = 512
"""Largest side of a preview tile in the preview's own pixels at its level (zoomed out; zoomed in the page asks for
tiles of one animation tile, 128); one request holds 16 frames (the preview's chunks)."""
PTILES_KEPT_BYTES = 400e6
ptile_cache: OrderedDict = OrderedDict()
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
frame_cache: OrderedDict = OrderedDict()
frame_lock = threading.Lock()
EXPOSED = ("X-Frame, X-Detail, X-Pixel-M, X-Pending, X-Draw-Ms, X-Total-Ms, X-Held, X-Level-M, X-Rows, X-Cols, X-Extent, "
           "X-Frames, X-Dry, X-Pack-Ms, X-Queue-Ms, X-Wait-Ms, X-Enc")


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
        "backend": state["backend"],
        "draw_workers": len(state["draw"]),
        "shape": list(source.shape),
        "part": PART,
        "preview": {"side": PREVIEW_SIDE, "under": UNDER_CELLS, "levels": preview.LEVELS, "slab": preview.SLAB},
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
    """One saved map over a view at full detail, drawn by the worker whose share it is, or from memory."""
    start = time.perf_counter()
    index = state["source"].frame_at(t)
    key = (field, index, round(xmin, 3), round(ymin, 3), round(xmax, 3), round(ymax, 3), int(w), int(h))
    with frame_lock:
        held = frame_cache.get(key)
        if held is not None:
            frame_cache.move_to_end(key)
    if held is None:
        workers = state["draw"]
        body, head = workers[index % len(workers)].submit(drawer.frame, t, (xmin, ymin, xmax, ymax), w, h, field).result()
        if head["X-Pending"] == "0":
            with frame_lock:
                frame_cache[key] = (body, head)
                state["frame_bytes"] = state.get("frame_bytes", 0) + len(body)
                while state["frame_bytes"] > FRAMES_KEPT_BYTES and len(frame_cache) > 1:
                    _old, (gone, _h) = frame_cache.popitem(last=False)
                    state["frame_bytes"] -= len(gone)
        held_now = "0"
    else:
        body, head = held
        held_now = "1"
    headers = {**head, "X-Held": held_now, "X-Total-Ms": f"{(time.perf_counter() - start) * 1000:.1f}",
               "Cache-Control": "no-store", "Access-Control-Expose-Headers": EXPOSED}  # fmt: skip
    return Response(body, media_type="image/png", headers=headers)


def _keep(cache: OrderedDict, key, value: tuple[bytes, dict], total: str, most: float) -> None:
    with frame_lock:
        cache[key] = value
        state[total] = state.get(total, 0) + len(value[0])
        while state[total] > most and len(cache) > 1:
            _old, (gone, _h) = cache.popitem(last=False)
            state[total] -= len(gone)


async def _gone(request) -> None:
    """Returns when the browser has gone (the request cancelled, the page closed)."""
    while (await request.receive())["type"] != "http.disconnect":
        pass


class Dispatch:
    """The drawing workers' one queue (W116, his word of 2026-12-08: as smooth as the QGIS slider). A job goes to a
    worker only when it is free, so what waits stays here, where it can be put in order and dropped: the frame on the
    screen now (priority 0) before frames read ahead (1), the newest first among those on screen now, and a job whose
    browser has gone (the map moved, the request cancelled) dropped before it is drawn. Run on the server's event loop
    only, so it needs no lock."""

    def __init__(self, workers: list) -> None:
        self.workers = workers
        self.free = list(range(len(workers)))
        self.queue: list = []
        self.count = 0

    async def run(self, request, priority: int, fn, *args):
        import asyncio
        import heapq

        loop = asyncio.get_running_loop()
        self.count += 1
        order = -self.count if priority == 0 else self.count  # the newest slider frame first; reads ahead in turn
        job = {"fn": fn, "args": args, "done": loop.create_future(), "started": False, "dropped": False,
               "at": time.perf_counter(), "waited": 0.0}  # fmt: skip
        heapq.heappush(self.queue, (priority, order, id(job), job))
        self._next(loop)
        gone = asyncio.ensure_future(_gone(request))  # Starlette's is_disconnected() never sees a disconnect under
        # the access middleware (it cancels its own read at once), so the request's messages are read here instead
        try:
            await asyncio.wait({job["done"], gone}, return_when=asyncio.FIRST_COMPLETED)
            if job["done"].done():
                return job["done"].result(), job["waited"]
            job["dropped"] = not job["started"]
            if job["dropped"]:
                return None, job["waited"]
            return await job["done"], job["waited"]  # begun already: its pieces are kept for the next asking
        except asyncio.CancelledError:  # the request ended under us (the browser went): not drawn if not begun
            job["dropped"] = not job["started"]
            raise
        finally:
            gone.cancel()

    def _next(self, loop) -> None:
        import heapq

        while self.free and self.queue:
            _p, _o, _i, job = heapq.heappop(self.queue)
            if job["dropped"]:
                state["dropped"] = state.get("dropped", 0) + 1
                continue
            worker = self.free.pop(0)
            job["started"], job["waited"] = True, time.perf_counter() - job["at"]
            future = self.workers[worker].submit(job["fn"], *job["args"])
            future.add_done_callback(lambda f, w=worker, j=job: loop.call_soon_threadsafe(self._finish, loop, w, j, f))

    def _finish(self, loop, worker: int, job: dict, future) -> None:
        self.free.append(worker)
        if not job["done"].done():
            error = future.exception()
            if error is None:
                job["done"].set_result(future.result())
            else:
                job["done"].set_exception(error)
        self._next(loop)


@app.get("/api/parts")
async def anim_parts(
    request: Request, r: float, t: float, want: str, field: str = "depth", enc: int = 16, p: int = 1
) -> Response:  # fmt: skip
    """Pieces of one saved map at full detail, ``want`` their columns and rows on the grid of ``PART`` pixels at pixel
    ``r`` ("col.row,..."): those not in memory drawn by the engine in one go (the box round them, by the first worker
    free, in the order :class:`Dispatch` keeps), each sent as a PNG, empty where dry; ``enc`` 8 sends depth and speed
    in 8 bits (``maxtiles.pack8``), ``p`` 0 marks the frame on the screen now. The body: a little-endian uint32 giving
    the length of a JSON head ({"parts": [[col, row, offset, length], ...]}), the head, then the PNGs one after
    another."""
    import struct

    start = time.perf_counter()
    source = state["source"]
    index = source.frame_at(t)
    enc = 8 if enc == 8 and field in ("depth", "speed") else 16
    wanted = [tuple(int(v) for v in w.split(".")) for w in want.split(",") if w]
    found, missing = {}, []
    with frame_lock:
        for col, row in wanted:
            held = frame_cache.get(("part", field, enc, round(r, 6), col, row, index))
            if held is None:
                missing.append((col, row))
            else:
                frame_cache.move_to_end(("part", field, enc, round(r, 6), col, row, index))
                found[(col, row)] = held[0]
    head = {"X-Pending": "0", "X-Held": "1" if not missing else "0", "X-Enc": str(enc)}
    if missing:
        span, inset = PART * r, 1e-7  # inset: the box's own cells, not a row or column of the next
        a, b = min(c for c, _ in missing), max(c for c, _ in missing)
        c, d = min(w for _, w in missing), max(w for _, w in missing)
        extent = (source.x0 + a * span + inset, source.y0 - (d + 1) * span + inset,
                  source.x0 + (b + 1) * span - inset, source.y0 - c * span - inset)  # fmt: skip
        offsets = [(col - a, row - c) for col, row in missing]
        done, waited = await state["dispatch"].run(
            request, 0 if p == 0 else 1, drawer.parts, t, extent, (b - a + 1) * PART, (d - c + 1) * PART, PART,
            offsets, field, enc, time.time(),
        )  # fmt: skip
        if done is None:  # the browser went before a worker was free: nothing drawn
            return Response(status_code=204)
        pngs, drawn = done
        head.update(drawn)
        head["X-Wait-Ms"] = f"{waited * 1000:.1f}"
        for place, png in zip(missing, pngs, strict=True):
            found[place] = png
            if drawn["X-Pending"] == "0":
                key = ("part", field, enc, round(r, 6), *place, index)
                _keep(frame_cache, key, (png, {}), "frame_bytes", FRAMES_KEPT_BYTES)
    parts, at = [], 0
    for col, row in wanted:
        parts.append([col, row, at, len(found[(col, row)])])
        at += len(found[(col, row)])
    meta = json.dumps({"parts": parts}).encode()
    body = struct.pack("<I", len(meta)) + meta + b"".join(found[place] for place in wanted)
    headers = {**head, "X-Total-Ms": f"{(time.perf_counter() - start) * 1000:.1f}", "Cache-Control": "no-store",
               "Access-Control-Expose-Headers": EXPOSED}  # fmt: skip
    return Response(body, media_type="application/octet-stream", headers=headers)


@app.get("/api/ptile")
def preview_tile(k: int, side: int, tx: int, ty: int, s: int) -> Response:
    """16 frames of one preview tile (``preview.slab_tile``), ``side`` pixels a side at level ``k``: the browser keeps
    the answer, so a frame seen once is never asked for again."""
    attrs = _preview_attrs()
    if attrs is None:
        return JSONResponse({"building": _preview_progress()}, status_code=503, headers={"Retry-After": "2"})
    side = min(max(side, 16), PREVIEW_SIDE)
    key = (k, side, tx, ty, s)
    with frame_lock:
        held = ptile_cache.get(key)
        if held is not None:
            ptile_cache.move_to_end(key)
    if held is None:
        path = str(preview.path_of(state["source"].run))
        body, first, count = state["tiles"].submit(preview.slab_tile, path, k, tx, ty, s, side).result()
        held = (body, {"X-First": str(first), "X-Frames": str(count)})
        _keep(ptile_cache, key, held, "ptile_bytes", PTILES_KEPT_BYTES)
    return Response(held[0], media_type="application/octet-stream", headers={
        **held[1], "Content-Encoding": "gzip", "Cache-Control": "private, max-age=86400",
        "Access-Control-Expose-Headers": "X-First, X-Frames"})  # fmt: skip


def _preview_attrs() -> dict | None:
    """The run's preview once it is whole; None while it is being built."""
    found = state.get("preview_attrs")
    if found is None and preview.is_current(state["source"].run):
        found = state["preview_attrs"] = state["tiles"].submit(preview.info, str(preview.path_of(state["source"].run))).result()
    return found


@app.get("/api/preview")
def preview_frames(xmin: float, ymin: float, xmax: float, ymax: float, res: float) -> Response:
    """Every frame of a view at once, at the cells or coarser (``preview.py``): depth in centimetres as little-endian
    16-bit integers, frames by rows by columns, gzip on the wire; its level and cell-aligned extent in the headers."""
    attrs = _preview_attrs()
    if attrs is None:
        return JSONResponse({"building": _preview_progress()}, status_code=503, headers={"Retry-After": "2"})
    found = preview.window(attrs, xmin, ymin, xmax, ymax, res, PREVIEW_CAP)
    if found is None:
        return Response(status_code=204)
    level, size, rows, cols, extent = found
    path = str(preview.path_of(state["source"].run))
    body = state["tiles"].submit(preview.read, path, level, rows, cols).result()
    return Response(body, media_type="application/octet-stream", headers={
        "Content-Encoding": "gzip", "Cache-Control": "private, max-age=3600", "Access-Control-Expose-Headers": EXPOSED,
        "X-Level-M": f"{size:g}", "X-Rows": str(rows[1] - rows[0]), "X-Cols": str(cols[1] - cols[0]),
        "X-Frames": str(attrs["frames"]), "X-Extent": ",".join(f"{v:.3f}" for v in extent)})  # fmt: skip


@app.get("/api/bundle")
def bundle_index() -> Response:
    """The whole run the browser keeps (``preview.build_bundle``): its index, or 503 while it is made (once per
    preview, in a tile worker, seconds). The page fetches its files in the background and keeps them."""
    if _preview_attrs() is None:
        return JSONResponse({"building": "preview"}, status_code=503, headers={"Retry-After": "5"})
    index = preview.bundle_index(state["source"].run)
    if index is not None:
        return JSONResponse(index, headers={"Cache-Control": "no-store"})
    job = state.get("bundle_job")
    if job is not None and job.done() and job.exception() is not None:
        return JSONResponse({"failed": repr(job.exception())}, status_code=500)
    if job is None or job.done():
        state["bundle_job"] = state["tiles"].submit(preview.build_bundle, str(state["source"].run), PREVIEW_SIDE)
    return JSONResponse({"building": "bundle"}, status_code=503, headers={"Retry-After": "3"})


@app.get("/bundle/{version}/{name}")
def bundle_file(version: str, name: str) -> Response:
    """A file of the bundle at an address that changes with the preview, so the browser and Cloudflare may keep it."""
    found = preview.bundle_file(state["source"].run, version, name)
    if found is None:
        return Response(status_code=404)
    return FileResponse(found, media_type="application/octet-stream",
                        headers={"Cache-Control": "public, max-age=31536000, immutable"})  # fmt: skip


def _preview_progress() -> dict:
    try:
        return json.loads(Path(state["preview_progress"]).read_text())
    except (KeyError, OSError, ValueError):
        return {}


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
    return JSONResponse(state["draw"][0].submit(drawer.point, t, x, y).result())


@app.get("/api/stats")
def stats() -> JSONResponse:
    """What the server holds; ``failures=1`` asks every worker for its map-pixel faults (after the frames queued)."""
    found = {
        "frames": len(state["source"].names), "frames_held": len(frame_cache),
        "frames_held_mb": round(state.get("frame_bytes", 0) / 1024**2, 1), "draw_workers": len(state["draw"]),
        "dropped_before_drawn": state.get("dropped", 0),
        "preview": "ready" if _preview_attrs() is not None else {"building": _preview_progress()},
    }  # fmt: skip
    return JSONResponse(found)


@app.get("/api/failures")
def failures() -> JSONResponse:
    """Every worker's map-pixel faults (asked after the frames already queued with it)."""
    return JSONResponse([worker.submit(drawer.failures).result() for worker in state["draw"]])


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
    parser.add_argument("--workers", type=int, default=DRAW_WORKERS)
    args = parser.parse_args()
    source = open_run(Path(args.run))
    state["source"] = source
    if not preview.is_current(source.run):  # built once per run, beside the frames (74 s and 92 MB for W1D T1)
        state["preview_progress"] = str(Path(tempfile.gettempdir()) / f"wadi2d_preview_{os.getpid()}.json")
        state["preview_build"] = multiprocessing.Process(
            target=preview.build, args=(source.run, args.backend, Path(state["preview_progress"])), daemon=True)  # fmt: skip
        state["preview_build"].start()
    state["draw"] = [ProcessPoolExecutor(1) for _ in range(max(args.workers, 1))]
    state["dispatch"] = Dispatch(state["draw"])
    started = [worker.submit(drawer.start, str(source.run), args.backend) for worker in state["draw"]]
    ready = [s.result() for s in started]  # every worker up before the first visit
    first = ready[0]
    state["backend"], state["map_pixel"] = first["backend"], first["map_pixel"]
    state["tiles"] = ProcessPoolExecutor(TILE_WORKERS)
    for field, name in MAX_FILES.items():  # the workers started and the rasters opened before the first visit
        if (source.run / "pixels" / name).is_file():
            for _ in range(TILE_WORKERS):
                state["tiles"].submit(
                    maxtiles.tile, str(source.run / "pixels" / name), field, source.x0, source.y0, 512.0, 1
                )
    if preview.is_current(source.run) and preview.bundle_index(source.run) is None:  # ready before the first visit
        state["bundle_job"] = state["tiles"].submit(preview.build_bundle, str(source.run), PREVIEW_SIDE)
    print(f"ready: {source.run.name}, {len(source.names)} frames, drawn on {state['backend']} by {len(state['draw'])} workers", flush=True)
    uvicorn.run(app, host=args.host, port=args.port, log_level="warning")


if __name__ == "__main__":
    main()
