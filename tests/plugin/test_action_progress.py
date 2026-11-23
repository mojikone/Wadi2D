# Wadi2D QGIS plugin tests. Copyright (C) 2026 Mojtaba.
# SPDX-License-Identifier: GPL-3.0-or-later
"""The progress lines of a long action read off its stdout, and what its bar shows (W109); no Qt."""

from __future__ import annotations

import json

from wadi2d_qgis.domain_rows import parse_domain
from wadi2d_qgis.progress import bar_text, progress_events
from wadi2d_qgis.protocol import parse_basin, parse_mesh
from wadi2d_qgis.suggest_lines import parse_breaklines


def _out(*events: dict) -> str:
    return "".join(json.dumps(e) + "\n" for e in events)


def test_progress_lines_found_among_the_commands_own() -> None:
    out = _out(
        {"ev": "progress", "task": "mesh", "stage": "Reading", "pct": 2.0},
        {"ev": "warn", "message": "a progress word in a warning"},
        {"ev": "progress", "task": "mesh", "stage": "Placing", "pct": 55.0},
    ) + "not json at all progress\n"
    events = progress_events(out.encode())
    assert [e["stage"] for e in events] == ["Reading", "Placing"]


def test_each_command_parser_still_finds_its_last_event_after_progress_lines() -> None:
    p = {"ev": "progress", "task": "x", "stage": "s", "pct": 50.0}
    assert parse_mesh(_out(p, {"ev": "mesh", "cells": 3}, p))["cells"] == 3
    assert parse_basin(_out(p, {"ev": "basin", "basin": "b"}))["basin"] == "b"
    assert parse_domain(_out(p, p, {"ev": "domain", "domain_km2": 1.0}))["domain_km2"] == 1.0
    assert parse_breaklines(_out(p, {"ev": "breaklines", "banks": 4}))["banks"] == 4


def test_bar_text() -> None:
    assert bar_text({"stage": "Tracing the streams", "pct": 35.4}) == (35, "Tracing the streams: %p %")
    assert bar_text({"pct": 140}) == (100, "%p %")
    assert bar_text({"stage": "5 % slope", "pct": "x"})[0] == 0
    assert "%" not in bar_text({"stage": "5 % slope", "pct": 1})[1].replace("%p %", "")
