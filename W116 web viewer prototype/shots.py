"""W116: still pictures of the viewer for the record: the depth at the height of the flood and the 2 m maximum depth,
at 1:39,000 and 1:3,667 on a wadi."""
import time
from pathlib import Path
from playwright.sync_api import sync_playwright
HERE = Path(__file__).resolve().parent
OUT = HERE / "measure"
WADI = (457850.0, 2711400.0)
def res(scale): return scale * 0.0254 / 96
with sync_playwright() as p:
    b = p.chromium.launch(channel="chrome", headless=True)
    page = b.new_context(viewport={"width": 1366, "height": 768}).new_page()
    page.goto("http://127.0.0.1:8790/")
    page.wait_for_function("typeof view !== 'undefined' && view.coloured && view.coloured.size > 0", timeout=120000)
    for name, scale in (("1_39000", 39000.0), ("1_3667", 3667.0)):
        page.evaluate(f"map.getView().setCenter([{WADI[0]}, {WADI[1]}]); map.getView().setResolution({res(scale)}); setFrame(52)")
        page.wait_for_function("view.coloured.has(current) && (view.raw.get(current) || {}).detail === 'pixel'", timeout=180000)
        time.sleep(0.5)
        page.screenshot(path=str(OUT / f"depth_13h_{name}.png"))
        page.check("input[value=max]")
        page.wait_for_function("view.max && view.max.bitmap", timeout=60000)
        time.sleep(0.5)
        page.screenshot(path=str(OUT / f"max_depth_2m_{name}.png"))
        page.check("input[value=anim]")
    b.close()
print("done")
