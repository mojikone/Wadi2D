"""W115 drag through the real dock on his W1D T1 run (read only): open the pixel slider at his 1:3,667 view, drag the
slider fast across the run (a frame every 100 ms, three frames at a time), then jump about once the view is buffered;
each step drawn as QGIS draws it, timed. QGIS shows a layer empty past 250 ms of drawing: a slower step blinks."""

import time
from pathlib import Path

from qgis.core import QgsDateTimeRange, QgsMapRendererParallelJob, QgsMapSettings, QgsPointXY, QgsProject, QgsRectangle
from qgis.PyQt.QtCore import QSize
from qgis.PyQt.QtGui import QColor

RUN = Path(r"D:\Mojtaba\Renardet\2224 WS11\Wadi 2D test\W2D test 1\Output1\Hybrid2D")
CENTRE = QgsPointXY(457850.0, 2711400.0)
SIZE = (946, 729)


def view_at(scale):
    half = (SIZE[0] / 2.0 / 96 * 0.0254 * scale, SIZE[1] / 2.0 / 96 * 0.0254 * scale)
    return QgsRectangle(CENTRE.x() - half[0], CENTRE.y() - half[1], CENTRE.x() + half[0], CENTRE.y() + half[1])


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
    return round((time.perf_counter() - start) * 1000)


def scenario(h):
    dock = yield from h.open_dock()
    from wadi2d_qgis import render_client
    from wadi2d_qgis.slider_layer import at_seconds

    panel = dock.panel
    dock.show_run(str(RUN))
    panel.pixel_frames_button.click()
    yield lambda: panel.pixel_frames_button.isEnabled() and "Starting" not in panel.message.text()
    layer = next(l for l in QgsProject.instance().mapLayers().values() if l.name() == "Flood over time, pixels")
    frames = layer.dataProvider().info["frames_s"]
    client = render_client.existing(RUN)
    for name, scale in (("1:3,667 (2 m)", 3667.0), ("1:39,000 (10 m)", 39_000.0)):
        extent = view_at(scale)
        box = {"op": "values", "extent": [extent.xMinimum(), extent.yMinimum(), extent.xMaximum(), extent.yMaximum()],
               "width": SIZE[0], "height": SIZE[1], "field": "depth", "nodata": -1.0, "t": frames[40]}
        opened = time.perf_counter()

        def detailed(box=box, opened=opened):
            head, _ = client.ask(box)
            return (head.get("detail") == "pixel" and head.get("pending") == 0) or time.perf_counter() - opened > 300

        yield detailed
        h.log(f"{name}: first view at the pixel after {time.perf_counter() - opened:.1f} s")
        steps = []
        for n in range(40, 190, 3):  # a fast drag: three frames every 100 ms
            took = draw(layer, frames[n], at_seconds, extent)
            head, _ = client.ask({"op": "stats"})
            steps.append((n, took, head["last"]["frame"], head["last"]["detail"]))
            time.sleep(max(0.0, 0.1 - took / 1000.0))
        late = [s for s in steps if s[1] > 250]
        coarse = [s for s in steps if s[3] != "pixel"]
        h.log(f"{name}, fast drag (frame asked, ms, frame shown, detail): {steps}")
        h.check(f"{name}: every drag step drawn within 250 ms", not late, late)
        h.check(f"{name}: never a coarser picture while dragging", not coarse, coarse)
        draw(layer, frames[0], at_seconds, extent)  # the slider let go at the start: QGIS's own view is the one filled
        buffered = time.perf_counter() + 240.0  # the rest of the view's frames buffered
        while time.perf_counter() < buffered:
            head, _ = client.ask({"op": "stats"})
            if head.get("buffered", 0) >= head["frames_total"]:
                break
            time.sleep(1.0)
        h.log(f"{name}: {head.get('buffered')} of {head['frames_total']} frames held, {head.get('buffer_mb')} MB")
        h.log(f"{name}: buffered after {time.perf_counter() - opened:.0f} s from the first view")
        jumps = []
        for n in (191, 3, 120, 60, 150, 10, 90, 180, 30, 0):
            took = draw(layer, frames[n], at_seconds, extent)
            head, _ = client.ask({"op": "stats"})
            jumps.append((n, took, head["last"]["frame"]))
        h.log(f"{name}, jumps once buffered (frame asked, ms, frame shown): {jumps}")
        h.check(f"{name}: a jump once buffered is its own frame within 250 ms", all(t <= 250 and a == s for a, t, s in jumps), jumps)
    h.finish()
