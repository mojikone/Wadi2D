"""W116: a long play at 2 m (60 s at 4 frames a second) on a fresh view: requests cancelled and drawn against frames
loaded, so a read-ahead that keeps asking for and cancelling the same frames shows.

    python measure_longplay.py [--url http://127.0.0.1:8791/] [--mbit 0] [--label local] [--out measure]
"""

from __future__ import annotations

import argparse
import json
import time
from pathlib import Path

from measure_stream import VIEWPORT, wait
from playwright.sync_api import sync_playwright

HERE = Path(__file__).resolve().parent
PLACE = (456500.0, 2713500.0)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--url", default="http://127.0.0.1:8791/")
    parser.add_argument("--mbit", type=float, default=0.0)
    parser.add_argument("--label", default="local")
    parser.add_argument("--seconds", type=float, default=60.0)
    parser.add_argument("--out", default=str(HERE / "measure"))
    args = parser.parse_args()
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
        page.evaluate("setFrame(40)")
        mark = page.evaluate("performance.now()")
        page.evaluate(f"map.getView().setCenter([{PLACE[0]}, {PLACE[1]}]); map.getView().setResolution(2)")
        page.evaluate("document.getElementById('fps').value = '4'; play(true)")
        samples = []
        for k in range(int(args.seconds / 5)):
            time.sleep(5)
            samples.append(page.evaluate(f"""(() => {{ const T = window.__w116, m = {mark};
              const f = T.fetches.filter(x => x.at >= m), c = T.events.filter(e => e.kind === 'cancelled' && e.at >= m);
              const d = T.events.filter(e => e.kind === 'draw' && e.at >= m && e.at >= performance.now() - 5000);
              return {{ s: {5 * (k + 1)}, frames_loaded: fullFrames(), requests: f.length, drawn: f.filter(x => !x.held).length,
                        cancelled: c.length, mb: +(f.reduce((a, x) => a + x.bytes, 0) / 1e6).toFixed(1),
                        sharp_last_5s: +(d.filter(e => e.own === e.tiles).length / (d.length || 1)).toFixed(2), frame: current }}; }})()"""))
            print(samples[-1], flush=True)
        errors = page.evaluate("window.__w116.events.filter(e => e.kind === 'error').length")
        browser.close()
    out = {"label": args.label, "mbit": args.mbit, "samples": samples, "errors": errors}
    Path(args.out, f"longplay_{args.label}.json").write_text(json.dumps(out, indent=1))


if __name__ == "__main__":
    main()
