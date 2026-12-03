"""Stellar Genesis: Prometheus's start-up sequence, painted over the already built main window.

A spark of stolen fire falls into a spiral nebula, which collapses into a protostar with polar jets. It
ignites with a flash and a chromatic shockwave, a sun is born and its orbits are drawn in, PROMETHEUS forms
from embers thrown off the sun, and the sun flies to its place on Home while the scene fades away.

The application is fully loaded underneath: the sequence never blocks start-up, and click, Esc, Enter or
Space skip to the hand-off. Everything is drawn with QPainter (no OpenGL needed), so it looks the same on
every machine and in offscreen tests. The timeline, the three versions (cinematic, everyday, reduced) and
the start-up checks are plain Python in `app/services/launch_sequence.py`.
"""

from __future__ import annotations

import math
import time
from typing import Callable, List, Optional, Sequence, Tuple

import numpy as np
from PyQt6.QtCore import QEasingCurve, QLineF, QPointF, QPropertyAnimation, QRectF, Qt, QTimer, pyqtSignal
from PyQt6.QtGui import QColor, QFont, QImage, QLinearGradient, QPainter, QPainterPath, QPen, QPolygonF, QRadialGradient
from PyQt6.QtWidgets import QGraphicsOpacityEffect, QWidget

from .. import APP_NAME
from ..services.launch_sequence import (
    EVERYDAY,
    FAIL,
    HANDOFF,
    IGNITION,
    REDUCED,
    TOTAL,
    WARN,
    BootCheck,
    GenesisTimeline,
    seg,
)
from . import theme as T
from .sun import paint_solar

FADE_MS = 450  # used only when the sequence is cut short before its own fade
DESIGN_W, DESIGN_H = 1320.0, 829.0  # the layout the proportions were designed at (the default window)
Target = Optional[Tuple[float, float, float]]  # Home sun centre x, y and photosphere radius, in overlay pixels


def eo(x: float) -> float:
    return 1 - (1 - x) ** 3


def eio(x: float) -> float:
    return 4 * x * x * x if x < 0.5 else 1 - (-2 * x + 2) ** 3 / 2


def lerp(a: float, b: float, x: float) -> float:
    return a + (b - a) * x


def _eio_np(x: np.ndarray) -> np.ndarray:
    return np.where(x < 0.5, 4 * x**3, 1 - (-2 * x + 2) ** 3 / 2)


def _font(stack: str, px: float, weight: QFont.Weight = QFont.Weight.Normal, spacing: float = 0.0) -> QFont:
    f = QFont()
    f.setFamilies([n.strip().strip('"') for n in stack.split(",")])
    f.setPixelSize(max(1, int(round(px))))
    f.setWeight(weight)
    if spacing:
        f.setLetterSpacing(QFont.SpacingType.AbsoluteSpacing, spacing)
    return f


def _rgba(r: int, g: int, b: int, a: float) -> QColor:
    return QColor(r, g, b, max(0, min(255, int(a * 255))))


# ----- the particles: generated once, in unit coordinates, scaled to the window when painted -----
_rng = np.random.default_rng(17)
_N = 1600
_arm = np.where(_rng.random(_N) < 0.5, 0.0, math.pi)
NEB_R0 = 0.1 + _rng.random(_N) ** 0.7 * 0.9
NEB_A0 = _arm + NEB_R0 * 3.4 + (_rng.random(_N) - 0.5) * 0.9
NEB_H = (_rng.random(_N) - 0.5) * 0.3
NEB_C = _rng.random(_N)
NEB_COLOURS = ((255, 150, 80), (255, 205, 150), (170, 90, 60), (170, 120, 220))
NEB_CLASS = np.digitize(NEB_C, (0.55, 0.85, 0.95))
NEB_BAND = np.digitize(NEB_R0, (0.4, 0.7))
_rng = np.random.default_rng(23)
DISK_R = 0.16 + _rng.random(800) ** 0.8
DISK_A = _rng.random(800) * 2 * math.pi
DISK_HOT = np.digitize(1 - DISK_R, (0.0, 0.4))
_rng = np.random.default_rng(3)
STAR_X, STAR_Y = _rng.random(420), _rng.random(420)
STAR_Z = 0.3 + _rng.random(420) * 0.7
STAR_GROUP = _rng.integers(0, 3, 420)
_rng = np.random.default_rng(5)
DEB_A = _rng.random(240) * 2 * math.pi
DEB_V = 0.3 + _rng.random(240) * 0.9
DEB_L = 10 + _rng.random(240) * 60


def _dots(p: QPainter, xs: np.ndarray, ys: np.ndarray, colour: QColor, size: float) -> None:
    if len(xs) == 0 or colour.alpha() <= 0:
        return
    pen = QPen(colour)
    pen.setWidthF(max(1.0, size))
    pen.setCapStyle(Qt.PenCapStyle.SquareCap)
    p.setPen(pen)
    p.drawPoints(QPolygonF([QPointF(x, y) for x, y in zip(xs.tolist(), ys.tolist(), strict=True)]))


def _circle(x: float, y: float, r: float) -> QPainterPath:
    path = QPainterPath()
    path.addEllipse(QPointF(x, y), r, r)
    return path


def _glow(p: QPainter, x: float, y: float, r: float, stops: Sequence[Tuple[float, QColor]]) -> None:
    if r <= 0:
        return
    g = QRadialGradient(QPointF(x, y), r)
    for at, c in stops:
        g.setColorAt(at, c)
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(g)
    p.drawEllipse(QPointF(x, y), r, r)


class GenesisPainter:
    """Paints one frame of the sequence for a given timeline state. Holds the per-size caches (sampled
    wordmark, glow image); everything else is computed from the timeline, so any moment can be drawn."""

    def __init__(self) -> None:
        self._text_key: Optional[tuple] = None
        self._text_pts: Optional[Tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]] = None
        self._glow_key: Optional[tuple] = None
        self._glow_img: Optional[QImage] = None

    # ----- layout -----
    @staticmethod
    def layout(w: float, h: float) -> Tuple[float, float, float, float]:
        s = min(w / DESIGN_W, h / DESIGN_H)
        return s, w / 2, h * 0.42, 118 * s  # scale, centre x, centre y, radius of the newborn sun

    def wordmark_font(self, s: float) -> QFont:
        return _font(T.FONT_DISPLAY, 54 * s, QFont.Weight.DemiBold, 18 * s)

    # ----- the frame -----
    def paint(self, p: QPainter, w: int, h: int, tl: GenesisTimeline, checks: Sequence[BootCheck] = (), target: Target = None) -> None:
        ct, rt = tl.concept_time(), tl.t
        anim = 0.0 if tl.mode == REDUCED else rt  # Reduce motion: nothing drifts or turns
        home = tl.home_alpha
        vis = 1 - seg(ct, HANDOFF, HANDOFF + 0.45) if tl.mode != REDUCED else 1 - home
        s, cx, cy, rf = self.layout(w, h)
        p.save()
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.fillRect(QRectF(0, 0, w, h), _rgba(3, 2, 3, 1 - home))
        self._stars(p, w, h, s, anim, seg(ct, 0.1, 1.2) * (1 - home))
        if tl.mode != EVERYDAY:
            self._nebula(p, ct, s, cx, cy)
        if ct < 4.2:
            self._spark(p, ct, w, s, cx, cy)
        self._protostar(p, ct, s, cx, cy)
        self._sun(p, tl, ct, anim, s, cx, cy, rf, vis, home, target)
        self._shockwave(p, ct, w, h, s, cx, cy)
        wy = cy + rf + 96 * s
        self._ember_wordmark(p, ct, w, s, cx, cy, rf, wy, vis)
        self._words(p, ct, tl, w, s, wy + 44 * s, vis)
        self._flash(p, ct, w, h)
        self._boot_log(p, tl, ct, h, s, checks, home)
        if home < 0.05:
            p.setFont(_font(T.FONT_UI, max(10, 11 * s)))
            p.setPen(QColor(255, 255, 255, 76))
            p.drawText(QRectF(0, h - 28 * s - 10, w, 20), Qt.AlignmentFlag.AlignHCenter, "Click or press Esc to skip")
        p.restore()

    # ----- layers -----
    def _stars(self, p: QPainter, w: int, h: int, s: float, t: float, a: float) -> None:
        if a <= 0:
            return
        p.setRenderHint(QPainter.RenderHint.Antialiasing, False)
        for g in range(3):
            m = STAR_GROUP == g
            tw = 0.6 + 0.4 * math.sin(t * 1.7 + g * 2.1)
            for big in (False, True):
                mm = m & ((STAR_Z > 0.7) == big)
                _dots(p, STAR_X[mm] * w, STAR_Y[mm] * h, _rgba(255, 240, 225, a * (0.25 + 0.6 * (0.85 if big else 0.5) * tw)), (1.6 if big else 1.0) * max(1, s))
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)

    def _nebula(self, p: QPainter, t: float, s: float, cx: float, cy: float) -> None:
        nv = seg(t, 0.9, 1.9) * (1 - seg(t, 4.0, 4.9))
        if nv <= 0:
            return
        k = eio(seg(t, 1.4, 4.2))
        rn = 581 * s
        p.save()
        p.setCompositionMode(QPainter.CompositionMode.CompositionMode_Plus)
        for i in range(3):
            an = i * 2.1 + t * 0.08 * (1 + k * 2)
            d = rn * 0.35 * (1 - k * 0.8)
            x, y = cx + math.cos(an) * d, cy + math.sin(an) * d * 0.45
            rr = rn * 0.6 * (1 - k * 0.6)
            col = _rgba(150, 90, 200, 0.1 * nv) if i == 2 else _rgba(255, 120, 60, 0.12 * nv)
            _glow(p, x, y, rr, ((0.0, col), (1.0, QColor(0, 0, 0, 0))))
        r = NEB_R0 * (1 - 0.9 * k)
        a = NEB_A0 + (t - 1) * (0.12 + 1.6 * k) / (r + 0.25)
        xs = cx + np.cos(a) * r * rn
        ys = cy + (np.sin(a) * r * 0.42 + NEB_H * r) * rn
        p.setRenderHint(QPainter.RenderHint.Antialiasing, False)
        for ci, rgb in enumerate(NEB_COLOURS):
            for band, inner in enumerate((0.75, 0.5, 0.2)):
                m = (NEB_CLASS == ci) & (NEB_BAND == band)
                _dots(p, xs[m], ys[m], _rgba(*rgb, nv * (0.35 + 0.5 * inner) * (0.6 + 0.6 * k)), (1.6 - band * 0.3) * (1 + k * 0.4) * max(1, s))
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        _glow(p, cx, cy, (30 + 140 * k) * s, ((0.0, _rgba(255, 220, 170, 0.6 * nv * k + 0.1)), (1.0, QColor(255, 120, 40, 0))))
        p.restore()

    def _spark(self, p: QPainter, t: float, w: int, s: float, cx: float, cy: float) -> None:
        t0, t1, size = 0.15, 1.4, 5 * s
        if t < t0:
            return
        a0, c1, b0 = (w * 0.1, 40 * s), (w * 0.32, cy - 220 * s), (cx, cy)

        def at(u: float) -> Tuple[float, float]:
            return ((1 - u) ** 2 * a0[0] + 2 * (1 - u) * u * c1[0] + u * u * b0[0], (1 - u) ** 2 * a0[1] + 2 * (1 - u) * u * c1[1] + u * u * b0[1])

        u = eio(seg(t, t0, t1))
        tf = 1 - seg(t, t1, t1 + 0.6)
        p.save()
        p.setCompositionMode(QPainter.CompositionMode.CompositionMode_Plus)
        p.setPen(Qt.PenStyle.NoPen)
        if tf > 0:
            for k in range(26, 0, -1):
                uu = u - k * 0.013
                if uu <= 0:
                    continue
                x, y = at(uu)
                p.setBrush(_rgba(255, 150 + (26 - k) * 3, 70, (1 - k / 27) * 0.5 * tf))
                rr = size * (1 - k / 32)
                p.drawEllipse(QPointF(x, y), rr, rr)
        x, y = at(u)
        _glow(p, x, y, size * 9, ((0.0, _rgba(255, 240, 200, 0.95)), (0.2, _rgba(255, 170, 80, 0.45)), (1.0, QColor(255, 120, 40, 0))))
        p.setBrush(QColor("#fff8e6"))
        p.drawEllipse(QPointF(x, y), size * 0.6, size * 0.6)
        p.restore()

    def _protostar(self, p: QPainter, t: float, s: float, cx: float, cy: float) -> None:
        on, blow = seg(t, 3.5, 4.4), seg(t, 6.0, 6.9)
        p.save()
        p.setCompositionMode(QPainter.CompositionMode.CompositionMode_Plus)
        if on > 0 and blow < 1:
            rd, tilt = 200 * s, -0.22
            rr = DISK_R * rd * (1 + blow * 5)
            a = DISK_A + t * 1.2 / np.sqrt(DISK_R)
            x0, y0 = np.cos(a) * rr, np.sin(a) * rr * 0.26
            xs = cx + x0 * math.cos(tilt) - y0 * math.sin(tilt)
            ys = cy + x0 * math.sin(tilt) + y0 * math.cos(tilt)
            p.setRenderHint(QPainter.RenderHint.Antialiasing, False)
            for band, hot in enumerate((0.15, 0.55, 0.9)):
                m = DISK_HOT == band
                _dots(p, xs[m], ys[m], _rgba(255, int(120 + hot * 120), int(60 + hot * 120), on * (1 - blow) * (0.25 + 0.6 * hot)), 1.4 * max(1, s))
            p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
            jl = 381 * s * eo(seg(t, 4.1, 5.4)) * (1 - blow)
            if jl > 2:
                for sg in (-1, 1):
                    dx, dy = -math.sin(tilt) * sg, math.cos(tilt) * sg
                    ex, ey = cx + dx * jl, cy + dy * jl
                    for wd, al in ((16, 0.22), (6, 0.5), (1.6, 1.0)):
                        grad = QLinearGradient(QPointF(cx, cy), QPointF(ex, ey))
                        f = al * (0.8 + 0.2 * math.sin(t * 31 + sg))
                        grad.setColorAt(0, _rgba(210, 230, 255, 0.6 * f))
                        grad.setColorAt(1, QColor(120, 160, 255, 0))
                        pen = QPen(grad, wd * s)
                        pen.setCapStyle(Qt.PenCapStyle.RoundCap)
                        p.setPen(pen)
                        p.drawLine(QPointF(cx, cy), QPointF(ex, ey))
                    for q in range(4):
                        u = (t * 0.8 + q / 4) % 1
                        r = (12 * (1 - u) + 2) * s
                        _glow(p, cx + dx * jl * u, cy + dy * jl * u, r, ((0.0, _rgba(230, 240, 255, 0.8)), (1.0, QColor(150, 180, 255, 0))))
        if 3.6 < t < 6.25:
            cr = (5 + 6 * on + 36 * eio(seg(t, 5.5, 6.0)) + 2 * math.sin(t * 9) * on) * s
            _glow(p, cx, cy, cr * 4, ((0.0, QColor(255, 255, 245)), (0.25, _rgba(255, 220, 150, 0.9)), (1.0, QColor(255, 140, 50, 0))))
        p.restore()

    def _sun(self, p, tl: GenesisTimeline, t, anim, s, cx, cy, rf, vis, home, target: Target) -> None:
        if t < IGNITION:
            return
        k = tl.handoff
        if k <= 0:
            grow = eo(seg(t, 6.0, 7.6))
            r = lerp(16 * s, rf, grow) * (1 + 0.05 * math.sin(seg(t, 6.6, 8.0) * math.pi))
            energy = 1 - seg(t, 7.0, 8.4)  # the newborn sun is wilder before it settles
            rings = [(rf * (1.75 + i * 0.62), -0.2 + i * 0.07, eo(seg(t, 7.0 + i * 0.25, 7.9 + i * 0.25))) for i in range(3)]
            for rx, rot, q in rings:  # the far side of each orbit passes behind the sun
                if q > 0:
                    self._orbit(p, cx, cy, rx, rot, q, vis, s, front=False)
            self._big_sun(p, cx, cy, r, anim, energy)
            for rx, rot, q in rings:
                if q > 0:
                    self._orbit(p, cx, cy, rx, rot, q, vis, s, front=True)
            return
        tx, ty, tr = target if target else (cx, cy, rf * 0.4)
        x, y, r = lerp(cx, tx, eio(k)), lerp(cy, ty, eio(k)), lerp(rf, tr, eio(k))
        a = 1 - home**2.2
        if a > 0:
            # in flight the launch corona hands over to the Home sun's own look, so the landing is seamless
            p.save()
            p.setOpacity(a * (1 - eio(k)))
            self._big_sun(p, x, y, r, anim, 0.0)
            p.setOpacity(a * eio(k))
            paint_solar(p, QPointF(x, y), r, "IDLE", anim)
            p.restore()

    def _big_sun(self, p: QPainter, x: float, y: float, r: float, t: float, energy: float) -> None:
        """The newborn sun at full size: a deep corona, soft turning streamers, the photosphere, a living surface."""
        _glow(p, x, y, r * (2.6 + 0.4 * energy + 0.25 * energy * math.sin(t * 5)),
              ((0.0, _rgba(255, 214, 150, 0.5 + 0.2 * energy)), (0.38, _rgba(255, 150, 50, 0.26 + 0.2 * energy)), (0.7, _rgba(255, 110, 30, 0.08)), (1.0, QColor(255, 100, 20, 0))))
        p.save()
        p.setCompositionMode(QPainter.CompositionMode.CompositionMode_Plus)
        p.translate(x, y)
        p.setPen(Qt.PenStyle.NoPen)
        grad = QRadialGradient(QPointF(0, 0), r * 2.3)
        grad.setColorAt(0.4, _rgba(255, 190, 90, 0.34 + 0.2 * energy))
        grad.setColorAt(1.0, QColor(255, 140, 40, 0))
        p.setBrush(grad)
        for i in range(18):
            ang = i * 20 + t * 2.5 * (1 if i % 2 else -0.6)
            length = r * (1.45 + 0.35 * math.sin(t * 0.9 + i * 2.3) + 0.5 * energy)
            half = r * (0.16 + 0.05 * math.sin(t * 1.3 + i))
            p.save()
            p.rotate(ang)
            path = QPainterPath()
            path.moveTo(r * 0.8, -half)
            path.cubicTo(r * 1.1, -half * 0.6, length * 0.8, -half * 0.15, length, 0)
            path.cubicTo(length * 0.8, half * 0.15, r * 1.1, half * 0.6, r * 0.8, half)
            path.closeSubpath()
            p.drawPath(path)
            p.restore()
        p.restore()
        paint_solar(p, QPointF(x, y), r, "WORKING" if energy > 0.3 else "IDLE", t, rays=False, cells=False)
        p.save()
        p.setClipPath(_circle(x, y, r))
        for i in range(9):  # slow, soft convection cells: brighter plumes and darker lanes
            ang = t * (0.05 + 0.02 * i) + i * 2.3
            rr = r * (0.18 + 0.08 * (i % 5))
            px, py = x + math.cos(ang) * rr, y + math.sin(ang) * rr * 0.85
            col = _rgba(255, 240, 190, 0.16) if i % 3 else _rgba(120, 40, 0, 0.14)
            _glow(p, px, py, r * (0.22 + 0.06 * (i % 3)), ((0.0, col), (1.0, QColor(col.red(), col.green(), col.blue(), 0))))
        _glow(p, x, y, r, ((0.0, QColor(0, 0, 0, 0)), (0.72, QColor(0, 0, 0, 0)), (1.0, _rgba(110, 30, 0, 0.45))))  # limb darkening
        p.restore()
        p.save()
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.setPen(QPen(_rgba(255, 226, 160, 0.55), max(1.0, r * 0.025)))
        p.drawEllipse(QPointF(x, y), r, r)
        p.restore()

    def _orbit(self, p: QPainter, cx: float, cy: float, rx: float, rot: float, q: float, vis: float, s: float, front: bool) -> None:
        """An orbit drawn in from the bottom, sweeping q of a turn. Canvas-style angles (clockwise on screen,
        0 at +x): the front half is 0..pi (below the centre), the far half pi..2pi."""
        ry = rx * 0.26
        start, end = math.pi / 2, math.pi / 2 + 2 * math.pi * q
        spans = ((0.0, math.pi), (2 * math.pi, 3 * math.pi)) if front else ((math.pi, 2 * math.pi),)
        p.save()
        p.translate(cx, cy)
        p.rotate(math.degrees(rot))
        p.setPen(QPen(_rgba(247, 217, 139, (0.42 if front else 0.3) * vis), 1.2 * max(1, s)))
        p.setBrush(Qt.BrushStyle.NoBrush)
        rect = QRectF(-rx, -ry, 2 * rx, 2 * ry)
        for lo, hi in spans:
            a, b = max(start, lo), min(end, hi)
            if b > a:  # Qt angles run counter-clockwise, in 1/16 degree
                p.drawArc(rect, int(-math.degrees(a) * 16), int(-math.degrees(b - a) * 16))
        if front:
            g = vis * (1 - seg(q, 0.85, 1.0))  # the bright head that draws the orbit, gone once it closes
            if g > 0:
                _glow(p, math.cos(end) * rx, math.sin(end) * ry, 10 * s, ((0.0, _rgba(255, 230, 170, g)), (1.0, QColor(255, 160, 60, 0))))
        p.restore()

    def _shockwave(self, p: QPainter, t: float, w: int, h: int, s: float, cx: float, cy: float) -> None:
        q = seg(t, IGNITION, IGNITION + 1.5)
        if q <= 0 or q >= 1:
            return
        far = max(w, h)
        p.save()
        p.setCompositionMode(QPainter.CompositionMode.CompositionMode_Plus)
        p.setBrush(Qt.BrushStyle.NoBrush)
        for d, rgb in ((4, (255, 80, 60)), (0, (255, 245, 225)), (-4, (90, 190, 255))):
            p.setPen(QPen(_rgba(*rgb, (1 - q) * 0.75), (2 + 26 * (1 - q) ** 2) * s))
            r = max(1.0, eo(q) * far * 0.8 + d * s)
            p.drawEllipse(QPointF(cx, cy), r, r)
        q2 = seg(t, IGNITION + 0.2, IGNITION + 1.7)
        if 0 < q2 < 1:
            p.setPen(QPen(_rgba(255, 220, 170, (1 - q2) * 0.5), 1.5))
            r = eo(q2) * far * 0.62
            p.drawEllipse(QPointF(cx, cy), r, r)
        d = eo(q) * far * 0.6 * DEB_V
        m = d >= 20 * s
        lines = [QLineF(cx + math.cos(a) * max(0.0, dd - ll * s), cy + math.sin(a) * max(0.0, dd - ll * s), cx + math.cos(a) * dd, cy + math.sin(a) * dd)
                 for a, dd, ll in zip(DEB_A[m].tolist(), d[m].tolist(), DEB_L[m].tolist(), strict=True)]
        if lines:
            p.setPen(QPen(_rgba(255, 225, 150, (1 - q) * 0.8), 1.2))
            p.drawLines(lines)
        p.restore()

    def _flash(self, p: QPainter, t: float, w: int, h: int) -> None:
        a = seg(t, IGNITION - 0.25, IGNITION) ** 2 if t < IGNITION else math.exp(-(t - IGNITION) * 4.5)
        if a >= 0.01:
            p.fillRect(QRectF(0, 0, w, h), _rgba(255, 248, 232, a))

    # ----- the name -----
    def _sample_wordmark(self, w: int, s: float):
        key = (w, round(s, 3))
        if self._text_key == key and self._text_pts is not None:
            return self._text_pts
        bh = max(40, int(160 * s))
        img = QImage(w, bh, QImage.Format.Format_ARGB32_Premultiplied)
        img.fill(0)
        q = QPainter(img)
        q.setFont(self.wordmark_font(s))
        q.setPen(QColor(255, 255, 255))
        q.drawText(QRectF(0, 0, w, bh), Qt.AlignmentFlag.AlignCenter, APP_NAME.upper())
        q.end()
        ptr = img.constBits()
        ptr.setsize(img.sizeInBytes())
        arr = np.frombuffer(ptr, dtype=np.uint8).reshape(bh, img.bytesPerLine() // 4, 4)[:, :w, 3]
        step = max(2, int(round(3 * s)))
        ys, xs = np.nonzero(arr[::step, ::step] > 140)
        xs, ys = xs * step, ys * step - bh / 2
        rng = np.random.default_rng(9)
        delay = xs / max(1, w) * 0.55 + rng.random(len(xs)) * 0.25
        ang = rng.random(len(xs)) * 2 * math.pi
        self._text_key, self._text_pts = key, (xs.astype(float), ys.astype(float), delay, ang)
        return self._text_pts

    def _glow_image(self, w: int, s: float) -> QImage:
        key = (w, round(s, 3))
        if self._glow_key == key and self._glow_img is not None:
            return self._glow_img
        bh = max(40, int(160 * s))
        img = QImage(w, bh, QImage.Format.Format_ARGB32_Premultiplied)
        img.fill(0)
        q = QPainter(img)
        q.setFont(self.wordmark_font(s))
        q.setPen(QColor(255, 170, 60))
        q.drawText(QRectF(0, 0, w, bh), Qt.AlignmentFlag.AlignCenter, APP_NAME.upper())
        q.end()
        small = img.scaled(max(1, w // 10), max(1, bh // 10), Qt.AspectRatioMode.IgnoreAspectRatio, Qt.TransformationMode.SmoothTransformation)
        self._glow_key, self._glow_img = key, small.scaled(w, bh, Qt.AspectRatioMode.IgnoreAspectRatio, Qt.TransformationMode.SmoothTransformation)
        return self._glow_img

    def _ember_wordmark(self, p: QPainter, t: float, w: int, s: float, cx: float, cy: float, rf: float, y: float, vis: float) -> None:
        t0, dur = 8.0, 1.1
        if t <= t0 or vis <= 0:
            return
        fo = 1 - seg(t, t0 + dur + 0.75, t0 + dur + 1.2)
        if fo > 0:
            xs, ys, delay, ang = self._sample_wordmark(w, s)
            k = _eio_np(np.clip((t - t0 - delay) / dur, 0, 1))
            on = k > 0
            sx, sy = cx + np.cos(ang) * rf, cy + np.sin(ang) * rf
            px = sx + (xs - sx) * k + np.sin(t * 6 + ang) * 5 * s * (1 - k)
            py = sy + (y + ys - sy) * k + np.cos(t * 5 + ang) * 5 * s * (1 - k)
            p.save()
            p.setCompositionMode(QPainter.CompositionMode.CompositionMode_Plus)
            p.setRenderHint(QPainter.RenderHint.Antialiasing, False)
            for lo, hi in ((0.0, 0.33), (0.33, 0.8), (0.8, 1.01)):
                m = on & (k >= lo) & (k < hi)
                km = (lo + hi) / 2
                hot = 1 - km
                _dots(p, px[m], py[m], _rgba(255, int(180 + hot * 70), int(60 + hot * 150), (0.5 + 0.5 * km) * fo * vis), (1.8 + hot * 1.2) * max(1, s))
            p.restore()
        a = seg(t, t0 + dur + 0.45, t0 + dur + 1.0) * vis
        if a > 0:
            bh = max(40, int(160 * s))
            p.save()
            p.setOpacity(0.55 * a)
            p.setCompositionMode(QPainter.CompositionMode.CompositionMode_Plus)
            p.drawImage(QPointF(0, y - bh / 2), self._glow_image(w, s))
            p.restore()
            p.setFont(self.wordmark_font(s))
            p.setPen(_rgba(244, 181, 44, a))
            p.drawText(QRectF(0, y - bh / 2, w, bh), Qt.AlignmentFlag.AlignCenter, APP_NAME.upper())

    def _words(self, p: QPainter, t: float, tl: GenesisTimeline, w: int, s: float, y: float, vis: float) -> None:
        t0 = 9.4
        a = seg(t, t0, t0 + 0.5) * vis * 0.8
        if a > 0:
            p.setFont(_font(T.FONT_MONO, max(10, 12 * s), QFont.Weight.Medium, 6 * s))
            p.setPen(_rgba(247, 217, 139, a))
            p.drawText(QRectF(0, y - 12 * s, w, 24 * s), Qt.AlignmentFlag.AlignCenter, "ENGINEERING WORKSTATION")
        if tl.first:
            d = seg(t, t0 + 0.6, t0 + 1.2) * (1 - seg(t, HANDOFF - 0.3, HANDOFF)) if tl.mode != REDUCED else 1.0
            d *= vis
            if d > 0:
                p.setFont(_font(T.FONT_UI, max(13, 20 * s), QFont.Weight.Light))
                p.setPen(_rgba(247, 217, 139, d))
                p.drawText(QRectF(0, y + 28 * s, w, 26 * s), Qt.AlignmentFlag.AlignCenter, "Created with love.")

    # ----- the real start-up checks -----
    def _boot_log(self, p: QPainter, tl: GenesisTimeline, t: float, h: int, s: float, checks: Sequence[BootCheck], home: float) -> None:
        a = (1 - home) * (1 - seg(t, HANDOFF, HANDOFF + 0.4) if tl.mode != REDUCED else 1)
        if a <= 0 or not checks:
            return
        f = _font(T.FONT_MONO, max(10, 11 * s))
        p.setFont(f)
        line = max(16, 18 * s)
        n = len(checks)
        for i, ch in enumerate(checks):
            shown, result = tl.check_reveal(i)
            if not shown:
                continue
            y = h - 30 * s - (n - 1 - i) * line
            p.setPen(_rgba(247, 217, 139, 0.62 * a))
            p.drawText(QPointF(24 * s, y), ch.label)
            if result:
                colour = {FAIL: (248, 113, 113), WARN: (251, 191, 36)}.get(ch.level, (74, 222, 128))
                mark = {FAIL: "✕ ", WARN: "! "}.get(ch.level, "✓ ")
                p.setPen(_rgba(*colour, a))
                p.drawText(QPointF(24 * s + 300 * max(1.0, s), y), mark + ch.result)
            else:
                p.setPen(_rgba(247, 217, 139, 0.45 * a))
                p.drawText(QPointF(24 * s + 300 * max(1.0, s), y), "…")


class LaunchOverlay(QWidget):
    """Covers the main window during the sequence; Home shows through as it fades. Emits `done` once."""

    done = pyqtSignal()

    def __init__(self, parent: QWidget, timeline: Optional[GenesisTimeline] = None, checks: Sequence[BootCheck] = (),
                 target: Optional[Callable[[], Target]] = None):
        super().__init__(parent)
        self.setObjectName("launch")
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setAccessibleName(f"{APP_NAME} is starting")
        self.timeline = timeline or GenesisTimeline(EVERYDAY)
        self.checks: List[BootCheck] = list(checks)
        self._target_fn = target
        self.painter = GenesisPainter()
        self._finished = False
        self._last = 0.0
        self.timer = QTimer(self)
        self.timer.timeout.connect(self._tick)

    def start(self) -> None:
        self.setGeometry(self.parent().rect())
        # prepare the name's ember positions and glow now, so the first frame that needs them does not stall
        s = self.painter.layout(self.width(), self.height())[0]
        try:
            self.painter._sample_wordmark(self.width(), s)
            self.painter._glow_image(self.width(), s)
        except Exception:  # only a warm-up: the frame computes them itself if this fails
            pass
        self.show()
        self.raise_()
        self.setFocus()
        self._last = time.perf_counter()
        self.timer.start(16)
        # a safety net: whatever happens to the animation, the app is revealed
        QTimer.singleShot(int((self.timeline.total + 4.0) * 1000), self.finish)

    def _tick(self) -> None:
        now = time.perf_counter()
        dt, self._last = min(0.1, now - self._last), now
        if self.geometry() != self.parent().rect():
            self.setGeometry(self.parent().rect())
        finished = self.timeline.tick(dt)
        # while the scene covers everything, Qt need not repaint the window underneath every frame
        self.setAttribute(Qt.WidgetAttribute.WA_OpaquePaintEvent, self.timeline.home_alpha <= 0.0)
        self.update()
        if finished:
            self.finish()

    def target(self) -> Target:
        if self._target_fn is None:
            return None
        try:
            return self._target_fn()
        except Exception:
            return None

    def paintEvent(self, _e) -> None:
        p = QPainter(self)
        try:
            self.painter.paint(p, self.width(), self.height(), self.timeline, self.checks, self.target() if self.timeline.handoff > 0 else None)
        finally:
            p.end()

    def skip(self) -> None:
        if self.timeline.t < self.timeline.skip_target:
            self.timeline.skip()
            self.update()
        else:
            self.finish()

    def finish(self) -> None:
        if self._finished:
            return
        self._finished = True
        self.timer.stop()
        if self.timeline.home_alpha >= 1.0 or not self.isVisible():
            self._close()
            return
        fx = QGraphicsOpacityEffect(self)
        self.setGraphicsEffect(fx)
        a = QPropertyAnimation(fx, b"opacity", self)
        a.setDuration(FADE_MS)
        a.setStartValue(1.0)
        a.setEndValue(0.0)
        a.setEasingCurve(QEasingCurve.Type.InOutCubic)
        a.finished.connect(self._close)
        a.start()
        self._anim = a

    def _close(self) -> None:
        self.hide()
        self.done.emit()
        self.deleteLater()

    def mousePressEvent(self, e) -> None:
        self.skip()

    def keyPressEvent(self, e) -> None:
        if e.key() in (Qt.Key.Key_Escape, Qt.Key.Key_Return, Qt.Key.Key_Enter, Qt.Key.Key_Space):
            self.skip()
        else:
            super().keyPressEvent(e)


def render_frame(w: int, h: int, timeline: GenesisTimeline, checks: Sequence[BootCheck] = (), target: Target = None,
                 painter: Optional[GenesisPainter] = None, background: Optional[QImage] = None) -> QImage:
    """One frame as an image (tests, screenshots, documentation). `background` stands in for the window underneath."""
    img = QImage(w, h, QImage.Format.Format_ARGB32_Premultiplied)
    img.fill(QColor(T.BG))
    p = QPainter(img)
    if background is not None:
        p.drawImage(QRectF(0, 0, w, h), background)
    (painter or GenesisPainter()).paint(p, w, h, timeline, checks, target if timeline.handoff > 0 else None)
    p.end()
    return img


__all__ = ["GenesisPainter", "LaunchOverlay", "render_frame", "TOTAL"]
