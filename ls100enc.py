#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-only
"""Erzeugt Jobdateien fuer Gravograph L-Solution (LS100 IQ) im Format des Treibers 7.27 - nur Vektor.

Aufbau einer Jobdatei (alles Big-Endian):
    "!LB 1;" "!LA 192;" + 192 Byte Kopf (16 Byte Name + 44 x int32)
    danach Befehle  FF FD + 2 ASCII + uint16  und 12-Byte-Fahrsaetze (6 x int16)

Koordinaten: 0,01 mm, Ursprung links oben auf der Platte, y nach unten.
"""
import struct

from ls100plan import Chain, Params, add_move, plan

# Kopf, wie ihn der Treiber fuer "L-Solution 100 IQ, 35 W" schreibt (aus einem Mitschnitt des Windows-Treibers)
HEADER_LS100IQ = [0, 0, 0, 270, 0, 0, 500, 500, 25, 60, 40000, 2000, 1, 0, 0, 1, 0, 50, 0, -1, 0, 2, 0, 0,
                  1, 0, 0, 0, 35, 100, 0, 100, 0, 0, 0, 0, 0, 0, 0, 0, 600, 458779, -1, 10]
H_MACHINE, H_DPI_X, H_DPI_Y, H_PAGE_W, H_PAGE_H, H_WATT = 3, 6, 7, 10, 11, 28

# Sicherheitsgrenzen des Encoders (unabhaengig davon, was LightBurn schickt)
BED_W = 46000          # 460 mm
BED_H = 30500          # 305 mm


class Layer:
    """Eine Parametergruppe (entspricht einer Farbzeile im Treiber)."""

    def __init__(self, power, speed, air=False, cut_pass=False, freq=250, source=1):
        self.power = int(power)              # Leistung in %
        self.speed10 = int(round(speed * 10))  # Geschwindigkeit in Promille (20 % -> 200)
        self.air = bool(air)
        self.cut_pass = bool(cut_pass)       # True = Durchgang "Schneiden" (V2 1), laeuft nach allen anderen
        self.freq = int(freq)
        self.source = int(source)
        self.paths = []                      # Polylinien: Listen von (x, y) in 0,01 mm

    def add_path(self, pts):
        pts = [(int(x), int(y)) for x, y in pts]
        clean = [pts[0]]
        for p in pts[1:]:
            if p != clean[-1]:
                clean.append(p)
        if len(clean) >= 2:
            self.paths.append(clean)


class Job:
    def __init__(self, name='LB', page_w=BED_W, page_h=BED_H, dpi=500, header=None):
        self.name = name
        self.page_w = int(page_w)
        self.page_h = int(page_h)
        self.dpi = int(dpi)
        self.header = list(header or HEADER_LS100IQ)
        self.layers = []
        self.max_power = 100
        self.limit_w = BED_W
        self.limit_h = BED_H

    def add_layer(self, layer):
        self.layers.append(layer)
        return layer

    def check(self):
        """Wirft ValueError, wenn der Job ausserhalb der Grenzen liegt."""
        if not (0 < self.page_w <= self.limit_w and 0 < self.page_h <= self.limit_h):
            raise ValueError(f"Plattengroesse {self.page_w / 100} x {self.page_h / 100} mm ausserhalb des Tisches")
        for n, layer in enumerate(self.layers):
            if not 0 <= layer.power <= self.max_power:
                raise ValueError(f"Ebene {n}: Leistung {layer.power} % ausserhalb 0..{self.max_power}")
            if not 1 <= layer.speed10 <= 1000:
                raise ValueError(f"Ebene {n}: Geschwindigkeit {layer.speed10 / 10} % ausserhalb 0,1..100")
            for path in layer.paths:
                for x, y in path:
                    if not (0 <= x <= self.page_w and 0 <= y <= self.page_h):
                        raise ValueError(f"Ebene {n}: Punkt ({x / 100:.2f}, {y / 100:.2f}) mm liegt ausserhalb "
                                         f"der Platte {self.page_w / 100:.0f} x {self.page_h / 100:.0f} mm")

    def encode(self):
        self.check()
        return _encode(self)


def cmd(code, arg):
    return b'\xff\xfd' + code.encode('ascii') + struct.pack('>H', arg & 0xFFFF)


def _records(recs):
    return b''.join(struct.pack('>6h', *r) for r in recs)


def _encode(job):
    hdr = list(job.header)
    hdr[H_DPI_X] = hdr[H_DPI_Y] = job.dpi
    hdr[H_PAGE_W] = job.page_w
    hdr[H_PAGE_H] = job.page_h
    name = job.name.encode('latin1', 'replace')[:16].ljust(16, b' ')
    block = name + struct.pack('>44i', *hdr)
    out = [b'!LB 1;', b'!LA %d;' % len(block), block]

    state = {'x': 0, 'y': 0, 'down': False, 'time': 0.0}
    last = {}

    def run_chain(pen_down, speed10, points):
        ch = Chain(pen_down, state['x'], state['y'], speed10)
        for x, y in points:
            if add_move(ch, x, y):
                flush(ch)
        flush(ch)
        state['x'], state['y'] = ch.x, ch.y

    def flush(ch):
        if len(ch):
            recs, t = plan(ch)
            state['time'] += t
            out.append(_records(recs))
            ch.recs = []
            ch.pts = []

    def params(layer):
        want = [('DPh', 'DP', (job.dpi >> 16) & 0xFFFF), ('DPl', 'DP', job.dpi & 0xFFFF),
                ('PW', 'PW', layer.power), ('VD', 'VD', layer.speed10 // 10), ('vd', 'vd', layer.speed10),
                ('AI', 'AI', 1 if layer.air else 0), ('FR', 'FR', layer.freq), ('SL', 'SL', layer.source)]
        dp_changed = last.get('DPh') != want[0][2] or last.get('DPl') != want[1][2]
        for key, code, val in want:
            changed = dp_changed if key in ('DPh', 'DPl') else last.get(key) != val
            if changed:
                out.append(cmd(code, val))
                last[key] = val

    out.append(cmd('V2', 0))
    for pass_no in (0, 1):
        layers = [l for l in job.layers if l.cut_pass == bool(pass_no) and l.paths]
        if pass_no == 1:
            if not layers:
                continue
            if state['down']:
                out.append(cmd('PU', 0))
                state['down'] = False
            out.append(cmd('V2', 1))
        for layer in layers:
            for path in layer.paths:
                out.append(cmd('PU', 0))
                state['down'] = False
                run_chain(False, 1000, [path[0]])
                params(layer)
                out.append(cmd('PD', 0))
                state['down'] = True
                run_chain(True, layer.speed10, path[1:])
    out.append(cmd('PU', 0))
    out.append(cmd('AI', 0))
    out.append(cmd('OP', 0))
    secs = int(state['time'])
    out.append(cmd('TE', (secs >> 16) & 0xFFFF))
    out.append(cmd('TE', secs & 0xFFFF))
    out.append(cmd('JF', 0))
    return b''.join(out)
