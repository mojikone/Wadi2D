import sys, time, importlib.util
from pathlib import Path
spec = importlib.util.spec_from_file_location("b", r"D:/Mojtaba/Renardet/Wadi2D/W115 time slider aligned cells and zoom-out/slider_bench.py"); b = importlib.util.module_from_spec(spec); spec.loader.exec_module(b)
from wadi2d.render.run_source import open_run
from wadi2d.render.renderer import FrameRenderer
from wadi2d.render.view import View
run = Path(r"D:/Mojtaba/Renardet/2224 WS11/Wadi 2D test/W2D test 1/Output1/Hybrid2D")
peak = b.Peak()
t0 = time.perf_counter()
src = open_run(run); r = FrameRenderer(src, sys.argv[1])
v = View.of((456850, 2710400, 458850, 2712400), 946, 946)
while True:
    d = r.draw(src.times[60], v, "depth", 0.4)
    if d.detail == "pixel" and d.pending == 0: break
    time.sleep(0.2)
first = time.perf_counter() - t0
while len(r.buffer.final) < len(src.names): time.sleep(0.5)
full = time.perf_counter() - t0
print(f"{sys.argv[1]}: first 2 m view {first:.1f} s, view buffered {full:.0f} s, memory now {b.rss_gb()} GB, peak {peak.end()} GB, buffer budget {r.buffer_bytes/1e9:.2f} GB, held {r.buffer.held/1e6:.0f} MB")
r.close()
