"""The floating orb: a small always-on-top sun that shows Prometheus's real state over other applications.

* Frameless, on top, does not take focus, not in the taskbar (a Qt tool window).
* Drag it anywhere; a click (no drag) opens the Cockpit; right-click opens its menu.
* Its position is saved relative to the screen it is on (app/services/cockpit.py restore_orb_position). If that
  screen is gone at the next start, or the position would be off it, it goes to the bottom-right of the
  primary screen. Sizes are in device-independent pixels, so it is the same size on every scale factor.
* Painted (no OpenGL: an always-on-top window must stay cheap). It animates only while a reply, a tool or
  audio is active and not under Reduce motion; hidden, it draws nothing.
* Shown only when it is turned on (Settings → Cockpit or the top bar) and the main window is not in front.
"""

from __future__ import annotations

import time
from typing import Any, Callable, Dict, List, Optional

from PyQt6.QtCore import QPoint, QPointF, QRectF, Qt, QTimer, pyqtSignal
from PyQt6.QtGui import QColor, QFont, QGuiApplication, QPainter, QPen
from PyQt6.QtWidgets import QApplication, QMenu, QWidget

from ..services import cockpit as C
from . import theme as T
from .pages.cockpit import TONE_COLOR

SIZE = C.ORB_SIZE
DRAG_SLOP = 4


def screens_info() -> List[Dict[str, Any]]:
    prim = QGuiApplication.primaryScreen()
    out = []
    for s in QGuiApplication.screens():
        g = s.availableGeometry()
        out.append({"name": s.name(), "x": g.x(), "y": g.y(), "w": g.width(), "h": g.height(), "primary": s is prim, "dpr": s.devicePixelRatio()})
    return out


class FloatingOrb(QWidget):
    open_cockpit = pyqtSignal()
    talk = pyqtSignal()
    interrupt = pyqtSignal()
    hide_requested = pyqtSignal()

    def __init__(self, settings, parent: Optional[QWidget] = None):
        super().__init__(parent, Qt.WindowType.Tool | Qt.WindowType.FramelessWindowHint | Qt.WindowType.WindowStaysOnTopHint
                         | Qt.WindowType.WindowDoesNotAcceptFocus | Qt.WindowType.NoDropShadowWindowHint)
        self.settings = settings
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
        self.setFixedSize(SIZE, SIZE)
        self.setWindowTitle("Prometheus orb")
        self.setAccessibleName("Prometheus floating orb")
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.state = "idle"
        self.info = C.describe("idle")
        self.level = 0.0
        self.badge = 0
        self.reduced = False
        self.angle = 0.0
        self._t0 = time.perf_counter()
        self._press: Optional[QPoint] = None
        self._origin: Optional[QPoint] = None
        self._dragged = False
        self.timer = QTimer(self)
        self.timer.setInterval(33)
        self.timer.timeout.connect(self._tick)
        self.screens_fn: Callable[[], List[Dict[str, Any]]] = screens_info
        self.place()

    # ----- position -----
    def place(self) -> None:
        x, y, _ = C.restore_orb_position(self.settings.get("cockpit_orb_pos"), self.screens_fn(), SIZE)
        self.move(x, y)

    def reset_position(self) -> None:
        self.settings.set("cockpit_orb_pos", {})
        self.place()

    def _save(self) -> None:
        c = self.frameGeometry().center()
        scr = next((s for s in self.screens_fn() if s["x"] <= c.x() < s["x"] + s["w"] and s["y"] <= c.y() < s["y"] + s["h"]), None)
        if scr is not None:
            self.settings.set("cockpit_orb_pos", C.orb_position_record(self.x(), self.y(), scr))

    # ----- state -----
    def set_state(self, state: str, badge: int = 0) -> None:
        self.state, self.badge = state, badge
        self.info = C.describe(state)
        self.setToolTip(f"Prometheus · {self.info['name'].capitalize()}: {self.info['line']}\nClick opens the Cockpit · right-click for more")
        self.setAccessibleDescription(f"{self.info['name']}: {self.info['line']}")
        self._sync()
        self.update()

    def set_level(self, level: float) -> None:
        self.level = max(0.0, min(1.0, float(level)))
        if self.reduced and self.isVisible():
            self.update()

    def set_reduced_motion(self, reduced: bool) -> None:
        self.reduced = reduced
        self._sync()
        self.update()

    def animating(self) -> bool:
        return self.timer.isActive()

    def _sync(self) -> None:
        moving = self.state in C.BUSY or self.state in ("listening", "speaking")
        if self.isVisible() and moving and not self.reduced:
            if not self.timer.isActive():
                self.timer.start()
        else:
            self.timer.stop()

    def _tick(self) -> None:
        self.angle = (self.angle + 4.0) % 360
        if self.state not in ("listening", "speaking"):
            self.level *= 0.85
        self.update()

    def showEvent(self, e) -> None:
        self._sync()
        super().showEvent(e)

    def hideEvent(self, e) -> None:
        self.timer.stop()
        super().hideEvent(e)

    # ----- input -----
    def mousePressEvent(self, e) -> None:
        if e.button() == Qt.MouseButton.LeftButton:
            self._press = e.globalPosition().toPoint()
            self._origin = self.pos()
            self._dragged = False

    def mouseMoveEvent(self, e) -> None:
        if self._press is None:
            return
        d = e.globalPosition().toPoint() - self._press
        if not self._dragged and d.manhattanLength() < DRAG_SLOP:
            return
        self._dragged = True
        self.move(self._origin + d)

    def mouseReleaseEvent(self, e) -> None:
        if e.button() != Qt.MouseButton.LeftButton or self._press is None:
            return
        if self._dragged:
            self._keep_on_screen()
            self._save()
        else:
            self.open_cockpit.emit()
        self._press = None

    def _keep_on_screen(self) -> None:
        screens = self.screens_fn()
        c = self.frameGeometry().center()
        scr = next((s for s in screens if s["x"] <= c.x() < s["x"] + s["w"] and s["y"] <= c.y() < s["y"] + s["h"]), None)
        if scr is None:
            self.place()
            return
        x = max(scr["x"], min(self.x(), scr["x"] + scr["w"] - SIZE))
        y = max(scr["y"], min(self.y(), scr["y"] + scr["h"] - SIZE))
        self.move(x, y)

    def menu(self) -> QMenu:
        m = QMenu(self)
        m.addAction("Open Cockpit", self.open_cockpit.emit)
        m.addAction("Talk", self.talk.emit)
        a = m.addAction("Interrupt", self.interrupt.emit)
        a.setEnabled(self.info["interruptible"])
        m.addSeparator()
        m.addAction("Move to the primary screen", self.reset_position)
        m.addAction("Hide the orb", self.hide_requested.emit)
        return m

    def contextMenuEvent(self, e) -> None:
        self.menu().exec(e.globalPos())

    def keyPressEvent(self, e) -> None:
        if e.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter, Qt.Key.Key_Space):
            self.open_cockpit.emit()
        elif e.key() == Qt.Key.Key_Escape and self.info["interruptible"]:
            self.interrupt.emit()
        else:
            super().keyPressEvent(e)

    # ----- drawing -----
    def paintEvent(self, _e) -> None:
        from .sun import paint_solar

        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        paint_orb(p, self.width(), self.height(), self.state, self.info, 0.0 if self.reduced else time.perf_counter() - self._t0,
                  self.angle if not self.reduced else 300.0, self.level, self.badge, paint_solar)
        p.end()


def paint_orb(p: QPainter, w: float, h: float, state: str, info: Dict[str, Any], t: float, angle: float, level: float, badge: int, paint_solar) -> None:
    """The orb as the mockup draws it: a dark disc, the sun, a turning arc while busy, a level ring while
    listening or speaking, and a badge (approvals waiting, or an error)."""
    cx, cy = w / 2, h / 2
    ring = QColor(TONE_COLOR.get(info["tone"], T.ACCENT))
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(QColor(8, 9, 14, 235))
    p.drawEllipse(QPointF(cx, cy), w / 2 - 1, h / 2 - 1)
    p.setPen(QPen(QColor(T.BORDER_STRONG), 1))
    p.setBrush(Qt.BrushStyle.NoBrush)
    p.drawEllipse(QPointF(cx, cy), w / 2 - 1.5, h / 2 - 1.5)
    audio = state in ("listening", "speaking")
    paint_solar(p, QPointF(cx, cy), w * 0.22 * (1 + 0.05 * (level if audio else 0.0)), info["solar"], t, level if audio else 0.0)
    if state in ("thinking", "working", "approval"):
        pen = QPen(ring, 3)
        pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        p.setPen(pen)
        r = w / 2 - 6
        p.drawArc(QRectF(cx - r, cy - r, 2 * r, 2 * r), int(-angle * 16), int(-60 * 16))
    if audio:
        c = QColor(ring)
        c.setAlphaF(0.4 + 0.6 * level)
        pen = QPen(c, 2 + 4 * level)
        pen.setDashPattern([0.6, 1.0, 1.2, 0.8, 0.4, 1.2])
        p.setPen(pen)
        r = w / 2 - 9
        p.drawEllipse(QPointF(cx, cy), r, r)
    mark = "!" if state == "fault" else (str(badge) if badge else "")
    if mark:
        bc = QColor(T.ERR if state == "fault" else T.SECONDARY_ACCENT)
        p.setPen(QPen(QColor(T.BG), 2))
        p.setBrush(bc)
        br = QRectF(w - 26, 4, 20, 20)
        p.drawEllipse(br)
        f = QFont(p.font())
        f.setPixelSize(11)
        f.setWeight(QFont.Weight.Bold)
        p.setFont(f)
        p.setPen(QColor("#1A1204" if state != "fault" else "#FFFFFF"))
        p.drawText(br, Qt.AlignmentFlag.AlignCenter, mark)


def orb_should_show(enabled: bool, main_active: bool, main_visible: bool, main_minimized: bool) -> bool:
    """The orb is for when you are elsewhere: on, and the main window not in front."""
    return bool(enabled) and (not main_active or not main_visible or main_minimized)


def application_active() -> bool:
    app = QApplication.instance()
    return bool(app) and app.applicationState() == Qt.ApplicationState.ApplicationActive
