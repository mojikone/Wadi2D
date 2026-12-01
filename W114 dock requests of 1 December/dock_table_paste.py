"""W114 through the real dock: Excel's copy and paste on every table (his word of 2026-12-01), shown on Data tables:
a pattern and an ARF curve pasted as Excel copies them, kept in the project's store; and every table of the dock
answering Ctrl+V.

Run: powershell -File tests/dock/run_check.ps1 "W114 dock requests of 1 December/dock_table_paste.py" <throwaway folder> -Name w114t
"""


def scenario(h):
    from qgis.PyQt.QtCore import QEvent, Qt
    from qgis.PyQt.QtGui import QGuiApplication, QKeyEvent
    from qgis.PyQt.QtWidgets import QTableWidget

    from pathlib import Path

    h.VENV = Path(r"D:\Mojtaba\Renardet\Wadi2D\.venv\Scripts\python.exe")  # the worktree has no venv of its own
    dock = yield from h.open_dock()
    clip = QGuiApplication.clipboard()

    def ctrl_v(table):
        table.setFocus()
        for kind in (QEvent.ShortcutOverride, QEvent.KeyPress):
            QGuiApplication.sendEvent(table, QKeyEvent(kind, Qt.Key_V, Qt.ControlModifier))

    tables = dock.findChildren(QTableWidget)
    given = [t for t in tables if t.property("wadi2d_clipboard")]
    h.check("every table of the dock takes Ctrl+V", len(given) == len(tables), f"{len(given)} of {len(tables)}")

    d = dock.tables
    d.which.setCurrentIndex(d.which.findData("patterns"))
    d.new_button.click()
    name = d.current()
    d.time_units.setCurrentIndex(d.time_units.findData("minutes"))
    d.pairs.table.setCurrentCell(0, 0)
    clip.setText("Time\tDepth\r\n0:00\t0\r\n0:30\t25%\r\n1:00\t1,000\r\n")
    ctrl_v(d.pairs.table)
    kept = d.store["patterns"][name]
    h.check("a pattern pasted from Excel is kept", kept["time"][-3:] == [0.0, 30.0, 60.0] and kept["depth"][-3:] == [0.0, 25.0, 1000.0], kept)

    d.which.setCurrentIndex(d.which.findData("arf_curves"))
    d.new_button.click()
    curve = d.current()
    d.pairs.table.clearSelection()
    d.pairs.table.setCurrentCell(0, 0)
    clip.setText("10\t0.99\r\n100\t0.913\r\n1,000\t0.75\r\n")
    ctrl_v(d.pairs.table)
    rows = d.pairs.rows()
    h.check("an ARF curve pasted from Excel", rows[:3] == [(10.0, 0.99), (100.0, 0.913), (1000.0, 0.75)], rows)
    h.check("and kept in the store", curve in d.store["arf_curves"], list(d.store["arf_curves"]))
    h.widget_shot("data_tables", d)
