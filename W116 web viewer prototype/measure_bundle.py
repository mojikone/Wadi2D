"""W116: the whole run kept in the browser (his go of 2026-12-08, after the early-warning site's way). Timed in a real
Chrome with a throwaway profile kept between two visits:

- first visit: how long the whole-run file takes in the background; then play at 8 frames a second for 8 s at 32, 64
  and 128 m and at 16 m (stand-ins of 80 m): how many preview requests still go to the server, the stalls;
- second visit (same profile): the file read back from the browser's storage, nothing asked for it;
- held to ``--mbit`` (10 by default): the first sharp frame at 2 m on arrival with the file on and off (``?bundle=0``),
  so the background download is seen not to stand in front of the screen.

    python measure_bundle.py [--url http://127.0.0.1:8791/] [--out measure/bundle]
"""

from __future__ import annotations

import argparse
import json
import tempfile
import time
from pathlib import Path

from playwright.sync_api import sync_playwright

HERE = Path(__file__).resolve().parent
VIEWPORT = {"width": 1366, "height": 768}
CENTRE = (452000.0, 2716000.0)
PLACE_2M = (457850.0, 2711400.0)
SHARP = "screen && screen.detail && lastDraw.own === screen.list.length && lastFrame === current"
TRACK = """(() => { window.lastFrame = -1; const o = window.__w116.events.push.bind(window.__w116.events);
  window.__w116.events.push = e => { if (e.kind === 'draw') window.lastFrame = e.frame; return o(e); }; })()"""


def wait(page, test: str, limit: float) -> float:
    start = time.perf_counter()
    while time.perf_counter() - start < limit:
        if page.evaluate(test):
            return round(time.perf_counter() - start, 2)
        time.sleep(0.05)
    return float("nan")


def event(page, kind: str):
    return page.evaluate(f"(window.__w116.events.filter(e => e.kind === '{kind}').slice(-1)[0] || null)")


def play_at(page, requests: list, centre, r: float, seconds: float = 8.0) -> dict:
    page.evaluate(
        f"play(false); setFrame(0); map.getView().setCenter([{centre[0]}, {centre[1]}]); map.getView().setResolution({r})"
    )
    time.sleep(1.0)
    mark, asked = page.evaluate("performance.now()"), len(requests)
    page.evaluate("document.getElementById('fps').value = '8'; play(true)")
    time.sleep(seconds)
    page.evaluate("play(false)")
    out = page.evaluate(f"""(() => {{ const T = window.__w116, from = {mark};
      const s = T.slabs.filter(x => x.at >= from), st = T.events.filter(e => e.kind === 'stall' && e.at >= from);
      const d = T.events.filter(e => e.kind === 'draw' && e.at >= from);
      return {{ frames_shown: new Set(d.map(e => e.frame)).size, slabs_unpacked_here: s.filter(x => x.local).length,
               slabs_from_server: s.filter(x => !x.local).length, stalls: st.length }}; }})()""")
    out["preview_requests"] = sum(1 for u in requests[asked:] if "/api/ptile" in u)
    return out


def visit(context, url: str, requests: list, plays: bool) -> dict:
    page = context.new_page()
    page.set_viewport_size(VIEWPORT)
    page.on("request", lambda r: requests.append(r.url))
    start = len(requests)
    page.goto(url)
    wait(page, "typeof screen !== 'undefined' && screen !== null", 60)
    page.evaluate(TRACK)
    done = wait(
        page, "window.__w116.events.some(e => e.kind === 'bundle-done' || e.kind === 'bundle-off')", 240
    )
    out = {"whole_run_in_s": done, "index": event(page, "bundle-index"), "done": event(page, "bundle-done"),
           "off": event(page, "bundle-off"),
           "file_requests": sum(1 for u in requests[start:] if "/bundle/" in u)}  # fmt: skip
    slabs = page.evaluate(
        "window.__w116.events.filter(e => e.kind === 'bundle-slab').map(e => [e.s, e.bytes, Math.round(e.ms)])"
    )
    out["files"] = slabs
    if plays:
        for r in (32.0, 64.0, 128.0):
            out[f"play_{r:g}m"] = play_at(page, requests, CENTRE, r)
        out["play_16m"] = play_at(page, requests, (452000.0, 2716000.0), 16.0)
    page.close()
    return out


def first_sharp(p, url: str, mbit: float) -> dict:
    browser = p.chromium.launch(channel="chrome", headless=True)
    page = browser.new_page(viewport=VIEWPORT)
    cdp = page.context.new_cdp_session(page)
    cdp.send("Network.enable")
    cdp.send("Network.emulateNetworkConditions", {"offline": False, "latency": 40,
             "downloadThroughput": mbit * 1e6 / 8, "uploadThroughput": 10e6 / 8})  # fmt: skip
    page.goto(url)
    wait(page, "typeof screen !== 'undefined' && screen !== null && lastDraw.own > 0", 60)
    page.evaluate(TRACK)
    time.sleep(3.0)  # the whole-run file under way (when on)
    page.evaluate(
        f"setFrame(40); map.getView().setCenter([{PLACE_2M[0]}, {PLACE_2M[1]}]); map.getView().setResolution(2)"
    )
    sharp = wait(page, SHARP, 60)
    state = page.evaluate(
        "bundle ? {state: bundle.state, done: bundle.done, total: bundle.total, paused: bundle.paused} : null"
    )
    browser.close()
    return {"first_sharp_2m_s": sharp, "whole_run": state}


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--url", default="http://127.0.0.1:8791/")
    parser.add_argument("--mbit", type=float, default=10.0)
    parser.add_argument("--out", default=str(HERE / "measure" / "bundle"))
    args = parser.parse_args()
    results: dict = {}
    with sync_playwright() as p, tempfile.TemporaryDirectory() as profile:
        context = p.chromium.launch_persistent_context(
            profile, channel="chrome", headless=True, viewport=VIEWPORT
        )
        requests: list = []
        results["first_visit"] = visit(context, args.url, requests, plays=True)
        print("first visit", json.dumps(results["first_visit"]), flush=True)
        results["second_visit"] = visit(context, args.url, requests, plays=False)
        print("second visit", json.dumps(results["second_visit"]), flush=True)
        context.close()
        for label, url in (("off", args.url + "?bundle=0"), ("on", args.url)):
            results[f"{args.mbit:g}mbit_{label}"] = first_sharp(p, url, args.mbit)
            print(label, json.dumps(results[f"{args.mbit:g}mbit_{label}"]), flush=True)
    Path(args.out).mkdir(parents=True, exist_ok=True)
    Path(args.out, "bundle.json").write_text(json.dumps(results, indent=1))


if __name__ == "__main__":
    main()
