# Wadi2D QGIS plugin tests. Copyright (C) 2026 Mojtaba.
# SPDX-License-Identifier: GPL-3.0-or-later
"""Where a model's runs go by default (his layout of 2026-12-01), without Qt."""

from __future__ import annotations

from pathlib import Path

from wadi2d_qgis.model_types import HYBRID_LUMPED, TWO_D
from wadi2d_qgis.run_folders import default_folder, follows, is_default

ROOT = str(Path("D:/Wadi 2D test/W2D test 1/QGIS"))


def test_runs_go_beside_the_project_by_type_then_model() -> None:
    assert default_folder(ROOT, TWO_D, "Model 1") == str(Path(ROOT, "runs", "2D", "Model 1"))
    assert default_folder(ROOT, HYBRID_LUMPED, "Faydh: 10 m") == str(Path(ROOT, "runs", "Hybrid Lumped", "Faydh_ 10 m"))
    assert default_folder(ROOT, None, "Model 1") == str(Path(ROOT, "runs", "Model 1")), "no type chosen yet"
    assert default_folder("", TWO_D, "Model 1") == "", "an unsaved project has no folder to put runs beside"


def test_a_default_follows_the_type_and_a_chosen_folder_stays() -> None:
    first = default_folder(ROOT, None, "Model 1")
    assert follows("", ROOT, TWO_D, "Model 1") == default_folder(ROOT, TWO_D, "Model 1")
    assert follows(first, ROOT, TWO_D, "Model 1") == default_folder(ROOT, TWO_D, "Model 1")
    assert is_default(default_folder(ROOT, TWO_D, "Model 1").lower(), ROOT, "Model 1"), "Windows paths, any case"
    his = r"D:\Mojtaba\Renardet\Wadi2D\W106 Block 2 from the dock, gaps fixed\runs\Hybrid2D"
    assert follows(his, ROOT, TWO_D, "Model 1") == his, "a folder he chose is never moved"
    assert follows("", "", TWO_D, "Model 1") == ""
