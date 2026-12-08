"""W116: does the animation feel like streaming (his word of 2026-12-08: "as you did in QGIS")? Timed in a real Chrome
(its own throwaway profile) on a server just started, at 2, 8 and 16 m, on this PC and on a link held to a set speed.

For each pixel size, at a place not seen before:
- play: Play pressed at 4 frames a second at once on arrival, 12 s: the share of the time every piece on screen is
  sharp (its own frame), some on a preview, an older frame or blank, and the stalls;
- drag: the slider dragged 30 frames in 1.5 s, then let go: how long until the frame under it is sharp;
- pan: playing, the map moved half a screen three times, 4 s apart: the share sharp, and how long after each move
  until the screen is sharp again.

    python measure_stream.py [--url http://127.0.0.1:8791/] [--mbit 0] [--label local] [--out measure]

``--mbit`` above 0 holds the page's link to that many megabits a second down (40 ms each way). Writes
``stream_<label>.json`` in the out folder.
"""

from __future__ import annotations

import argparse
import json
import time
from pathlib import Path

from playwright.sync_api import sync_playwright

HERE = Path(__file__).resolve().parent
VIEWPORT = {"width": 1366, "height": 768}
PLACES = {2.0: (457850.0, 2711400.0), 8.0: (452000.0, 2711400.0), 16.0: (452000.0, 2716000.0)}
WEST = {2.0: 1, 8.0: -1, 16.0: -1}
"""The way each pan goes: east at 2 m, west at 8 and 16 m (east runs off the grid)."""
"""Places with water at frame 40 to 100, each seen at one pixel size only, so no step finds another's frames."""

SUMMARY = """(from => {
  const d = window.__w116.events.filter(e => e.kind === 'draw' && e.at >= from && e.detail);
  const end = performance.now(), held = d.map((e, k) => (k + 1 < d.length ? d[k + 1].at : end) - e.at);
  const n = held.reduce((a, x) => a + x, 0) || 1, part = test => d.reduce((a, e, k) => a + (test(e) ? held[k] : 0), 0);
  const sharp = part(e => e.own + (e.near || 0) === e.tiles), own = part(e => e.own === e.tiles);
  const preview = part(e => e.previewed > 0), older = part(e => e.older > 0), blank = part(e => e.waiting > 0);
  const st = window.__w116.events.filter(e => (e.kind === 'stall' || e.kind === 'resume') && e.at >= from);
  let stalled = 0, open = null, stalls = 0;
  for (const e of st) { if (e.kind === 'stall') { open = e.at; stalls++; } else if (open !== null) { stalled += e.at - open; open = null; } }
  if (open !== null) stalled += performance.now() - open;
  const f = window.__w116.fetches.filter(x => x.at >= from);
  return { pictures: d.length, sharp_share: +(sharp / n).toFixed(3), own_share: +(own / n).toFixed(3),
           preview_share: +(preview / n).toFixed(3), older_share: +(older / n).toFixed(3), blank_share: +(blank / n).toFixed(3),
           stalls, stalled_s: +(stalled / 1000).toFixed(2),
           requests: f.length, mb: +(f.reduce((a, x) => a + x.bytes, 0) / 1e6).toFixed(1) };
})"""
SHARP = "screen && screen.detail && lastDraw.own + (lastDraw.near || 0) === screen.list.length && lastFrame === current"


def wait(page, test: str, limit: float) -> float:
    start = time.perf_counter()
    while time.perf_counter() - start < limit:
        if page.evaluate(test):
            return round(time.perf_counter() - start, 2)
        time.sleep(0.03)
    return float("nan")


def go(page, centre, r) -> float:
    mark = page.evaluate("performance.now()")
    page.evaluate(f"map.getView().setCenter([{centre[0]}, {centre[1]}]); map.getView().setResolution({r})")
    return mark


def level(page, r: float) -> dict:
    x, y = PLACES[r]
    out: dict = {}
    page.evaluate("play(false); setFrame(40)")
    mark = go(page, (x, y), r)
    page.evaluate("document.getElementById('fps').value = '4'; play(true)")
    first = wait(page, SHARP, 12.0)
    time.sleep(max(0.0, 12.0 - (0 if first != first else first)))
    out["play"] = {"first_sharp_s": first, **page.evaluate(f"{SUMMARY}({mark})")}
    page.evaluate("play(false)")
    # drag: 30 frames in 1.5 s, then let go
    start = page.evaluate("current")
    mark = page.evaluate("performance.now()")
    for k in range(1, 31):
        page.evaluate(f"setFrame({start + k})")
        time.sleep(0.05)
    out["drag"] = {"sharp_after_letting_go_s": wait(page, SHARP, 15.0), **page.evaluate(f"{SUMMARY}({mark})")}
    # pan while playing: half a screen east three times, 4 s apart
    page.evaluate("setFrame(60); play(true)")
    mark = page.evaluate("performance.now()")
    after = []
    for k in range(1, 4):
        go(page, (x + WEST[r] * k * VIEWPORT["width"] / 2 * r, y), r)
        moved = time.perf_counter()
        sharp = wait(page, SHARP, 4.0)
        after.append(sharp)
        time.sleep(max(0.0, 4.0 - (time.perf_counter() - moved)))
    page.evaluate("play(false)")
    out["pan"] = {"sharp_after_each_move_s": after, **page.evaluate(f"{SUMMARY}({mark})")}
    out["errors"] = page.evaluate("window.__w116.events.filter(e => e.kind === 'error').length")
    return out


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--url", default="http://127.0.0.1:8791/")
    parser.add_argument("--mbit", type=float, default=0.0)
    parser.add_argument("--label", default="local")
    parser.add_argument("--out", default=str(HERE / "measure"))
    args = parser.parse_args()
    results: dict = {"label": args.label, "mbit": args.mbit, "levels": {}}
    with sync_playwright() as p:
        browser = p.chromium.launch(channel="chrome", headless=True)
        page = browser.new_page(viewport=VIEWPORT)
        if args.mbit > 0:
            cdp = page.context.new_cdp_session(page)
            cdp.send("Network.enable")
            cdp.send("Network.emulateNetworkConditions", {"offline": False, "latency": 40,
                     "downloadThroughput": args.mbit * 1e6 / 8, "uploadThroughput": 10e6 / 8})  # fmt: skip
        page.goto(args.url)
        wait(page, "typeof screen !== 'undefined' && screen !== null", 60)
        page.evaluate("window.lastFrame = -1")
        page.evaluate("""(() => { const o = window.__w116.events.push.bind(window.__w116.events);
          window.__w116.events.push = e => { if (e.kind === 'draw') window.lastFrame = e.frame; return o(e); }; })()""")
        for r in (2.0, 8.0, 16.0):
            results["levels"][f"{r:g}m"] = level(page, r)
            print(f"{r:g} m", json.dumps(results["levels"][f"{r:g}m"]), flush=True)
        browser.close()
    Path(args.out, f"stream_{args.label}.json").write_text(json.dumps(results, indent=1))


if __name__ == "__main__":
    main()
