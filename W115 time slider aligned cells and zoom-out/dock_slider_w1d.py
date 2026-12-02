"""W115 through the real dock, on his own W1D T1 run (read only): the plain Time slider button is gone, Time slider at
the pixel opens on a run with aligned cells, says they are drawn, and draws them; seen whole the run is wet by the
share of its cells, not by its wettest cell."""

import time
from pathlib import Path

from qgis.core import QgsPointXY

RUN = Path(r"D:\Mojtaba\Renardet\2224 WS11\Wadi 2D test\W2D test 1\Output1\Hybrid2D")


def blue_share(path):
    from qgis.PyQt.QtGui import QColor, QImage

    image = QImage(str(path))
    wet = total = 0
    for y in range(0, image.height(), 3):
        for x in range(0, image.width(), 3):
            c = QColor(image.pixel(x, y))
            total += 1
            wet += c.blue() > c.red() + 10
    return wet / max(total, 1)


def scenario(h):
    dock = yield from h.open_dock()
    from wadi2d_qgis.slider_layer import at_seconds

    panel = dock.panel
    h.check("the plain Time slider button is gone", not hasattr(panel, "frames_button"))
    dock.show_run(str(RUN))
    h.check("pixel slider button on for his run", panel.pixel_frames_button.isEnabled())
    panel.pixel_frames_button.click()
    yield lambda: panel.pixel_frames_button.isEnabled() and "Starting" not in panel.message.text()
    full = str(panel.message.property("wadi2d_full_text") or panel.message.text())
    h.log(f"dock: {full}")
    found = [n.layer() for n in h.group_of(RUN.name).findLayers() if n.layer().name() == "Flood over time, pixels"] if h.group_of(RUN.name) else []
    if not found:
        from qgis.core import QgsProject

        found = [l for l in QgsProject.instance().mapLayers().values() if l.name() == "Flood over time, pixels"]
    h.check("a valid slider layer", bool(found) and found[0].isValid())
    layer = found[0]
    info = layer.dataProvider().info
    h.check("says zoomed in is the map pixel", "drawn at the map pixel" in info.get("note", ""), info.get("note"))
    extent = layer.extent()
    when = at_seconds(24 * 3600.0)
    whole = h.render("whole_1_277000_h24", [layer], extent.center(), 277_468, size=(1000, 1000), temporal=when)
    share = blue_share(whole)
    # by the cells' mean depth (2026-12-02): 7 % of the domain at hour 24, 2.6 % of this picture; 25 % by the lowest point
    h.check("seen whole at hour 24, wet by the cells' mean depth, not their lowest point", 0.005 < share < 0.08, round(share, 3))
    import numpy as np

    with np.load(RUN / "strip_lattice.npz") as held:
        rows, cols = held["rows"], held["cols"]
    info_x0, info_y0, dx = 407629.98973783385, 2746842.893463373, 20.0  # the run's grid (results.h5; QGIS has no h5py)
    i = len(rows) // 2
    centre = QgsPointXY(info_x0 + (cols[i] + 0.5) * dx, info_y0 - (rows[i] + 0.5) * dx)
    zoom = h.render("wadi_1_20000_h24", [layer], centre, 20_000, size=(1000, 800), temporal=when)
    h.check("a wadi on aligned cells is drawn wet", blue_share(zoom) > 0.02, round(blue_share(zoom), 3))

    # zoomed in (a cell 4 screen pixels or more): the frame at the map pixel, once worked in the background
    from wadi2d_qgis import render_client

    client = render_client.existing(RUN)
    half = 1000.0
    ask = {"op": "values", "t": 24 * 3600.0, "extent": [centre.x() - half, centre.y() - half, centre.x() + half, centre.y() + half],
           "width": 800, "height": 800, "field": "depth", "nodata": -1.0}
    started = time.perf_counter()
    heads = []

    def detailed():
        head, _payload = client.ask(ask)
        heads.append(head)
        return head.get("detail") == "pixel" or time.perf_counter() - started > 900

    yield detailed
    head = heads[-1]
    h.log(f"zoomed in: {head.get('detail')} at {head.get('pixel_m')} m after {time.perf_counter() - started:.0f} s, {len(heads)} asks")
    h.check("zoomed in, drawn at the map pixel (2 m)", head.get("detail") == "pixel" and abs(head.get("pixel_m", 0) - 2.0) < 1e-6, head)
    h.render("wadi_1_8000_h24_pixel", [layer], centre, 8_000, size=(1000, 1000), temporal=when)
    steps = []
    for hour_quarter in range(1, 6):  # the animation's next steps, one saved map each
        started = time.perf_counter()
        head, _ = client.ask({**ask, "t": 24 * 3600.0 + hour_quarter * 900.0})
        steps.append((head.get("detail"), round(time.perf_counter() - started, 2)))
    h.log(f"the next five frames, same window: {steps}")
    h.check("the animation's next frames come at the map pixel", all(d == "pixel" for d, _s in steps), steps)
    h.log(f"info {dict((k, info[k]) for k in ('detail', 'pixel_m', 'backend') if k in info)}; strip squares {len(rows)}")
    h.finish()
