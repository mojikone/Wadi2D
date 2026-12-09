"""Keep the web viewer online: start its server and its Cloudflare tunnel when either is not running.

The scheduled task "Wadi2D viewer online" (install_task.ps1) runs this every minute with pythonw, so no window
shows. It starts only what is missing and never stops anything; every start is a line in keep_online.log. The
settings (port, run folder, tunnel) are in online.json beside it.
"""

from __future__ import annotations

import json
import subprocess
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
VIEWER = HERE.parent
LOG = HERE / "keep_online.log"
NO_WINDOW = subprocess.CREATE_NO_WINDOW
DETACH = subprocess.CREATE_NO_WINDOW | subprocess.CREATE_NEW_PROCESS_GROUP


def _note(text: str) -> None:
    with LOG.open("a", encoding="utf-8") as f:
        f.write(f"{time.strftime('%Y-%m-%d %H:%M:%S')}  {text}\n")


def _command_lines() -> list[str]:
    """Command lines of every python and cloudflared process (Windows has no other way without psutil)."""
    script = (
        "Get-CimInstance Win32_Process -Filter \"Name='python.exe' OR Name='cloudflared.exe'\" "
        "| ForEach-Object { $_.CommandLine }"
    )
    out = subprocess.run(
        ["powershell", "-NoProfile", "-NonInteractive", "-Command", script],
        capture_output=True,
        text=True,
        timeout=60,
        creationflags=NO_WINDOW,
    )
    return [line for line in out.stdout.splitlines() if line.strip()]


def _start(args: list[str], cwd: Path, out: Path | None, err: Path | None) -> int:
    """Start a process that outlives this script and the task that ran it."""
    stdout = out.open("ab") if out else subprocess.DEVNULL
    stderr = err.open("ab") if err else subprocess.DEVNULL
    try:
        flags = DETACH | subprocess.CREATE_BREAKAWAY_FROM_JOB
        try:
            proc = subprocess.Popen(args, cwd=cwd, stdout=stdout, stderr=stderr, creationflags=flags)
        except OSError:  # the task's job does not allow breakaway: start inside it
            proc = subprocess.Popen(args, cwd=cwd, stdout=stdout, stderr=stderr, creationflags=DETACH)
        return proc.pid
    finally:
        for f in (stdout, stderr):
            if f is not subprocess.DEVNULL:
                f.close()


def main() -> None:
    cfg = json.loads((HERE / "online.json").read_text(encoding="utf-8"))
    lines = [line.lower() for line in _command_lines()]
    port_flag = f"--port {cfg['port']}"
    server_up = any("server.py" in line and port_flag in line for line in lines)
    config = cfg["tunnel_config"].lower()
    tunnel_up = any(
        "cloudflared" in line and config in line and f"run {cfg['tunnel']}" in line for line in lines
    )
    if not server_up:
        args = [
            cfg["python"],
            "server.py",
            cfg["run"],
            "--port",
            str(cfg["port"]),
            "--workers",
            str(cfg["workers"]),
        ]
        pid = _start(args, VIEWER, VIEWER / "server.log", VIEWER / "server.err.log")
        _note(f"server was not running: started on port {cfg['port']} (pid {pid})")
    if not tunnel_up:
        args = [
            cfg["cloudflared"], "tunnel", "--no-autoupdate", "--config", cfg["tunnel_config"],
            "--logfile", cfg["tunnel_log"], "run", cfg["tunnel"],
        ]  # fmt: skip
        pid = _start(args, VIEWER, None, None)
        _note(f"tunnel {cfg['tunnel']} was not running: started (pid {pid})")


if __name__ == "__main__":
    try:
        main()
    except Exception as error:  # a scheduled run has nobody to show a traceback to
        _note(f"check failed: {type(error).__name__}: {error}")
