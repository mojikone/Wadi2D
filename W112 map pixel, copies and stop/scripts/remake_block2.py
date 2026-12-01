"""The pixel maps of W106's Block 2 run Hybrid2D_5 at 0.5 m made again on a copy in W112 (never in W106), timed by
stage, with the host's peak memory: the copies built while the windows are drawn (W112).

usage: python remake_block2.py <run copy> <log json>"""

import ctypes
import json
import sys
import time
from ctypes import wintypes
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from wadi2d.io import progress as progress_module  # noqa: E402
from wadi2d.products import runner  # noqa: E402

run, log = Path(sys.argv[1]), Path(sys.argv[2])
marks: list[tuple[float, str, int, int]] = []
T0 = time.monotonic()
original = progress_module.Progress.emit


def emit(self, what, **event):
    if what == "products":
        marks.append((time.monotonic() - T0, event.get("stage"), event.get("done", 0), event.get("of", 0)))
    return original(self, what, **event)


progress_module.Progress.emit = emit


class Counters(ctypes.Structure):
    _fields_ = [
        ("cb", wintypes.DWORD), ("PageFaultCount", wintypes.DWORD), ("PeakWorkingSetSize", ctypes.c_size_t),
        ("WorkingSetSize", ctypes.c_size_t), ("QuotaPeakPagedPoolUsage", ctypes.c_size_t),
        ("QuotaPagedPoolUsage", ctypes.c_size_t), ("QuotaPeakNonPagedPoolUsage", ctypes.c_size_t),
        ("QuotaNonPagedPoolUsage", ctypes.c_size_t), ("PagefileUsage", ctypes.c_size_t),
        ("PeakPagefileUsage", ctypes.c_size_t),
    ]  # fmt: skip


def peak_gb() -> float:
    counters = Counters()
    counters.cb = ctypes.sizeof(Counters)
    handle = ctypes.windll.kernel32.GetCurrentProcess()
    ctypes.windll.psapi.GetProcessMemoryInfo(handle, ctypes.byref(counters), counters.cb)
    return counters.PeakWorkingSetSize / 2**30


code = runner.remake(run)
total = time.monotonic() - T0


def first(stage, done=None):
    for t, s, d, o in marks:
        if s == stage and (done is None or (d == o if done == "end" else d == done)):
            return t
    return None


maps_end = first("maps", "end")
rasters_end = max((t for t, s, _d, _o in marks if s == "rasters"), default=None)
summary = {
    "exit": code,
    "total_s": round(total, 1),
    "maps_start_s": round(first("maps") or 0.0, 1),
    "maps_end_s": None if maps_end is None else round(maps_end, 1),
    "copies_after_maps_s": None if maps_end is None or rasters_end is None else round(rasters_end - maps_end, 1),
    "peak_host_gb": round(peak_gb(), 2),
    "files_mb": {p.name: round(p.stat().st_size / 2**20, 1) for p in sorted((run / "pixels").glob("*.tif"))},
}
log.write_text(json.dumps({"summary": summary, "marks": marks[-60:]}, indent=1), encoding="utf-8")
print(json.dumps(summary, indent=1))
