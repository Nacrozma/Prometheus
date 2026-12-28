"""Cockpit: one screen that shows what Prometheus is doing right now and lets you command or stop it.

It is a front for the existing engine, not a second one. Commands go through the Companion's conversation,
worker and approval gate (`CompanionPage.send`, `.interrupt`), so every rule there (approval cards, denied
tools, Forge mission limits) applies unchanged. What the Cockpit adds is presentation and one deliberate
control: Interrupt, which stops the reply, the tool loop, speech and the microphone, and sends E-STOP to the
arm controller when a link is open (Settings → Cockpit can turn that last part off).

Layout (the mockup in docs/redesign/prototypes/command-cockpit/): telemetry on the left, the solar
reactor (or the spatial workspace) in the centre, the event feed on the right, the command dock below.
Everything shown comes from real sources: app/services/telemetry.py (psutil, the router, the arm link),
app/services/cockpit.py (the session's events, the reactor states, the spatial layout) and the stores.
"""

from __future__ import annotations

import re
import time
from typing import Any, Callable, Dict, List, Optional

from PyQt6.QtCore import QPointF, QRectF, QSize, Qt, QTimer, pyqtSignal
from PyQt6.QtGui import QColor, QFont, QKeySequence, QPainter, QPen, QRadialGradient, QShortcut
from PyQt6.QtWidgets import (QFrame, QGraphicsItem, QGraphicsObject, QGraphicsScene, QGraphicsView, QHBoxLayout, QLabel,
                             QLineEdit, QPushButton, QSizePolicy, QStackedWidget, QVBoxLayout, QWidget)

from ...services import cockpit as C
from ...services.telemetry import Telemetry
from .. import icons
from .. import theme as T
from ..widgets import Page

MONO = T.FONT_MONO
#: reactor ring colour per state tone (app/services/cockpit.py STATES)
TONE_COLOR = {"accent": T.ACCENT, "highlight": T.HIGHLIGHT, "amber": T.SECONDARY_ACCENT, "warn": T.WARN, "err": T.ERR, "neutral": T.TEXT_SECONDARY}
#: event-feed label colour per event tone
EVENT_COLOR = {"accent": T.ACCENT, "highlight": T.HIGHLIGHT, "ok": T.OK, "warn": T.WARN, "err": T.ERR, "neutral": T.TEXT_SECONDARY, "amber": T.SECONDARY_ACCENT}
NAV_TEXT = "#C9CCD6"


def _plain(md: str) -> str:
    """Markdown reply → one readable paragraph for the Latest reply panel."""
    t = re.sub(r"```.*?```", " [code] ", md or "", flags=re.S)
    t = re.sub(r"`([^`]*)`", r"\1", t)
    t = re.sub(r"!\[[^\]]*\]\([^)]*\)", "", t)
    t = re.sub(r"\[([^\]]*)\]\([^)]*\)", r"\1", t)
    t = re.sub(r"(\*{1,3}|_{1,3})(?=\S)(.+?)(?<=\S)\1", r"\2", t)          # bold / italics, before bullets
    t = re.sub(r"^\s*(?:#{1,6}|>+|[-*+]|\d+[.)])\s+", "", t, flags=re.M)   # headings, quotes, list markers
    return " ".join(t.split())


def _css_px(px: int, colour: str = "", weight: int = 0, mono: bool = False, spacing: float = 0.0) -> str:
    s = f"font-size: {px}px;"
    if colour:
        s += f" color: {colour};"
    if weight:
        s += f" font-weight: {weight};"
    if mono:
        s += f" font-family: {MONO};"
    if spacing:
        s += f" letter-spacing: {spacing}em;"
    return s


def _lbl(text: str = "", px: int = 12, colour: str = T.TEXT_SECONDARY, weight: int = 0, mono: bool = False, spacing: float = 0.0, wrap: bool = False) -> QLabel:
    w = QLabel(text)
    w.setStyleSheet(_css_px(px, colour, weight, mono, spacing) + " background: transparent;")
    w.setWordWrap(wrap)
    return w


# ================================================================================================ reactor
def paint_rings(p: QPainter, cx: float, cy: float, D: float, ring: str, busy_angle: Optional[float], level: Optional[float]) -> None:
    """The reactor's rings, in the mockup's 400-unit geometry scaled to D: two quiet frame rings, a dashed ring
    in the state colour, a turning arc while a reply or tool runs, and a level ring that follows the real
    microphone or playback level while listening or speaking (just outside the sun's corona, so it reads)."""
    k = D / 400.0
    p.save()
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.setBrush(Qt.BrushStyle.NoBrush)
    p.setPen(QPen(QColor(T.BORDER), 1))
    p.drawEllipse(QPointF(cx, cy), 194 * k, 194 * k)
    p.setPen(QPen(QColor(T.BORDER_STRONG), 1))
    p.drawEllipse(QPointF(cx, cy), 168 * k, 168 * k)
    c = QColor(ring)
    c.setAlphaF(0.35)
    pen = QPen(c, 1)
    pen.setDashPattern([2, 9])
    p.setPen(pen)
    p.drawEllipse(QPointF(cx, cy), 182 * k, 182 * k)
    if busy_angle is not None:
        pen = QPen(QColor(ring), max(2.0, 3 * k))
        pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        p.setPen(pen)
        r = 176 * k
        p.drawArc(QRectF(cx - r, cy - r, 2 * r, 2 * r), int(-busy_angle * 16), int(-39 * 16))
    if level is not None:
        lv = max(0.0, min(1.0, level))
        c = QColor(ring)
        c.setAlphaF(0.35 + 0.6 * lv)
        pen = QPen(c, max(3.0, (4 + 9 * lv) * k))
        pen.setDashPattern([0.6, 1.0, 1.2, 0.8, 0.4, 1.2, 1.6, 0.8, 0.6, 1.4, 1.0, 1.0])
        p.setPen(pen)
        p.drawEllipse(QPointF(cx, cy), 175 * k, 175 * k)
    p.restore()


class _RingLayer(QWidget):
    """Transparent layer over the shader sun that draws the rings (the shader draws the sun only)."""

    def __init__(self, reactor: "Reactor", parent: QWidget):
        super().__init__(parent)
        self.reactor = reactor
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.setAttribute(Qt.WidgetAttribute.WA_NoSystemBackground)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)

    def paintEvent(self, _e) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        w, h = self.width(), self.height()
        # the shader draws a full square (its starfield); fade its edges into the page so only the round
        # reactor is seen, as in the mockup
        g = QRadialGradient(QPointF(w / 2, h / 2), min(w, h) * 0.5)
        bg = QColor(T.BG)
        clear = QColor(bg)
        clear.setAlpha(0)
        g.setColorAt(0.0, clear)
        g.setColorAt(0.80, clear)
        g.setColorAt(0.97, bg)
        g.setColorAt(1.0, bg)
        p.fillRect(self.rect(), g)
        self.reactor.paint_overlay(p, w, h)
        p.end()


class Reactor(QWidget):
    BUSY_MS = 33
    IDLE_MS = 83
    """The solar reactor: the app's own sun (the GLSL SolarAvatar when OpenGL 3.3 is available, else the
    painted sun) inside rings that show the real state. It animates only while visible, busy or hearing
    audio, and not under Reduce motion."""

    SUN = 0.28          # photosphere radius / box size (the mockup's 56 % disc)

    def __init__(self, size: int = 400, parent: Optional[QWidget] = None, use_gl: Optional[bool] = None):
        super().__init__(parent)
        self.D = size
        self.setFixedSize(size, size)
        self.state = "idle"
        self.ring = T.ACCENT
        self.solar = "IDLE"
        self.level = 0.0
        self.reduced = False
        self.angle = 0.0
        self._t0 = time.perf_counter()
        self.avatar = None
        self.overlay = None
        if use_gl is None:
            from .companion import _gl_available

            use_gl = _gl_available()
        if use_gl:
            try:
                from ..solar import SolarAvatar

                self.avatar = SolarAvatar(self)
                self.avatar.disc_scale = 0.78
                self.avatar.setGeometry(self.rect())
                self.overlay = _RingLayer(self, self.avatar)
                self.overlay.setGeometry(self.avatar.rect())
            except Exception:
                self.avatar = None
        self.setAccessibleName("Prometheus, the solar reactor")
        self.timer = QTimer(self)
        self.timer.setInterval(33)
        self.timer.timeout.connect(self._tick)

    def set_size(self, size: int) -> None:
        if size == self.D:
            return
        self.D = size
        self.setFixedSize(size, size)
        if self.avatar is not None:
            self.avatar.setGeometry(self.rect())
            self.overlay.setGeometry(self.avatar.rect())
        self.update()

    def set_state(self, info: Dict[str, Any]) -> None:
        self.state, self.solar = info["state"], info["solar"]
        self.ring = TONE_COLOR.get(info["tone"], T.ACCENT)
        if self.avatar is not None:
            self.avatar.set_semantic(self.solar)
        self.setAccessibleDescription(info["name"].capitalize())
        self._sync()
        self._repaint()

    def set_level(self, level: float) -> None:
        self.level = max(0.0, min(1.0, float(level)))
        if self.avatar is not None:
            self.avatar.set_audio_level(self.level)
        if self.reduced:
            self._repaint()

    def set_reduced_motion(self, reduced: bool) -> None:
        self.reduced = reduced
        if self.avatar is not None:
            self.avatar.set_reduced_motion(reduced)
        self._sync()
        self._repaint()

    def set_paused(self, paused: bool) -> None:
        if self.avatar is not None:
            self.avatar.set_paused(paused)
        self._sync(paused)

    def animating(self) -> bool:
        return self.timer.isActive()

    def _wants_motion(self) -> bool:
        return self.state in C.BUSY or self.state in ("listening", "speaking") or self.avatar is None

    def _sync(self, paused: bool = False) -> None:
        if not paused and not self.reduced and self.isVisible() and self._wants_motion():
            # busy rings turn at 30 fps; the painted idle sun only drifts, so 12 fps is enough there
            busy = self.state in C.BUSY or self.state in ("listening", "speaking")
            interval = self.BUSY_MS if busy else self.IDLE_MS
            if self.timer.interval() != interval:
                self.timer.setInterval(interval)
            if not self.timer.isActive():
                self.timer.start()
        else:
            self.timer.stop()

    def _tick(self) -> None:
        self.angle = (self.angle + 3.6) % 360
        if self.state not in ("listening", "speaking"):
            self.level *= 0.85
        self._repaint()

    def _repaint(self) -> None:
        if self.overlay is not None:
            self.overlay.update()
        self.update()

    def showEvent(self, e) -> None:
        self._sync()
        super().showEvent(e)

    def hideEvent(self, e) -> None:
        self.timer.stop()
        super().hideEvent(e)

    def paint_overlay(self, p: QPainter, w: float, h: float) -> None:
        busy = self.state in ("thinking", "working", "approval")
        audio = self.state in ("listening", "speaking")
        paint_rings(p, w / 2, h / 2, min(w, h), self.ring, (self.angle if not self.reduced else 300.0) if busy else None,
                    self.level if audio else None)

    def paintEvent(self, _e) -> None:
        if self.avatar is not None:
            return
        from ..sun import paint_solar

        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        w, h = self.width(), self.height()
        t = 0.0 if self.reduced else time.perf_counter() - self._t0
        R = min(w, h) * self.SUN * (1 + 0.03 * (self.level if self.state in ("listening", "speaking") else 0.0))
        paint_solar(p, QPointF(w / 2, h / 2), R, self.solar, t, self.level if self.state in ("listening", "speaking") else 0.0)
        self.paint_overlay(p, w, h)
        p.end()


# ================================================================================================ telemetry
class TelemetryRow(QFrame):
    def __init__(self, key: str, parent: Optional[QWidget] = None):
        super().__init__(parent)
        self.key = key
        self.setObjectName("cockpitTele")
        lay = QVBoxLayout(self)
        lay.setContentsMargins(10, 8, 10, 8)
        lay.setSpacing(3)
        top = QHBoxLayout()
        top.setSpacing(8)
        self.name = _lbl("", 12)
        top.addWidget(self.name)
        top.addStretch(1)
        self.value = _lbl("", 17, T.TEXT, mono=True)
        self.value.setTextFormat(Qt.TextFormat.RichText)
        top.addWidget(self.value)
        lay.addLayout(top)
        self.bar = _Bar()
        lay.addWidget(self.bar)
        self.source = _lbl("", 11)
        self.source.setWordWrap(True)
        lay.addWidget(self.source)
        self.compact = False

    def show_reading(self, r: Dict[str, Any], compact: bool = False) -> None:
        self.name.setText(r["label"])
        unit = r["detail"] if r["key"] == "memory" and r["available"] else r["unit"]
        small = not r["available"] or r["key"] in ("arm", "gpu") or (r["key"] == "provider" and not r["text"])
        size = 14 if compact else (13 if small else 17)
        colour = T.WARN if r["warn"] else (T.TEXT_SECONDARY if small else T.TEXT)
        text = r["text"] or "—"
        u = f'<span style="font-size: 11px; color: {T.TEXT_SECONDARY};"> {unit}</span>' if unit and r["available"] and r["key"] not in ("provider", "arm") else ""
        self.value.setText(f'<span style="font-size: {size}px; color: {colour};">{_esc(text)}</span>{u}')
        self.bar.setVisible(r["available"] and r["percent"] is not None and r["key"] in ("cpu", "memory", "disk", "battery"))
        if self.bar.isVisible():
            self.bar.set(r["percent"] / 100.0, T.WARN if r["warn"] else T.BRONZE if r["key"] == "disk" else T.ACCENT)
        every = r["interval_s"]
        when = f"every {every:.0f} s" if every < 600 else "checked at start"
        if not r["available"]:
            src = r["reason"]
        elif r["key"] == "provider":
            src = r["detail"]
        elif r["key"] == "arm":
            src = r["detail"] or r["source"]
        elif r["key"] == "disk":
            src = f"{r['source']} · {when}"
        else:
            src = f"{r['source']} · {when}"
        self.source.setText(src)
        self.source.setVisible(not compact)
        self.setProperty("warn", bool(r["warn"]))
        self.setStyleSheet(f"#cockpitTele {{ background: {T.SURFACE}; border: 1px solid {T.BORDER_WARM if r['warn'] else T.RAISED}; border-radius: 10px; }}")
        tip = f"{r['label']}: {text} {unit}".strip() + f"\nSource: {r['source']}\nRefreshed {when}" + (f"\nUnavailable: {r['reason']}" if not r["available"] else "")
        self.setToolTip(tip)
        self.setAccessibleName(f"{r['label']} {text} {unit}".strip())


def _esc(s: str) -> str:
    return s.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


class _Bar(QWidget):
    def __init__(self):
        super().__init__()
        self.setFixedHeight(4)
        self.frac, self.colour = 0.0, T.ACCENT

    def set(self, frac: float, colour: str) -> None:
        self.frac, self.colour = max(0.0, min(1.0, frac)), colour
        self.update()

    def paintEvent(self, _e) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(T.RAISED))
        p.drawRoundedRect(QRectF(0, 0, self.width(), 4), 2, 2)
        p.setBrush(QColor(self.colour))
        p.drawRoundedRect(QRectF(0, 0, self.width() * self.frac, 4), 2, 2)
        p.end()


class TelemetryPanel(QWidget):
    ORDER = ("cpu", "memory", "process", "disk", "network", "provider", "arm", "battery", "gpu")

    def __init__(self, telemetry: Telemetry, parent: Optional[QWidget] = None):
        super().__init__(parent)
        self.t = telemetry
        self.setObjectName("cockpitColumn")
        lay = QVBoxLayout(self)
        lay.setContentsMargins(16, 16, 16, 12)
        lay.setSpacing(10)
        head = QHBoxLayout()
        head.addWidget(_lbl("TELEMETRY", 11, T.TEXT_SECONDARY, 600, spacing=0.12))
        head.addStretch(1)
        self.live = _lbl("live · this computer", 11)
        head.addWidget(self.live)
        lay.addLayout(head)
        self.rows: Dict[str, TelemetryRow] = {}
        for k in self.ORDER:
            row = TelemetryRow(k)
            self.rows[k] = row
            lay.addWidget(row)
        lay.addStretch(1)
        self.compact = False

    def set_compact(self, compact: bool) -> None:
        self.compact = compact
        self.live.setText("live" if compact else "live · this computer")
        self.show_all()

    def show_all(self) -> None:
        snap = {r["key"]: r for r in self.t.snapshot()}
        shown = 0
        limit = 6 if self.compact else 8
        for k in self.ORDER:
            r = snap[k]
            row = self.rows[k]
            # battery: only on computers that have one (a desktop shows nothing rather than "no battery")
            want = not (k == "battery" and not r["available"]) and shown < limit
            row.setVisible(want)
            if want:
                row.show_reading(r, self.compact)
                shown += 1

    def update_keys(self, keys: List[str]) -> None:
        if keys:
            self.show_all()


# ================================================================================================ event feed
class EventFeedView(QWidget):
    LABELS = (("all", "All"), ("tools", "Tools"), ("approvals", "Approvals"), ("system", "System"))

    def __init__(self, feed: C.EventFeed, parent: Optional[QWidget] = None):
        super().__init__(parent)
        self.feed = feed
        self.group = "all"
        self.setObjectName("cockpitColumn")
        lay = QVBoxLayout(self)
        lay.setContentsMargins(14, 16, 14, 12)
        lay.setSpacing(10)
        head = QHBoxLayout()
        head.addWidget(_lbl("EVENTS", 11, T.TEXT_SECONDARY, 600, spacing=0.12))
        head.addStretch(1)
        head.addWidget(_lbl("newest first", 11))
        lay.addLayout(head)
        chip_box = QVBoxLayout()
        chip_box.setSpacing(6)
        chips = QHBoxLayout()
        chips.setSpacing(6)
        self.chips2 = QHBoxLayout()
        self.chips2.setSpacing(6)
        self.chips_row1 = chips
        self.chips: Dict[str, QPushButton] = {}
        for key, text in self.LABELS:
            b = QPushButton(text)
            b.setCheckable(True)
            b.setObjectName("cockpitChip")
            b.setCursor(Qt.CursorShape.PointingHandCursor)
            b.setAccessibleName(f"Show {text.lower()} events")
            b.clicked.connect(lambda _=False, k=key: self.set_group(k))
            self.chips[key] = b
            chips.addWidget(b)
        chips.addStretch(1)
        self.chips2.addStretch(1)
        chip_box.addLayout(chips)
        chip_box.addLayout(self.chips2)
        lay.addLayout(chip_box)
        from PyQt6.QtWidgets import QScrollArea

        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setFrameShape(QFrame.Shape.NoFrame)
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.scroll.setStyleSheet("QScrollArea { background: transparent; } QScrollArea > QWidget > QWidget { background: transparent; }")
        self.list_host = QWidget()
        self.list = QVBoxLayout(self.list_host)
        self.list.setContentsMargins(0, 0, 0, 0)
        self.list.setSpacing(0)
        self.scroll.setWidget(self.list_host)
        lay.addWidget(self.scroll, 1)
        self.empty = _lbl("Nothing has happened in this session yet. Messages, tools, approvals, reminders and the arm link appear here as they happen.", 12, wrap=True)
        self.list.addWidget(self.empty)
        self.list.addStretch(1)
        self.rows: List[QWidget] = []
        feed.listeners.append(lambda _e: self.render())
        self.set_group("all")

    def set_group(self, group: str) -> None:
        self.group = group
        for k, b in self.chips.items():
            b.setChecked(k == group)
        self.render()

    def visible_count(self) -> int:
        return len(self.rows)

    def set_compact(self, compact: bool) -> None:
        """Narrow column: the last chip moves to a second row instead of being cut off (the mockup's
        minimum-size layout)."""
        b = self.chips["system"]
        (self.chips_row1 if compact else self.chips2).removeWidget(b)
        if compact:
            self.chips2.insertWidget(0, b)
        else:
            self.chips_row1.insertWidget(3, b)

    def render(self) -> None:
        for r in self.rows:
            self.list.removeWidget(r)
            r.deleteLater()
        self.rows = []
        items = self.feed.items(self.group, limit=40)
        self.empty.setVisible(not items)
        if not items:
            self.empty.setText("Nothing has happened in this session yet. Messages, tools, approvals, reminders and the arm link appear here as they happen."
                               if self.group == "all" else f"No {dict(self.LABELS)[self.group].lower()} events in this session yet.")
        for i, e in enumerate(items):
            row = QFrame()
            row.setObjectName("cockpitEvent")
            h = QHBoxLayout(row)
            h.setContentsMargins(6, 8, 6, 8)
            h.setSpacing(10)
            t = _lbl(e["time"], 11, T.TEXT_SECONDARY, mono=True)
            t.setAlignment(Qt.AlignmentFlag.AlignTop)
            h.addWidget(t, 0, Qt.AlignmentFlag.AlignTop)
            v = QVBoxLayout()
            v.setSpacing(2)
            v.addWidget(_lbl(e["label"] + (f"  ×{e['count']}" if e["count"] > 1 else ""), 11, EVENT_COLOR.get(e["tone"], T.TEXT_SECONDARY), 600, spacing=0.06))
            body = _lbl(e["text"], 13, T.TEXT, wrap=True)
            v.addWidget(body)
            h.addLayout(v, 1)
            row.setToolTip(e["detail"] or e["text"])
            row.setAccessibleName(f"{e['time']} {e['label']}: {e['text']}")
            self.list.insertWidget(i, row)
            self.rows.append(row)



# ================================================================================================ spatial
CLUSTER_COLOR = {"conversations": T.ACCENT, "projects": T.SECONDARY_ACCENT, "reminders": T.HIGHLIGHT, "experiments": T.OK, "memory": NAV_TEXT}
#: default places, as fractions of the view (the mockup's layout); (x, y, width)
CLUSTER_HOME = {"conversations": (0.05, 0.07, 0.30), "projects": (0.65, 0.07, 0.30), "reminders": (0.05, 0.62, 0.30),
                "experiments": (0.65, 0.62, 0.30), "memory": (0.38, 0.60, 0.24)}


class ClusterItem(QGraphicsObject):
    moved = pyqtSignal(str)
    opened = pyqtSignal(dict)
    CARD_H = 40

    def __init__(self, cluster: Dict[str, Any], width: float):
        super().__init__()
        self.c = cluster
        self.w = width
        self.setFlag(QGraphicsItem.GraphicsItemFlag.ItemIsMovable, True)
        self.setFlag(QGraphicsItem.GraphicsItemFlag.ItemSendsGeometryChanges, True)
        self.setCursor(Qt.CursorShape.OpenHandCursor)
        self.hint = f"{cluster['title'].title()}: drag to arrange, double-click an item to open it"
        self.setToolTip(self.hint)
        self.setAcceptHoverEvents(True)
        self._press = None

    def rows(self) -> List[Dict[str, Any]]:
        if self.c["error"]:
            return [{"text": "Could not read this store", "meta": self.c["error"], "kind": "", "error": True}]
        return self.c["items"] or [{"text": "Nothing here yet", "meta": "", "kind": "", "empty": True}]

    def boundingRect(self) -> QRectF:
        return QRectF(0, 0, self.w, 22 + len(self.rows()) * (self.CARD_H + 4))

    def paint(self, p: QPainter, _opt, _w=None) -> None:
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        f = QFont(p.font())
        f.setPixelSize(11)
        f.setWeight(QFont.Weight.DemiBold)
        f.setLetterSpacing(QFont.SpacingType.PercentageSpacing, 112)
        p.setFont(f)
        p.setPen(QColor(CLUSTER_COLOR.get(self.c["key"], T.ACCENT)))
        p.drawText(QRectF(0, 0, self.w, 16), Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter, f"{self.c['title']} · {self.c['count']}")
        y = 22.0
        for r in self.rows():
            rect = QRectF(0.5, y + 0.5, self.w - 1, self.CARD_H - 1)
            p.setPen(QPen(QColor(T.BORDER), 1))
            p.setBrush(QColor(T.SURFACE))
            p.drawRoundedRect(rect, 8, 8)
            f1 = QFont(p.font())
            f1.setPixelSize(12)
            f1.setWeight(QFont.Weight.Normal)
            f1.setLetterSpacing(QFont.SpacingType.PercentageSpacing, 100)
            p.setFont(f1)
            p.setPen(QColor(T.WARN if r.get("error") else T.TEXT_SECONDARY if r.get("empty") else T.TEXT))
            fm = p.fontMetrics()
            p.drawText(QRectF(10, y + 5, self.w - 20, 16), Qt.AlignmentFlag.AlignLeft, fm.elidedText(r["text"], Qt.TextElideMode.ElideRight, int(self.w - 20)))
            if r.get("meta"):
                f2 = QFont(f1)
                f2.setPixelSize(11)
                p.setFont(f2)
                p.setPen(QColor(T.TEXT_SECONDARY))
                fm2 = p.fontMetrics()
                p.drawText(QRectF(10, y + 21, self.w - 20, 14), Qt.AlignmentFlag.AlignLeft, fm2.elidedText(r["meta"], Qt.TextElideMode.ElideRight, int(self.w - 20)))
            y += self.CARD_H + 4

    def row_at(self, pos: QPointF) -> Optional[Dict[str, Any]]:
        if pos.y() < 22:
            return None
        i = int((pos.y() - 22) // (self.CARD_H + 4))
        rows = self.rows()
        return rows[i] if 0 <= i < len(rows) and rows[i].get("kind") else None

    def hoverMoveEvent(self, e) -> None:
        # long titles are elided on the card; the tooltip carries the whole text
        r = self.row_at(e.pos())
        self.setToolTip("\n".join(x for x in (r["text"], r.get("meta", "")) if x) + "\n\nDouble-click to open" if r else self.hint)
        super().hoverMoveEvent(e)

    def mousePressEvent(self, e) -> None:
        self._press = self.pos()
        self.setCursor(Qt.CursorShape.ClosedHandCursor)
        super().mousePressEvent(e)

    def mouseReleaseEvent(self, e) -> None:
        super().mouseReleaseEvent(e)
        self.setCursor(Qt.CursorShape.OpenHandCursor)
        if self._press is not None and self.pos() != self._press:
            self.moved.emit(self.c["key"])
        self._press = None

    def mouseDoubleClickEvent(self, e) -> None:
        r = self.row_at(e.pos())
        if r is not None:
            self.opened.emit(r)


class SpatialView(QGraphicsView):
    """The spatial workspace: the five stores around the sun, each a cluster you can drag; where you put
    them is kept in the data folder (cockpit_spatial.json). Double-click an item to open it."""

    def __init__(self, layout: C.SpatialLayout, on_open: Callable[[dict], None], parent: Optional[QWidget] = None):
        super().__init__(parent)
        self.layout_store = layout
        self.on_open = on_open
        self.scene_ = QGraphicsScene(self)
        self.setScene(self.scene_)
        self.setRenderHint(QPainter.RenderHint.Antialiasing)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setFrameShape(QFrame.Shape.NoFrame)
        self.setObjectName("cockpitSpatial")
        self.setAccessibleName("Spatial workspace")
        self.setStyleSheet("background: transparent;")
        self.items_: Dict[str, ClusterItem] = {}
        self.data: List[Dict[str, Any]] = []

    def set_data(self, clusters: List[Dict[str, Any]]) -> None:
        self.data = clusters
        self._build()

    def _build(self) -> None:
        self.scene_.clear()
        self.items_ = {}
        W, H = max(1, self.viewport().width()), max(1, self.viewport().height())
        self.scene_.setSceneRect(0, 0, W, H)
        for c in self.data:
            fx, fy, fw = CLUSTER_HOME.get(c["key"], (0.4, 0.4, 0.24))
            item = ClusterItem(c, max(150.0, W * fw))
            saved = self.layout_store.get(c["key"])
            if saved is not None:
                fx, fy = saved
            h = item.boundingRect().height()
            if saved is None and fy > 0.5 and c["key"] != "memory":
                fy = (H * 0.93 - h) / H          # bottom clusters sit on the bottom edge like the mockup
            item.setPos(self._clamp(fx * W, fy * H, item))
            item.moved.connect(self._moved)
            item.opened.connect(self.on_open)
            self.scene_.addItem(item)
            self.items_[c["key"]] = item

    def _clamp(self, x: float, y: float, item: ClusterItem) -> QPointF:
        W, H = self.viewport().width(), self.viewport().height()
        br = item.boundingRect()
        return QPointF(max(4.0, min(x, W - br.width() - 4)), max(4.0, min(y, H - br.height() - 26)))

    def _moved(self, key: str) -> None:
        item = self.items_.get(key)
        if item is None:
            return
        item.setPos(self._clamp(item.pos().x(), item.pos().y(), item))
        W, H = max(1, self.viewport().width()), max(1, self.viewport().height())
        self.layout_store.set(key, item.pos().x() / W, item.pos().y() / H)

    def reset_layout(self) -> None:
        self.layout_store.reset()
        self._build()

    def resizeEvent(self, e) -> None:
        super().resizeEvent(e)
        if self.data:
            self._build()

    def drawBackground(self, p: QPainter, rect: QRectF) -> None:
        W, H = self.viewport().width(), self.viewport().height()
        c = QPointF(W * 0.5, H * 0.48)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        g = QRadialGradient(c, max(W, H) * 0.6)
        g.setColorAt(0.0, QColor(244, 181, 44, 23))
        g.setColorAt(1.0, QColor(8, 9, 14, 0))
        p.fillRect(rect, g)
        pen = QPen(QColor(T.BORDER), 1)
        pen.setDashPattern([2, 8])
        p.setPen(pen)
        p.setBrush(Qt.BrushStyle.NoBrush)
        for r in (120, 230):
            p.drawEllipse(c, r, r)
        from ..sun import paint_solar

        paint_solar(p, c, 34 * 0.92, "IDLE", 0.0, 0.0, rays=False)
        f = QFont(p.font())
        f.setPixelSize(11)
        p.setFont(f)
        p.setPen(QColor(T.TEXT_SECONDARY))
        p.drawText(QRectF(14, H - 24, W - 28, 16), Qt.AlignmentFlag.AlignLeft, "Drag to arrange · double-click opens · positions are kept on this computer")


# ================================================================================================ dock
class DropZone(QFrame):
    dropped = pyqtSignal(str)
    EMPTY_NOTE = "Its path is added; nothing runs"
    EMPTY_NOTE_SHORT = "Path only; nothing runs"

    def __init__(self, parent: Optional[QWidget] = None):
        super().__init__(parent)
        self.setAcceptDrops(True)
        self.setObjectName("cockpitDrop")
        self.setFixedWidth(220)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(10, 6, 10, 6)
        lay.setSpacing(2)
        self.title = _lbl("", 12, T.TEXT)
        self.note = _lbl("", 11)
        self._texts = ("Drop a file here", self.EMPTY_NOTE)
        lay.addWidget(self.title)
        lay.addWidget(self.note)
        self.ref: Optional[Dict[str, Any]] = None
        self.cleared = None                      # called when the reference is removed (double-click)
        self.setAccessibleName("Drop a file here: its path is added to the command, the file is not opened or run")
        self.show_ref(None)

    def _style(self, hot: bool) -> None:
        border = T.ACCENT if hot else (T.BORDER_WARM if self.ref else T.BORDER_STRONG)
        self.setStyleSheet(f"#cockpitDrop {{ border: 1px dashed {border}; border-radius: 10px; background: {'rgba(244,181,44,0.06)' if hot else 'transparent'}; }}")

    def show_ref(self, ref: Optional[Dict[str, Any]]) -> None:
        self.ref = ref if ref and ref.get("ok") else None
        if ref is None:
            self._texts = ("Drop a file here", self.EMPTY_NOTE)
            self.setToolTip("Drop a file here: its path goes with your next command. The file is not opened or run.")
        elif not ref.get("ok"):
            self._texts = (ref["name"], ref["message"])
            self.setToolTip(f"{ref['name']}: {ref['message']}")
        else:
            self._texts = (f"{ref['name']} · {ref['text']}", ref["note"])
            self.setToolTip(f"{ref['path']}\nSent as a path with your next command; the file is not opened or run.\nDouble-click to remove it.")
        self._fit()
        self._style(False)

    def _chrome(self) -> int:
        m = self.layout().contentsMargins()
        return m.left() + m.right() + 2 * self.frameWidth() + 2      # margins, frame, the dashed border

    def compact_width(self) -> int:
        """At least 150 px, and wide enough for the short note in this platform's font (Windows' is wider)."""
        self.note.ensurePolished()
        return max(150, min(220, self.note.fontMetrics().horizontalAdvance(self.EMPTY_NOTE_SHORT) + self._chrome() + 2))

    def _fit(self) -> None:
        """Fit both lines to the zone's width (it narrows in compact windows); the tooltip keeps the full text."""
        self.title.ensurePolished()
        self.note.ensurePolished()
        room = max(40, self.width() - self._chrome())
        title, note = self._texts
        if note == self.EMPTY_NOTE and self.note.fontMetrics().horizontalAdvance(note) > room:
            note = self.EMPTY_NOTE_SHORT
        self.title.setText(self.title.fontMetrics().elidedText(title, Qt.TextElideMode.ElideMiddle, room))
        self.note.setText(self.note.fontMetrics().elidedText(note, Qt.TextElideMode.ElideRight, room))

    def resizeEvent(self, e) -> None:
        super().resizeEvent(e)
        self._fit()

    def mouseDoubleClickEvent(self, e) -> None:
        if self.ref is not None:
            self.show_ref(None)
            if self.cleared:
                self.cleared()

    def dragEnterEvent(self, e) -> None:
        if e.mimeData().hasUrls() and any(u.isLocalFile() for u in e.mimeData().urls()):
            e.acceptProposedAction()
            self._style(True)

    def dragLeaveEvent(self, e) -> None:
        self._style(False)

    def dropEvent(self, e) -> None:
        for u in e.mimeData().urls():
            if u.isLocalFile():
                self.dropped.emit(u.toLocalFile())
                e.acceptProposedAction()
                break
        self._style(False)


class CommandInput(QLineEdit):
    """The command box; files dropped on it are referenced like on the drop zone."""
    dropped = pyqtSignal(str)

    def __init__(self):
        super().__init__()
        self.setAcceptDrops(True)

    def dragEnterEvent(self, e) -> None:
        if e.mimeData().hasUrls():
            e.acceptProposedAction()
        else:
            super().dragEnterEvent(e)

    def dropEvent(self, e) -> None:
        if e.mimeData().hasUrls():
            for u in e.mimeData().urls():
                if u.isLocalFile():
                    self.dropped.emit(u.toLocalFile())
                    break
            e.acceptProposedAction()
        else:
            super().dropEvent(e)


# ================================================================================================ page
class CockpitPage(Page):
    title = "Cockpit"
    subtitle = "What Prometheus is doing now, and the controls to command or stop it."
    eyebrow = "Overview"
    header = "none"
    margins = (0, 0, 0, 0)

    interrupted_signal = pyqtSignal()
    state_changed = pyqtSignal(str)

    def __init__(self, core, settings, conversations, companion, data_dir: str, arm_page=None, notifications=None,
                 open_item: Optional[Callable[[dict], None]] = None, go: Optional[Callable[[str], None]] = None,
                 telemetry: Optional[Telemetry] = None, parent: Optional[QWidget] = None, use_gl: Optional[bool] = None):
        super().__init__(core, parent)
        self.settings, self.conversations, self.companion = settings, conversations, companion
        self.arm_page = arm_page
        self.go = go or (lambda _n: None)
        self.open_item = open_item or (lambda _r: None)
        self.feed = C.EventFeed()
        self.telemetry = telemetry or Telemetry(data_dir, router_fn=lambda: core.router, arm_fn=self._arm_info)
        self.layout_store = C.SpatialLayout(data_dir)
        self.interrupted = False
        self.cstate = "idle"
        self.companion_state = getattr(companion, "state", "IDLE")
        self.busy_since: Optional[float] = None
        self.tool = ""
        self.approval_tool = ""
        self.reply = ""
        self.configured = bool(getattr(core.router, "configured", False))
        self.compact = False
        self.view = "reactor"

        root = QVBoxLayout()
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)
        self.content.addLayout(root, 1)
        main = QHBoxLayout()
        main.setContentsMargins(0, 0, 0, 0)
        main.setSpacing(0)
        root.addLayout(main, 1)

        self.tele = TelemetryPanel(self.telemetry)
        self.tele.setFixedWidth(280)
        main.addWidget(self.tele)

        # ---- centre ----
        self.centre = QWidget()
        self.centre.setObjectName("cockpitCentre")
        cv = QVBoxLayout(self.centre)
        cv.setContentsMargins(20, 12, 20, 0)
        cv.setSpacing(0)
        tabs = QHBoxLayout()
        tabs.addStretch(1)
        tab_host = QFrame()
        tab_host.setObjectName("cockpitTabs")
        th = QHBoxLayout(tab_host)
        th.setContentsMargins(3, 3, 3, 3)
        th.setSpacing(2)
        self.tab_btns: Dict[str, QPushButton] = {}
        for key, text in (("reactor", "Reactor"), ("spatial", "Spatial")):
            b = QPushButton(text)
            b.setCheckable(True)
            b.setObjectName("cockpitTab")
            b.setCursor(Qt.CursorShape.PointingHandCursor)
            b.setAccessibleName(f"{text} view")
            b.clicked.connect(lambda _=False, k=key: self.set_view(k))
            th.addWidget(b)
            self.tab_btns[key] = b
        tabs.addWidget(tab_host)
        cv.addLayout(tabs)
        self.views = QStackedWidget()
        cv.addWidget(self.views, 1)

        rv = QWidget()
        rl = QVBoxLayout(rv)
        rl.setContentsMargins(0, 0, 0, 0)
        rl.setSpacing(0)
        self.reactor = Reactor(400, use_gl=use_gl)
        rl.addWidget(self.reactor, 0, Qt.AlignmentFlag.AlignHCenter)
        st = QVBoxLayout()
        st.setSpacing(4)
        st.setContentsMargins(0, 6, 0, 0)
        self.state_name = _lbl("IDLE", 12, T.ACCENT, 600, spacing=0.22)
        self.state_line = _lbl("Ready", 15, T.TEXT)
        self.state_hint = _lbl("", 12, wrap=True)
        for w in (self.state_name, self.state_line, self.state_hint):
            w.setAlignment(Qt.AlignmentFlag.AlignHCenter)
            st.addWidget(w)
        self.state_line.setAccessibleName("Prometheus state")
        rl.addLayout(st)
        rep = QFrame()
        rep.setObjectName("cockpitReply")
        rep.setMaximumWidth(640)
        rpl = QVBoxLayout(rep)
        rpl.setContentsMargins(0, 12, 0, 0)
        rpl.setSpacing(6)
        rh = QHBoxLayout()
        rh.addWidget(_lbl("LATEST REPLY", 11, T.TEXT_SECONDARY, spacing=0.1))
        rh.addStretch(1)
        self.open_companion = QPushButton("Open in Companion")
        self.open_companion.setObjectName("cockpitLink")
        self.open_companion.setCursor(Qt.CursorShape.PointingHandCursor)
        self.open_companion.clicked.connect(lambda: self.go("Companion"))
        rh.addWidget(self.open_companion)
        rpl.addLayout(rh)
        self.reply_lbl = _lbl("", 14, T.TEXT, wrap=True)
        self.reply_lbl.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self.reply_lbl.setAlignment(Qt.AlignmentFlag.AlignTop | Qt.AlignmentFlag.AlignLeft)
        rpl.addWidget(self.reply_lbl, 1)
        rl.addSpacing(14)
        rep_row = QHBoxLayout()
        rep_row.addStretch(1)
        rep_row.addWidget(rep, 100)
        rep_row.addStretch(1)
        rl.addLayout(rep_row, 1)
        rep.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        self.reply_frame = rep
        self.views.addWidget(rv)
        self.spatial = SpatialView(self.layout_store, self.open_item)
        sp_host = QFrame()
        sp_host.setObjectName("cockpitSpatialHost")
        sph = QVBoxLayout(sp_host)
        sph.setContentsMargins(1, 1, 1, 1)
        sph.addWidget(self.spatial)
        self.views.addWidget(sp_host)
        main.addWidget(self.centre, 1)

        self.events = EventFeedView(self.feed)
        self.events.setFixedWidth(320)
        main.addWidget(self.events)

        # ---- command dock ----
        dock = QFrame()
        dock.setObjectName("cockpitDock")
        dv = QVBoxLayout(dock)
        dv.setContentsMargins(20, 10, 20, 12)
        dv.setSpacing(8)
        info = QHBoxLayout()
        info.setSpacing(14)
        self.task_lbl = _lbl("", 12)
        self.task_lbl.setTextFormat(Qt.TextFormat.RichText)
        info.addWidget(self.task_lbl)
        info.addWidget(_lbl("·", 12))
        self.approval_lbl = _lbl("No approval waiting", 12)
        info.addWidget(self.approval_lbl)
        self.review = QPushButton("Review in Companion")
        self.review.setObjectName("cockpitLink")
        self.review.setCursor(Qt.CursorShape.PointingHandCursor)
        self.review.clicked.connect(lambda: self.go("Companion"))
        info.addWidget(self.review)
        info.addStretch(1)
        self.keys_lbl = _lbl("Esc interrupts · Ctrl+Shift+Space talks", 12)
        info.addWidget(self.keys_lbl)
        dv.addLayout(info)
        row = QHBoxLayout()
        row.setSpacing(10)
        self.drop = DropZone()
        self.drop.dropped.connect(self.reference)
        self.drop.cleared = self._sync_dock
        row.addWidget(self.drop)
        self.input = CommandInput()
        self.input.setObjectName("cockpitInput")
        self.input.setFixedHeight(48)
        self.input.setPlaceholderText("Ask, command, or drop a file…")
        self.input.setAccessibleName("Command")
        self.input.returnPressed.connect(self.send)
        self.input.dropped.connect(self.reference)
        self.input.textChanged.connect(lambda _t: self._sync_dock())
        row.addWidget(self.input, 1)
        self.talk = QPushButton(icons.icon("mic", T.TEXT), " Talk")
        self.talk.setObjectName("cockpitTalk")
        self.talk.setCheckable(True)
        self.talk.setFixedHeight(48)
        self.talk.setAccessibleName("Talk: use the microphone")
        self.talk.clicked.connect(self._talk_clicked)
        row.addWidget(self.talk)
        self.send_btn = QPushButton("Send")
        self.send_btn.setObjectName("cockpitSend")
        self.send_btn.setFixedHeight(48)
        self.send_btn.clicked.connect(self.send)
        row.addWidget(self.send_btn)
        self.int_btn = QPushButton(icons.icon("stop", T.TEXT_SECONDARY), " INTERRUPT")
        self.int_btn.setObjectName("cockpitInterrupt")
        self.int_btn.setFixedHeight(48)
        self.int_btn.setAccessibleName("Interrupt: stop the reply, tools, speech and microphone")
        self.int_btn.clicked.connect(self.interrupt)
        row.addWidget(self.int_btn)
        dv.addLayout(row)
        root.addWidget(dock)

        self.setStyleSheet(self._qss())
        QShortcut(QKeySequence("Escape"), self, activated=self.interrupt, context=Qt.ShortcutContext.WidgetWithChildrenShortcut)

        # ---- wiring: real events only ----
        cp = companion
        cp.state_changed.connect(self._companion_state)
        cp.busy_changed.connect(self._busy)
        cp.activity.connect(self._activity)
        cp.tool_started.connect(self._tool_started)
        cp.tool_result.connect(self._tool_result)
        cp.approval.connect(self._approval)
        cp.reply_text.connect(self._reply)
        cp.transcribed.connect(self._transcribed)
        cp.audio_level.connect(self.reactor.set_level)
        cp.mic.toggled.connect(self._mic)
        try:
            cp.tts.speaking.connect(self._speaking)
        except Exception:
            pass
        if notifications is not None:
            self._notes = notifications
            self._seen_notes = len(notifications.items)
            notifications.listeners.append(self._notification)
        if arm_page is not None and hasattr(arm_page, "link_listeners"):
            arm_page.link_listeners.append(self._arm_link)
        self._seed()

        self.timer = QTimer(self)
        self.timer.setInterval(250)
        self.timer.timeout.connect(self._tick)
        self.set_view("reactor")
        self.telemetry.sample(force=True)
        self.tele.show_all()
        self._refresh_state()

    # ----- style -----
    def _qss(self) -> str:
        return f"""
        #cockpitColumn {{ background: {T.BG}; }}
        #cockpitCentre {{ background: {T.BG}; }}
        #cockpitReply {{ border-top: 1px solid {T.BORDER}; background: transparent; }}
        #cockpitTabs {{ background: {T.SURFACE}; border: 1px solid {T.BORDER}; border-radius: 9px; }}
        QPushButton#cockpitTab {{ height: 28px; min-height: 28px; max-height: 28px; padding: 0 12px; border-radius: 7px; border: none; font-size: 12px; background: transparent; color: {T.TEXT_SECONDARY}; }}
        QPushButton#cockpitTab:checked {{ background: rgba(244,181,44,0.14); color: {T.HIGHLIGHT}; }}
        QPushButton#cockpitChip {{ min-height: 26px; max-height: 28px; padding: 0 10px; border-radius: 13px; border: 1px solid {T.BORDER_STRONG}; background: transparent; color: {T.TEXT_SECONDARY}; font-size: 12px; }}
        QPushButton#cockpitChip:checked {{ border: 1px solid {T.BORDER_WARM}; background: rgba(244,181,44,0.12); color: {T.HIGHLIGHT}; }}
        #cockpitEvent {{ border-bottom: 1px solid {T.ELEVATED}; background: transparent; }}
        QPushButton#cockpitLink {{ border: none; background: transparent; color: {T.HIGHLIGHT}; font-size: 12px; text-decoration: underline; padding: 0; min-height: 0; }}
        QPushButton#cockpitLink:hover {{ color: {T.ACCENT_HOVER}; }}
        #cockpitDock {{ background: {T.SURFACE}; border-top: 1px solid {T.BORDER}; }}
        QLineEdit#cockpitInput {{ padding: 0 14px; border-radius: 10px; border: 1px solid {T.BORDER_STRONG}; background: {T.ELEVATED}; color: {T.TEXT}; font-size: 13px; }}
        QLineEdit#cockpitInput:focus {{ border: 1px solid {T.FOCUS}; }}
        QPushButton#cockpitTalk {{ padding: 0 16px; border-radius: 10px; border: 1px solid {T.BORDER_STRONG}; background: transparent; color: {T.TEXT}; font-size: 13px; }}
        QPushButton#cockpitTalk:checked {{ border: 1px solid {T.HIGHLIGHT}; background: rgba(247,217,139,0.12); color: {T.HIGHLIGHT}; }}
        QPushButton#cockpitTalk:disabled {{ color: {T.TEXT_FAINT}; border-color: {T.BORDER}; }}
        QPushButton#cockpitSend {{ padding: 0 20px; border-radius: 10px; border: none; background: {T.ACCENT}; color: {T.ON_ACCENT}; font-size: 13px; font-weight: 600; }}
        QPushButton#cockpitSend:hover {{ background: {T.ACCENT_HOVER}; }}
        QPushButton#cockpitSend:disabled {{ background: {T.RAISED}; color: {T.TEXT_SECONDARY}; }}
        QPushButton#cockpitInterrupt {{ padding: 0 18px; border-radius: 10px; border: 1px solid {T.BORDER_STRONG}; background: transparent; color: {T.TEXT_SECONDARY}; font-size: 13px; font-weight: 600; letter-spacing: 0.08em; }}
        QPushButton#cockpitInterrupt[live="true"] {{ border: 1px solid {T.ERR}; background: rgba(255,107,94,0.16); color: #FFB3AB; }}
        QPushButton#cockpitInterrupt[live="true"]:hover {{ background: rgba(255,107,94,0.26); }}
        #cockpitSpatialHost {{ border: 1px solid {T.RAISED}; border-radius: 12px; background: transparent; margin-top: 8px; margin-bottom: 12px; }}
        """

    # ----- layout -----
    def set_view(self, view: str) -> None:
        self.view = view if view in ("reactor", "spatial") else "reactor"
        for k, b in self.tab_btns.items():
            b.setChecked(k == self.view)
        self.views.setCurrentIndex(0 if self.view == "reactor" else 1)
        if self.view == "spatial":
            self.refresh_spatial()
        self.reactor.set_paused(self.view != "reactor" or not self.isVisible())

    def refresh_spatial(self) -> None:
        try:
            self.spatial.set_data(C.spatial_items(self.core, self.conversations))
        except Exception as e:  # the view stays; the clusters say what failed
            self.spatial.set_data([{"key": "conversations", "title": "WORKSPACE", "count": 0, "items": [], "error": f"{type(e).__name__}: {e}"}])

    def resizeEvent(self, e) -> None:
        super().resizeEvent(e)
        self._fit()

    def compact_width(self) -> int:
        """At least 150 px, and wide enough for the short note in this platform's font (Windows' is wider)."""
        return max(150, min(200, self.note.fontMetrics().horizontalAdvance(self.EMPTY_NOTE_SHORT) + 24))

    def _fit(self) -> None:
        w, h = self.width(), self.height()
        compact = w < 1000 or h < 640
        if compact != self.compact:
            self.compact = compact
            self.tele.setFixedWidth(210 if compact else 280)
            self.events.setFixedWidth(250 if compact else 320)
            self.drop.setFixedWidth(self.drop.compact_width() if compact else 220)
            self.tele.set_compact(compact)
            self.events.set_compact(compact)
            self.keys_lbl.setVisible(not compact or w >= 1000)
        dock_h = 104
        room = h - dock_h - 52 - 74 - 90          # tabs, state words, a few lines of reply
        size = int(max(200, min(400, room, self.centre.width() - 40)))
        self.reactor.set_size(size)
        if self.drop.ref:
            self.drop.show_ref(self.drop.ref)

    # ----- lifecycle -----
    def refresh(self) -> None:
        self.configured = bool(getattr(self.core.router, "configured", False))
        self.telemetry.sample(force=True)
        self.tele.show_all()
        if self.view == "spatial":
            self.refresh_spatial()
        self._refresh_state()

    def showEvent(self, e) -> None:
        super().showEvent(e)
        self.timer.start()
        self.reactor.set_paused(self.view != "reactor")
        self._fit()

    def hideEvent(self, e) -> None:
        self.timer.stop()                 # nothing is sampled while the Cockpit is not on screen
        self.reactor.set_paused(True)
        super().hideEvent(e)

    def set_reduced_motion(self, reduced: bool) -> None:
        self.reactor.set_reduced_motion(reduced)

    def set_telemetry_rate(self, slow: bool) -> None:
        for k, base in (("cpu", 1.0), ("memory", 2.0), ("process", 2.0), ("disk", 30.0), ("network", 1.0), ("provider", 2.0), ("arm", 1.0), ("battery", 30.0)):
            self.telemetry.readings[k].interval_s = base * (5 if slow else 1)
        self.tele.show_all()

    def _tick(self) -> None:
        changed = self.telemetry.sample()
        self.tele.update_keys(changed)
        conf = bool(getattr(self.core.router, "configured", False))
        if conf != self.configured:
            self.configured = conf
            self.feed.add("system", "A model provider is configured" if conf else "No provider could be configured")
            self._refresh_state()
        elif self.cstate == "thinking" and self.busy_since is not None:
            self._show_words()

    # ----- arm -----
    def _arm_info(self) -> Dict[str, Any]:
        if self.arm_page is None or not hasattr(self.arm_page, "link_status"):
            return {"connected": False}
        try:
            return self.arm_page.link_status()
        except Exception:
            return {"connected": False}

    # ----- events → state -----
    def _seed(self) -> None:
        """Start the feed with what really happened before the Cockpit opened: the last tool calls in the audit log."""
        try:
            tail = self.core.audit_tail(8)
        except Exception:
            tail = []
        for a in tail:
            try:
                ts = time.mktime(time.strptime(str(a.get("ts", ""))[:19], "%Y-%m-%dT%H:%M:%S"))
            except (ValueError, OverflowError):
                ts = None
            outcome = str(a.get("outcome", ""))
            kind, text = C.tool_event(str(a.get("tool", "tool")), "success" if outcome in ("ok", "success", "allowed") else outcome)
            self.feed.add(kind, text, str(a.get("detail", ""))[:200], at=ts)
        self.events.render()
        last = next((m for m in reversed(self.companion.messages) if m.get("role") == "assistant" and isinstance(m.get("content"), str) and m["content"].strip()), None)
        self.reply = last["content"] if last else ""

    def _companion_state(self, state: str) -> None:
        if state == self.companion_state:
            return
        self.companion_state = state
        if state in ("LISTENING", "THINKING"):
            self.interrupted = False
        if state == "ERROR":
            err = getattr(self.companion, "last_error", "") or "Something went wrong"
            self.feed.add("error", err)
        self._refresh_state()

    def _busy(self, busy: bool) -> None:
        if busy:
            self.busy_since = time.monotonic()
            self.interrupted = False
        else:
            self.busy_since = None
            self.tool = ""
        self._refresh_state()

    def _activity(self, kind: str, text: str) -> None:
        self.feed.add(kind, text)

    def _tool_started(self, tool: str) -> None:
        self.tool = tool
        self.feed.add("tool_running", f"{tool} — running")
        self._refresh_state()

    def _tool_result(self, tool: str, status: str) -> None:
        kind, text = C.tool_event(tool, status)
        self.feed.add(kind, text)

    def _approval(self, what: str, tool: str) -> None:
        if what == "waiting":
            self.approval_tool = tool
            self.feed.add("approval_waiting", f"Waiting: {tool}")
        else:
            self.approval_tool = ""
            self.feed.add("approval", f"You {what} {tool}")
        self._refresh_state()

    def _reply(self, text: str) -> None:
        self.reply = text
        self._show_reply()

    def _transcribed(self, text: str) -> None:
        self.input.setText(text)
        self.input.setFocus()

    def _mic(self, on: bool) -> None:
        self.talk.blockSignals(True)
        self.talk.setChecked(on)
        self.talk.blockSignals(False)
        self.talk.setText(" Stop" if on else " Talk")
        self.feed.add("voice", "Microphone on · the words go into the box" if on else "Microphone off")
        if on:
            self.interrupted = False
        self._refresh_state()

    def _speaking(self, playing: bool) -> None:
        if playing and getattr(self.companion, "_speech_mine", False):
            self.feed.add("voice", "Speaking the reply")

    def _notification(self) -> None:
        items = self._notes.items
        new = max(0, len(items) - self._seen_notes) if len(items) < 100 else 1
        self._seen_notes = len(items)
        for n in reversed(items[:new]):
            if n.get("source") == "Cockpit":
                continue                              # the Cockpit's own toasts are already in the feed
            self.feed.add(C.notification_kind(n.get("source", ""), n.get("tone", "")), f"{n['title']}" + (f" · {n['body']}" if n.get("body") else ""))

    def _arm_link(self, text: str, tone: str) -> None:
        self.feed.add("arm", f"Controller: {text}")
        self.tele.show_all()

    # ----- commands -----
    def send(self) -> None:
        text = self.input.text().strip()
        if not text or not self.send_btn.isEnabled():
            return
        self.interrupted = False
        ref = self.drop.ref["path"] if self.drop.ref else ""
        self.input.clear()
        self.drop.show_ref(None)
        self.companion.send(C.with_reference(text, ref))
        self._refresh_state()

    def interrupt(self) -> None:
        """The hard interrupt. Stops what this conversation is doing; with an open controller link and the
        setting on, also sends E-STOP to the arm (the arm then needs an acknowledgement and a deliberate arm)."""
        was = self.companion.interrupt()
        parts = ["reply, tools and speech stopped"] if was else ["nothing was running"]
        if self.settings.get("cockpit_interrupt_estop") and self.arm_page is not None and hasattr(self.arm_page, "estop_if_connected"):
            try:
                res = self.arm_page.estop_if_connected()
            except Exception as e:
                res = {"ok": False, "message": str(e)}
            if res is not None:
                parts.append("arm E-STOP sent" if res.get("ok") else f"arm E-STOP not sent: {res.get('message', '')}")
                was = True
        self.feed.add("you", "Interrupted · " + " · ".join(parts))
        if was:
            self.interrupted = True
        self.interrupted_signal.emit()
        self._refresh_state()

    def toggle_talk(self) -> None:
        if self.companion.mic_available():
            self.companion.set_listening(not self.companion.listening())

    def _talk_clicked(self, on: bool) -> None:
        if not self.companion.mic_available():
            self.talk.setChecked(False)
            self.feed.add("system", "Voice input is not set up · Settings → Voice")
            return
        self.companion.set_listening(on)

    def reference(self, path: str) -> None:
        ref = C.reference_for(path)
        self.drop.show_ref(ref)
        if ref.get("ok"):
            self.input.setFocus()
        self._sync_dock()

    # ----- rendering -----
    def _refresh_state(self) -> None:
        busy = self.companion.busy()
        s = C.cockpit_state(self.companion_state, self.configured, self.interrupted, busy)
        if self.companion.approval_waiting():
            s = "approval"
        if s != self.cstate:
            self.cstate = s
            self.state_changed.emit(s)
        self.reactor.set_state(C.describe(s))
        self._show_words()
        self._show_reply()
        self._sync_dock()

    def _show_words(self) -> None:
        s = self.cstate
        detail = ""
        if s == "thinking" and self.busy_since is not None:
            detail = f"Writing a reply · {time.monotonic() - self.busy_since:.1f} s"
        elif s == "working" and self.tool:
            detail = f"Running a tool · {self.tool}"
        elif s == "approval":
            detail = f"Running a tool · {self.tool}" if self.tool else "Running a tool"
        elif s == "fault":
            detail = (getattr(self.companion, "last_error", "") or "Something went wrong")[:110]
        elif s == "disconnected":
            detail = "No model provider"
        info = C.describe(s, detail)
        colour = TONE_COLOR.get(info["tone"], T.ACCENT)
        self.state_name.setText(info["name"])
        self.state_name.setStyleSheet(_css_px(12, colour, 600, spacing=0.22) + " background: transparent;")
        self.state_line.setText(info["line"])
        hint = info["hint"]
        if s == "approval" and self.approval_tool:
            hint = f"One approval is waiting ({self.approval_tool}): nothing changes until you answer it."
        self.state_hint.setText(hint)
        self.state_line.setAccessibleDescription(f"{info['name']}: {info['line']}. {info['hint']}")

    def _show_reply(self) -> None:
        if self.cstate == "disconnected":
            text, colour = "Nothing can be answered until a model provider is configured. Telemetry and events keep working.", T.TEXT
        elif self.reply.strip():
            t = _plain(self.reply)
            text, colour = (t[:600] + ("…" if len(t) > 600 else "")) + (" (stopped)" if self.cstate == "interrupted" else ""), T.TEXT
        else:
            text, colour = "No reply yet in this conversation. Ask, command or talk below.", T.TEXT_SECONDARY
        self.reply_lbl.setText(text)
        self.reply_lbl.setStyleSheet(_css_px(14, colour) + " background: transparent; line-height: 155%;")

    def _sync_dock(self) -> None:
        cp = self.companion
        title = (cp.conv.get("title") if isinstance(getattr(cp, "conv", None), dict) else "") or "New conversation"
        n = len(cp.visible(cp.messages)) if hasattr(cp, "visible") else len(cp.messages)
        self.task_lbl.setText(f'Task: <span style="color: {T.TEXT};">{_esc(title)}</span> · {n} message{"s" if n != 1 else ""}')
        waiting = cp.approval_waiting()
        self.approval_lbl.setText(f"1 approval waiting · {self.approval_tool}" if waiting and self.approval_tool else "1 approval waiting" if waiting else "No approval waiting")
        self.approval_lbl.setStyleSheet(_css_px(12, T.WARN if waiting else T.TEXT_SECONDARY) + " background: transparent;")
        self.review.setVisible(waiting)
        info = C.describe(self.cstate)
        live = info["interruptible"] or cp.listening()
        if self.int_btn.property("live") != live:
            self.int_btn.setProperty("live", live)
            self.int_btn.setIcon(icons.icon("stop", "#FFB3AB" if live else T.TEXT_SECONDARY))
            self.int_btn.style().unpolish(self.int_btn)
            self.int_btn.style().polish(self.int_btn)
        offline = not self.configured
        self.input.setPlaceholderText("Configure a provider to send" if offline else "Ask, command, or drop a file…")
        self.send_btn.setEnabled(not offline and not cp.busy() and bool(self.input.text().strip()))
        self.input.setToolTip(f"Sent with the referenced file's path: {self.drop.ref['path']}" if self.drop.ref else "")
        self.send_btn.setToolTip("Add a key in Settings → Providers, or start Ollama" if offline else "Still working: Interrupt stops it" if cp.busy() else "Send (Enter)")
        self.talk.setEnabled(cp.mic_available())
        self.talk.setToolTip("Talk: the words go into the box for you to check" if cp.mic_available() else "Voice input is not set up: Settings → Voice")

    def sizeHint(self) -> QSize:
        return QSize(1240, 800)
