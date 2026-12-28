#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-only
"""Parser fuer das Gravograph-L-Solution-Jobformat (.las / Spooldatei des Treibers).

Aufbau (alles Big-Endian):
  optional  "!LB 1;" (ein- oder mehrfach)
  "!LA <n>;" + n Byte Kopfblock: 16 Byte Jobname + (n-16)/4 int32-Felder
  danach ein Strom aus
     Befehl:  FF FD + 2 ASCII + uint16      (bei C1/C2: uint16 = Anzahl 16-Bit-Worte Nutzdaten, die folgen)
     Fahrsatz: 12 Byte = 6 x int16          (nur im Vektorteil)
"""
import re
import struct
import sys

RASTER_ROWS = (b"C1", b"C2")


def parse(data):
    pos = 0
    prefix = []
    while data[pos:pos + 3] == b"!LB":
        end = data.index(b";", pos) + 1
        prefix.append(data[pos:end].decode("latin1"))
        pos = end
    m = re.match(rb"!LA (\d+);", data[pos:pos + 16])
    if not m:
        raise ValueError("kein !LA-Kopf gefunden")
    n = int(m.group(1))
    pos += m.end()
    block = data[pos:pos + n]
    pos += n
    name = block[:16].decode("latin1")
    fields = list(struct.unpack(">%di" % ((n - 16) // 4), block[16:]))
    items = []
    while pos < len(data):
        if data[pos:pos + 2] == b"\xff\xfd" and pos + 6 <= len(data):
            code = data[pos + 2:pos + 4]
            arg = struct.unpack(">H", data[pos + 4:pos + 6])[0]
            pos += 6
            if code in RASTER_ROWS:
                payload = data[pos:pos + 2 * arg]
                pos += 2 * arg
                items.append(("row", code.decode("latin1"), payload))
            else:
                items.append(("cmd", code.decode("latin1"), arg))
        elif pos + 12 <= len(data):
            items.append(("move",) + struct.unpack(">6h", data[pos:pos + 12]))
            pos += 12
        else:
            items.append(("rest", data[pos:]))
            break
    return {"prefix": prefix, "name": name, "fields": fields, "items": items}


def unpackbits(payload):
    out = bytearray()
    i = 0
    while i < len(payload):
        c = payload[i]
        i += 1
        if c == 0x80:
            continue
        if c < 0x80:
            out += payload[i:i + c + 1]
            i += c + 1
        else:
            out += bytes([payload[i]]) * (257 - c)
            i += 1
    return bytes(out)


if __name__ == "__main__":
    job = parse(open(sys.argv[1], "rb").read())
    print("Prefix:", job["prefix"], "| Name:", repr(job["name"]))
    print("Kopf-Felder:", job["fields"])
    limit = int(sys.argv[2]) if len(sys.argv) > 2 else 80
    for it in job["items"][:limit]:
        if it[0] == "cmd":
            print(f"  {it[1]} {it[2]}")
        elif it[0] == "row":
            row = unpackbits(it[2])
            print(f"  {it[1]} Zeile: {len(row) * 8} Bit, {sum(bin(b).count('1') for b in row)} gesetzt")
        elif it[0] == "move":
            print("     Fahrt  a=%d b=%d c=%d d=%d   dx=%d dy=%d" % it[1:])
        else:
            print("  REST", it[1].hex())
