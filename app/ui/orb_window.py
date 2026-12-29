"""The floating orb: a small always-on-top sun that shows Prometheus's real state over other applications.

* Frameless, on top, does not take focus, not in the taskbar (a Qt tool window).
* Drag it anywhere; a click (no drag) opens the Cockpit; right-click opens its menu.
* Its position is saved relative to the screen it is on (app/services/cockpit.py restore_orb_position). If that
  screen is gone at the next start, or the position would be off it, it goes to the bottom-right of the
  primary screen. Sizes are in device-independent pixels, so it is the same size on every scale factor.
* Painted (no OpenGL: an always-on-top window must stay cheap). It animates only while a reply, a tool or
  audio is active and not under Reduce motion; hidden, it draws nothing.
* Shown when it is turned on (Settings → Cockpit, Settings → Presence or the top bar): by default only while the main
  window is not in front; with "Always" (Settings → Presence) over every app, Prometheus included.
* Presence (voice): it shows the real voice phase (heard you, listening, transcribing, stopped, Private) from
  `presence.state.display_state`, a microphone dot whenever the microphone is open (red: recording your words;
  amber: listening for the wake word; grey and crossed: Private mode), and a caption beside it with what was
  heard and what Prometheus says aloud. The caption is a second small tool window that never takes focus.
* Three sizes (Settings → Presence): small 72, default 96, large 128 device-independent pixels.
"""

from __future__ import annotations

import time
from typing import Any, Callable, Dict, List, Optional

from PyQt6.QtCore import QPoint, QPointF, QRect, QRectF, Qt, QTimer, pyqtSignal
from PyQt6.QtGui import QColor, QFont, QFontMetrics, QGuiApplication, QPainter, QPen
from PyQt6.QtWidgets import QApplication, QMenu, QWidget

from ..services import cockpit as C
from . import theme as T
from .pages.cockpit import TONE_COLOR

SIZE = C.ORB_SIZE
SIZES = {"small": 72, "default": SIZE, "large": 128}
DRAG_SLOP = 4
#: what the orb draws for a Presence display key (presence/state.py DISPLAY): the Cockpit state it looks like
_LOOKS_LIKE = {"wake": "listening", "listening": "listening", "interrupted": "listening", "transcribing": "thinking",
               "private": "idle", "dormant": "idle", "error": "fault", "offline": "disconnected", "looking": "listening"}


def orb_size(name: object) -> int:
    return SIZES.get(str(name or ""), SIZE)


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
        self.setFixedSize(orb_size(settings.get("presence_orb_size")), orb_size(settings.get("presence_orb_size")))
        self.setWindowTitle("Prometheus orb")
        self.setAccessibleName("Prometheus floating orb")
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.state = "idle"
        self.display = ""                   # Presence display key, when the voice pipeline set one
        self.mic: Dict[str, str] = {"dot": "off", "text": "Microphone off"}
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
        self.caption = OrbCaption(self)
        self.place()

    # ----- position -----
    def place(self) -> None:
        x, y, _ = C.restore_orb_position(self.settings.get("cockpit_orb_pos"), self.screens_fn(), self.width())
        self.move(x, y)
        self.caption.follow()

    def set_size(self, name: str) -> None:
        n = orb_size(name)
        if n != self.width():
            self.setFixedSize(n, n)
            self._keep_on_screen()
            self.caption.follow()
            self.update()

    def reset_position(self) -> None:
        self.settings.set("cockpit_orb_pos", {})
        self.place()

    def _save(self) -> None:
        c = self.frameGeometry().center()
        scr = next((s for s in self.screens_fn() if s["x"] <= c.x() < s["x"] + s["w"] and s["y"] <= c.y() < s["y"] + s["h"]), None)
        if scr is not None:
            self.settings.set("cockpit_orb_pos", C.orb_position_record(self.x(), self.y(), scr))

    # ----- state -----
    def set_state(self, state: str, badge: int = 0, display: str = "") -> None:
        """`state` is the Cockpit state; `display` the Presence display key (voice phase included) when known."""
        from ..services.presence import state as PS

        self.badge, self.display = badge, display
        self.state = _LOOKS_LIKE.get(display, display) if display and display in _LOOKS_LIKE else state
        self.info = C.describe(self.state)
        if display:
            d = PS.describe(display)
            self.info = {**self.info, "name": d["label"].lower(), "line": d["line"]}
        mic = "" if self.mic["dot"] == "off" else f"\n{self.mic['text']}"
        self.setToolTip(f"Prometheus · {self.info['name'].capitalize()}: {self.info['line']}{mic}\nClick opens the Cockpit · right-click for more")
        self.setAccessibleDescription(f"{self.info['name']}: {self.info['line']}. {self.mic['text']}")
        self._sync()
        self.update()

    def set_microphone(self, mic: Dict[str, str]) -> None:
        """The microphone indicator (presence.state.microphone): drawn on the orb whenever the microphone is open."""
        if mic != self.mic:
            self.mic = dict(mic)
            self.set_state(self.state if not self.display else self.state, self.badge, self.display)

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
        self.caption.hide()
        super().hideEvent(e)

    def moveEvent(self, e) -> None:
        self.caption.follow()
        super().moveEvent(e)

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
        x = max(scr["x"], min(self.x(), scr["x"] + scr["w"] - self.width()))
        y = max(scr["y"], min(self.y(), scr["y"] + scr["h"] - self.height()))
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
        paint_mic(p, self.width(), self.height(), self.mic.get("dot", "off"))
        p.end()


class OrbCaption(QWidget):
    """A short line beside the orb: what was heard, what is being said, what is waiting. Never takes focus;
    hides itself after `seconds` (0: stays until replaced or cleared). Clicking it asks for the conversation."""

    clicked = pyqtSignal()
    WIDTH = 300

    def __init__(self, orb: "FloatingOrb"):
        super().__init__(None, Qt.WindowType.Tool | Qt.WindowType.FramelessWindowHint | Qt.WindowType.WindowStaysOnTopHint
                         | Qt.WindowType.WindowDoesNotAcceptFocus | Qt.WindowType.NoDropShadowWindowHint)
        self.orb = orb
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
        self.setWindowTitle("Prometheus caption")
        self.setAccessibleName("Prometheus caption")
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.label, self.text, self.tone = "", "", "accent"
        self.left_side = False
        self.timer = QTimer(self)
        self.timer.setSingleShot(True)
        self.timer.timeout.connect(self.clear)

    def show_text(self, label: str, text: str, tone: str = "accent", seconds: float = 4.0) -> None:
        text = " ".join(str(text or "").split())
        if len(text) > 160:
            text = text[:157].rstrip() + "…"
        self.label, self.text, self.tone = str(label or "").upper()[:28], text, tone
        self.setAccessibleDescription(f"{self.label}: {self.text}")
        self.setToolTip(self.text if len(self.text) > 60 else "")
        self._layout()
        if self.orb.isVisible() and (self.text or self.label):
            self.follow()
            self.show()
            self.raise_()
            self.update()
        self.timer.stop()
        if seconds > 0:
            self.timer.start(int(seconds * 1000))

    def clear(self) -> None:
        self.label = self.text = ""
        self.timer.stop()
        self.hide()

    def showing(self) -> str:
        return self.text if self.isVisible() else ""

    def _layout(self) -> None:
        f = QFont(self.font())
        f.setPixelSize(13)
        fm = QFontMetrics(f)
        r = fm.boundingRect(QRect(0, 0, self.WIDTH - 28, 400), int(Qt.TextFlag.TextWordWrap), self.text)
        lines = max(1, min(3, round(r.height() / max(1, fm.lineSpacing()))))
        self.setFixedSize(self.WIDTH, 34 + lines * fm.lineSpacing())

    def follow(self) -> None:
        """Stay beside the orb, on the side with more room on its screen."""
        o = self.orb.frameGeometry()
        screens = self.orb.screens_fn()
        c = o.center()
        scr = next((s for s in screens if s["x"] <= c.x() < s["x"] + s["w"] and s["y"] <= c.y() < s["y"] + s["h"]), None)
        mid = (scr["x"] + scr["w"] / 2) if scr else c.x() + 1
        self.left_side = c.x() > mid
        x = o.left() - self.width() - 8 if self.left_side else o.right() + 8
        y = int(c.y() - self.height() / 2)
        if scr:
            y = max(scr["y"], min(y, scr["y"] + scr["h"] - self.height()))
        self.move(int(x), y)

    def mouseReleaseEvent(self, e) -> None:
        if e.button() == Qt.MouseButton.LeftButton:
            self.clicked.emit()

    def paintEvent(self, _e) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        w, h = self.width(), self.height()
        p.setPen(QPen(QColor(T.BORDER_STRONG), 1))
        p.setBrush(QColor(8, 9, 14, 238))
        p.drawRoundedRect(QRectF(0.5, 0.5, w - 1, h - 1), 12, 12)
        f = QFont(p.font())
        f.setPixelSize(10)
        f.setWeight(QFont.Weight.DemiBold)
        f.setLetterSpacing(QFont.SpacingType.AbsoluteSpacing, 1.2)
        p.setFont(f)
        p.setPen(QColor(TONE_COLOR.get(self.tone, T.ACCENT)))
        p.drawText(QRectF(14, 8, w - 28, 14), int(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter), self.label)
        f = QFont(p.font())
        f.setPixelSize(13)
        f.setWeight(QFont.Weight.Normal)
        f.setLetterSpacing(QFont.SpacingType.AbsoluteSpacing, 0)
        p.setFont(f)
        p.setPen(QColor(T.TEXT))
        p.drawText(QRectF(14, 25, w - 28, h - 31), int(Qt.TextFlag.TextWordWrap | Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop), self.text)
        p.end()


def paint_mic(p: QPainter, w: float, h: float, dot: str) -> None:
    """The microphone indicator at the orb's lower left: red while your words are recorded, amber while it listens
    for the wake word, grey and crossed in Private mode; nothing while the microphone is closed."""
    if dot not in ("recording", "monitoring", "private"):
        return
    r = max(4.0, w * 0.06)
    cx, cy = w * 0.17, h * 0.83
    col = QColor(T.ERR if dot == "recording" else T.WARN if dot == "monitoring" else T.TEXT_SECONDARY)
    p.setPen(QPen(QColor(8, 9, 14), 2))
    p.setBrush(col)
    p.drawEllipse(QPointF(cx, cy), r, r)
    if dot == "private":
        p.setPen(QPen(QColor(8, 9, 14), 2))
        p.drawLine(QPointF(cx - r * 0.7, cy + r * 0.7), QPointF(cx + r * 0.7, cy - r * 0.7))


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


def orb_should_show(enabled: bool, main_active: bool, main_visible: bool, main_minimized: bool, mode: str = "away") -> bool:
    """On, and: "always" shows it over every app; "away" (default) only while the main window is not in front."""
    if not enabled:
        return False
    return mode == "always" or not main_active or not main_visible or main_minimized


def application_active() -> bool:
    app = QApplication.instance()
    return bool(app) and app.applicationState() == Qt.ApplicationState.ApplicationActive
