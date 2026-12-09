"""W116: a preview of every saved frame at the run's cells and coarser, built once per run, for the web viewer.

His word of 2026-12-08: the wait for the 2 m frames of a new view was too long; a coarser layer should show what to
expect at once, with a note that the finer one is coming. A coarse frame drawn on demand was no faster than a 2 m one
(200 to 500 ms against 260 to 370 ms: each read the run's whole saved maps and its aligned cells). Here every frame is
drawn once by the slider's own coarse rule (:func:`wadi2d.render.cells.draw_cells`: wet by the cell's mean depth, the
aligned cells on the squares they replaced; a coarser level wet by the share of its cells, holding their mean) and
kept as depth in centimetres, 0 dry, at the cell size and 2, 4, 8, 16 and 32 times it. A view then reads all its
frames at once from chunks that hold 16 frames each.

    python preview.py <run folder>      (the web server starts it by itself when the file is missing or older)
"""

from __future__ import annotations

import gzip
import json
import math
import sys
import time
from pathlib import Path

import h5py
import numpy as np

PREVIEW_FILE = "web_preview.h5"
BUNDLE_DIR = "web_bundle"
BUNDLE_LEVELS = (1, 2, 3, 4, 5)
"""The whole run the browser keeps (his go of 2026-12-08): the levels of twice the cell size and coarser (W1D T1: 40 to
640 m), one file per 16 frames, the same tile bodies :func:`slab_tile` sends."""
FORMAT = 1
LEVELS = 6
"""The cell size times 1, 2, 4, 8, 16 and 32 (W1D T1: 20 to 640 m)."""
SLAB = 16
"""Frames per chunk and per write."""
SIDE = 64
PER_M = 100.0
CODE_MAX = 65535


def path_of(run: Path) -> Path:
    return Path(run) / PREVIEW_FILE


def is_current(run: Path) -> bool:
    """The preview exists, is of this format and is newer than the run's results."""
    found, results = path_of(run), Path(run) / "results.h5"
    if not found.is_file():
        return False
    if results.is_file() and found.stat().st_mtime < results.stat().st_mtime:
        return False
    try:
        with h5py.File(found, "r") as f:
            return int(f.attrs.get("format", 0)) == FORMAT
    except OSError:
        return False


def _code(xp, value):
    """Depth (NaN dry) to centimetres, 1 at least where wet, 0 dry."""
    wet = ~xp.isnan(value)
    return xp.where(wet, xp.clip(xp.rint(xp.nan_to_num(value) * PER_M), 1, CODE_MAX), 0).astype(xp.uint16)


def build(run: Path, backend: str = "auto", progress: Path | None = None) -> Path:
    """Write the run's preview beside its results (a ``.part`` file renamed when whole); returns its path."""
    from wadi2d.products.pixels import array_module
    from wadi2d.render.cells import _pooled
    from wadi2d.render.run_source import STRIP_FIELDS, open_run

    run = Path(run)
    source = open_run(run)
    xp = array_module(backend)
    rule = source.cfg.outputs.pixels
    share = source.cfg.outputs.slider.wet_share
    ny, nx = source.shape
    frames = len(source.names)
    mask = xp.asarray(source.mask)
    strip = source.strip
    if strip is None and source.cfg.strips.enabled:  # a preview without its wadis is said, not silent (W117)
        print(source.note, file=sys.stderr, flush=True)
    part = run / (PREVIEW_FILE + ".part")
    start = time.perf_counter()
    with h5py.File(source.results, "r") as f, h5py.File(part, "w") as out:
        out.attrs.update({"format": FORMAT, "x0": source.x0, "y0": source.y0, "dx": source.dx, "frames": frames,
                          "levels": LEVELS, "per_m": PER_M, "ny": ny, "nx": nx, "depth_floor": rule.depth_floor, "wet_share": share})  # fmt: skip
        shapes = []
        for k in range(LEVELS):
            n = 2**k
            shape = (-(-ny // n), -(-nx // n))
            shapes.append(shape)
            out.create_dataset(
                f"level{k}", (frames, *shape), np.uint16, chunks=(min(SLAB, frames), min(SIDE, shape[0]), min(SIDE, shape[1])),
                compression="gzip", compression_opts=4, shuffle=True, fillvalue=0,
            )  # fmt: skip
        for t0 in range(0, frames, SLAB):
            t1 = min(t0 + SLAB, frames)
            slabs = [np.zeros((t1 - t0, *shape), np.uint16) for shape in shapes]
            for j, i in enumerate(range(t0, t1)):
                group = f["maps"][source.names[i]]
                depth, mean = group["depth"][:], group["mean_depth"][:]
                if strip is not None:  # the aligned cells on the squares they replaced, as the slider draws them
                    rows, cols, cell = strip
                    for name, field in (("depth", depth), ("mean_depth", mean)):
                        if STRIP_FIELDS[name] in group:
                            field[rows, cols] = np.asarray(group[STRIP_FIELDS[name]][:]).reshape(-1)[cell]
                depth, mean = xp.asarray(depth, xp.float32), xp.asarray(mean, xp.float32)
                wet = (mean >= rule.depth_floor) & mask
                for k in range(LEVELS):
                    n = 2**k
                    if n == 1:
                        value = xp.where(wet, depth, xp.nan).astype(xp.float32)
                    else:
                        value = _pooled(xp, depth, mean, wet, mask, n, rule, share, False)
                    code = _code(xp, value)
                    slabs[k][j] = code if xp is np else code.get()
            for k in range(LEVELS):
                out[f"level{k}"][t0:t1] = slabs[k]
            if progress is not None:
                progress.write_text(json.dumps({"done": t1, "frames": frames, "s": round(time.perf_counter() - start, 1)}))
    part.replace(path_of(run))
    return path_of(run)


_open: dict = {}


def info(path: str) -> dict:
    f = _file(path)
    return {key: (v.item() if hasattr(v, "item") else v) for key, v in f.attrs.items()}


def _file(path: str):
    f = _open.get(path)
    if f is None:
        f = _open[path] = h5py.File(path, "r")
    return f


def read(path: str, level: int, rows: tuple[int, int], cols: tuple[int, int]) -> bytes:
    """Every frame of one level over rows and columns, as gzip of little-endian uint16 (frames, rows, cols)."""
    data = _file(path)[f"level{level}"][:, rows[0] : rows[1], cols[0] : cols[1]]
    return gzip.compress(np.ascontiguousarray(data, "<u2").tobytes(), compresslevel=1, mtime=0)


def slab_tile(path: str, level: int, tx: int, ty: int, slab: int, side: int) -> tuple[bytes, int, int]:
    """One tile of one level, ``side`` of its pixels a side from the grid's corner (dry past the run's edge), for the 16
    frames of one slab, with its first frame and frame count: gzip of the little-endian uint16 (frames, side, side)
    shuffled, every low byte first, then every high byte (a wet 10 km tile of W1D T1: 1.56 MB against 2.07 unshuffled)."""
    data = _file(path)[f"level{level}"]
    frames, ny, nx = data.shape
    t0, t1 = slab * SLAB, min((slab + 1) * SLAB, frames)
    r0, c0 = ty * side, tx * side
    r1, c1 = min(r0 + side, ny), min(c0 + side, nx)
    codes = np.zeros((max(t1 - t0, 0), side, side), "<u2")
    if t1 > t0 and r1 > r0 and c1 > c0:
        codes[:, : r1 - r0, : c1 - c0] = data[t0:t1, r0:r1, c0:c1]
    shuffled = np.ascontiguousarray(codes.view(np.uint8).reshape(-1, 2).T)
    return gzip.compress(shuffled.tobytes(), compresslevel=4, mtime=0), t0, max(t1 - t0, 0)


def bundle_version(run: Path) -> str:
    """Names the preview as it is now: a rebuilt preview gives the bundle new file addresses."""
    found = path_of(run).stat()
    return f"{FORMAT}.{int(found.st_mtime)}.{found.st_size}"


def bundle_index(run: Path) -> dict | None:
    """The bundle's index when it is whole and made from the preview as it is now; None otherwise."""
    try:
        version = bundle_version(run)
        return json.loads((Path(run) / BUNDLE_DIR / version / "index.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def bundle_file(run: Path, version: str, name: str) -> Path | None:
    """One of the current bundle's files by the names its index gives; None for anything else."""
    index = bundle_index(run)
    if index is None or index["version"] != version or name not in {s["file"] for s in index["slabs"]}:
        return None
    found = Path(run) / BUNDLE_DIR / version / name
    return found if found.is_file() else None


def build_bundle(run: str, side: int) -> dict:
    """Write the bundle beside the preview (``web_bundle/<version>/``: a file per 16 frames holding every tile of
    :data:`BUNDLE_LEVELS`, ``side`` pixels a side, as :func:`slab_tile` sends it, then ``index.json`` with each tile's
    place in its file); older versions are removed where nothing holds them open. Returns the index."""
    import shutil

    run = Path(run)
    path, version = str(path_of(run)), bundle_version(run)
    attrs = info(path)
    frames = int(attrs["frames"])
    home = run / BUNDLE_DIR
    part = home / (version + ".part")
    shutil.rmtree(part, ignore_errors=True)
    part.mkdir(parents=True)
    index = {"version": version, "side": side, "levels": list(BUNDLE_LEVELS), "frames": frames, "slab": SLAB, "slabs": []}
    for s in range(-(-frames // SLAB)):
        name, entries, offset = f"slab{s:02d}.bin", [], 0
        with open(part / name, "wb") as f:
            for k in BUNDLE_LEVELS:
                ny, nx = -(-int(attrs["ny"]) // 2**k), -(-int(attrs["nx"]) // 2**k)
                for ty in range(-(-ny // side)):
                    for tx in range(-(-nx // side)):
                        body, first, count = slab_tile(path, k, tx, ty, s, side)
                        f.write(body)
                        entries.append([k, tx, ty, first, count, offset, len(body)])
                        offset += len(body)
        index["slabs"].append({"file": name, "bytes": offset, "entries": entries})
    (part / "index.json").write_text(json.dumps(index), encoding="utf-8")
    for old in home.iterdir():
        if old != part:
            shutil.rmtree(old, ignore_errors=True)
    part.replace(home / version)
    return index


def window(attrs: dict, xmin: float, ymin: float, xmax: float, ymax: float, res: float, cap: int):
    """The level and cells a view of pixel ``res`` reads: no finer than its pixel nor the cell, at most ``cap`` cells a
    frame; None when it covers no cell."""
    dx, x0, y0 = attrs["dx"], attrs["x0"], attrs["y0"]
    k = 0
    while k < attrs["levels"] - 1 and dx * 2**k < res * (1.0 - 1e-9):
        k += 1
    while True:
        size = dx * 2**k
        ny, nx = -(-attrs["ny"] // 2**k), -(-attrs["nx"] // 2**k)
        c0, c1 = max(math.floor((xmin - x0) / size), 0), min(math.ceil((xmax - x0) / size), nx)
        r0, r1 = max(math.floor((y0 - ymax) / size), 0), min(math.ceil((y0 - ymin) / size), ny)
        if (r1 - r0) * (c1 - c0) <= cap or k == attrs["levels"] - 1:
            break
        k += 1
    if r1 <= r0 or c1 <= c0:
        return None
    return k, size, (r0, r1), (c0, c1), (x0 + c0 * size, y0 - r1 * size, x0 + c1 * size, y0 - r0 * size)


if __name__ == "__main__":
    t = time.perf_counter()
    done = build(Path(sys.argv[1]))
    print(f"{done} in {time.perf_counter() - t:.0f} s, {done.stat().st_size / 1e6:.0f} MB")
