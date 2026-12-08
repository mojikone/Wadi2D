"""W116: the animation in fixed tiles timed in a real Chrome (its own throwaway profile): what a pan and a zoom ask
for again, and how fast a view, a pan and a return come (his question of 2026-12-08: a pan dropped every 2 m frame).

    python measure_pans.py [--url http://127.0.0.1:8790/] [--out measure]

Writes pans.json and a screenshot per step into the out folder.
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


def wait(page, test: str, limit: float = 120.0) -> float:
    start = time.perf_counter()
    while time.perf_counter() - start < limit:
        if page.evaluate(test):
            return round(time.perf_counter() - start, 2)
        time.sleep(0.05)
    return float("nan")


def go(page, centre, resolution) -> float:
    mark = page.evaluate("performance.now()")
    if centre is None:
        page.evaluate("map.getView().fit(info.extent, { padding: [20, 20, 80, 20] })")
    else:
        page.evaluate(f"map.getView().setCenter([{centre[0]}, {centre[1]}]); map.getView().setResolution({resolution})")
    return mark


def step(page, out: Path, name: str, centre, resolution, results: list, whole: bool = True) -> dict:
    mark = go(page, centre, resolution)
    started = time.perf_counter()
    wait(page, f"window.__w116.events.some(e => e.kind === 'draw' && e.at >= {mark})", 10)
    on_screen = wait(page, "screen && lastDraw.own === screen.list.length && !lastDraw.waiting", 180)
    row = {"step": name, "own_frame_on_screen_s": on_screen}
    if whole:
        row["whole_view_s"] = wait(page, "screen.list.every(complete)", 600)
    else:
        row["whole_view_s"] = None
    row["elapsed_s"] = round(time.perf_counter() - started, 1)
    row.update(page.evaluate(f"""(() => {{
        const f = window.__w116.fetches.filter(x => x.at >= {mark});
        const s = window.__w116.slabs.filter(x => x.at >= {mark});
        const v = window.__w116.events.filter(e => e.kind === 'view' && e.at >= {mark}).pop();
        return {{ tiles: screen.list.length, tiles_already_loaded: v ? v.ready : null, detail: screen.detail, r: screen.r,
                 engine_requests: f.length, served_from_server_memory: f.filter(x => x.held).length,
                 engine_mb: +(f.reduce((a, x) => a + x.bytes, 0) / 2 ** 20).toFixed(1),
                 preview_requests: s.length, frames_in_browser: fullFrames(),
                 median_tile_ms: f.length ? Math.round(f.map(x => x.ms).sort((a, b) => a - b)[f.length >> 1]) : null }};
    }})()"""))
    page.screenshot(path=str(out / f"pans_{name}.png"))
    results.append(row)
    print(row, flush=True)
    return row


def playback(page, fps: int, seconds: float, results: dict) -> None:
    page.evaluate(f"document.getElementById('fps').value = '{fps}'")
    mark = page.evaluate("performance.now()")
    page.evaluate("play(true)")
    time.sleep(seconds)
    page.evaluate("play(false)")
    row = page.evaluate(f"""(() => {{
        const e = window.__w116.events.filter(x => x.at >= {mark});
        const asked = e.filter(x => x.kind === 'asked'), stalls = e.filter(x => x.kind === 'stall');
        const draws = e.filter(x => x.kind === 'draw');
        return {{ fps: {fps}, steps: asked.length, stalls: stalls.length,
                 draws_all_own: draws.filter(d => d.own === d.tiles).length, draws: draws.length }};
    }})()""")
    results.setdefault("playback", []).append(row)
    print(row, flush=True)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--url", default="http://127.0.0.1:8790/")
    parser.add_argument("--out", default=str(HERE / "measure"))
    args = parser.parse_args()
    out = Path(args.out)
    out.mkdir(exist_ok=True)
    results: dict = {"steps": []}
    with sync_playwright() as p:
        browser = p.chromium.launch(channel="chrome", headless=True)
        page = browser.new_page(viewport=VIEWPORT)
        page.goto(args.url)
        wait(page, "typeof screen !== 'undefined' && screen !== null", 60)
        page.evaluate("setFrame(90)")
        s = results["steps"]
        half = VIEWPORT["width"] / 2 * 2.0  # half the screen at 2 m, in metres
        step(page, out, "whole_run", None, None, s)
        step(page, out, "wadi_2m", WADI, 2.0, s)
        step(page, out, "pan_half_screen_east", (WADI[0] + half, WADI[1]), 2.0, s)
        step(page, out, "pan_back", WADI, 2.0, s)
        step(page, out, "zoom_out_4m", WADI, 4.0, s)
        step(page, out, "zoom_in_2m_again", WADI, 2.0, s)
        step(page, out, "whole_run_again", None, None, s)
        step(page, out, "wadi_2m_after_whole_run", WADI, 2.0, s)
        playback(page, 8, 8.0, results)
        mark = go(page, (WADI[0] - 3000, WADI[1] + 2000), 2.0)  # a new place, played at once
        page.evaluate("setFrame(40)")
        time.sleep(0.3)
        playback(page, 4, 12.0, results)
        page.screenshot(path=str(out / "pans_playback_new_place.png"))
        results["errors"] = page.evaluate("window.__w116.events.filter(e => e.kind === 'error')")
        browser.close()
    (out / "pans.json").write_text(json.dumps(results, indent=1))


if __name__ == "__main__":
    main()
