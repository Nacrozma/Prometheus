"""The launch sequence's newborn sun, painted with QPainter.

A faithful port of `drawSun` in the approved mockup (`docs/redesign/prototypes/prometheus-boot.html`, concept
"Stellar Genesis"). Parts are listed outside in:
* a wide warm glow;
* three layers of flickering corona flames;
* sixteen thin curved streamers;
* five prominence loops;
* when the sun is energetic, a travelling shock arc and a flare spark;
* the white-hot photosphere: granulation, sunspots, a filament, a highlight and limb darkening;
* the rim (with still sparks around it under Reduce motion).

Pseudo-random layout values come from the same Park-Miller sequence as the mockup (seed 11), so spots,
prominences and streamers sit where the owner saw them. Nothing is simulated: any moment can be drawn
from its time alone (skip, tests, screenshots).
"""

from __future__ import annotations

import math
from typing import List, Optional, Tuple

from PyQt6.QtCore import QPointF, QRectF, Qt
from PyQt6.QtGui import QBrush, QColor, QImage, QLinearGradient, QPainter, QPainterPath, QPen, QPolygonF, QRadialGradient, QTransform

TAU = 6.2832


def _park_miller(seed: int):
    s = seed

    def nxt() -> float:
        nonlocal s
        s = (s * 16807) % 2147483647
        return s / 2147483647

    return nxt


_R0 = _park_miller(11)
PH = [[_R0() * TAU for _ in range(4)] for _ in range(3)]
STRM = [_R0() * TAU for _ in range(16)]
PROM: List[Tuple[float, float, float, float]] = []  # angle, span, height, phase
for _i in range(5):
    _a = _i * 1.3 + _R0() * 0.6
    _s = 0.16 + _R0() * 0.16
    _h = 0.2 + _R0() * 0.3
    PROM.append((_a, _s, _h, _R0() * TAU))
SPOTS = []  # latitude, longitude, size
for _i in range(4):
    _lat = (_R0() - 0.5) * 0.9
    _lon = _R0() * TAU
    SPOTS.append((_lat, _lon, 0.05 + _R0() * 0.06))


def _rgba(r: float, g: float, b: float, a: float) -> QColor:
    return QColor(int(r), int(g), int(b), max(0, min(255, int(a * 255))))


_GRAN: Optional[QImage] = None


def granulation() -> QImage:
    """The 256×256 seamless granulation tile (built once, about 1,500 convection cells)."""
    global _GRAN
    if _GRAN is not None:
        return _GRAN
    img = QImage(256, 256, QImage.Format.Format_ARGB32_Premultiplied)
    img.fill(QColor("#b9500c"))
    p = QPainter(img)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.setPen(Qt.PenStyle.NoPen)
    r = _park_miller(7)
    for _ in range(1500):
        x, y, s, hot = r() * 256, r() * 256, 2.5 + r() * 5.5, r()
        for dx in (-256, 0, 256):
            for dy in (-256, 0, 256):
                X, Y = x + dx, y + dy
                if X < -8 or X > 264 or Y < -8 or Y > 264:
                    continue
                g = QRadialGradient(QPointF(X, Y), s)
                g.setColorAt(0, _rgba(255, 200 + int(hot * 50), 110 + int(hot * 80), 0.5 + hot * 0.45))
                g.setColorAt(0.65, _rgba(255, 140, 40, 0.18))
                g.setColorAt(1, _rgba(110, 28, 0, 0.4))
                p.setBrush(g)
                p.drawEllipse(QPointF(X, Y), s, s)
    p.end()
    _GRAN = img
    return img


_GLOW: dict = {}


def _glow_image(R: float, M: float) -> QImage:
    """The wide glow at its brightest, for one sun size (rounded, so the gentle size wobble reuses it)."""
    key = (round(R / 2), round(M / R, 2))
    img = _GLOW.get(key)
    if img is None:
        _GLOW.clear()  # one size at a time: it changes only while the sun grows or flies
        n = max(2, int(math.ceil(2 * M)))
        img = QImage(n, n, QImage.Format.Format_ARGB32_Premultiplied)
        img.fill(0)
        q = QPainter(img)
        q.setRenderHint(QPainter.RenderHint.Antialiasing)
        q.setPen(Qt.PenStyle.NoPen)
        c = n / 2
        q.setBrush(_ring_gradient(c, c, R * 0.9, M, (
            (0.0, _rgba(255, 150, 50, 0.52)), (0.4, _rgba(255, 110, 30, 0.10 * 0.52 / 0.42)), (1.0, _rgba(255, 90, 20, 0)))))
        q.drawEllipse(QPointF(c, c), M, M)
        q.end()
        _GLOW[key] = img
    return img


def _ring_gradient(cx: float, cy: float, r0: float, r1: float, stops) -> QRadialGradient:
    """Canvas's createRadialGradient(cx, cy, r0, cx, cy, r1) as a Qt gradient: stops are placed between the
    two radii, and the inside of r0 takes the first colour."""
    g = QRadialGradient(QPointF(cx, cy), max(r1, 1e-3))
    f0 = max(0.0, min(1.0, r0 / max(r1, 1e-3)))
    g.setColorAt(0.0, stops[0][1])
    for at, c in stops:
        g.setColorAt(f0 + (1 - f0) * at, c)
    return g


def _hash(n: int, k: int) -> float:
    """A stable pseudo-random number in [0, 1) for item n, property k."""
    v = math.sin(n * 127.1 + k * 311.7) * 43758.5453
    return v - math.floor(v)


def paint_launch_sun(p: QPainter, cx: float, cy: float, R: float, T: float, *, live: bool = False, calm: bool = False,
                     max_r: Optional[float] = None) -> None:
    """Paint the sun. T: animation time (seconds). live: the energetic newborn (faster flicker, a shock arc
    and a flare). calm: Reduce motion (no wobble; a few still sparks around it)."""
    if R <= 0.5:
        return
    k = 1.0
    M = max_r or R * 3
    if not calm:
        R *= 1 + 0.007 * math.sin(T * 1.3) + (0.01 * math.sin(T * 4.1) if live else 0.0)
    p.save()
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.setPen(Qt.PenStyle.NoPen)

    # the wide warm glow (cached: it is the largest gradient; its flicker is an opacity change)
    flicker = (0.42 + (0.1 * math.sin(T * 3) if live else 0.0)) / 0.52
    p.save()
    p.setOpacity(p.opacity() * flicker)
    p.drawImage(QRectF(cx - M, cy - M, 2 * M, 2 * M), _glow_image(R, M))
    p.restore()

    p.setCompositionMode(QPainter.CompositionMode.CompositionMode_Plus)
    # three layers of corona flames
    for L in range(3):
        amp, base, al = (0.38, 0.24, 0.13)[L], (1.05, 1.03, 1.015)[L], (0.09, 0.16, 0.3)[L] * k
        poly = QPolygonF()
        for i in range(141):
            a = i / 140 * TAU
            n = 0.0
            for h in range(4):
                n += math.sin(a * (3 + h * 4 + L) + PH[L][h] + T * (0.35 + h * 0.22) * (-1 if h % 2 else 1)) / (h + 1.3)
            r = R * (base + amp * (0.5 + 0.4 * n) * (0.65 + 0.35 * math.sin(a * 2 + T * 0.2)))
            poly.append(QPointF(cx + math.cos(a) * r, cy + math.sin(a) * r))
        p.setBrush(_ring_gradient(cx, cy, R * 0.95, R * (base + amp * 1.1), (
            (0.0, _rgba(255, 205, 100, al * 2)), (0.5, _rgba(255, 120, 30, al)), (1.0, _rgba(255, 60, 10, 0)))))
        p.drawPolygon(poly)

    # thin curved streamers (faint and fading, so they are stroked without antialiasing: a third of the cost)
    p.setBrush(Qt.BrushStyle.NoBrush)
    p.setRenderHint(QPainter.RenderHint.Antialiasing, False)
    for i, a0 in enumerate(STRM):
        a = a0 + T * 0.015 * (1 if i % 2 else -1)
        length = R * (1.55 + 0.55 * math.sin(T * 0.45 + i * 1.3))
        bend = R * 0.25 * math.sin(T * 0.3 + i)
        x0, y0 = cx + math.cos(a) * R, cy + math.sin(a) * R
        x1, y1 = cx + math.cos(a) * length, cy + math.sin(a) * length
        g = QLinearGradient(QPointF(x0, y0), QPointF(x1, y1))
        g.setColorAt(0, _rgba(255, 190, 90, 0.2 * k))
        g.setColorAt(1, _rgba(255, 120, 40, 0))
        p.setPen(QPen(QBrush(g), max(0.6, R * 0.028)))
        path = QPainterPath(QPointF(x0, y0))
        path.quadTo(QPointF((x0 + x1) / 2 - math.sin(a) * bend, (y0 + y1) / 2 + math.cos(a) * bend), QPointF(x1, y1))
        p.drawPath(path)

    p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    # prominence loops
    for pa, ps, ph_, pp in PROM:
        a1 = pa + T * 0.012
        a2 = a1 + ps
        am = (a1 + a2) / 2
        hh = R * ph_ * (0.55 + 0.45 * math.sin(T * 0.6 + pp))
        P1 = QPointF(cx + math.cos(a1) * R * 0.97, cy + math.sin(a1) * R * 0.97)
        P2 = QPointF(cx + math.cos(a2) * R * 0.97, cy + math.sin(a2) * R * 0.97)
        C1 = QPointF(cx + math.cos(am - ps * 0.3) * (R + hh * 1.35), cy + math.sin(am - ps * 0.3) * (R + hh * 1.35))
        C2 = QPointF(cx + math.cos(am + ps * 0.3) * (R + hh * 1.35), cy + math.sin(am + ps * 0.3) * (R + hh * 1.35))
        loop = QPainterPath(P1)
        loop.cubicTo(C1, C2, P2)
        filled = QPainterPath(loop)
        filled.closeSubpath()
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(_rgba(255, 120, 50, 0.12 * k))
        p.drawPath(filled)
        p.setBrush(Qt.BrushStyle.NoBrush)
        for w, a in ((0.09, 0.1), (0.045, 0.26), (0.016, 0.75)):
            p.setPen(QPen(_rgba(255, 110 + int(a * 80), 60, a * k), max(0.5, R * w)))
            p.drawPath(loop)

    # the energetic newborn: a shock arc travelling outward
    if live and not calm:
        per = 5.0
        ph = (T % per) / per
        d = 0.6 + math.floor(T / per) * 2.1
        rr = min(M * 0.96, R * (1.05 + ph * 2.2))
        sector = QPolygonF()
        for j in range(25):
            a = d - 0.55 + 1.1 * j / 24
            sector.append(QPointF(cx + math.cos(a) * rr, cy + math.sin(a) * rr))
        for j in range(25):
            a = d + 0.55 - 1.1 * j / 24
            sector.append(QPointF(cx + math.cos(a) * rr * 0.84, cy + math.sin(a) * rr * 0.84))
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(_ring_gradient(cx, cy, rr * 0.84, rr, ((0.0, _rgba(255, 150, 60, 0)), (1.0, _rgba(255, 195, 115, 0.38 * (1 - ph))))))
        p.drawPolygon(sector)
    p.setCompositionMode(QPainter.CompositionMode.CompositionMode_SourceOver)

    # the photosphere: white-hot towards the upper left, deep orange at the limb
    g = QRadialGradient(QPointF(cx, cy), R, QPointF(cx - R * 0.22, cy - R * 0.25), R * 0.05)
    for at, c in ((0, "#fff6d6"), (0.25, "#ffd27a"), (0.55, "#ffa235"), (0.82, "#f06a12"), (1, "#9a3306")):
        g.setColorAt(at, QColor(c))
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(g)
    p.drawEllipse(QPointF(cx, cy), R, R)

    if R > 14:
        p.save()
        disc = QPainterPath()
        disc.addEllipse(QPointF(cx, cy), R, R)
        p.setClipPath(disc)
        box = QRectF(cx - R, cy - R, 2 * R, 2 * R)
        tile = granulation()
        sc = R / 150
        brush = QBrush(tile)
        brush.setTransform(QTransform().translate(cx - R + T * R * 0.06, cy - R).scale(sc, sc))
        p.setOpacity(0.42 * k)
        p.setCompositionMode(QPainter.CompositionMode.CompositionMode_Overlay)
        p.fillRect(box, brush)
        brush2 = QBrush(tile)
        brush2.setTransform(QTransform().translate(cx - R - T * R * 0.035, cy - R + 37).scale(sc * 1.35, sc * 1.35).rotate(30))
        p.setOpacity((0.18 + 0.14 * math.sin(T * 0.9)) * k)
        p.setCompositionMode(QPainter.CompositionMode.CompositionMode_SoftLight)
        p.fillRect(box, brush2)
        p.setCompositionMode(QPainter.CompositionMode.CompositionMode_SourceOver)
        p.setOpacity(1.0)
        # sunspots turning with the sun: a bright facula, the penumbra, the umbra
        for lat, lon0, ss in SPOTS:
            lon = lon0 + T * 0.07
            c = math.cos(lon)
            if c < 0.08:
                continue
            x = cx + R * 0.93 * math.cos(lat) * math.sin(lon)
            y = cy + R * 0.93 * math.sin(lat)
            p.setBrush(_rgba(255, 235, 190, 0.16))
            p.drawEllipse(QPointF(x + R * ss * 1.2 * c, y - R * ss * 0.6), R * ss * 1.6 * c, R * ss * 1.1)
            p.setBrush(_rgba(120, 38, 6, 0.55))
            p.drawEllipse(QPointF(x, y), R * ss * c, R * ss)
            p.setBrush(_rgba(45, 12, 2, 0.85))
            p.drawEllipse(QPointF(x, y), R * ss * 0.5 * c, R * ss * 0.5)
        # a dark filament
        fl = 2.4 + T * 0.07
        pen = QPen(_rgba(70, 18, 4, 0.5 * k), max(0.7, R * 0.022))
        pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        p.setPen(pen)
        p.setBrush(Qt.BrushStyle.NoBrush)
        run: Optional[QPainterPath] = None
        for i in range(31):
            u = i / 30
            lon = fl + u * 0.75
            lat = -0.18 + u * 0.45 + 0.06 * math.sin(u * 9 + T * 0.3)
            if math.cos(lon) < 0.12:
                if run is not None:
                    p.drawPath(run)
                run = None
                continue
            pt = QPointF(cx + R * 0.95 * math.cos(lat) * math.sin(lon), cy + R * 0.95 * math.sin(lat))
            if run is None:
                run = QPainterPath(pt)
            else:
                run.lineTo(pt)
        if run is not None:
            p.drawPath(run)
        p.setPen(Qt.PenStyle.NoPen)
        # the highlight and limb darkening
        hx, hy = cx - R * 0.15, cy - R * 0.18
        hg = QRadialGradient(QPointF(hx, hy), R * 0.7)
        hg.setColorAt(0, _rgba(255, 255, 235, (0.3 + 0.1 * math.sin(T * 1.7)) * k))
        hg.setColorAt(1, _rgba(255, 240, 200, 0))
        p.setCompositionMode(QPainter.CompositionMode.CompositionMode_Plus)
        p.fillRect(box, QBrush(hg))
        p.setCompositionMode(QPainter.CompositionMode.CompositionMode_SourceOver)
        p.fillRect(box, QBrush(_ring_gradient(cx, cy, R * 0.55, R, ((0.0, _rgba(120, 30, 0, 0)), (1.0, _rgba(110, 25, 0, 0.55))))))
        p.restore()

    # the rim, the flare spark and the sparks thrown off
    p.setCompositionMode(QPainter.CompositionMode.CompositionMode_Plus)
    p.setBrush(Qt.BrushStyle.NoBrush)
    p.setPen(QPen(_rgba(255, 120, 70, 0.55 * k), max(0.8, R * 0.03)))
    p.drawEllipse(QPointF(cx, cy), R * 1.01, R * 1.01)
    if live and not calm:
        ph = (T * 0.5) % 1
        fa = 1.1 + math.floor(T * 0.5) * 2.4
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(_rgba(255, 250, 220, (1 - ph) * 0.8))
        p.drawEllipse(QPointF(cx + math.cos(fa) * R * 0.98, cy + math.sin(fa) * R * 0.98), R * 0.07 * (1 + ph), R * 0.07 * (1 + ph))
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.setPen(QPen(_rgba(255, 200, 120, (1 - ph) * 0.5), max(0.5, R * 0.015)))
        p.drawEllipse(QPointF(cx + math.cos(fa) * R, cy + math.sin(fa) * R), R * 0.5 * ph, R * 0.5 * ph)
    if calm and R > 14:
        _still_sparks(p, cx, cy, R, k)
    p.restore()


def _still_sparks(p: QPainter, cx: float, cy: float, R: float, k: float) -> None:
    """Reduce motion: 24 still sparks hang around the sun, as in the mockup."""
    p.setPen(Qt.PenStyle.NoPen)
    f = 0.75
    p.setBrush(_rgba(255, 180 + int(f * 60), 90 + int(f * 80), f * 0.75 * k))
    rr = max(0.6, R * 0.018 * (0.5 + f))
    for n in range(24):
        a = _hash(n, 1) * TAU
        r = R * (1.05 + _hash(n, 2) * 0.9)
        p.drawEllipse(QPointF(cx + math.cos(a) * r, cy + math.sin(a) * r), rr, rr)
