"""Stop in the copies stage at scale (W112 item 4): the pixel maps of the Block 2 copy made again from the command
line, the stop file touched once the rasters are being sealed (the long stretch that used to be deaf), the time to
the engine's exit, and what is left beside the maps.

usage: python stop_at_scale.py <run copy> <log json>"""

import json
import os
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
run, log = Path(sys.argv[1]), Path(sys.argv[2])
pixels = run / "pixels"
before = {p.name: p.stat().st_mtime for p in pixels.glob("*.tif")}
events = run / "products.jsonl"
events.unlink(missing_ok=True)
env = {**os.environ, "PYTHONPATH": str(ROOT), "NUMBA_NUM_THREADS": "8"}
t0 = time.monotonic()
engine = subprocess.Popen([sys.executable, "-m", "wadi2d.engine.cli", "products", str(run)], env=env, cwd=str(ROOT))
pressed = None
stage_at_press = None
while engine.poll() is None:
    time.sleep(0.5)
    if pressed is None and events.is_file():
        lines = events.read_text(encoding="utf-8").splitlines()
        sealing = [json.loads(s) for s in lines if '"rasters"' in s]
        if sealing and sealing[-1].get("of", 0) > 1 and sealing[-1].get("done", 0) > 0:
            (run / "stop").touch()
            pressed = time.monotonic()
            stage_at_press = sealing[-1]
code = engine.wait()
gone = time.monotonic()
after = {p.name: p.stat().st_mtime for p in pixels.glob("*.tif")}
left = sorted(p.name for p in pixels.iterdir())
text = events.read_text(encoding="utf-8") if events.is_file() else ""
result = {
    "exit_code": code,
    "total_s": round(gone - t0, 1),
    "stage_when_pressed": stage_at_press,
    "exit_after_stop_s": None if pressed is None else round(gone - pressed, 2),
    "said_stopped": "Pixel maps stopped on request" in text,
    "left_in_pixels": left,
    "rasters_untouched": before == after,
    "stop_file_left": (run / "stop").exists(),
}
log.write_text(json.dumps(result, indent=1), encoding="utf-8")
print(json.dumps(result, indent=1))
