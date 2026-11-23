"""Render the run's record rasters with the plugin's own styles at three scales, headless; read only."""
import sys
from pathlib import Path
from qgis.core import QgsApplication, QgsRasterLayer, QgsMapSettings, QgsMapRendererParallelJob, QgsRectangle, QgsCoordinateReferenceSystem
from qgis.PyQt.QtCore import QSize
from qgis.PyQt.QtGui import QColor
app = QgsApplication([], False); app.initQgis()
sys.path.insert(0, r"D:\Mojtaba\Renardet\Wadi2D\plugin")
from wadi2d_qgis import style
RUN = Path(sys.argv[1]); OUT = Path(sys.argv[2]); OUT.mkdir(parents=True, exist_ok=True)
dem = QgsRasterLayer(r"D:\Mojtaba\Renardet\2224 WS11\Batinah\Block 2\Hydrology\Terrain\GGC_2_MERGE_HDSM_5.tif", "dem")
from qgis.core import QgsHillshadeRenderer
dem.setRenderer(QgsHillshadeRenderer(dem.dataProvider(), 1, 315, 45))
layers = {}
for name, styler in (("depth", style.style_pixel_depth), ("hazard", style.style_pixel_hazard), ("speed", None), ("level", None)):
    l = QgsRasterLayer(str(RUN / "pixels" / f"pixel_{name}.tif"), name)
    if styler: styler(l)
    layers[name] = l
views = {
    "out": (432000, 2724000, 24000),
    "mid": (431000, 2735500, 2500),
    "in": (430800, 2736000, 400),
    "plain_mid": (444000, 2730000, 2500),
    "plain_in": (444500, 2730500, 400),
}
for vname, (cx, cy, half) in views.items():
    for lname, layer in layers.items():
        ms = QgsMapSettings()
        ms.setDestinationCrs(QgsCoordinateReferenceSystem("EPSG:32640"))
        ms.setLayers([layer])
        ms.setExtent(QgsRectangle(cx - half, cy - half, cx + half, cy + half))
        ms.setOutputSize(QSize(1100, 1100)); ms.setBackgroundColor(QColor("#d9d4c8"))
        job = QgsMapRendererParallelJob(ms); job.start(); job.waitForFinished()
        job.renderedImage().save(str(OUT / f"{vname}_{lname}.png"))
        print(vname, lname, flush=True)
app.exitQgis()
