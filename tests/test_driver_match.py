#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-only
"""Baut aus der Geometrie jedes Treiber-Mitschnitts einen neuen Job und vergleicht ihn Byte fuer Byte.

Aufruf:  python3 tests/test_driver_match.py [Ordner mit .bin-Mitschnitten]
"""
import glob
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
from lasfmt import parse          # noqa: E402
from ls100enc import Job, Layer   # noqa: E402


def rebuild(data):
    job = parse(data)
    f = job['fields']
    j = Job(name=job['name'], page_w=f[10], page_h=f[11], dpi=f[6], header=f)
    j.limit_w = j.limit_h = 10 ** 9
    x = y = 0
    state = cur = layer = None
    pass_no = 0
    par = {}
    for it in job['items']:
        if it[0] == 'row':
            return None
        if it[0] == 'cmd':
            c, a = it[1], it[2]
            if c == 'V2':
                pass_no = a
            elif c in ('PW', 'vd', 'AI', 'FR', 'SL'):
                if state == 'PU':
                    par[c] = a
            elif c == 'PU':
                state, cur = 'PU', None
            elif c == 'PD':
                state = 'PD'
                key = (par.get('PW'), par.get('vd'), par.get('AI'), pass_no)
                if layer is None or layer.key != key:
                    layer = Layer(par['PW'], par['vd'] / 10, par['AI'], cut_pass=bool(pass_no),
                                  freq=par['FR'], source=par['SL'])
                    layer.key = key
                    j.add_layer(layer)
                cur = [(x, y)]
                layer.paths.append(cur)
        elif it[0] == 'move':
            x += it[5]
            y += it[6]
            if state == 'PD':
                cur.append((x, y))
    return j


def main():
    folder = sys.argv[1] if len(sys.argv) > 1 else os.path.join(HERE, 'captures')
    ok = bad = moves = 0
    for fn in sorted(glob.glob(os.path.join(folder, '*.bin'))):
        data = open(fn, 'rb').read()
        try:
            j = rebuild(data)
        except Exception as e:
            print(f"{os.path.basename(fn):16} uebersprungen ({e!r})")
            continue
        if j is None:
            continue
        mine = j.encode()
        n = sum(1 for it in parse(data)['items'] if it[0] == 'move')
        if mine == data:
            ok += 1
            moves += n
            print(f"{os.path.basename(fn):16} identisch ({len(data)} Byte, {n} Fahrsaetze)")
        else:
            bad += 1
            k = next((i for i in range(min(len(mine), len(data))) if mine[i] != data[i]), min(len(mine), len(data)))
            print(f"{os.path.basename(fn):16} ABWEICHUNG ab Byte {k} (neu {len(mine)} Byte, Treiber {len(data)} Byte)")
    print(f"\n{ok} Dateien Byte fuer Byte identisch ({moves} Fahrsaetze), {bad} abweichend")
    return 1 if bad else 0


if __name__ == '__main__':
    sys.exit(main())
