# LS100-Lightburn

Use a **Gravograph LS100 IQ** CO2 laser from **LightBurn**.

`ls100-bridge` is a small Python service for a Raspberry Pi that sits between the two. LightBurn talks to
it as if it were a GRBL laser on the network. The bridge turns each job into the machine's own job format
and passes it on over USB.

    LightBurn (PC)  --GRBL over TCP-->  Raspberry Pi (ls100_bridge.py)  --USB-->  LS100 IQ

> **Unofficial project.** Not affiliated with or endorsed by Gravotech/Gravograph or LightBurn Software.
> A CO2 laser can start fires and damage eyes. You use this at your own risk.

Deutsche Schritt-für-Schritt-Anleitung: [docs/anleitung-raspberry-pi.de.md](docs/anleitung-raspberry-pi.de.md)

## Status

| | |
|---|---|
| Works | LightBurn's **Line** mode: cutting and engraving along vector paths, several layers with their own power and speed, air assist per layer |
| Does not work | **Fill** and **Image** modes (raster). Stop, Pause, Frame and jogging from LightBurn |
| Tested with | LS100 IQ (35 W), Raspberry Pi 3 Model B with Raspberry Pi OS Lite (64-bit), LightBurn 1.5.01 on Windows, December 2026 |
| Not tested | Other Gravograph models, the driver's plain "LS100" setting (it uses an older record format), other LightBurn versions |

How the output was checked: `tests/captures` holds 33 jobs captured from the original Windows driver
("L-Solution" 7.27). `tests/test_driver_match.py` rebuilds each of them from its geometry, and the result
has to match the driver's output byte for byte (14,429 motion records in total).

## What you need

- An LS100 IQ and its USB cable
- A Raspberry Pi with network access and a USB port, running Raspberry Pi OS. Python 3 is enough, no extra packages
- LightBurn. The machine is added as a GRBL device, so any LightBurn licence that covers GCode devices will do

## Quick start

Program messages are in German. The lines to look for are quoted below.

On the Pi:

    git clone https://github.com/MarkBrandis/LS100-Lightburn.git ls100-bridge
    cd ls100-bridge
    python3 tests/test_driver_match.py

The last word of the first line names the folder. The service file and the German guide expect `ls100-bridge`.

The last line must read `33 Dateien Byte fuer Byte identisch (14429 Fahrsaetze), 0 abweichend`
(33 files identical byte for byte, 0 different). Do not go on if it says anything else.

### 1. Dry run, no machine needed

    python3 ls100_bridge.py serve

In LightBurn:

1. **Devices → Create Manually → GRBL → Ethernet/TCP**, then the IP address of the Pi (`hostname -I` shows it).
2. Work area X 460 mm, Y 305 mm. Origin **front left**. Auto-home off.
3. **Edit → Device Settings**: set **Network Port** to 2300. S-value max must be 1000.
4. In the Laser window, use **Start From: Absolute Coords**.

Send a small Line-mode job. The bridge prints a summary and writes the job (`.las`) and an SVG preview
to `jobs/`. Nothing goes to the machine.

### 2. USB check

    sudo usermod -aG lp $USER        # once, then log out and in again
    python3 ls100_bridge.py check

`check` sends nothing. It must show a device ID containing `GRAVOGRAPH`.

Then send the reference square, a capture from the original driver (12 × 12 mm, 40 to 52 mm from the left
edge, 4 to 16 mm from the rear edge, 30 % power, 20 % speed):

    python3 ls100_bridge.py send tests/captures/test_sq.bin --device /dev/usb/lp0

The job `LS100_test_sq` appears on the machine's display. Put scrap material in the rear left corner,
focus, close the door, switch on the extraction, then press Start on the machine.

### 3. Jobs from LightBurn

    python3 ls100_bridge.py serve --device /dev/usb/lp0 --max-power 40

`--max-power` is an upper limit in percent. Jobs above it are refused. Leave it out for the full range.

### 4. Start at boot (optional)

`ls100-bridge.service` is a systemd unit for a user `laser` with the code in `/home/laser/ls100-bridge`.
Change the user name and the paths in the file if yours differ, then:

    sudo cp ls100-bridge.service /etc/systemd/system/
    sudo systemctl daemon-reload
    sudo systemctl enable --now ls100-bridge
    sudo systemctl status ls100-bridge --no-pager

## How LightBurn settings reach the machine

| LightBurn | Machine |
|---|---|
| Power in % | The same percentage |
| Speed in mm/s | 200 mm/s is 100 %, so mm/s divided by 2 gives the percentage. Faster jobs are refused |
| Air switch of a layer | Air assist |
| Top of the workspace | Rear of the table. The machine counts from the rear left corner; the bridge converts, which is why LightBurn's origin stays at front left |
| Work area | 460 × 305 mm. Change it with `--bed` if you must |

## What to keep in mind

- **Stop and Pause in LightBurn do not reach the machine** once a job has been sent. Stop at the machine.
- A job waits in the machine until Start is pressed on its panel.
- Frame, jog and home in LightBurn do not move the machine.
- Never leave the laser running unattended. Extraction on, door closed, first tests at low power on scrap.
- The bridge refuses jobs that leave the work area, exceed 200 mm/s or exceed `--max-power`. It reads every
  job back before sending and checks that the device on the USB port identifies itself as a Gravograph machine.
- The service accepts jobs from any device that can reach it. There is no password. Run it on a network you trust.

## Files

| File | Purpose |
|---|---|
| `ls100_bridge.py` | The network side for LightBurn, the checks, output to file or USB. Commands: `serve`, `send`, `check`, `show` |
| `ls100enc.py` | Builds a job file: header, commands, motion records |
| `ls100plan.py` | The motion planning the machine expects from its driver: junction speeds, accelerations, S-curve travel moves |
| `lasfmt.py` | Reads job files |
| `ls100-bridge.service` | systemd unit |
| `tests/` | The 33 captures and the comparison test |
| `tools/prn_capture.ps1` | Windows script that prints test shapes through the original driver into files. Some of the captures were made with it, the rest with earlier variants that printed other shapes |
| `docs/job-format.md` | Description of the job format |

`python3 ls100_bridge.py show FILE` prints any job file in readable form.

## Where the format comes from

The job format and the motion planning were worked out by analysing the manufacturer's Windows driver,
with the aim of making the machine work with other software. This repository contains no files from the
manufacturer's software. The files in `tests/captures` are print jobs that the original driver produced
from our own test drawings.

Gravograph, L-Solution and LightBurn are trademarks of their respective owners.

## License

Copyright (C) 2026 MarkBrandis

This program is free software: you can redistribute it and/or modify it under the terms of the GNU General
Public License as published by the Free Software Foundation, version 3.

This program is distributed in the hope that it will be useful, but WITHOUT ANY WARRANTY; without even the
implied warranty of MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE. See the GNU General Public License
in [LICENSE](LICENSE) for more details.

The files in `tests/captures` are reference data, not program code: jobs that the original driver
produced from our test drawings.
