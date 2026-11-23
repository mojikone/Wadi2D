# Wadi2D tests. Copyright (C) 2026 Mojtaba.
# SPDX-License-Identifier: GPL-3.0-or-later
"""The long actions' progress lines (W109): off by default, JSON on stdout when a command turns them on."""

from __future__ import annotations

import json

from wadi2d.engine import steps


def test_off_by_default_prints_nothing(capsys) -> None:
    steps.off()
    steps.stage("Reading the ground", 2.0)
    steps.part(1, 2, "Banks", 10.0, 20.0)
    assert capsys.readouterr().out == ""


def test_on_prints_stage_lines_and_throttles_parts(capsys) -> None:
    steps.to_stdout("suggest")
    try:
        steps.stage("Reading the ground", 2.0)
        for n in range(1, 1001):
            steps.part(n, 1000, "Finding the banks of 1000 streams", 45.0, 85.0)
        steps.stage("Writing the layer", 97.0)
    finally:
        steps.off()
    events = [json.loads(line) for line in capsys.readouterr().out.splitlines()]
    assert all(e["ev"] == "progress" and e["task"] == "suggest" for e in events)
    assert events[0]["stage"] == "Reading the ground" and events[0]["pct"] == 2.0
    assert events[-1]["stage"] == "Writing the layer" and events[-1]["pct"] == 97.0
    parts = [e for e in events if e["stage"].startswith("Finding")]
    assert 1 <= len(parts) < 50, "a loop of a thousand items gives a handful of lines, not a thousand"
    assert all(45.0 <= e["pct"] <= 85.0 for e in parts)
    assert [e["pct"] for e in events] == sorted(e["pct"] for e in events)


def test_pct_is_held_between_0_and_100(capsys) -> None:
    steps.to_stdout("mesh")
    try:
        steps.stage("too far", 140.0)
        steps.stage("too soon", -3.0)
    finally:
        steps.off()
    pcts = [json.loads(line)["pct"] for line in capsys.readouterr().out.splitlines()]
    assert pcts == [100.0, 0.0]
