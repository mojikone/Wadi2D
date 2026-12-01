# Wadi2D QGIS plugin. Copyright (C) 2026 Mojtaba.
# SPDX-License-Identifier: GPL-3.0-or-later
"""The engine as a process.

``EngineQuery`` runs one short command. ``EngineRun`` starts or re-attaches to a run; the progress file is its
only source of events, so both cases share one code path. No thread and no ``QgsTask``: the engine is already
another process and these signals arrive on the GUI thread.

Qt starts a console program with no window when QGIS has no console of its own, which is why ``QProcess`` is used
and ``startDetached`` is not: that one opens a console. Output goes to files, not pipes, so the engine keeps
running if QGIS closes.
"""

from __future__ import annotations

import os
import signal
from pathlib import Path

from qgis.PyQt.QtCore import QObject, QProcess, QProcessEnvironment, QTimer, pyqtSignal

from .progress import ProgressTail, RunState, progress_events
from .protocol import (
    DRAWINGS_STDERR,
    DRAWINGS_STDOUT,
    EXIT_CANCELLED,
    EXIT_FINISHED,
    EXIT_STOPPED,
    POLL_MS,
    PRODUCTS_LOG,
    PROGRESS_FILE,
    QUERY_TIMEOUT_S,
    STDERR_FILE,
    STDOUT_FILE,
    STOP_FILE,
    STOP_GRACE_S,
    clean_env,
    drawings_args,
    engine_error_text,
    parse_engine,
    pid_alive,
    read_run_info,
    run_args,
    study_args,
    write_run_info,
)
from .study_state import StudyState

MILLISECONDS = 1000


def engine_environment() -> QProcessEnvironment:
    """The system environment without what QGIS added for its own interpreter."""
    system = QProcessEnvironment.systemEnvironment()
    names = system.keys()
    clean = QProcessEnvironment()
    for key, value in clean_env({name: system.value(name) for name in names}).items():
        clean.insert(key, value)
    return clean


def end_tree(process: QProcess) -> None:
    """``process`` and its children ended: ``taskkill /T`` on Windows, a plain kill elsewhere or if that fails."""
    pid = int(process.processId() or 0)
    if os.name == "nt" and pid:
        import subprocess
        from contextlib import suppress

        with suppress(OSError, subprocess.SubprocessError):
            subprocess.run(
                ["taskkill", "/PID", str(pid), "/T", "/F"], capture_output=True, timeout=20,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            )  # fmt: skip
    if process.state() != QProcess.NotRunning:
        process.kill()


class EngineQuery(QObject):
    """One short command. ``done`` carries the exit code (-1 if it never ran), stdout and stderr; ``progress`` each
    ``{"ev": "progress"}`` line the long actions print as they go (W109), the whole stdout still in ``done``."""

    done = pyqtSignal(int, str, str)
    progress = pyqtSignal(dict)

    def __init__(self, engine_text: str, parent=None) -> None:
        super().__init__(parent)
        self._engine_text = engine_text
        self._process: QProcess | None = None
        self._out = bytearray()
        self._seen = 0
        """Bytes of ``_out`` already parsed for progress lines."""
        self._timeout = QTimer(self)
        self._timeout.setSingleShot(True)
        self._timeout.timeout.connect(self._give_up)
        self.cancelled = False

    def start(self, args: list[str], timeout_s: int = QUERY_TIMEOUT_S) -> None:
        try:
            program, *base = parse_engine(self._engine_text)
        except ValueError as problem:
            reason = str(problem)
            QTimer.singleShot(0, lambda: self.done.emit(-1, "", reason))
            return
        self._out, self._seen = bytearray(), 0
        self.cancelled = False
        self._process = QProcess(self)
        self._process.setProcessEnvironment(engine_environment())
        self._process.finished.connect(self._finished)
        self._process.errorOccurred.connect(self._failed)
        self._process.readyReadStandardOutput.connect(self._read)
        self._timeout.start(timeout_s * MILLISECONDS)
        self._process.start(program, [*base, *args])

    def _text(self, data) -> str:
        return bytes(data).decode("utf-8", "replace")

    def _read(self) -> None:
        """What arrived on stdout, kept whole for ``done``; each complete progress line goes out at once."""
        if self._process is None:
            return
        self._out.extend(bytes(self._process.readAllStandardOutput()))
        end = self._out.rfind(b"\n") + 1
        if end <= self._seen:
            return
        for event in progress_events(bytes(self._out[self._seen : end])):
            self.progress.emit(event)
        self._seen = end

    def _finished(self, code: int, _status=None) -> None:
        self._timeout.stop()
        process = self._process
        self._read()
        out = self._text(bytes(self._out))
        err = self._text(process.readAllStandardError())
        if self.cancelled:  # ended from the dock: its words, not the engine's crash words
            self.done.emit(EXIT_CANCELLED, out, "")
            return
        self.done.emit(code, out, err)

    def _failed(self, error) -> None:
        if error == QProcess.FailedToStart:
            self._timeout.stop()
            self.done.emit(-1, "", self._process.errorString())

    def _give_up(self) -> None:
        if self._process is not None:
            self._process.kill()

    def cancel(self) -> None:
        """End the engine and every process it started (his word of 2026-12-01); ``done`` follows with
        ``EXIT_CANCELLED``. A batch launcher's Python would outlive a plain kill, so the whole tree goes."""
        process = self._process
        if process is None or process.state() == QProcess.NotRunning:
            return
        self.cancelled = True
        end_tree(process)


class _ReleasableProcess(QProcess):
    def forget(self) -> None:
        """Drop the child without killing it; a QProcess destroyed while running would kill it."""
        self.setProcessState(QProcess.NotRunning)


class EngineRun(QObject):
    """One run folder. ``updated`` carries the state on every poll with news, ``ended`` the final state."""

    received = pyqtSignal(dict)
    updated = pyqtSignal(object)
    ended = pyqtSignal(object)

    def __init__(self, engine_text: str = "", parent=None) -> None:
        super().__init__(parent)
        self._engine_text = engine_text
        self.out_dir: Path | None = None
        self.state = RunState()
        self.crs = ""
        self.pid: int | None = None
        self.stop_grace_ms = STOP_GRACE_S * MILLISECONDS
        self._process: _ReleasableProcess | None = None
        self._tail: ProgressTail | None = None
        self._closed = False
        self._killed = False
        self._poll_timer = QTimer(self)
        self._poll_timer.timeout.connect(self._poll)
        self._kill_timer = QTimer(self)
        self._kill_timer.setSingleShot(True)
        self._kill_timer.timeout.connect(self._kill)

    progress_file = PROGRESS_FILE
    output_files = (STDOUT_FILE, STDERR_FILE)

    def _watch(self, out_dir: Path | str) -> None:
        self.out_dir = Path(out_dir)
        self._tail = ProgressTail(self.out_dir / self.progress_file)
        self._poll_timer.start(POLL_MS)

    def start(
        self, job: Path | str, out_dir: Path | str, crs: str, t_end: float, resume: bool = False
    ) -> None:
        program, *base = parse_engine(self._engine_text)
        out = Path(out_dir)
        out.mkdir(parents=True, exist_ok=True)
        (out / STOP_FILE).unlink(missing_ok=True)
        self.crs = crs
        self.state = self._fresh_state(out, t_end)
        process = _ReleasableProcess(self)
        process.setProcessEnvironment(engine_environment())
        process.setStandardOutputFile(str(out / self.output_files[0]))
        process.setStandardErrorFile(str(out / self.output_files[1]))
        process.started.connect(self._started)
        process.finished.connect(self._exited)
        process.errorOccurred.connect(self._failed)
        self._process = process
        self._watch(out)
        process.start(program, [*base, *self._arguments(job, out, resume)])

    def _fresh_state(self, _out: Path, t_end: float | None):
        return RunState(t_end=t_end)

    def _arguments(self, job: Path | str, out: Path, resume: bool) -> list[str]:
        return run_args(job, out, resume=resume)

    def attach(self, out_dir: Path | str) -> None:
        """Follow a run this object did not start; the events replay from the top of the file."""
        info = read_run_info(out_dir)
        self.crs = info.get("crs", "")
        self.pid = info.get("pid")
        self.state = RunState(t_end=info.get("t_end"))
        self._watch(out_dir)
        self._poll()

    def _started(self) -> None:
        self.pid = int(self._process.processId())
        write_run_info(self.out_dir, self.pid, self.crs, self.state.t_end)

    def _drain(self) -> None:
        for event in self._tail.poll():
            self.state.apply(event)
            self.received.emit(event)
        self.updated.emit(self.state)

    def _poll(self) -> None:
        self._drain()
        if self._process is not None:
            if self.state.finished and not self._kill_timer.isActive():
                self._kill_timer.start(self.stop_grace_ms)  # said done, so it must exit
            return
        gone = not pid_alive(self.pid) if self.pid else bool(self.state.error)
        if self.state.finished or gone:
            self._drain()
            self._close(self.state.exit_code)

    def stop(self) -> None:
        """Ask for a stop: the engine finishes the step, writes its maps and exits; killed if it does not."""
        if self.out_dir is None or self._closed:
            return
        (self.out_dir / STOP_FILE).touch()
        if not self._kill_timer.isActive():
            self._kill_timer.start(self.stop_grace_ms)

    def _kill(self) -> None:
        self._killed = True
        if self._process is not None:
            self._process.kill()  # the exit signal closes the run
            return
        if self.pid and pid_alive(self.pid):
            os.kill(self.pid, signal.SIGTERM)  # TerminateProcess on Windows
        self._close(self.state.exit_code)

    def _exited(self, code: int, _status=None) -> None:
        self._poll_timer.stop()
        self._drain()
        self._close(self.state.exit_code if self.state.exit_code is not None else code)

    def _failed(self, error) -> None:
        if error == QProcess.FailedToStart:
            self.state.message = f"The engine could not be started: {self._process.errorString()}"
            self._close(None)

    def _close(self, code: int | None) -> None:
        if self._closed:
            return
        self._closed = True
        self._poll_timer.stop()
        self._kill_timer.stop()
        self.state.exit_code = code
        if self._killed and not self.state.finished:
            self.state.message = "The engine did not stop in time and was killed."
        elif not self.state.error and code not in (EXIT_FINISHED, EXIT_STOPPED, None):
            self.state.error = self._stderr_text()  # stderr of a clean end is only library chatter
        self.state.finished = True
        self.ended.emit(self.state)

    def _stderr_text(self) -> str | None:
        try:
            text = (self.out_dir / self.output_files[1]).read_text(encoding="utf-8", errors="replace")
        except OSError:
            return None
        return engine_error_text(text) or None

    def release(self) -> None:
        """QGIS is closing or the plugin is unloading: leave the engine running, re-attach later."""
        self._poll_timer.stop()
        self._kill_timer.stop()
        self._closed = True
        if self._process is not None:
            self._process.finished.disconnect(self._exited)
            self._process.errorOccurred.disconnect(self._failed)
            self._process.forget()
            self._process = None


class DrawingRun(EngineRun):
    """``wadi2d drawings`` on a finished run: its smooth polygons and depth picture, made when a map sheet needs them.

    It reports in the run's ``products.jsonl``, stops on the run's stop file, and writes its output beside the run's
    own, which stays as the run left it; nor does it take the run's place in ``plugin_run.json``.
    """

    progress_file = PRODUCTS_LOG
    output_files = (DRAWINGS_STDOUT, DRAWINGS_STDERR)

    def start_drawing(self, run_dir: Path | str) -> None:
        (Path(run_dir) / self.progress_file).unlink(missing_ok=True)  # an older one would replay as this one's events
        self.start("", run_dir, "", None)

    def _fresh_state(self, _out: Path, t_end: float | None):
        return RunState(t_end=t_end, product_stage="smooth")  # the drawing's words from the start, not a run's clock

    def _drain(self) -> None:
        for event in self._tail.poll():
            self.state.apply(event)
            self.received.emit(event)
        self.state.product_stage = "smooth"  # to its end too: its "done" would leave a run's clock at 0 h 00 min
        self.updated.emit(self.state)

    def _arguments(self, job: Path | str, out: Path, resume: bool) -> list[str]:
        return drawings_args(out)

    def _started(self) -> None:
        self.pid = int(self._process.processId())


class StudyRun(EngineRun):
    """A depth-area study: one engine process that makes one run after another, each in its own folder.

    The study's progress file says which run it is on; the state reads that run's own file too. Stop works as for a
    run: the run in progress finishes its step and writes its maps, and the study ends with no table.
    """

    def _fresh_state(self, out: Path, t_end: float | None):
        return StudyState(base=out, t_end=t_end)

    def _arguments(self, job: Path | str, out: Path, resume: bool) -> list[str]:
        return study_args(job, out)

    def _drain(self) -> None:
        self.state.poll_run()
        super()._drain()
