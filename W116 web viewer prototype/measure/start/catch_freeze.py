"""measure_stream's steps at 2, 8 and 16 m, each page call given 30 s: a call that gets no answer pauses the page's
debugger and prints the JavaScript call stack where the main thread is stuck, then its heap use. Exit 3 on a freeze.

    python catch_freeze.py URL OUTFILE
"""

import asyncio
import json
import sys
import time

sys.path.insert(0, r"D:\Mojtaba\Renardet\Wadi2D\W116 web viewer prototype")
import measure_stream as ms  # noqa: E402
from playwright.async_api import async_playwright  # noqa: E402

T0 = time.perf_counter()
LOG = []


def say(text: str) -> None:
    line = f"{time.perf_counter() - T0:8.2f} {text}"
    LOG.append(line)
    print(line, flush=True)


class Frozen(Exception):
    pass


async def main(url: str, out: str) -> int:
    async with async_playwright() as p:
        browser = await p.chromium.launch(channel="chrome", headless=True)
        page = await browser.new_page(viewport=ms.VIEWPORT)
        page.on("pageerror", lambda e: say(f"pageerror: {e}"))
        page.on("crash", lambda *_: say("page crashed"))
        cdp = await page.context.new_cdp_session(page)
        paused: asyncio.Future = asyncio.get_running_loop().create_future()

        def on_paused(event):
            if not paused.done():
                paused.set_result(event)

        cdp.on("Debugger.paused", on_paused)
        await cdp.send("Debugger.enable")

        async def ev(code: str):
            try:
                return await asyncio.wait_for(page.evaluate(code), 30)
            except asyncio.TimeoutError:
                say(f"FROZEN on: {' '.join(code.split())[:100]}")
                await cdp.send("Debugger.pause")
                event = await asyncio.wait_for(paused, 30)
                for f in event["callFrames"][:40]:
                    loc = f["location"]
                    say(f"  at {f['functionName'] or '(anonymous)'} line {loc['lineNumber'] + 1} col {loc.get('columnNumber', 0) + 1}")
                try:
                    heap = await cdp.send("Runtime.getHeapUsage")
                    say(f"  heap used {heap['usedSize'] / 1e6:.0f} MB of {heap['totalSize'] / 1e6:.0f} MB")
                except Exception as error:  # noqa: BLE001
                    say(f"  heap: {error}")
                raise Frozen from None

        async def wait(test: str, limit: float) -> float:
            start = time.perf_counter()
            while time.perf_counter() - start < limit:
                if await ev(test):
                    return round(time.perf_counter() - start, 2)
                await asyncio.sleep(0.03)
            return float("nan")

        async def go(centre, r):
            mark = await ev("performance.now()")
            await ev(f"map.getView().setCenter([{centre[0]}, {centre[1]}]); map.getView().setResolution({r})")
            return mark

        await page.goto(url)
        await wait("typeof screen !== 'undefined' && screen !== null", 60)
        await ev("window.lastFrame = -1")
        await ev("""(() => { const o = window.__w116.events.push.bind(window.__w116.events);
          window.__w116.events.push = e => { if (e.kind === 'draw') window.lastFrame = e.frame; return o(e); }; })()""")
        code = 0
        try:
            for r in (2.0, 8.0, 16.0):
                x, y = ms.PLACES[r]
                say(f"level {r}")
                await ev("play(false); setFrame(40)")
                mark = await go((x, y), r)
                await ev("document.getElementById('fps').value = '4'; play(true)")
                first = await wait(ms.SHARP, 12.0)
                await asyncio.sleep(max(0.0, 12.0 - (0 if first != first else first)))
                say(f"  play: first sharp {first} s, {json.dumps(await ev(f'{ms.SUMMARY}({mark})'))}")
                await ev("play(false)")
                start = await ev("current")
                for k in range(1, 31):
                    await ev(f"setFrame({start + k})")
                    await asyncio.sleep(0.05)
                say(f"  drag: sharp after {await wait(ms.SHARP, 15.0)} s")
                await ev("setFrame(60); play(true)")
                for k in range(1, 4):
                    await go((x + ms.WEST[r] * k * ms.VIEWPORT['width'] / 2 * r, y), r)
                    moved = time.perf_counter()
                    sharp = await wait(ms.SHARP, 4.0)
                    say(f"  pan {k}: sharp after {sharp} s")
                    await asyncio.sleep(max(0.0, 4.0 - (time.perf_counter() - moved)))
                await ev("play(false)")
            say("no freeze")
        except Frozen:
            code = 3
        await browser.close()
    with open(out, "w", encoding="utf-8") as f:
        f.write("\n".join(LOG) + "\n")
    return code


if __name__ == "__main__":
    sys.exit(asyncio.run(main(sys.argv[1], sys.argv[2])))
