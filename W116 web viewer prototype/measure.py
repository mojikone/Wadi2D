"""W116: the web viewer timed in a real Chrome (its own throwaway profile, not his), with a video of the session.

    python measure.py [--url http://127.0.0.1:8790/] [--out folder]

For each view (the whole run, 1:39,000 and 1:3,667 on a wadi): the first frame, the whole view in the browser, a fast
drag (three frames every 60 ms, as a hand drags the slider), playback at 8 frames a second; then the maximum depth
raster at the same views. Every step's drawing is timed by the page itself. Writes measure.json and the video.
"""

from __future__ import annotations

import argparse
import json
import time
from pathlib import Path

from playwright.sync_api import sync_playwright

HERE = Path(__file__).resolve().parent
WADI = (457850.0, 2711400.0)
VIEWPORT = {"width": 1366, "height": 768}
METRES_PER_INCH = 0.0254


def resolution_for(scale: float, dpi: float = 96.0) -> float:
    return scale * METRES_PER_INCH / dpi


def wait(page, test: str, limit: float = 300.0) -> float:
    start = time.perf_counter()
    while time.perf_counter() - start < limit:
        if page.evaluate(test):
            return time.perf_counter() - start
        time.sleep(0.1)
    return float("nan")


def draws_since(page, mark: float) -> list:
    return page.evaluate(f"window.__w116.events.filter(e => e.kind === 'draw' && e.at >= {mark})")


def one_view(page, name: str, centre, scale) -> dict:
    out: dict = {"view": name}
    if scale is None:
        page.evaluate("map.getView().fit(info.extent, { padding: [20, 20, 80, 20] })")
    else:
        page.evaluate(f"map.getView().setCenter([{centre[0]}, {centre[1]}]); map.getView().setResolution({resolution_for(scale)})")
    page.evaluate("setFrame(60)")
    time.sleep(0.3)
    started = page.evaluate("view.started")
    out["first_frame_s"] = round(wait(page, "view.firstAt > 0 && view.coloured.size > 0"), 2)
    out["whole_view_in_browser_s"] = round(wait(page, "view.fullAt > 0", 600.0), 1)
    out["detail"] = page.evaluate("(() => { const r = view.raw.get(current); return r ? `${r.detail} ${r.pixel} m` : '' })()")
    out["mb_in_browser"] = round(page.evaluate("[...view.raw.values()].reduce((a, r) => a + r.blob.size, 0)") / 2**20, 1)
    out["view_started_ms"] = started
    # a fast drag: forward over 120 frames, three at a time every 60 ms, then back
    mark = page.evaluate("performance.now()")
    for i in list(range(60, 180, 3)) + list(range(180, 0, -3)):
        page.evaluate(f"setFrame({i})")
        time.sleep(0.06)
    time.sleep(0.5)
    drag = draws_since(page, mark)
    out["drag_draw_ms_max"] = round(max((d["ms"] for d in drag), default=float("nan")), 1)
    out["drag_draw_ms_mean"] = round(sum(d["ms"] for d in drag) / max(len(drag), 1), 1)
    out["drag_steps_on_their_own_frame"] = f"{sum(1 for d in drag if d['shown'] == d['frame'])} of {len(drag)}"
    # playback at 8 frames a second for 6 s
    page.evaluate("document.getElementById('fps').value = '8'")
    mark = page.evaluate("performance.now()")
    page.click("#play")
    time.sleep(6.0)
    page.click("#play")
    play = draws_since(page, mark)
    out["play_draw_ms_max"] = round(max((d["ms"] for d in play), default=float("nan")), 1)
    out["play_steps_on_their_own_frame"] = f"{sum(1 for d in play if d['shown'] == d['frame'])} of {len(play)}"
    out["fetch_kb_mean"] = round(page.evaluate("window.__w116.fetches.slice(-150).reduce((a, f) => a + f.bytes, 0) / Math.max(1, Math.min(150, window.__w116.fetches.length))") / 1024, 0)
    return out


def max_layer(page, name: str, centre, scale) -> dict:
    page.check("input[value=max]")
    if scale is None:
        page.evaluate("map.getView().fit(info.extent, { padding: [20, 20, 80, 20] })")
    else:
        page.evaluate(f"map.getView().setCenter([{centre[0]}, {centre[1]}]); map.getView().setResolution({resolution_for(scale)})")
    time.sleep(0.2)
    page.evaluate("view.max = null; view.maxKey = ''; maxSource.changed()")
    took = wait(page, "view.max && view.max.bitmap", 60.0)
    found = page.evaluate("view.max ? { ms: view.max.ms, server: view.max.server, pixel: view.max.pixel } : null") or {}
    time.sleep(1.0)
    page.check("input[value=anim]")
    return {"view": name, "loaded_s": round(took, 2), "browser_ms": round(found.get("ms", float("nan"))),
            "server_ms": round(found.get("server", float("nan"))), "raster_pixel_m": found.get("pixel")}


def record_gif(page, path: Path) -> str:
    """The 1:3,667 view on the wadi: a drag across the run, then playback at 8 frames a second, as screenshots
    every ~0.15 s into a GIF (Playwright's video needs a download; this needs nothing)."""
    from io import BytesIO

    from PIL import Image

    page.evaluate(f"map.getView().setCenter([{WADI[0]}, {WADI[1]}]); map.getView().setResolution({resolution_for(3_667.0)})")
    page.evaluate("setFrame(40)")
    wait(page, "view.fullAt > 0", 300.0)
    shots = []

    def shot() -> None:
        image = Image.open(BytesIO(page.screenshot(type="png"))).convert("RGB")
        shots.append(image.resize((image.width * 2 // 3, image.height * 2 // 3)))

    for i in list(range(40, 150, 4)):
        page.evaluate(f"setFrame({i})")
        shot()
    page.evaluate("document.getElementById('fps').value = '8'")
    page.click("#play")
    for _ in range(24):
        shot()
    page.click("#play")
    shots[0].save(path, save_all=True, append_images=shots[1:], duration=150, loop=0, optimize=True)
    return str(path)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--url", default="http://127.0.0.1:8790/")
    parser.add_argument("--out", default=str(HERE / "measure"))
    args = parser.parse_args()
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    views = [("whole run", None, None), ("1:39,000", WADI, 39_000.0), ("1:3,667 on a wadi", WADI, 3_667.0)]
    report = {"viewport": VIEWPORT}
    with sync_playwright() as p:
        browser = p.chromium.launch(channel="chrome", headless=True)
        context = browser.new_context(viewport=VIEWPORT)
        page = context.new_page()
        opened = time.perf_counter()
        page.goto(args.url)
        report["page_to_first_frame_s"] = round(wait(page, "typeof view !== 'undefined' && view.coloured && view.coloured.size > 0") + 0, 2)
        report["page_open_s"] = round(time.perf_counter() - opened, 2)
        report["animation"] = [one_view(page, *v) for v in views]
        report["max_depth"] = [max_layer(page, *v) for v in views]
        page.screenshot(path=str(out / "last.png"))
        report["gif"] = record_gif(page, out / "drag_and_play_1_3667.gif")
        context.close()
        browser.close()
    (out / "measure.json").write_text(json.dumps(report, indent=1), encoding="utf-8")
    print(json.dumps(report, indent=1))


if __name__ == "__main__":
    main()
