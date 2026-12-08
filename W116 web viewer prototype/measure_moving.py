"""W116: moving the map while the 2 m frames are still loading (his complaint of 2026-12-08), and what stands in
before a piece's own frame comes, timed in a real Chrome (its own throwaway profile) on a server just started.

    python measure_moving.py [--url http://127.0.0.1:8790/] [--out measure]

Writes moving.json and screenshots moving_*.png into the out folder.
"""

from __future__ import annotations

import argparse
import json
import threading
import time
from pathlib import Path

from measure_pans import VIEWPORT, WADI, go, wait
from playwright.sync_api import sync_playwright

HERE = Path(__file__).resolve().parent
KEPT = "(keys => keys.reduce((a, k) => a + (tiles.get(k) ? tiles.get(k).raw.size : 0), 0))"


def stand_in_then_own(page, out: Path, name: str, centre, resolution: float, results: dict) -> None:
    """The picture while only stand-ins are on screen, then with every piece's own frame."""
    go(page, centre, resolution)
    found = wait(page, "screen && lastDraw.previewed === screen.list.length && lastDraw.own === 0", 30)
    page.screenshot(path=str(out / f"moving_{name}_stand_in.png"))
    own = wait(page, "screen && lastDraw.own === screen.list.length", 120)
    page.screenshot(path=str(out / f"moving_{name}_own.png"))
    results[name] = {"stand_in_on_screen_s": found, "own_frame_s": own}
    print(name, results[name], flush=True)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--url", default="http://127.0.0.1:8790/")
    parser.add_argument("--out", default=str(HERE / "measure"))
    args = parser.parse_args()
    out = Path(args.out)
    results: dict = {}
    with sync_playwright() as p:
        browser = p.chromium.launch(channel="chrome", headless=True)
        page = browser.new_page(viewport=VIEWPORT)
        page.goto(args.url)
        wait(page, "typeof screen !== 'undefined' && screen !== null", 60)
        page.evaluate("setFrame(90)")
        stand_in_then_own(page, out, "16m", WADI, 16.0, results)
        stand_in_then_own(page, out, "2m", WADI, 2.0, results)
        # a new place at 2 m, moved while loading: half a screen east after 3 s, 4 m after 2 s more, back to 2 m
        place = (WADI[0] - 2732.0, WADI[1] + 1536.0)
        mark = go(page, place, 2.0)
        time.sleep(3.0)
        first_keys = page.evaluate("screen.list.map(t => t.key)")
        samples: list = []
        stop = threading.Event()
        steps = []

        def record(label: str) -> None:
            steps.append({"at": label, "kept_frames": page.evaluate(f"{KEPT}({json.dumps(first_keys)})"),
                          "draw": page.evaluate("lastDraw"), "pieces": page.evaluate("screen.list.length"),
                          "already_in": page.evaluate("screen.list.filter(t => t.raw.size > 0).length")})  # fmt: skip

        record("3 s into the new place")
        go(page, (place[0] + 1366.0, place[1]), 2.0)
        for _ in range(10):
            time.sleep(0.2)
            samples.append(page.evaluate(f"{KEPT}({json.dumps(first_keys)})"))
        record("2 s after a pan of half a screen")
        go(page, (place[0] + 1366.0, place[1]), 4.0)
        for _ in range(10):
            time.sleep(0.2)
            samples.append(page.evaluate(f"{KEPT}({json.dumps(first_keys)})"))
        record("2 s after a zoom out to 4 m")
        go(page, (place[0] + 1366.0, place[1]), 2.0)
        time.sleep(0.5)
        record("0.5 s after zooming back to 2 m")
        stop.set()
        done = wait(page, "screen.list.every(complete)", 600)
        record("whole view in")
        page.screenshot(path=str(out / "moving_final.png"))
        drawn = page.evaluate(f"window.__w116.fetches.filter(f => f.at >= {mark} && !f.held)"
                              ".map(f => [f.draw, f.wait || 0, f.pack || 0, f.ms])")
        draws = [d[0] for d in drawn]
        waits = sorted(d[1] for d in drawn)
        packs = sorted(d[2] for d in drawn)
        round_trips = sorted(d[3] for d in drawn)
        results["moving"] = {
            "steps": steps,
            "kept_frames_never_dropped": all(b >= a for a, b in zip(samples, samples[1:], strict=False)),
            "final_view_complete_s_after_zoom_back": done,
            "engine_draws": len(draws),
            "draw_ms_median": sorted(draws)[len(draws) // 2] if draws else None,
            "draws_over_800_ms": sum(1 for d in draws if d > 800),
            "draw_ms_largest": sorted(draws)[-5:],
            "queue_wait_ms_median": waits[len(waits) // 2] if waits else None,
            "queue_wait_ms_largest": waits[-5:],
            "pack_ms_median": packs[len(packs) // 2] if packs else None,
            "round_trip_ms_median": round(round_trips[len(round_trips) // 2]) if round_trips else None,
            "round_trip_ms_largest": [round(x) for x in round_trips[-5:]],
            "errors": page.evaluate("window.__w116.events.filter(e => e.kind === 'error')"),
        }
        print(json.dumps(results["moving"], indent=1), flush=True)
        browser.close()
    (out / "moving.json").write_text(json.dumps(results, indent=1))


if __name__ == "__main__":
    main()
