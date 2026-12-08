"""Run measure_stream's steps with every page call, console line and page error printed with a time stamp, to find a hang."""

import sys
import time

sys.path.insert(0, r"D:\Mojtaba\Renardet\Wadi2D\W116 web viewer prototype")
import measure_stream as ms  # noqa: E402
from playwright.sync_api import sync_playwright  # noqa: E402

T0 = time.perf_counter()


def say(text: str) -> None:
    print(f"{time.perf_counter() - T0:8.2f} {text}", flush=True)


class Traced:
    def __init__(self, page):
        self._page = page
        self.play_marks = []

    def evaluate(self, code, *a):
        poll = str(code).startswith("screen &&")
        start = time.perf_counter()
        if not poll:
            say("eval> " + " ".join(str(code).split())[:90])
        if "play(true)" in str(code) and "fps" in str(code):  # Play pressed: when, to time the start
            self.play_marks.append(self._page.evaluate("performance.now()"))
        out = self._page.evaluate(code, *a)
        if not poll or time.perf_counter() - start > 1.0:
            say(f"eval< ok in {time.perf_counter() - start:.2f} s" + (" (poll)" if poll else ""))
        return out

    def __getattr__(self, name):
        return getattr(self._page, name)


def main() -> None:
    url = sys.argv[1]
    with sync_playwright() as p:
        browser = p.chromium.launch(channel="chrome", headless=True)
        page = browser.new_page(viewport=ms.VIEWPORT)
        page.on("console", lambda m: say(f"console {m.type}: {m.text[:200]}"))
        page.on("pageerror", lambda e: say(f"pageerror: {e}"))
        page.on("crash", lambda *_: say("page crashed"))
        page.goto(url)
        tp = Traced(page)
        say(f"screen up after {ms.wait(page, 'typeof screen !== \"undefined\" && screen !== null', 60)} s")
        page.evaluate("window.lastFrame = -1")
        page.evaluate("""(() => { const o = window.__w116.events.push.bind(window.__w116.events);
          window.__w116.events.push = e => { if (e.kind === 'draw') window.lastFrame = e.frame; return o(e); }; })()""")
        for r in (2.0, 8.0, 16.0):
            say(f"level {r}")
            out = ms.level(tp, r)
            mark = tp.play_marks[-1]
            started = page.evaluate(
                f"(window.__w116.events.find(e => e.kind === 'started' && e.at >= {mark}) || {{at: NaN}}).at - {mark}"
            )
            out["play"]["started_s"] = round(started / 1000, 2) if started == started else None
            say(f"level {r} done: {out['play']}")
        browser.close()
    say("all done")


if __name__ == "__main__":
    main()
