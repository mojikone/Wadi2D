"""W116: what stands in at 8 and 16 m before a piece's own frame comes. The page's piece requests are held (never
answered) so only the preview can draw; each view is then screenshotted and the draw counted.

    python measure_standin.py [--url http://127.0.0.1:8790/] [--out measure]

Writes standin.json and screenshots standin_*.png into the out folder.
"""

from __future__ import annotations

import argparse
import json
import time
from pathlib import Path

from measure_pans import VIEWPORT, WADI, go, wait
from playwright.sync_api import sync_playwright

HERE = Path(__file__).resolve().parent
ON_GRID = (452000.0, 2711400.0)  # the wadi view moved west until the screen lies on the grid at 16 m


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--url", default="http://127.0.0.1:8790/")
    parser.add_argument("--out", default=str(HERE / "measure"))
    args = parser.parse_args()
    out = Path(args.out)
    results: list = []
    with sync_playwright() as p:
        browser = p.chromium.launch(channel="chrome", headless=True)
        page = browser.new_page(viewport=VIEWPORT)
        page.route("**/api/parts*", lambda route: None)  # held: never answered, so no own frame comes
        page.goto(args.url)
        wait(page, "typeof screen !== 'undefined' && screen !== null", 60)
        page.evaluate("setFrame(90)")
        for name, centre, r in (("wadi_16m", WADI, 16.0), ("on_grid_16m", ON_GRID, 16.0),
                                ("wadi_8m", WADI, 8.0), ("on_grid_8m", ON_GRID, 8.0)):  # fmt: skip
            go(page, centre, r)
            settled = wait(page, "screen && lastDraw.waiting === 0 && lastDraw.previewed === screen.list.length", 20)
            time.sleep(0.5)
            row = {
                "view": name,
                "r": r,
                "pieces": page.evaluate("screen.list.length"),
                "draw": page.evaluate("lastDraw"),
                "all_on_preview_s": settled,
                "detail": page.evaluate("screen.detail"),
            }
            page.screenshot(path=str(out / f"standin_{name}.png"))
            results.append(row)
            print(row, flush=True)
        browser.close()
    (out / "standin.json").write_text(json.dumps(results, indent=1))


if __name__ == "__main__":
    main()
