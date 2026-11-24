"""W112 through the real dock: the map pixel as a plain choice (item 1), the warning before very large maps (item 3),
and Stop through the map stage (item 4), on Bidah on the 0.5 m terrain so that Finest and Automatic differ.

Run: powershell -File tests/dock/run_check.ps1 "W112 map pixel, copies and stop/dock_map_pixel_stop.py" <throwaway folder>
The runs go to W112's runs folder, beside the copy of W106's cache that holds the 0.5 m terrain's store (read only for
W106 itself: nothing here touches it).
"""

import json
import time
from pathlib import Path

W112 = Path(__file__).resolve().parent
RUNS = W112 / "runs"
BLOCK = Path(r"D:\Mojtaba\Renardet\2224 WS11\Batinah\Block 2\Hydrology")


def scenario(h):
    from qgis.core import QgsProject

    h.VENV = Path(r"D:\Mojtaba\Renardet\Wadi2D\.venv\Scripts\python.exe")  # the worktree has no venv of its own
    ground = h.Bidah()
    fine = h.add_raster(BLOCK / "Terrain" / "GGC_2_MERGE_HDSM.tif", "terrain 0.5 m")
    dock = yield from h.open_dock()
    from wadi2d_qgis import map_size
    from wadi2d_qgis.job_builder import build_job
    from wadi2d_qgis.progress import STOP_MAPS_WORDS
    from wadi2d_qgis.sections.run import AUTO, CUSTOM, FINEST

    p = dock.panel
    h.set_rain_job(dock, ground, "unused", dx=20.0, rain=60.0, hours=0.5, sim_hours=1.5, pixels=True)
    dock.terrain.dem.setLayer(fine)
    dock.simulation.maps.setCurrentIndex(1)  # maps every 5 minutes: a map stage long enough to be stopped

    h.log("=== item 1: the map pixel is a choice of three, the job keeps its numbers")
    p.setCollapsed(False)
    labels = [p.map_pixel_choice.itemText(i) for i in range(p.map_pixel_choice.count())]
    h.check("three choices in words", labels == ["Automatic (up to 2 m, by the rule)", "Finest terrain", "Custom (m)"], labels)
    h.check("Automatic by default, the saved value -1, no custom box", p.map_pixel_choice.currentData() == AUTO
            and p.map_pixel.value() == -1.0 and p.map_pixel_custom.isHidden(), (p.map_pixel_choice.currentText(), p.map_pixel.value()))
    h.check("the choice is in sight, the old box is not", p.map_pixel_choice.isVisibleTo(p) and not p.map_pixel.isVisibleTo(p))
    crs = fine.crs()
    p.map_pixel_choice.setCurrentIndex(p.map_pixel_choice.findData(FINEST))
    h.check("Finest terrain is 0", p.map_pixel.value() == 0.0 and p.values(crs)["map_pixel"] == 0.0, p.map_pixel.value())
    p.map_pixel_choice.setCurrentIndex(p.map_pixel_choice.findData(CUSTOM))
    p.map_pixel_custom.setValue(4.0)
    h.check("Custom shows its box and is the metres", p.map_pixel_custom.isVisibleTo(p) and p.map_pixel.value() == 4.0
            and p.values(crs)["map_pixel"] == 4.0, p.map_pixel.value())
    p.map_pixel_choice.setCurrentIndex(p.map_pixel_choice.findData(AUTO))
    h.check("Automatic is -1 and the job leaves pixel_m to the rule", p.map_pixel.value() == -1.0 and p.values(crs)["map_pixel"] is None)
    saved = p.state()["widgets"]
    h.check("the model saves the one number, not the choice", saved.get("map_pixel") == -1.0
            and "map_pixel_choice" not in saved and "map_pixel_custom" not in saved, {k: v for k, v in saved.items() if "pixel" in k})
    for value, kind in ((0.0, FINEST), (2.5, CUSTOM), (-1.0, AUTO)):
        p.restore({"widgets": {"map_pixel": value}})  # a saved model, old or new: only the number
        h.check(f"a saved {value} reads back as {kind}", p.map_pixel_choice.currentData() == kind and p.map_pixel.value() == value
                and (kind != CUSTOM or p.map_pixel_custom.value() == value), (p.map_pixel_choice.currentText(), p.map_pixel.value()))
    p.map_pixel.setValue(0.0)  # an imported job or an older check sets the box as before
    h.check("setting the number sets the choice", p.map_pixel_choice.currentData() == FINEST)
    values = dock._collect()
    job = build_job({**values, "output": str(RUNS / "w112_job_check")}, RUNS / "w112_job_check")
    h.check("Finest writes pixel_m 0 into the job, as before", job["outputs"]["pixels"].get("pixel_m") == 0.0, job["outputs"].get("pixels"))

    h.log("=== item 3: very large maps said before the run, the automatic pixel offered")
    map_size.LARGE_PIXELS = 5.0e7  # Bidah's box at 0.5 m is over 10^8 pixels, at 2 m under 10^7: Block 2 in small
    p.folder.setFilePath(str(RUNS / "dock_auto"))
    found = map_size.size_of(values, 0.0)
    h.log(f"finest on Bidah: {found}")
    p.run_button.click()
    yield lambda: True
    h.check("Run did not start: the warning is shown beside it", dock.run is None and p.size_box.isVisibleTo(p), p.size_note.text())
    h.check("the warning names the pixel, the count, the size and the automatic pixel",
            "at 0.5 m" in p.size_note.text() and "million pixels" in p.size_note.text() and "The automatic pixel, 2 m" in p.size_note.text(),
            p.size_note.text())
    h.check("its buttons", p.size_auto_button.text() == "Use the automatic 2 m and run" and p.size_keep_button.text() == "Run at 0.5 m",
            (p.size_auto_button.text(), p.size_keep_button.text()))
    h.shot("size_warning")
    h.widget_shot("run_section_warning", p)
    p.size_auto_button.click()
    yield lambda: dock.run is not None or "bad" in p.message.styleSheet()
    h.check("the automatic pixel was taken and the run started", dock.run is not None and p.map_pixel.value() == -1.0
            and not p.size_box.isVisibleTo(p), p.message.text())
    yield h.idle(dock, 1500)
    auto_dir = sorted(RUNS.glob("dock_auto*"))[-1]
    stats = json.loads((auto_dir / "pixels" / "pixels.json").read_text(encoding="utf-8"))
    h.check("its maps are at 2 m", stats.get("pixel_m") == 2.0, stats.get("pixel_m"))
    job = json.loads((auto_dir / "job.json").read_text(encoding="utf-8"))
    h.check("its job leaves the pixel to the rule", "pixel_m" not in (job["outputs"].get("pixels") or {}), job["outputs"].get("pixels"))
    with __import__("rasterio").open(auto_dir / "pixels" / "pixel_depth.tif") as src:
        h.check("its copies are the wet-share ones, built while drawn", src.tags(ns="rio_overview") == {"resampling": "wet_share"}
                and bool(src.overviews(1)), (src.overviews(1), src.tags(ns="rio_overview")))
    h.check("no scratch left", not (auto_dir / "pixels" / ".copies.tmp").exists() and not list((auto_dir / "pixels").glob("*.tmp.*")))

    h.log("=== item 3b and 4: kept at 0.5 m, then Stop in the map stage")
    p.map_pixel_choice.setCurrentIndex(p.map_pixel_choice.findData(FINEST))
    p.folder.setFilePath(str(RUNS / "dock_stop"))
    p.run_button.click()
    yield lambda: True
    h.check("warned again for 0.5 m", dock.run is None and p.size_box.isVisibleTo(p))
    p.size_keep_button.click()
    yield lambda: dock.run is not None or "bad" in p.message.styleSheet()
    h.check("kept: the run started at 0.5 m", dock.run is not None and p.map_pixel.value() == 0.0, p.message.text())
    footer = dock.footer
    h.check("the footer's Stop shows while the run goes", footer.stop_button.isVisibleTo(footer) and footer.stop_button.isEnabled())
    seen = {}

    def in_maps():
        run = dock.run
        if run is None:
            seen["missed"] = True
            return True
        return run.state.product_stage in ("maps", "rasters")  # inside the drawing, past the ground read

    yield in_maps
    h.check("caught the map stage", not seen.get("missed"), seen)
    if not seen.get("missed"):
        stage = dock.run.state.product_stage
        h.log(f"map stage: {stage} {dock.run.state.product_done}/{dock.run.state.product_of}")
        h.check("Run's Stop is in the open and enabled in the map stage", p.stop_button.isVisibleTo(p) and p.stop_button.isEnabled())
        h.check("so is the footer's", footer.stop_button.isVisibleTo(footer) and footer.stop_button.isEnabled())
        h.shot("map_stage_stop")
        out = dock.run.out_dir
        pressed = time.monotonic()
        footer.stop_button.click()
        h.check("the stop file the engine watches is written", (out / "stop").exists() or dock.run is None)
        h.check("the dock says the maps stop, not the run", p.message.text() == STOP_MAPS_WORDS, p.message.text())
        yield h.idle(dock, 120)
        took = time.monotonic() - pressed
        h.check("the map stage stopped within seconds", took < 20.0, f"{took:.1f} s")
        text = (out / "progress.jsonl").read_text(encoding="utf-8")
        done = [json.loads(s) for s in text.splitlines() if s.startswith('{"ev": "done"')]
        h.check("the engine said so, and was not killed", "Pixel maps stopped on request" in text and done and done[-1].get("products") == "stopped"
                and "killed" not in p.message.text(), (done[-1:] if done else None, p.message.text()))
        pixels = out / "pixels"
        left = [x.name for x in pixels.iterdir()] if pixels.exists() else []
        h.check("nothing half-made left beside the maps", not any(".tmp" in name for name in left), left)
        h.check("the footer's Stop is gone again", not footer.stop_button.isVisibleTo(footer))
        h.log(f"left in pixels: {left}; took {took:.1f} s; said: {p.message.text()}")
    QgsProject.instance().setDirty(False)
