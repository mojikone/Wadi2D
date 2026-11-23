# Wadi2D QGIS plugin tests. Copyright (C) 2026 Mojtaba.
# SPDX-License-Identifier: GPL-3.0-or-later
"""On QGIS's own Python: the speed and level rasters of record load in colour, not QGIS's grey (W108). Started by
``test_record_styles_qgis.py`` with a folder; prints ``RECORD STYLES PASSED`` as its last line."""

from __future__ import annotations

import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "plugin"))
WORK = Path(sys.argv[1])

from osgeo import gdal  # noqa: E402
from qgis.core import QgsApplication, QgsRasterLayer  # noqa: E402

app = QgsApplication([], False)
app.initQgis()

from wadi2d_qgis import style  # noqa: E402


def raster(name: str, values: np.ndarray) -> QgsRasterLayer:
    path = WORK / name
    ds = gdal.GetDriverByName("GTiff").Create(str(path), values.shape[1], values.shape[0], 1, gdal.GDT_Float32)
    ds.SetGeoTransform((400000.0, 2.0, 0.0, 2700000.0, 0.0, -2.0))
    band = ds.GetRasterBand(1)
    band.SetNoDataValue(-9999.0)
    band.WriteArray(values.astype(np.float32))
    ds = None
    return QgsRasterLayer(str(path), name)


speed = raster("speed.tif", np.linspace(0.0, 6.0, 400).reshape(20, 20))
style.style_pixel_speed(speed)
assert speed.renderer().type() == "singlebandpseudocolor"
items = speed.renderer().shader().rasterShaderFunction().colorRampItemList()
assert [i.value for i in items] == [s for s, _ in style.SPEED_STOPS]
level = raster("level.tif", np.linspace(12.0, 812.0, 400).reshape(20, 20))
style.style_pixel_level(level)
items = level.renderer().shader().rasterShaderFunction().colorRampItemList()
assert abs(items[0].value - 12.0) < 1e-3 and abs(items[-1].value - 812.0) < 1e-3, [i.value for i in items]
assert level.customProperty(style.DEPTH_STYLE) is None, "the depth threshold never restyles the level"
print("RECORD STYLES PASSED")
