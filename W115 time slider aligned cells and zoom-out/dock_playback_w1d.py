"""W115 playback through the real dock on his W1D T1 run (read only): open the pixel slider, zoom to his 1:3,667 view
on aligned cells, then step the frames one a second as the Temporal Controller does, each step drawn as QGIS draws it,
timed. QGIS refreshes the canvas every 250 ms while a layer draws: a step longer than that blinks."""

import time
from pathlib import Path

from qgis.core import QgsDateTimeRange, QgsMapRendererParallelJob, QgsMapSettings, QgsPointXY, QgsRectangle
from qgis.PyQt.QtCore import QSize
from qgis.PyQt.QtGui import QColor

RUN = Path(r"D:\Mojtaba\Renardet\2224 WS11\Wadi 2D test\W2D test 1\Output1\Hybrid2D")
CENTRE = QgsPointXY(457850.0, 2711400.0)  # his view of 2026-12-02, a wadi on aligned cells
SIZE = (946, 729)
SCALE = 3667.0


def draw(layer, frame_s, at_seconds, extent):
    settings = QgsMapSettings()
    settings.setLayers([layer])
    settings.setDestinationCrs(layer.crs())
    settings.setOutputSize(QSize(*SIZE))
    settings.setOutputDpi(96)
    settings.setBackgroundColor(QColor("white"))
    settings.setExtent(extent)
    when = at_seconds(frame_s)
    settings.setIsTemporal(True)
    settings.setTemporalRange(QgsDateTimeRange(when, when.addSecs(60)))
    start = time.perf_counter()
    job = QgsMapRendererParallelJob(settings)
    job.start()
    job.waitForFinished()
    return time.perf_counter() - start


def scenario(h):
    dock = yield from h.open_dock()
    from wadi2d_qgis.slider_layer import at_seconds

    panel = dock.panel
    dock.show_run(str(RUN))
    panel.pixel_frames_button.click()
    yield lambda: panel.pixel_frames_button.isEnabled() and "Starting" not in panel.message.text()
    from qgis.core import QgsProject

    layer = next(l for l in QgsProject.instance().mapLayers().values() if l.name() == "Flood over time, pixels")
    frames = layer.dataProvider().info["frames_s"]
    half = (SIZE[0] / 2.0 / 96 * 0.0254 * SCALE, SIZE[1] / 2.0 / 96 * 0.0254 * SCALE)
    extent = QgsRectangle(CENTRE.x() - half[0], CENTRE.y() - half[1], CENTRE.x() + half[0], CENTRE.y() + half[1])
    from wadi2d_qgis import render_client

    client = render_client.existing(RUN)
    ask = {"op": "values", "extent": [extent.xMinimum(), extent.yMinimum(), extent.xMaximum(), extent.yMaximum()],
           "width": SIZE[0], "height": SIZE[1], "field": "depth", "nodata": -1.0}
    opened = time.perf_counter()
    first = 30

    def ready():
        head, _ = client.ask({**ask, "t": frames[first]})
        return head.get("detail") == "pixel" or time.perf_counter() - opened > 300

    yield ready
    h.log(f"first view at the map pixel after {time.perf_counter() - opened:.1f} s")
    steps = []
    for n in range(first, first + 12):
        took = draw(layer, frames[n], at_seconds, extent)
        head, _ = client.ask({"op": "stats"})
        steps.append((n, round(took * 1000), head["last"]["detail"]))
        end = time.perf_counter() + max(0.0, 1.0 - took)
        while time.perf_counter() < end:
            time.sleep(0.02)
    h.log(f"steps one a second (frame, ms, detail): {steps}")
    slow = [s for s in steps if s[1] > 250]
    h.check("every step drawn within QGIS's 250 ms refresh", not slow, slow)
    h.check("every step at the map pixel", all(s[2] == "pixel" for s in steps), steps)

    whole = layer.extent()
    for name, scale, every, first_n, centre in (
        ("1:39,000 (10 m)", 39_000.0, 1.0, 80, CENTRE),
        ("1:3,667 at two frames a second", SCALE, 0.5, 120, CENTRE),
        ("the whole run (cells)", None, 1.0, 50, whole.center()),
    ):
        if scale is None:
            view = whole
        else:
            half = (SIZE[0] / 2.0 / 96 * 0.0254 * scale, SIZE[1] / 2.0 / 96 * 0.0254 * scale)
            view = QgsRectangle(centre.x() - half[0], centre.y() - half[1], centre.x() + half[0], centre.y() + half[1])
        opened = time.perf_counter()
        draw(layer, frames[first_n], at_seconds, view)
        if scale is not None:
            box = {**ask, "extent": [view.xMinimum(), view.yMinimum(), view.xMaximum(), view.yMaximum()]}

            def detailed(box=box, first_n=first_n, opened=opened):
                head, _ = client.ask({**box, "t": frames[first_n]})
                return head.get("detail") == "pixel" or time.perf_counter() - opened > 300

            yield detailed
        h.log(f"{name}: first view ready after {time.perf_counter() - opened:.1f} s")
        steps = []
        for n in range(first_n + 1, first_n + 13):
            took = draw(layer, frames[n], at_seconds, view)
            head, _ = client.ask({"op": "stats"})
            steps.append((n, round(took * 1000), head["last"]["detail"], head["last"]["pixel_m"]))
            end = time.perf_counter() + max(0.0, every - took)
            while time.perf_counter() < end:
                time.sleep(0.02)
        h.log(f"{name}, a step every {every} s (frame, ms, detail, m): {steps}")
        slow = [s for s in steps[1:] if s[1] > 250]  # the first step after a new view is a jump, not playback
        h.check(f"{name}: every playback step within 250 ms", not slow, slow)
    h.finish()
