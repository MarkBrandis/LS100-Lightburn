#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-only
"""Bahnplaner des Gravograph-L-Solution-Treibers 7.27, nachgebaut aus gravolas.dll.

Der Originaltreiber rechnet im "neuen" Protokoll (12-Byte-Fahrsaetze) jede Bewegung selbst aus:
  * Schneidbewegungen (Stift unten): Eckengeschwindigkeiten, Beschleunigungen, Spitzengeschwindigkeit
  * Leerfahrten (Stift oben): S-Kurve aus bis zu 39 Teilsaetzen
Die Funktionen hier bilden die Routinen 0x1002f650 (Bewegung anhaengen), 0x1002bdc0 (Kette planen)
und 0x10029a80 (Zeitschaetzung) nach. Einheiten: Wege in 0,01 mm, Geschwindigkeit mm/s, Beschleunigung mm/s^2.
"""
import math

# Konstanten aus der DLL (der Treiber rechnet mit diesen gerundeten Werten, nicht mit math.pi)
HALF_PI = 1.57079615
ANG_MIN = 1e-07
INT16_MAX = 32767


class Params:
    """ParamVitVectStd - gilt u.a. fuer L-Solution 100 und 100 IQ."""
    vmin_travel = 3      # +0x04  Start-/Stoppgeschwindigkeit Leerfahrt
    vmin_cut = 3         # +0x06  Start-/Stoppgeschwindigkeit Schnitt, zugleich erlaubter Achssprung an Ecken
    acc_scurve = 1000    # +0x08  mittlere Beschleunigung der S-Kurve (Leerfahrt)
    acc_short = 400      # +0x0a  Beschleunigung kurzer Leerfahrten (<= 5 mm)
    acc_cut = 400        # +0x0c  Beschleunigung Schnitt (erster Satz / Obergrenze)
    vmax_travel = 500    # +0x0e  Hoechstgeschwindigkeit Leerfahrt
    vmax_cut = 200       # +0x10  Hoechstgeschwindigkeit Schnitt bei 100 %
    scurve_min_units = 500.0   # Leerfahrten bis 5 mm ohne S-Kurve
    buf_bytes = 60000          # Satzpuffer des Treibers (5000 Saetze)
    buf_reserve = 0x4b0        # Kette wird geplant, sobald weniger als 100 Saetze Platz bleiben


def ftol(x):
    """C-Cast double -> int (Abschneiden zur Null)."""
    return int(x)


def arrondi(x):
    """Rundung des Treibers (0x10029670): ab ,5 vom Betrag weg von Null."""
    i = int(x)
    if 0.5 <= abs(x - i):
        x = x + 1 if 0 <= x else x - 1
    return int(x)


def idiv(a, b):
    """Ganzzahldivision wie in C (Abschneiden zur Null)."""
    q = abs(a) // abs(b)
    return -q if (a < 0) != (b < 0) else q


def i16(v):
    """Wert so, wie er in einem 16-Bit-Feld landet."""
    v &= 0xFFFF
    return v - 0x10000 if v & 0x8000 else v


class Chain:
    """Eine zusammenhaengende Folge von Fahrsaetzen (entspricht stoc_var_bin2 im Treiber)."""

    def __init__(self, pen_down, x, y, speed10=1000):
        self.pen_down = pen_down     # p.8
        self.speed10 = speed10       # p.c  Geschwindigkeit in Promille (nur fuer die Zeitschaetzung)
        self.x = x                   # p.10 aktuelle Position
        self.y = y                   # p.14
        self.recs = []               # [v_ein, v_aus, v_max, a, dx, dy]
        self.pts = []                # absolute Endpunkte als double

    def __len__(self):
        return len(self.recs)

    def _append(self, pos, a, dx, dy):
        dx = i16(dx)
        dy = i16(dy)
        pos[0] += dx
        pos[1] += dy
        self.pts.append([pos[0], pos[1]])
        self.recs.append([0, 0, 0, i16(a), dx, dy])

    def full(self, P=Params):
        return len(self.recs) * 12 + P.buf_reserve > P.buf_bytes


def add_move(ch, tx, ty, P=Params):
    """Bewegung zum Punkt (tx, ty) anhaengen (0x1002f650). Liefert True, wenn die Kette jetzt geplant werden muss."""
    pos = [float(ch.x), float(ch.y)]
    dx = tx - ch.x
    dy = ty - ch.y
    ch.x += dx
    ch.y += dy
    if ch.pen_down:
        _add_split(ch, pos, dx, dy, P.acc_cut)
    else:
        _add_travel(ch, pos, dx, dy, P)
    return ch.full(P)


def _add_split(ch, pos, dx, dy, acc):
    """Satz anhaengen; laenger als 32767 Einheiten wird in gleiche Teile zerlegt."""
    length = arrondi(math.sqrt(float(dx * dx + dy * dy)))
    if length > INT16_MAX:
        n = idiv(length, INT16_MAX) + 1
        ddx, ddy, dl = idiv(dx, n), idiv(dy, n), idiv(length, n)
        sx = sy = sl = 0
        while n > 1:
            n -= 1
            if dl != 0:
                ch._append(pos, acc, ddx, ddy)
            sx += ddx
            sy += ddy
            sl += dl
        dx -= sx
        dy -= sy
        length -= sl
    if length != 0:
        ch._append(pos, acc, dx, dy)


def _add_travel(ch, pos, dx, dy, P):
    length_u = math.sqrt(float(dx * dx + dy * dy))
    if not (P.scurve_min_units < length_u):
        if 0 < length_u:
            ch._append(pos, P.acc_short, dx, dy)
        return
    total_dx, total_dy = dx, dy
    vmax = float(P.vmax_travel)
    acc = float(P.acc_scurve)
    T = vmax / acc
    half = acc * 0.5 * T * T
    if half + half < length_u / 100.0:
        pass                                     # lange Fahrt: Hoechstgeschwindigkeit wird erreicht
    else:
        half = length_u / 100.0 / 2.0
        T = math.sqrt(half / (acc * 0.5))
    dt = T / 2.0 / 10.0
    jerk = acc * 2.0 / (T / 2.0)
    tps = [0.0] * 20
    tps[0] = dt
    for k in range(1, 20):
        tps[k] = tps[k - 1] + dt
    tacc = [0.0] * 20
    for k in range(10):
        tacc[k] = jerk * tps[k]
    for k in range(10, 19):
        tacc[k] = tacc[9 - (k - 9)]
    tacc[19] = 0.0
    vit = [0.0] * 20
    vit[0] = tacc[0] * tps[0]
    for k in range(1, 20):
        vit[k] = (tps[k] - tps[k - 1]) * tacc[k] + vit[k - 1]
    dabs = [0.0] * 20
    dabs[0] = 0.5 * tacc[0] * tps[0] * tps[0]
    for k in range(1, 20):
        dabs[k] = (tps[k] - tps[k - 1]) * vit[k - 1] + dabs[k - 1] \
            + 0.5 * tacc[k] * (tps[k] - tps[k - 1]) * (tps[k] - tps[k - 1])
    drel = [dabs[0]] + [dabs[k] - dabs[k - 1] for k in range(1, 20)]

    segs = []
    fx = dx / 100.0
    fy = dy / 100.0
    fl = math.sqrt(fx * fx + fy * fy)
    for k in range(20):
        while drel[k] < fl and 0.01 < fl:
            fx /= 2.0
            fy /= 2.0
            fl = math.sqrt(fx * fx + fy * fy)
        if 0.01 < fl:
            sx = i16(arrondi(fx * 100.0))
            sy = i16(arrondi(fy * 100.0))
            dx -= sx
            dy -= sy
            segs.append((sx, sy, i16(ftol(tacc[k]))))
        fx = dx / 100.0
        fy = dy / 100.0
        fl = math.sqrt(fx * fx + fy * fy)

    for sx, sy, a in segs:
        ch._append(pos, a, sx, sy)
    # Mittelstueck (gleichfoermige Fahrt)
    dx = total_dx - 2 * (total_dx - dx)
    dy = total_dy - 2 * (total_dy - dy)
    _add_split(ch, pos, dx, dy, 0)
    for sx, sy, a in reversed(segs):
        ch._append(pos, a, sx, sy)


def plan(ch, P=Params):
    """Kette durchrechnen (0x1002bdc0). Liefert (Saetze, geschaetzte Zeit in s)."""
    recs = ch.recs
    pts = [p[:] for p in ch.pts]
    n = len(recs)
    if n == 0:
        return [], 0.0
    step = 0.1
    if ch.pen_down:
        vcap = P.vmax_cut
        vmin = float(P.vmin_cut)
    else:
        vcap = P.vmax_travel
        vmin = float(P.vmin_travel)

    if n <= 1:
        recs[0][0] = ftol(vmin)
        recs[0][1] = ftol(vmin)
        recs[0][2] = vcap
    else:
        # 1) Punkte glaetten (ab 5 Saetzen): halber Weg zum gleitenden 5-Punkte-Mittel, hoechstens 1 Einheit
        if n >= 5:
            for i in range(n - 1, -1, -1):
                if i in (n - 1, n - 2, 1, 0):
                    continue
                sx = sy = 0.0
                for k in (4, 3, 2, 1, 0):
                    q = pts[i + 2 - k]
                    sx += q[0]
                    sy += q[1]
                sx /= 5.0
                sy /= 5.0
                x = (pts[i][0] + sx) / 2.0
                y = (pts[i][1] + sy) / 2.0
                if pts[i][0] + 1.0 < x:
                    x = pts[i][0] + 1.0
                if pts[i][0] - 1.0 > x:
                    x = pts[i][0] - 1.0
                if 0.0 > x:
                    x = 0.0
                if pts[i][1] + 1.0 < y:
                    y = pts[i][1] + 1.0
                if pts[i][1] - 1.0 > y:
                    y = pts[i][1] - 1.0
                if 0.0 > y:
                    y = 0.0
                pts[i][0] = x
                pts[i][1] = y
        # 2) absolute Punkte -> Teilstrecken
        px, py = pts[0]
        pts[0] = [float(recs[0][4]), float(recs[0][5])]
        for i in range(1, n):
            pts[i][0] -= px
            pts[i][1] -= py
            px += pts[i][0]
            py += pts[i][1]

        def fold(ay, ax):
            a = math.atan2(ay, ax)
            if HALF_PI < a:
                a = HALF_PI
            if ANG_MIN > a:
                a = ANG_MIN
            return a

        # 3) Richtungswinkel im ersten Quadranten
        ang = [fold(abs(pts[i][1]), abs(pts[i][0])) for i in range(n)]
        # 4) Winkel glaetten, begrenzt auf die Winkelaufloesung der Strecke
        if n >= 5:
            for i in range(n - 1, -1, -1):
                if i in (n - 1, n - 2, 1, 0):
                    continue
                s = 0.0
                for k in (4, 3, 2, 1, 0):
                    s += ang[i + 2 - k]
                s /= 5.0
                a = (ang[i] + s) / 2.0
                ax = abs(pts[i][0])
                ay = abs(pts[i][1])
                if ay < ax:
                    ay += 1.0
                else:
                    ax += 1.0
                tol = abs(fold(ay, ax) - ang[i])
                if 0.1 < tol:
                    tol = 0.1
                if ang[i] + tol < a:
                    a = ang[i] + tol
                if ang[i] - tol > a:
                    a = ang[i] - tol
                if HALF_PI < a:
                    a = HALF_PI
                if ANG_MIN > a:
                    a = ANG_MIN
                ang[i] = a
        rx = [math.cos(ang[i + 1]) / math.cos(ang[i]) for i in range(n - 1)]
        ry = [math.sin(ang[i + 1]) / math.sin(ang[i]) for i in range(n - 1)]

        def seglen(i):
            return math.sqrt(pts[i][0] * pts[i][0] + pts[i][1] * pts[i][1])

        def axis_limit(ci, cj, trig, ratio, vreach):
            """Achsgeschwindigkeit vor dem Knick so weit senken, bis der Sprung <= vmin ist."""
            if ci == 0.0 or cj == 0.0 or (ci > 0.0) != (cj > 0.0):
                return vmin
            v = trig * vreach
            w = v * ratio
            if w < v:
                while w + vmin < v and vmin < v and step <= v:
                    v -= step
                    w = v * ratio
            else:
                while v + vmin < w and vmin < v and step <= v:
                    v -= step
                    w = v * ratio
            return v

        # 5) Vorwaertslauf: Geschwindigkeit an jedem Knick
        vj = [0.0] * n
        cur = vmin
        for i in range(n - 1):
            vreach = math.sqrt(float(recs[i][3]) * 2.0 * seglen(i) / 100.0 + cur * cur)
            if float(vcap) < vreach:
                vreach = float(vcap)
            a1 = ang[i]
            vx = axis_limit(pts[i][0], pts[i + 1][0], math.cos(a1), rx[i], vreach)
            vy = axis_limit(pts[i][1], pts[i + 1][1], math.sin(a1), ry[i], vreach)
            if vmin > vx:
                vx = vmin
            if vmin > vy:
                vy = vmin
            lx = vx / math.cos(a1)
            ly = vy / math.sin(a1)
            if vreach < lx:
                lx = vreach
            if vreach < ly:
                ly = vreach
            vj[i] = ly if ly < lx else lx
            cur = vj[i]
        vj[n - 1] = vmin

        def backward():
            for i in range(n - 1, 0, -1):
                v = math.sqrt(float(recs[i][3]) * 2.0 * seglen(i) / 100.0 + vj[i] * vj[i])
                if v < vj[i - 1]:
                    vj[i - 1] = v

        # 6) Rueckwaertslauf mit der Grundbeschleunigung
        backward()
        if ch.pen_down:
            # 7) geschwindigkeitsabhaengige Beschleunigung (ab dem zweiten Satz) und zweiter Durchgang
            for i in range(n - 1):
                j = i + 1
                low = vj[j] if vj[j] <= vj[i] else vj[i]
                acc = float(P.acc_cut - 100) / math.sqrt(low * 100.0 / float(vcap)) + 100.0
                v = math.sqrt(2.0 * acc * seglen(j) / 100.0 + vj[i] * vj[i])
                if vj[j] < v:
                    v = vj[j]
                vj[j] = v
                recs[j][3] = i16(arrondi(acc))
            backward()
        # 8) Saetze fuellen
        recs[0][0] = ftol(vmin)
        recs[0][1] = i16(arrondi(vj[0]))
        recs[0][2] = vcap
        for k in range(1, n):
            recs[k][0] = recs[k - 1][1]
            recs[k][1] = i16(arrondi(vj[k]))
            recs[k][2] = vcap

    # 9) Spitzengeschwindigkeit, wenn die Strecke fuer v_max zu kurz ist
    for r in recs:
        vin, vout, vpk, a, dx, dy = r
        length = math.sqrt(float(dx) * float(dx) + float(dy) * float(dy)) / 100.0
        if a == 0:
            d1 = _div0(float(vpk) * vpk - float(vin) * vin)
            d2 = _div0(float(vpk) * vpk - float(vout) * vout)
        else:
            d1 = (float(vpk) * vpk - float(vin) * vin) / (float(a) * 2.0)
            d2 = (float(vpk) * vpk - float(vout) * vout) / (float(a) * 2.0)
        s = d1 + d2
        if s > length:                      # NaN faellt wie im Original durch
            r[2] = i16(ftol(math.sqrt((float(a) * 2.0 * length + float(vin) * vin + float(vout) * vout) / 2.0)) + 1)
    return [tuple(r) for r in recs], estimate_time(ch, recs, P)


def _div0(x):
    if x > 0:
        return math.inf
    if x < 0:
        return -math.inf
    return math.nan


def estimate_time(ch, recs, P=Params):
    """Zeitschaetzung des Treibers (0x10029a80) fuer eine geplante Kette."""
    t = 0.0
    if ch.pen_down:
        lim = 0.2 if ch.speed10 == 0 else float(i16(P.vmax_cut) * ch.speed10) / 1000.0
    else:
        lim = float(P.vmax_travel)
    prev = float(recs[0][0])
    for vin, vout, vpk, a, dx, dy in recs:
        if ch.pen_down:
            v = float(vpk) - float((1000 - ch.speed10) * vpk * 50) / 100000.0
            vp = v if v <= lim else lim
        else:
            vp = float(vpk)
        ve = float(vout) if float(vout) <= vp else vp
        dist = 0.0
        if a != 0:
            t += (vp - prev) / float(a)
            dist = (vp * vp - prev * prev) / float(a * 2)
            t += (vp - ve) / float(a)
            dist += (vp * vp - ve * ve) / float(a * 2)
        dist = math.sqrt(float(dx) * dx + float(dy) * dy) / 100.0 - dist
        if vp != 0.0:
            t += dist / vp
        prev = ve
    return t
