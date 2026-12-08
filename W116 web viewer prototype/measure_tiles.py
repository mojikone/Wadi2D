"""W116: the tiled viewer timed in a real Chrome (its own throwaway profile): zooming in and out, the detail drawn when
zoomed in, and the maximum depth tiles taken from the browser on a return.

    python measure_tiles.py [--url http://127.0.0.1:8790/] [--out measure]

Writes tiles.json and a screenshot per step into the out folder.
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


def settle_tiles(page, quiet: float = 0.6, limit: float = 60.0) -> tuple[float, int]:
    """Seconds until no tile has come in for `quiet` s, and how many came in."""
    start = time.perf_counter()
    before = page.evaluate("window.__w116.tiles.length")
    last_count, last_change = before, time.perf_counter()
    while time.perf_counter() - start < limit:
        count = page.evaluate("window.__w116.tiles.length")
        if count != last_count:
            last_count, last_change = count, time.perf_counter()
        elif time.perf_counter() - last_change > quiet:
            break
        time.sleep(0.05)
    return round(last_change - start, 2), last_count - before


def go(page, centre, resolution) -> float:
    if centre is None:
        page.evaluate("map.getView().fit(info.extent, { padding: [20, 20, 80, 20] })")
    else:
        page.evaluate(f"map.getView().setCenter([{centre[0]}, {centre[1]}]); map.getView().setResolution({resolution})")
    return page.evaluate("performance.now()")


def first_draw(page, mark: float) -> dict:
    wait(page, f"window.__w116.events.some(e => e.kind === 'draw' && e.at >= {mark})", 10)
    return page.evaluate(f"window.__w116.events.find(e => e.kind === 'draw' && e.at >= {mark})")


def own_frame(page, mark: float) -> float:
    """Seconds from the move until the block on screen draws its own frame for the slider."""
    found = wait(page, f"window.__w116.events.some(e => e.kind === 'draw' && e.at >= {mark} && e.shown === current)", 120)
    return found


def anim_step(page, out: Path, name: str, centre, resolution, results: list) -> None:
    mark = go(page, centre, resolution)
    first = first_draw(page, mark)
    own = own_frame(page, mark)
    detail = page.evaluate("(() => { const r = block.raw.get(current); return r ? +r.pixel : null })()")
    row = {
        "step": name, "screen_m": page.evaluate("map.getView().getResolution()"),
        "block_level_m": page.evaluate("block.res"), "block_px": page.evaluate("block.size"),
        "first_draw_ms_after_move": round(first["at"] - mark, 1) if first else None,
        "first_draw_had_picture": bool(first and (first["shown"] >= 0 or first["under"] > 0)),
        "own_frame_s": own, "drawn_at_m": detail,
    }
    results.append(row)
    page.screenshot(path=str(out / f"tiles_{name}.png"))
    print(row, flush=True)


def max_step(page, out: Path, name: str, centre, resolution, results: list) -> None:
    go(page, centre, resolution)
    seconds, count = settle_tiles(page)
    row = {"step": name, "screen_m": page.evaluate("map.getView().getResolution()"), "tiles_fetched": count,
           "settled_s": seconds}
    results.append(row)
    page.screenshot(path=str(out / f"tiles_{name}.png"))
    print(row, flush=True)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--url", default="http://127.0.0.1:8790/")
    parser.add_argument("--out", default=str(HERE / "measure"))
    args = parser.parse_args()
    out = Path(args.out)
    out.mkdir(exist_ok=True)
    results: dict = {"animation": [], "max": []}
    with sync_playwright() as p:
        browser = p.chromium.launch(channel="chrome", headless=True)
        page = browser.new_page(viewport=VIEWPORT)
        t0 = time.perf_counter()
        page.goto(args.url)
        wait(page, "typeof block !== 'undefined' && block && block.firstAt > 0", 60)
        results["page_to_first_frame_s"] = round(time.perf_counter() - t0, 2)
        page.evaluate("setFrame(60)")
        a = results["animation"]
        anim_step(page, out, "whole_run", None, None, a)
        anim_step(page, out, "wadi_2m", WADI, 2.0, a)
        anim_step(page, out, "wadi_4m", WADI, 4.0, a)
        anim_step(page, out, "wadi_2m_again", WADI, 2.0, a)
        anim_step(page, out, "wadi_1m_overzoom", WADI, 1.0, a)
        anim_step(page, out, "pan_300m", (WADI[0] + 300, WADI[1]), 2.0, a)
        anim_step(page, out, "whole_run_again", None, None, a)
        anim_step(page, out, "wadi_2m_third", WADI, 2.0, a)
        full = wait(page, "block.fullAt > 0", 300)
        results["wadi_2m_whole_view_s_after_third"] = full
        # the maximum depth tiles
        page.evaluate("document.querySelector('input[value=max]').click()")
        m = results["max"]
        max_step(page, out, "max_whole_run", None, None, m)
        max_step(page, out, "max_wadi_2m", WADI, 2.0, m)
        max_step(page, out, "max_wadi_8m", WADI, 8.0, m)
        max_step(page, out, "max_whole_run_again", None, None, m)
        max_step(page, out, "max_wadi_2m_again", WADI, 2.0, m)
        max_step(page, out, "max_wadi_1m_overzoom", WADI, 1.0, m)
        results["tile_ms"] = page.evaluate("window.__w116.tiles.map(t => Math.round(t.ms))")
        browser.close()
    (out / "tiles.json").write_text(json.dumps(results, indent=1))


if __name__ == "__main__":
    main()
