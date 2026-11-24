# Wadi2D QGIS plugin tests. Copyright (C) 2026 Mojtaba.
# SPDX-License-Identifier: GPL-3.0-or-later
"""W112: the dock's kill reaches the engine. The engine is started through the venv's python.exe, on Windows a
launcher whose child is the interpreter that runs it; the launcher holds its child in a job that ends with it, so
the kill of the launcher the dock knows ends the engine too. Checked because his W106 run went on to its end."""

from __future__ import annotations

import os
import signal
import subprocess
import sys
import time
from pathlib import Path

import pytest
from wadi2d_qgis.protocol import pid_alive

VENV = Path(sys.executable)
"""The tests run in the venv, as the dock's engine does."""
SLEEPER = "import os, time; print(os.getpid(), flush=True); time.sleep(120)"


def _gone(pid: int, limit_s: float = 10.0) -> bool:
    end = time.monotonic() + limit_s
    while time.monotonic() < end:
        if not pid_alive(pid):
            return True
        time.sleep(0.1)
    return False


@pytest.mark.skipif(
    sys.platform != "win32" or sys.prefix == sys.base_prefix, reason="the venv's launcher on Windows"
)
@pytest.mark.parametrize("how", ["kill", "sigterm"])
def test_killing_the_launcher_ends_the_engine_it_started(how: str) -> None:
    """``kill``: QProcess.kill on a run the dock started; ``sigterm``: os.kill on a run it attached to after a restart."""
    launcher = subprocess.Popen([str(VENV), "-c", SLEEPER], stdout=subprocess.PIPE, text=True)
    engine = int(launcher.stdout.readline())
    try:
        assert engine != launcher.pid, "the venv's python.exe starts the interpreter as its child"
        if how == "kill":
            launcher.kill()
        else:
            os.kill(launcher.pid, signal.SIGTERM)
        assert _gone(engine), "the engine outlived its launcher"
    finally:
        if pid_alive(engine):
            os.kill(engine, signal.SIGTERM)
