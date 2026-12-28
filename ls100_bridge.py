#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-only
"""LightBurn -> Gravograph LS100 IQ: Netzwerk-Bruecke (fuer einen Raspberry Pi am USB-Anschluss des Lasers).

LightBurn sieht ein GRBL-Geraet im Netzwerk. Die Bruecke sammelt den Job ein, rechnet ihn in das
Jobformat des L-Solution-Treibers um (ls100enc.py) und schreibt ihn auf den USB-Anschluss der Maschine.
Nur Python-Standardbibliothek noetig. Stufe 1: Linien und Konturen (Vektor), keine Flaechen/Bilder.

  python3 ls100_bridge.py serve                               Trockenlauf: Jobdatei + Vorschau nach ./jobs
  python3 ls100_bridge.py serve --device /dev/usb/lp0          Jobs wirklich an die Maschine schicken
  python3 ls100_bridge.py check                                wird die Maschine am USB-Anschluss erkannt?
  python3 ls100_bridge.py send  jobs/job_x.las --device /dev/usb/lp0     fertige Jobdatei schicken
  python3 ls100_bridge.py show  jobs/job_x.las                 Jobdatei lesbar ausgeben

LightBurn: Geraet "GRBL", Verbindung Ethernet/TCP, Adresse des Pi, Ursprung vorne links,
Arbeitsflaeche 460 x 305 mm, S-Wert max 1000; in den Geraeteeinstellungen den Netzwerk-Port auf 2300 stellen.
Geschwindigkeit: mm/s geteilt durch 2 = Prozent an der Maschine.

ACHTUNG: Stopp/Pause in LightBurn erreichen die Maschine NICHT mehr, sobald der Job gesendet ist.
Gestoppt wird am LS100. Laser nie unbeaufsichtigt laufen lassen.
"""
import argparse
import math
import os
import queue
import re
import socket
import sys
import threading
import time
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from ls100enc import Job, Layer   # noqa: E402
from ls100plan import Params      # noqa: E402
import lasfmt                     # noqa: E402


class JobError(Exception):
    pass


class Config:
    bed_w = 460.0          # mm
    bed_h = 305.0
    s_max = 1000.0         # S-Wert in LightBurn fuer 100 %
    v_full = float(Params.vmax_cut)   # mm/s bei 100 % (Treiberwert fuer LS100/LS100 IQ)
    max_power = 100        # Obergrenze in %, alles darueber wird abgelehnt
    max_layers = 32        # mehr Leistung/Tempo-Wechsel deuten auf ein Bild oder Graustufen hin


class GCode:
    """Liest den GRBL-GCode von LightBurn. paths: [((S, F, Luft), [(x, y), ...]), ...]"""
    WORD = re.compile(r"([A-Z])\s*([-+]?(?:\d+\.?\d*|\.\d+))")

    def __init__(self):
        self.x = self.y = 0.0
        self.reset()

    def reset(self):
        self.motion, self.absolute, self.scale = 0, True, 1.0
        self.laser, self.air, self.s, self.f = False, False, 0.0, 0.0
        self.clear()

    def clear(self):
        self.paths, self.error = [], None

    def line(self, text):
        """Verarbeitet eine Zeile; True = Jobende (M2/M30)."""
        text = re.sub(r"\(.*?\)|;.*", "", text).upper()
        words = [(c, float(v)) for c, v in self.WORD.findall(text)]
        gs = [v for c, v in words if c == "G"]
        if 17 in gs and 54 in gs:      # Kopfzeile eines LightBurn-Jobs
            self.clear()
        end, val = False, {}
        for c, v in words:
            if c == "G":
                if v in (0, 1, 2, 3):
                    self.motion = int(v)
                elif v in (20, 21):
                    self.scale = 25.4 if v == 20 else 1.0
                elif v in (90, 91):
                    self.absolute = v == 90
                elif v not in (17, 40, 54, 94, 4, 49, 80):
                    self.error = self.error or f"G{v:g} wird nicht unterstuetzt"
            elif c == "M":
                if v in (3, 4):
                    self.laser = True
                elif v == 5:
                    self.laser = False
                elif v in (7, 8):
                    self.air = True
                elif v == 9:
                    self.air = False
                elif v in (2, 30):
                    end = True
            elif c == "S":
                self.s = v
            elif c == "F":
                self.f = v * self.scale
            else:
                val[c] = v * self.scale
        if ("X" in val or "Y" in val) and 4 not in gs:
            self._move(val)
        if end:
            self.laser, self.s = False, 0.0
        return end

    def _move(self, val):
        x0, y0 = self.x, self.y
        if self.absolute:
            x1, y1 = val.get("X", x0), val.get("Y", y0)
        else:
            x1, y1 = x0 + val.get("X", 0), y0 + val.get("Y", 0)
        self.x, self.y = x1, y1
        if not (self.laser and self.s > 0 and self.motion):
            return
        pts = [(x1, y1)] if self.motion == 1 else self._arc(x0, y0, x1, y1, val)
        key = (self.s, self.f, self.air)
        if self.paths and self.paths[-1][0] == key and self.paths[-1][1][-1] == (x0, y0):
            self.paths[-1][1].extend(pts)
        else:
            self.paths.append((key, [(x0, y0)] + pts))

    def _arc(self, x0, y0, x1, y1, val):
        if "I" not in val and "J" not in val:
            self.error = self.error or "Boegen nur mit I/J unterstuetzt"
            return [(x1, y1)]
        cx, cy = x0 + val.get("I", 0), y0 + val.get("J", 0)
        r = math.hypot(x0 - cx, y0 - cy)
        a0, a1 = math.atan2(y0 - cy, x0 - cx), math.atan2(y1 - cy, x1 - cx)
        sweep = (a1 - a0) % (2 * math.pi)
        if self.motion == 2:
            sweep -= 2 * math.pi
        if math.hypot(x1 - x0, y1 - y0) < 1e-6:
            sweep = math.copysign(2 * math.pi, 1 if self.motion == 3 else -1)
        # Sehnenfehler <= 0.01 mm
        step = 2 * math.acos(max(0.0, 1 - 0.01 / r)) if r > 0.01 else math.pi / 2
        n = max(2, math.ceil(abs(sweep) / step))
        pts = [(cx + r * math.cos(a0 + sweep * i / n), cy + r * math.sin(a0 + sweep * i / n))
               for i in range(1, n)]
        return pts + [(x1, y1)]


def build_job(gcode, name, cfg=Config):
    """Macht aus dem eingesammelten GCode einen Maschinenjob. Wirft JobError, wenn etwas nicht passt."""
    if gcode.error:
        raise JobError(gcode.error)
    if not gcode.paths:
        raise JobError("der Job enthaelt keine Linien mit Laserleistung")
    job = Job(name=name, page_w=round(cfg.bed_w * 100), page_h=round(cfg.bed_h * 100))
    job.max_power = cfg.max_power
    job.limit_w = max(job.limit_w, job.page_w)
    job.limit_h = max(job.limit_h, job.page_h)
    layer, last_key = None, None
    for key, pts in gcode.paths:
        s, f, air = key
        if key != last_key:
            power = round(100.0 * s / cfg.s_max)
            speed = f / 60.0 / cfg.v_full * 100.0
            if f <= 0:
                raise JobError("Linie ohne Vorschub (F) im Job")
            if power < 1:
                power = 1
            if power > cfg.max_power:
                raise JobError(f"Leistung {power} % ueber der Obergrenze von {cfg.max_power} %")
            if speed > 100.0:
                raise JobError(f"Geschwindigkeit {f / 60:.0f} mm/s ist mehr als die Maschine kann "
                               f"({cfg.v_full:.0f} mm/s)")
            if len(job.layers) >= cfg.max_layers:
                raise JobError(f"mehr als {cfg.max_layers} Wechsel von Leistung/Tempo "
                               "(Bild oder Graustufen? Stufe 1 kann nur Linien)")
            layer = job.add_layer(Layer(power, max(speed, 0.1), air))
            layer.lb = (s, f / 60.0)
            last_key = key
        for x, y in pts:
            if not (-0.005 <= x <= cfg.bed_w + 0.005 and -0.005 <= y <= cfg.bed_h + 0.005):
                raise JobError(f"Punkt ({x:.1f}, {y:.1f}) mm liegt ausserhalb der Arbeitsflaeche "
                               f"{cfg.bed_w:g} x {cfg.bed_h:g} mm")
        # LightBurn: Ursprung vorne links, y nach hinten. Maschine: Ursprung hinten links, y nach vorn.
        layer.add_path([(round(min(max(x, 0.0), cfg.bed_w) * 100),
                         round((cfg.bed_h - min(max(y, 0.0), cfg.bed_h)) * 100)) for x, y in pts])
    try:
        data = job.encode()
    except ValueError as e:
        raise JobError(str(e))
    verify(job, data)
    return job, data


def verify(job, data):
    """Liest die fertige Jobdatei zurueck und prueft, dass sie genau die bestellten Linien faehrt."""
    P = Params
    want = [(l, p) for l in job.layers for p in l.paths]
    x = y = 0
    state, cur, got, par = None, None, [], {}
    for it in lasfmt.parse(data)["items"]:
        if it[0] == "cmd":
            if it[1] in ("PW", "vd", "AI"):
                par[it[1]] = it[2]
            elif it[1] == "PU":
                state, cur = "PU", None
            elif it[1] == "PD":
                state, cur = "PD", [(x, y)]
                got.append((dict(par), cur))
        elif it[0] == "move":
            vin, vout, vpk, a, dx, dy = it[1:]
            cap = P.vmax_cut if state == "PD" else P.vmax_travel
            if not (P.vmin_cut <= vin <= cap and P.vmin_cut <= vout <= cap and vpk <= cap + 1
                    and 0 <= a <= 2 * P.acc_scurve and (dx or dy)):
                raise JobError(f"Selbsttest: unplausibler Fahrsatz {it[1:]}")
            x += dx
            y += dy
            if state == "PD":
                if cur[-1] != (x, y):
                    cur.append((x, y))
        elif it[0] == "rest":
            raise JobError("Selbsttest: Jobdatei endet mit unvollstaendigem Satz")
    if len(got) != len(want):
        raise JobError(f"Selbsttest: {len(got)} statt {len(want)} Linienzuege in der Jobdatei")
    for (par, path), (layer, ref) in zip(got, want):
        if par.get("PW") != layer.power or par.get("vd") != layer.speed10 or par.get("AI") != int(layer.air):
            raise JobError("Selbsttest: Leistung/Tempo in der Jobdatei weichen von der Ebene ab")
        # lange Geraden werden in gleiche Teile zerlegt; verglichen wird deshalb die Lage der Eckpunkte
        if path[0] != ref[0] or path[-1] != ref[-1] or not _same_polyline(path, ref):
            raise JobError("Selbsttest: Linienzug in der Jobdatei weicht von der Vorgabe ab")


def _same_polyline(got, ref):
    """ref-Punkte muessen in dieser Reihenfolge in got vorkommen; zusaetzliche got-Punkte liegen auf der Strecke."""
    k = 0
    for i in range(len(ref) - 1):
        a, b = ref[i], ref[i + 1]
        if got[k] != a:
            return False
        k += 1
        while k < len(got) and got[k] != b:
            p = got[k]
            cross = (b[0] - a[0]) * (p[1] - a[1]) - (b[1] - a[1]) * (p[0] - a[0])
            if abs(cross) > max(abs(b[0] - a[0]), abs(b[1] - a[1])):      # hoechstens 1 Einheit neben der Geraden
                return False
            k += 1
        if k >= len(got):
            return False
    return k == len(got) - 1


def summary(job, data):
    parsed = lasfmt.parse(data)
    te = [it[2] for it in parsed["items"] if it[0] == "cmd" and it[1] == "TE"]
    secs = (te[0] << 16 | te[1]) if len(te) == 2 else 0
    moves = sum(1 for it in parsed["items"] if it[0] == "move")
    lines = [f"{len(data)} Byte, {moves} Fahrsaetze, Schaetzung des Treibermodells: {secs} s"]
    for n, l in enumerate(job.layers):
        length = sum(math.hypot(b[0] - a[0], b[1] - a[1]) for p in l.paths for a, b in zip(p, p[1:])) / 100
        lines.append(f"  Ebene {n + 1}: {l.power:3d} % Leistung, {l.speed10 / 10:5.1f} % Tempo "
                     f"(= {l.speed10 / 1000 * Config.v_full:.0f} mm/s){', Luft' if l.air else ''}, "
                     f"{len(l.paths)} Linienzug/-zuege, {length:.0f} mm")
    return lines


def write_svg(path, job):
    w, h = job.page_w / 100, job.page_h / 100
    colors = ["#000", "#d00", "#080", "#00c", "#c0c", "#088", "#c60", "#666"]
    out = [f'<svg xmlns="http://www.w3.org/2000/svg" width="{w}mm" height="{h}mm" viewBox="0 0 {w} {h}">'
           '<rect width="100%" height="100%" fill="#fff" stroke="#999" stroke-width="0.5"/>']
    for n, l in enumerate(job.layers):
        for p in l.paths:
            pts = " ".join(f"{x / 100:.2f},{y / 100:.2f}" for x, y in p)
            out.append(f'<polyline fill="none" stroke-width="0.3" stroke="{colors[n % len(colors)]}" points="{pts}"/>')
    Path(path).write_text("\n".join(out + ["</svg>"]), encoding="utf-8")


def device_id(device):
    """Geraetekennung (IEEE 1284) des USB-Druckeranschlusses, z.B. 'MFG:GRAVOGRAPH;MDL:...'. Nur Linux."""
    name = os.path.basename(device)
    try:
        return Path(f"/sys/class/usbmisc/{name}/device/ieee1284_id").read_text(errors="replace").strip()
    except OSError:
        pass
    import fcntl
    fd = os.open(device, os.O_RDWR)
    try:
        buf = bytearray(1024)
        # LPIOC_GET_DEVICE_ID(len) = _IOC(_IOC_READ, 'P', 1, len)
        fcntl.ioctl(fd, (2 << 30) | (len(buf) << 16) | (ord("P") << 8) | 1, buf, True)
        n = (buf[0] << 8) | buf[1]
        return bytes(buf[2:max(2, min(n, len(buf)))]).decode("latin1", "replace").strip()
    finally:
        os.close(fd)


def send_to_device(device, data, check_id=True):
    """Schreibt die Jobdatei roh auf den USB-Druckeranschluss (Linux: /dev/usb/lp0)."""
    if check_id:
        try:
            ident = device_id(device)
        except (OSError, ImportError) as e:
            raise OSError(f"Geraetekennung an {device} nicht lesbar ({e}) - nichts gesendet")
        if "GRAVOGRAPH" not in ident.upper():
            raise OSError(f"an {device} meldet sich kein Gravograph-Geraet (Kennung: {ident!r}) - nichts gesendet")
    fd = os.open(device, os.O_WRONLY)
    try:
        view = memoryview(data)
        while view:
            n = os.write(fd, view[:4096])
            view = view[n:]
    finally:
        os.close(fd)


SETTINGS = {10: 0, 13: 0, 20: 0, 21: 0, 22: 0, 30: 1000, 31: 0, 32: 1, 100: 80, 101: 80,
            110: 12000, 111: 12000, 120: 400, 121: 400, 130: 460, 131: 305}
BANNER = b"\r\nGrbl 1.1f ['$' for help]\r\n"


class Session:
    """GRBL-Gegenstelle fuer eine LightBurn-Verbindung."""

    def __init__(self, send, on_job, log=False):
        self.send, self.on_job, self.log = send, on_job, log
        self.gc, self.buf = GCode(), bytearray()

    def feed(self, data):
        for b in data:
            if b == 0x18:                       # Soft-Reset = Job verwerfen
                self.buf.clear()
                self.gc.reset()
                self.send(BANNER)
            elif b == ord("?"):
                self.send(f"<Idle|MPos:{self.gc.x:.3f},{self.gc.y:.3f},0.000|FS:0,0|"
                          "WCO:0.000,0.000,0.000>\r\n".encode())
            elif b in b"!~" or b >= 0x80:       # Echtzeitbefehle ohne Wirkung
                pass
            elif b in b"\r\n":
                if b == 10 or self.buf:
                    text = self.buf.decode("ascii", "replace").strip()
                    self.buf.clear()
                    if text:
                        self.command(text)
            else:
                self.buf.append(b)

    def command(self, t):
        if self.log:
            print("<", t)
        u, reply = t.upper(), ""
        if u == "$$":
            reply = "".join(f"${k}={v:g}\r\n" for k, v in SETTINGS.items())
        elif u == "$I":
            reply = "[VER:1.1f.20170801:LS100-Bridge]\r\n[OPT:V,15,128]\r\n"
        elif u == "$G":
            reply = "[GC:G0 G54 G17 G21 G90 G94 M5 M9 T0 F0 S0]\r\n"
        elif u == "$H":
            self.gc.x = self.gc.y = 0.0
        elif u.startswith("$"):
            pass                                # Jog usw.: bewegt die Maschine nicht
        elif self.gc.line(t):
            job = GCode()
            job.paths, job.error = self.gc.paths, self.gc.error
            self.gc.clear()
            if job.paths or job.error:
                msg = self.on_job(job)
                reply = f"[MSG:LS100: {msg}]\r\n"
        self.send((reply + "ok\r\n").encode())


def serve(a):
    outdir = Path(a.out)
    outdir.mkdir(parents=True, exist_ok=True)
    lock = threading.Lock()

    def on_job(gc):
        with lock:
            name = time.strftime("job_%Y%m%d_%H%M%S")
            try:
                job, data = build_job(gc, time.strftime("LB %d.%m. %H:%M"))
            except JobError as e:
                print(f"JOB ABGELEHNT: {e}")
                return f"Job abgelehnt - {e}"
            (outdir / f"{name}.las").write_bytes(data)
            write_svg(outdir / f"{name}.svg", job)
            lines = summary(job, data)
            print(f"Job {name}: " + "\n".join(lines))
            if not a.device:
                print("  Trockenlauf: nichts an die Maschine gesendet.")
                return f"Trockenlauf, Datei {name}.las geschrieben ({len(data)} Byte)"
            try:
                send_to_device(a.device, data, not a.no_id_check)
            except OSError as e:
                print(f"  SENDEN FEHLGESCHLAGEN: {e}")
                return f"Senden fehlgeschlagen - {e}"
            print("  an die Maschine gesendet. Start und Stopp am Bedienfeld des LS100.")
            return f"an die Maschine gesendet ({len(data)} Byte) - Start am Bedienfeld"

    def client(conn):
        conn.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
        print("LightBurn verbunden.")
        with conn:
            try:
                conn.sendall(BANNER)
                s = Session(conn.sendall, on_job, a.log)
                while True:
                    data = conn.recv(4096)
                    if not data:
                        break
                    s.feed(data)
            except OSError:
                pass
        print("LightBurn getrennt.")

    sock = socket.create_server((a.bind, a.port))
    print(f"Bereit auf {a.bind}:{a.port} - " + (f"Ausgabe an {a.device}" if a.device else "TROCKENLAUF (kein --device)"))
    while True:
        conn, _ = sock.accept()
        threading.Thread(target=client, args=(conn,), daemon=True).start()


def check(device):
    """Zeigt, ob der Laser am USB-Anschluss erkannt wird. Sendet nichts."""
    print(f"Python {sys.version.split()[0]} auf {sys.platform}")
    if not os.path.exists(device):
        others = sorted(str(p) for p in Path("/dev/usb").glob("lp*")) if os.path.isdir("/dev/usb") else []
        print(f"{device} gibt es nicht." + (f" Vorhanden: {', '.join(others)}" if others else
              " Kein USB-Druckeranschluss gefunden - Kabel und Maschine pruefen, dann 'lsusb' und 'dmesg | tail' ansehen."))
        return
    try:
        ident = device_id(device)
    except (OSError, ImportError) as e:
        print(f"{device} ist da, aber die Kennung ist nicht lesbar: {e}")
        return
    print(f"{device} meldet: {ident}")
    ok = "GRAVOGRAPH" in ident.upper()
    print("Das ist die Gravograph-Maschine." if ok else "Das sieht NICHT nach der Gravograph-Maschine aus - es wird nichts gesendet.")
    if not os.access(device, os.W_OK):
        print(f"Kein Schreibrecht auf {device}:  sudo usermod -aG lp $USER  und neu anmelden.")


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = p.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("serve", help="auf LightBurn warten")
    s.add_argument("--bind", default="0.0.0.0")
    s.add_argument("--port", type=int, default=2300, help="in LightBurn unter Geraeteeinstellungen > Netzwerk-Port eintragen")
    s.add_argument("--device", help="USB-Anschluss der Maschine, z.B. /dev/usb/lp0 (ohne: Trockenlauf)")
    s.add_argument("--no-id-check", action="store_true", help="Geraetekennung vor dem Senden nicht pruefen")
    s.add_argument("--out", default="jobs")
    s.add_argument("--bed", default="460x305", help="Arbeitsflaeche in mm, wie in LightBurn eingestellt")
    s.add_argument("--max-power", type=int, default=100, help="Obergrenze der Leistung in Prozent")
    s.add_argument("--log", action="store_true", help="empfangene Befehle anzeigen")
    d = sub.add_parser("send", help="fertige Jobdatei an die Maschine schicken")
    d.add_argument("file")
    d.add_argument("--device", required=True)
    d.add_argument("--no-id-check", action="store_true")
    c = sub.add_parser("check", help="pruefen, ob die Maschine am USB-Anschluss erkannt wird")
    c.add_argument("--device", default="/dev/usb/lp0")
    v = sub.add_parser("show", help="Jobdatei lesbar ausgeben")
    v.add_argument("file")
    v.add_argument("--limit", type=int, default=200)
    a = p.parse_args()
    try:
        if a.cmd == "serve":
            w, h = a.bed.lower().split("x")
            Config.bed_w, Config.bed_h, Config.max_power = float(w), float(h), a.max_power
            serve(a)
        elif a.cmd == "send":
            data = Path(a.file).read_bytes()
            lasfmt.parse(data)                  # nur gueltige Jobdateien schicken
            send_to_device(a.device, data, not a.no_id_check)
            print(f"{len(data)} Byte an {a.device} gesendet. Start und Stopp am Bedienfeld des LS100.")
        elif a.cmd == "check":
            check(a.device)
        else:
            job = lasfmt.parse(Path(a.file).read_bytes())
            print("Name:", repr(job["name"]), "| Kopf:", job["fields"])
            for it in job["items"][:a.limit]:
                if it[0] == "cmd":
                    print(f"  {it[1]} {it[2]}")
                elif it[0] == "move":
                    print("     v %3d -> %3d  max %3d  a %4d   dx %6d  dy %6d" % it[1:])
                else:
                    print(f"  {it[0]} ({len(it[-1])} Byte)")
            if len(job["items"]) > a.limit:
                print(f"  ... {len(job['items']) - a.limit} weitere Eintraege (--limit)")
    except KeyboardInterrupt:
        pass
    except (JobError, OSError, ValueError) as e:
        raise SystemExit(f"Fehler: {e}")


if __name__ == "__main__":
    main()
