"""W116: a fresh 2 m view filled while paused (and with any second argument a half-screen pan after it): how busy the
three drawing workers are. python measure_fill.py <url> [pan]. Run on the build before streaming (6504b45) and this one."""
import json, sys, time
from playwright.sync_api import sync_playwright
url = sys.argv[1]
WADI = (457850.0, 2711400.0)
with sync_playwright() as p:
    b = p.chromium.launch(channel="chrome", headless=True)
    pg = b.new_page(viewport={"width": 1366, "height": 768})
    pg.goto(url)
    t0 = time.perf_counter()
    while not pg.evaluate("typeof screen !== 'undefined' && screen !== null"):
        time.sleep(0.1)
    pg.evaluate("setFrame(90)")
    mark = pg.evaluate("performance.now()")
    pg.evaluate(f"map.getView().setCenter([{WADI[0]}, {WADI[1]}]); map.getView().setResolution(2)")
    time.sleep(1.0)
    t1 = time.perf_counter()
    while not pg.evaluate("screen.list.every(complete)") and time.perf_counter() - t1 < 300:
        time.sleep(0.1)
    if len(sys.argv) > 2:  # then a pan of half a screen east, timed alone
        mark = pg.evaluate("performance.now()")
        pg.evaluate(f"map.getView().setCenter([{WADI[0] + 1366.0}, {WADI[1]}])")
        time.sleep(1.0)
        t1 = time.perf_counter()
        while not pg.evaluate("screen.list.every(complete)") and time.perf_counter() - t1 < 300:
            time.sleep(0.1)
        print("pan whole view s", round(time.perf_counter() - t1 + 1.0, 1))
    f = pg.evaluate(f"window.__w116.fetches.filter(x => x.at >= {mark} && !x.held)")
    b.close()
span = (max(x["at"] for x in f) - min(x["at"] - x["ms"] for x in f)) / 1000
draws = sorted(x["draw"] for x in f)
tot = sorted(x["server"] for x in f)
waits = sorted(x.get("wait", 0) for x in f)
packs = sorted(x.get("pack", 0) for x in f)
rt = sorted(x["ms"] for x in f)
med = lambda a: a[len(a) // 2]
print(json.dumps({"requests": len(f), "span_s": round(span, 1), "sum_draw_s": round(sum(draws) / 1000, 1),
                  "workers_busy": round(sum(draws) / 1000 / 3 / span, 2), "draw_med": med(draws), "draw_p90": draws[int(len(draws) * .9)],
                  "server_total_med": med(tot), "wait_med": med(waits), "pack_med": med(packs), "round_trip_med": round(med(rt)),
                  "first5_draw": [x["draw"] for x in f[:5]]}))
