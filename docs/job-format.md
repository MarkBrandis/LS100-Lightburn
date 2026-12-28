# Job format of the Gravograph L-Solution driver (LS100 IQ)

This describes what the Windows driver "L-Solution" 7.27 sends to an LS100 IQ for vector work, as far as
it has been worked out. It covers what `ls100enc.py` writes and `lasfmt.py` reads. Raster jobs are only
touched on at the end.

All numbers are big-endian. Lengths are in units of 0.01 mm.

## Transport

The machine is a USB printer-class device. Windows knows it as `USBPRINT\GRAVOGRAPH_LSolutionA097`.
On Linux the `usblp` driver provides `/dev/usb/lp0`, and a job is sent by writing its bytes to that
device. The IEEE 1284 device ID contains `GRAVOGRAPH`.

The Windows language monitor also asks the machine for its status (it sends `!TT 4;` followed by four
bytes). Sending jobs works without that.

The machine does not start a job by itself. The job shows up on the display with its name, power and
speed, and runs when Start is pressed.

## Overall layout

    !LB 1;                 ASCII, meaning unknown. Seen once; seen twice on jobs printed through GDI+
    !LA 192;               ASCII, announces a header of 192 bytes
    <192 bytes header>
    <commands and motion records, until the end of the job>

## Header

16 bytes of job name (Latin-1, padded with spaces), then 44 signed 32-bit integers.

| Index | Value in the captures | Meaning |
|---|---|---|
| 3 | 270 | Machine: 270 = LS100 IQ, 257 = LS100 |
| 6, 7 | 500, 500 | Resolution in dpi, X and Y |
| 8 | 25 | Power in % of the "black" row of the driver's colour table |
| 9 | 60 | Speed in % of the black row |
| 10, 11 | 40000, 2000 | Plate width and height in 0.01 mm (here 400 × 20 mm) |
| 21, 24 | 2, 1 | Low and high byte of one driver setting. A non-zero field 24 selects the 12-byte motion records described below. With 0 the driver writes an older 8-byte format, which is not covered here |
| 28 | 35 | Laser power in watts |
| 29 | 100 | A driver setting plus 100 |
| 31 | 100 | Unknown |
| 40 | 600 | Speed of the black row times 10 |
| 41 | 458779 | Driver version: 0x0007001B = 7.27 |
| 42 | -1 | Unknown |
| 43 | 10 | Unknown |

The complete header of the captures, as 44 integers:

    0 0 0 270 0 0 500 500 25 60 40000 2000 1 0 0 1 0 50 0 -1 0 2 0 0
    1 0 0 0 35 100 0 100 0 0 0 0 0 0 0 0 600 458779 -1 10

The bridge uses this header and changes only the plate size (fields 10 and 11). The power and speed of
vector work are not in the header. They travel as commands in the stream.

## Commands

A command is 6 bytes: `FF FD`, two ASCII characters, one unsigned 16-bit argument.

| Code | Argument | Meaning |
|---|---|---|
| `V2` | 0 or 1 | Start of a vector pass. 0 is the driver's mode "Vector", 1 its mode "Cut". The cut pass always comes last |
| `PU` | 0 | Pen up: the motion records that follow are travel moves with the laser off |
| `PD` | 0 | Pen down: the motion records that follow run with the laser on |
| `DP` | value | Resolution in dpi, sent as two commands: high word, then low word (0, then 500) |
| `PW` | 0 to 100 | Power in % |
| `VD` | 0 to 100 | Speed in whole percent |
| `vd` | 1 to 1000 | Speed in tenths of a percent (200 = 20.0 %) |
| `AI` | 0 or 1 | Air assist |
| `FR` | 250 | Always 250 in the captures, presumably the pulse frequency |
| `SL` | 1 | Always 1 in the captures, presumably the laser source |
| `OP` | 0 | Sent at the end of a job, meaning unknown |
| `TE` | value | Estimated job time in seconds, sent as two commands: high word, then low word. The machine shows it |
| `JF` | 0 | End of job |

100 % speed is 200 mm/s on this machine.

## Motion records

Everything in the stream that is not a command is a motion record of 12 bytes: six signed 16-bit integers.

| Field | Unit | Meaning |
|---|---|---|
| v_in | mm/s | Speed at the start of the segment |
| v_out | mm/s | Speed at its end |
| v_peak | mm/s | Highest speed within the segment |
| a | mm/s² | Acceleration |
| dx, dy | 0.01 mm | Relative move |

The position starts at the origin, the rear left corner of the table. X grows to the right, Y towards
the front. A cutting segment longer than 32767 units is split into equal parts.

## Order of a vector job

    V2 0
    for every path:
        PU 0, travel records to the start of the path
        parameters, but only those whose value has changed since they were last sent:
            DP, DP, PW, VD, vd, AI, FR, SL
        PD 0, records of the path
    if there are paths in "Cut" mode:
        PU 0 (if the pen is down), V2 1, then those paths in the same way
    PU 0, AI 0, OP 0, TE (high), TE (low), JF 0

A path that begins exactly where the previous one ended is appended to it without `PU`.

The reference square `tests/captures/test_sq.bin`, shortened (`python3 ls100_bridge.py show` prints this):

    V2 0
    PU 0
       v   3 ->   6  max   7  a  400   dx      4  dy      0      travel to (40.00, 4.00) mm,
       v   6 ->  12  max  12  a  600   dx      8  dy      1      39 records in all
       ...
    DP 0
    DP 500
    PW 30
    VD 20
    vd 200
    AI 1
    FR 250
    SL 1
    PD 0
       v   3 ->   3  max  70  a  400   dx   1200  dy      0      the four sides, 12 mm each
       v   3 ->   3  max  65  a  345   dx      0  dy   1200
       v   3 ->   3  max  65  a  345   dx  -1200  dy      0
       v   3 ->   3  max  65  a  345   dx      0  dy  -1200
    PU 0
    AI 0
    OP 0
    TE 0
    TE 1
    JF 0

## Motion planning

The machine runs the records as they are. Choosing the speeds and accelerations is the driver's job, and
the bridge has to do the same. `ls100plan.py` reproduces the driver's results exactly; the test compares
14,429 records. In outline:

- Values for LS100 and LS100 IQ: start and stop speed 3 mm/s, cutting acceleration 400 mm/s², cutting
  speed up to 200 mm/s, travel speed up to 500 mm/s with a mean acceleration of 1000 mm/s².
- Travel moves of up to 5 mm are one record with 400 mm/s². Longer ones become an S-curve made of small
  records, with the acceleration rising and falling in steps.
- Cutting moves get a speed for every corner, chosen so that neither axis has to change its speed by more
  than 3 mm/s there. A forward and a backward pass then limit the speeds to what the acceleration allows.
  On paths with five points or more the driver first smooths the points and the angles slightly.
- Records are planned for full speed. The speed setting travels separately (`VD`, `vd`). The driver's own
  time estimate assumes min(v_peak × (0.5 + s / 2), 200 mm/s × s) for a speed setting s between 0 and 1.
- The driver collects records in a buffer for 5000 of them and plans the chain once fewer than 100 fit.
  A long path therefore slows down to 3 mm/s at that point.

## Not covered

- Raster work. Rows arrive as `C1` and `C2` commands whose argument is the number of 16-bit words that
  follow; the rows are PackBits-compressed. Nothing here writes them.
- The older 8-byte record format of the plain "LS100" setting.
- Other machines. The driver holds further sets of motion values, and nothing is known here about which
  machine uses which.
