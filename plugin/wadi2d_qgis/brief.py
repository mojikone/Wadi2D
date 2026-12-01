# Wadi2D QGIS plugin. Copyright (C) 2026 Mojtaba.
# SPDX-License-Identifier: GPL-3.0-or-later
"""One line in the dock, the whole text in QGIS's Log Messages panel (his word of 2026-12-01: "a massive amount of
text appears, which is not useful; a simple message is enough").

A message's first sentence stays in the dock with a "Details" link when there was more; the whole message goes to
the Wadi2D tab of the Log Messages panel, which the link opens. Nothing is lost: a refusal's other reasons, the
file Suggest wrote, the counts, are all in the log. :func:`first_line` is plain Python; :func:`tell` is Qt.
"""

from __future__ import annotations

import html
import re

LOG_TAG = "Wadi2D"
LIMIT = 160
"""The longest line kept in the dock, in characters; a longer first sentence is cut at a word."""
FULL = "wadi2d_full_text"
"""The label's property that keeps the whole message, for code that reads a label's words back."""
DETAILS = "details"
_SENTENCE_END = re.compile(r"(?<=[.!?])\s+(?=[A-Z\"'(])")


def first_line(text: str, limit: int = LIMIT) -> tuple[str, bool]:
    """The first sentence of ``text``, cut at a word under ``limit``; and whether anything was left out."""
    text = " ".join(str(text or "").split())
    if not text:
        return "", False
    head = _SENTENCE_END.split(text, maxsplit=1)[0]
    if len(head) > limit:
        cut = head[:limit].rsplit(" ", 1)[0].rstrip(",;:")
        head = cut + "…"
    return head, head != text


def tell(label, text: str, tone: str | None = None) -> None:
    """``text`` into ``label`` as one line with a Details link when there is more, and whole into the log."""
    from qgis.core import Qgis, QgsMessageLog
    from qgis.PyQt.QtCore import Qt

    line, more = first_line(text)
    label.setProperty(FULL, str(text or ""))
    if not label.property("wadi2d_brief"):
        label.setProperty("wadi2d_brief", True)
        label.setTextFormat(Qt.RichText)
        label.setTextInteractionFlags(Qt.TextSelectableByMouse | Qt.LinksAccessibleByMouse)
        label.linkActivated.connect(lambda _link: open_log())
    shown = html.escape(line, quote=False) + (f' <a href="{DETAILS}">Details</a>' if more else "")
    label.setText(shown)
    if more:
        label.setToolTip("The whole message is in View > Panels > Log Messages, tab Wadi2D")
    if text:
        level = Qgis.Warning if tone == "bad" else Qgis.Info
        QgsMessageLog.logMessage(str(text), LOG_TAG, level, notifyUser=False)


def full_text(label) -> str:
    """The whole message a label was told, or its plain text for one never told through :func:`tell`."""
    held = label.property(FULL)
    return str(held) if held is not None else label.text()


def open_log() -> None:
    """The Log Messages panel, opened on the Wadi2D tab where QGIS allows it."""
    try:
        from qgis.utils import iface

        iface.openMessageLog(LOG_TAG)
    except TypeError:  # QGIS before 3.36 takes no tab
        from qgis.utils import iface

        iface.openMessageLog()
    except Exception:  # no interface (tests): nothing to open
        pass


__all__ = ["LOG_TAG", "first_line", "full_text", "open_log", "tell"]
