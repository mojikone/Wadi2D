# Wadi2D QGIS plugin tests. Copyright (C) 2026 Mojtaba.
# SPDX-License-Identifier: GPL-3.0-or-later
"""The Mesh lines table (W109), on QGIS's Python; skipped without this QGIS."""

from __future__ import annotations

import os
import subprocess
from pathlib import Path

import pytest

LAUNCHER = Path(os.environ.get("WADI2D_QGIS_PYTHON", r"C:\Program Files\QGIS 3.44.8\bin\python-qgis-ltr.bat"))
SCRIPT = Path(__file__).with_name("table_paste_qgis.py")
TIMEOUT_S = 240


@pytest.mark.skipif(not LAUNCHER.exists(), reason=f"no QGIS Python at {LAUNCHER}")
def test_every_table_takes_excel_copy_and_paste() -> None:
    env = {key: value for key, value in os.environ.items() if not key.upper().startswith("PYTHON")}
    env["QT_QPA_PLATFORM"] = "offscreen"
    done = subprocess.run([str(LAUNCHER), str(SCRIPT)], env=env, capture_output=True, text=True, timeout=TIMEOUT_S)
    assert "TABLE PASTE PASSED" in done.stdout, done.stdout + done.stderr
