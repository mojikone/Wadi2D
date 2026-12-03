"""W115 slider bench for another PC: a run with aligned cells made on the spot, then the time slider timed and its
memory read, as the QGIS plugin uses it. No data needed, nothing outside the folder given is touched.

    python slider_bench.py <empty folder> [--backend auto|cpu|gpu] [--size small|full]

Writes ``<folder>/slider_bench.json`` and prints it. The run: a valley 6 km by 3 km on a 1 m terrain (``full``; 2 by
1 km for ``small``), falling 1 % eastward, a winding wadi 20 m wide and 2 m deep, 10 m cells, a corridor of aligned
cells along the wadi, 100 mm of rain in 2 h on the grid, 4 h simulated, a map every 5 min (48 maps).
"""

from __future__ import annotations

import argparse
import json
import os
import platform
import sys
import threading
import time
from pathlib import Path

import numpy as np

X0, Y0 = 500000.0, 2700000.0
SIZES = {"full": (6000.0, 3000.0), "small": (2000.0, 1000.0)}
PIXEL = 1.0
DX = 10.0
MID = 0.5  # the wadi's mean line, as a share of the valley's width from the north


def rss_gb() -> float:
    """This process's resident memory, GB: psutil when it is there, else Windows' own count."""
    try:
        import psutil

        return round(psutil.Process().memory_info().rss / 1024**3, 2)
    except ImportError:
        pass
    try:
        import ctypes
        from ctypes import wintypes

        class Counters(ctypes.Structure):
            _fields_ = [("cb", wintypes.DWORD), ("PageFaultCount", wintypes.DWORD)] + [
                (name, ctypes.c_size_t) for name in ("PeakWorkingSetSize", "WorkingSetSize", "QuotaPeakPagedPoolUsage",
                "QuotaPagedPoolUsage", "QuotaPeakNonPagedPoolUsage", "QuotaNonPagedPoolUsage", "PagefileUsage",
                "PeakPagefileUsage")
            ]  # fmt: skip

        counters = Counters()
        counters.cb = ctypes.sizeof(Counters)
        kernel32, psapi = ctypes.WinDLL("kernel32"), ctypes.WinDLL("psapi")
        kernel32.GetCurrentProcess.restype = wintypes.HANDLE
        psapi.GetProcessMemoryInfo.argtypes = [wintypes.HANDLE, ctypes.POINTER(Counters), wintypes.DWORD]
        psapi.GetProcessMemoryInfo(kernel32.GetCurrentProcess(), ctypes.byref(counters), counters.cb)
        return round(counters.WorkingSetSize / 1024**3, 2)
    except (AttributeError, OSError):
        return -1.0


def ram_gb() -> tuple[float, float]:
    """The machine's memory and what is free now, GB."""
    try:
        import psutil

        v = psutil.virtual_memory()
        return round(v.total / 1024**3, 1), round(v.available / 1024**3, 1)
    except ImportError:
        pass
    try:
        import ctypes

        class Status(ctypes.Structure):
            _fields_ = [("dwLength", ctypes.c_ulong), ("dwMemoryLoad", ctypes.c_ulong)] + [
                (name, ctypes.c_ulonglong) for name in ("ullTotalPhys", "ullAvailPhys", "ullTotalPageFile",
                "ullAvailPageFile", "ullTotalVirtual", "ullAvailVirtual", "ullAvailExtendedVirtual")
            ]  # fmt: skip

        status = Status()
        status.dwLength = ctypes.sizeof(Status)
        ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(status))
        return round(status.ullTotalPhys / 1024**3, 1), round(status.ullAvailPhys / 1024**3, 1)
    except (AttributeError, OSError):
        return -1.0, -1.0


class Peak:
    """The highest resident memory of this process, read every 0.2 s on a thread."""

    def __init__(self) -> None:
        self.top, self.stop = 0.0, threading.Event()
        self.thread = threading.Thread(target=self._watch, daemon=True)
        self.thread.start()

    def _watch(self) -> None:
        while not self.stop.is_set():
            self.top = max(self.top, rss_gb())
            time.sleep(0.2)

    def end(self) -> float:
        self.stop.set()
        return self.top


def wadi_line(width: float, height: float) -> tuple[np.ndarray, np.ndarray]:
    xs = np.arange(0.0, width + 1.0, 10.0)
    ys = height * MID + height * 0.18 * np.sin(xs / width * 5.0 * np.pi)
    return xs, ys


def terrain(folder: Path, width: float, height: float) -> Path:
    import rasterio
    from rasterio.transform import Affine

    nx, ny = int(width / PIXEL), int(height / PIXEL)
    rng = np.random.default_rng(7)
    xs = (np.arange(nx) + 0.5) * PIXEL
    path = folder / "valley.tif"
    wx, wy = wadi_line(width, height)
    profile = dict(driver="GTiff", height=ny, width=nx, count=1, dtype="float32", crs="EPSG:32640", tiled=True,
                   blockxsize=256, blockysize=256, compress="deflate", nodata=-9999.0,
                   transform=Affine(PIXEL, 0.0, X0, 0.0, -PIXEL, Y0))  # fmt: skip
    with rasterio.open(path, "w", **profile) as dst:
        for r0 in range(0, ny, 512):
            rows = np.arange(r0, min(r0 + 512, ny))
            y = (rows + 0.5) * PIXEL  # metres south of the north edge
            centre = np.interp(xs, wx, wy)
            off = np.abs(y[:, None] - centre[None, :])
            z = 200.0 - 0.01 * xs[None, :] + 0.05 * off  # the valley floor, 5 % side slopes
            z -= np.clip(2.0 - np.maximum(off - 10.0, 0.0) * 0.4, 0.0, 2.0)  # the wadi: 20 m wide, 2 m deep
            z += rng.random(z.shape, dtype=np.float32) * 0.15  # roughness inside the cells
            dst.write(z.astype(np.float32)[None, :, :], window=((r0, r0 + rows.size), (0, nx)))
    return path


def job(folder: Path, dem: Path, width: float, height: float, backend: str):
    from wadi2d.config.schema import RunConfig

    wx, wy = wadi_line(width, height)
    centre = [(X0 + x, Y0 - y) for x, y in zip(wx[2:-2], wy[2:-2], strict=True)]
    data = {
        "grid": {"dx": DX, "extent": (X0, Y0 - height, X0 + width, Y0), "cache_dir": str(folder / "cache")},
        "terrain": {"dem": str(dem)},
        "storm": {"kind": "uniform", "depth_mm": 100.0, "duration_min": 120.0},
        "boundaries": [{"kind": "free", "coordinates": [(X0 + width - 1.0, Y0 - 1.0), (X0 + width - 1.0, Y0 - height + 1.0)]}],
        "strips": {"enabled": True, "corridors": [{"name": "wadi", "centre": centre, "offsets": [-20.0, -10.0, 0.0, 10.0, 20.0]}]},
        "outputs": {"map_every_s": 300.0, "series_every_s": 300.0, "live_every_s": 0.0, "pixels": {"enabled": True}},
        "run": {"duration_s": 4 * 3600.0, "backend": backend},
    }
    return RunConfig.model_validate(data)


def bench_slider(run: Path, backend: str, width: float, height: float) -> dict:
    from wadi2d.render.renderer import FrameRenderer
    from wadi2d.render.run_source import open_run
    from wadi2d.render.view import View

    out: dict = {}
    peak = Peak()
    start = time.perf_counter()
    source = open_run(run)
    renderer = FrameRenderer(source, backend)
    out["open_s"] = round(time.perf_counter() - start, 2)
    out["drawn_on"] = renderer.backend
    out["frames"] = len(source.names)
    out["note"] = source.note
    times = source.times
    whole = View.of(source.extent(), 1000, max(1, int(1000 * height / width)))

    def first_detail(view, frame: int, limit: float = 900.0) -> tuple[float, str, float]:
        began = time.perf_counter()
        while True:
            d = renderer.draw(float(times[frame]), view, "depth", 0.4)
            if (d.pending == 0 and d.frame == frame) or time.perf_counter() - began > limit:
                return round(time.perf_counter() - began, 2), d.detail, d.pixel_m
            time.sleep(0.2)

    def buffered(limit: float = 1800.0) -> float:
        began = time.perf_counter()
        while time.perf_counter() - began < limit:
            b = renderer.buffer
            if b is not None and len(b.final) >= len(source.names):
                break
            time.sleep(0.5)
        return round(time.perf_counter() - began, 1)

    def drag(view) -> list:
        steps = []
        for n in range(0, len(source.names), 2):
            t0 = time.perf_counter()
            d = renderer.draw(float(times[n]), view, "depth", 0.4)
            ms = round((time.perf_counter() - t0) * 1000)
            steps.append((n, ms, d.frame, d.detail))
            time.sleep(max(0.0, 0.1 - ms / 1000))
        return steps

    def jumps(view) -> list:
        found = []
        for n in (len(source.names) - 1, 3, len(source.names) // 2, 10, 0):
            t0 = time.perf_counter()
            d = renderer.draw(float(times[n]), view, "depth", 0.4)
            found.append((n, round((time.perf_counter() - t0) * 1000), d.frame))
        return found

    wx, wy = wadi_line(width, height)
    cx, cy = X0 + width * 0.5, Y0 - float(np.interp(width * 0.5, wx, wy))
    near = View.of((cx - 900.0, cy - 650.0, cx + 900.0, cy + 650.0), 946, 729)  # about 1:7,000 on a screen
    for name, view in (("whole", whole), ("zoomed_in", near)):
        part = {}
        part["first_s"], part["detail"], part["pixel_m"] = first_detail(view, len(source.names) // 2)
        part["drag"] = drag(view)
        part["drag_ms_max"] = max(s[1] for s in part["drag"][1:])
        part["buffered_s"] = buffered()
        part["jumps"] = jumps(view)
        part["jump_ms_max"] = max(j[1] for j in part["jumps"])
        part["rss_gb"] = rss_gb()
        out[name] = part
    try:
        renderer.close()
    except Exception as error:  # the close fault fixed after 69ff084: the numbers above stand
        out["close_error"] = f"{type(error).__name__}: {error}"
    out["rss_peak_gb"] = peak.end()
    return out


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("folder")
    parser.add_argument("--backend", default="auto", choices=("auto", "cpu", "gpu"))
    parser.add_argument("--size", default="full", choices=tuple(SIZES))
    args = parser.parse_args()
    folder = Path(args.folder)
    folder.mkdir(parents=True, exist_ok=True)
    width, height = SIZES[args.size]
    report = {"python": sys.version.split()[0], "machine": platform.processor(), "cpus": os.cpu_count(), "size": args.size}
    report["ram_gb"], report["ram_free_gb"] = ram_gb()
    try:
        import subprocess

        found = subprocess.run(["nvidia-smi", "--query-gpu=name,memory.total,driver_version", "--format=csv,noheader"],
                               capture_output=True, text=True, timeout=20)  # fmt: skip
        report["gpu"] = found.stdout.strip() or found.stderr.strip()[:200]
    except (OSError, ValueError, Exception):
        report["gpu"] = "none found"
    from wadi2d.run import run_job

    t = time.perf_counter()
    dem = terrain(folder, width, height)
    report["terrain_s"] = round(time.perf_counter() - t, 1)
    t = time.perf_counter()
    summary = run_job(job(folder, dem, width, height, args.backend), folder / "run")
    report["run_s"] = round(time.perf_counter() - t, 1)
    report["run_code"] = summary.exit_code
    report["run_backend"] = summary.backend
    if summary.exit_code != 0:
        report["run_message"] = summary.message
    else:
        report["slider"] = bench_slider(folder / "run", args.backend, width, height)
    text = json.dumps(report, indent=1)
    (folder / "slider_bench.json").write_text(text, encoding="utf-8")
    print(text)
    return 0 if summary.exit_code == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
