# prn_capture.ps1 - Hilfsmittel aus der Entwicklung von ls100-bridge (Meldungen auf Deutsch).
# SPDX-License-Identifier: GPL-3.0-only
# Druckt Testformen ueber den installierten Windows-Treiber "L-Solution" in Dateien. So entstehen Mitschnitte,
# mit denen sich der eigene Encoder Byte fuer Byte vergleichen laesst (siehe tests/test_driver_match.py).
# Teil 1 schreibt nur Dateien (der Laser wird dafuer nicht gebraucht).
# Teil 2 fragt am Ende, ob EIN kleines Testquadrat ueber den Originaltreiber an die Maschine gehen soll.
#        Gesendet wird nur, wenn man JA eintippt.
# Aufruf:  Rechtsklick > "Mit PowerShell ausfuehren"   oder   powershell -ExecutionPolicy Bypass -File prn_capture.ps1
param(
  [string]$Printer = "L-Solution",
  [string]$OutDir  = "$env:USERPROFILE\Desktop\ls100_capture"
)
$ErrorActionPreference = "Continue"
New-Item -ItemType Directory -Force -Path $OutDir | Out-Null
try { Start-Transcript -Path (Join-Path $OutDir "log.txt") -Force | Out-Null } catch {}
Write-Host "=== prn_capture v11 ==="

$src = @'
using System;
using System.Collections.Generic;
using System.Globalization;
using System.Runtime.InteropServices;

public static class LsGdi
{
    [StructLayout(LayoutKind.Sequential, CharSet = CharSet.Unicode)]
    struct DOCINFO { public int cbSize; public string lpszDocName; public string lpszOutput; public string lpszDatatype; public int fwType; }

    [StructLayout(LayoutKind.Sequential)]
    struct POINT { public int x; public int y; public POINT(int px, int py) { x = px; y = py; } }

    [DllImport("gdi32.dll", EntryPoint = "CreateDCW", CharSet = CharSet.Unicode, SetLastError = true)]
    static extern IntPtr CreateDC(string driver, string device, string output, IntPtr devmode);
    [DllImport("gdi32.dll")] static extern bool DeleteDC(IntPtr hdc);
    [DllImport("gdi32.dll")] static extern int GetDeviceCaps(IntPtr hdc, int index);
    [DllImport("gdi32.dll", EntryPoint = "StartDocW", CharSet = CharSet.Unicode, SetLastError = true)]
    static extern int StartDoc(IntPtr hdc, ref DOCINFO di);
    [DllImport("gdi32.dll")] static extern int EndDoc(IntPtr hdc);
    [DllImport("gdi32.dll")] static extern int AbortDoc(IntPtr hdc);
    [DllImport("gdi32.dll")] static extern int StartPage(IntPtr hdc);
    [DllImport("gdi32.dll")] static extern int EndPage(IntPtr hdc);
    [DllImport("gdi32.dll")] static extern IntPtr CreatePen(int style, int width, uint color);
    [DllImport("gdi32.dll")] static extern IntPtr SelectObject(IntPtr hdc, IntPtr obj);
    [DllImport("gdi32.dll")] static extern bool DeleteObject(IntPtr obj);
    [DllImport("gdi32.dll")] static extern IntPtr GetStockObject(int index);
    [DllImport("gdi32.dll")] static extern bool Polyline(IntPtr hdc, [In] POINT[] pts, int count);
    [DllImport("gdi32.dll")] static extern bool Ellipse(IntPtr hdc, int l, int t, int r, int b);
    [DllImport("gdi32.dll")] static extern bool Rectangle(IntPtr hdc, int l, int t, int r, int b);
    [DllImport("gdi32.dll")] static extern IntPtr CreateHatchBrush(int hatch, uint color);
    [DllImport("winspool.drv", EntryPoint = "OpenPrinterW", CharSet = CharSet.Unicode, SetLastError = true)]
    static extern bool OpenPrinter(string name, out IntPtr handle, IntPtr defaults);
    [DllImport("winspool.drv", SetLastError = true)] static extern bool ClosePrinter(IntPtr handle);
    [DllImport("winspool.drv", EntryPoint = "DocumentPropertiesW", CharSet = CharSet.Unicode, SetLastError = true)]
    static extern int DocumentProperties(IntPtr hwnd, IntPtr printer, string device, IntPtr output, IntPtr input, int mode);

    static IntPtr OpenDc(string printer)
    {
        IntPtr hp;
        if (!OpenPrinter(printer, out hp, IntPtr.Zero)) throw new Exception("OpenPrinter fehlgeschlagen, Fehler " + Marshal.GetLastWin32Error());
        IntPtr dm = IntPtr.Zero;
        try
        {
            int size = DocumentProperties(IntPtr.Zero, hp, printer, IntPtr.Zero, IntPtr.Zero, 0);
            if (size <= 0) throw new Exception("DocumentProperties (Groesse) fehlgeschlagen");
            dm = Marshal.AllocHGlobal(size);
            if (DocumentProperties(IntPtr.Zero, hp, printer, dm, IntPtr.Zero, 2) != 1) throw new Exception("DocumentProperties fehlgeschlagen");
            IntPtr hdc = CreateDC("WINSPOOL", printer, null, dm);
            if (hdc == IntPtr.Zero) throw new Exception("CreateDC fehlgeschlagen, Fehler " + Marshal.GetLastWin32Error());
            return hdc;
        }
        finally
        {
            if (dm != IntPtr.Zero) Marshal.FreeHGlobal(dm);
            ClosePrinter(hp);
        }
    }

    public static byte[] DevMode(string printer)
    {
        IntPtr hp;
        if (!OpenPrinter(printer, out hp, IntPtr.Zero)) throw new Exception("OpenPrinter fehlgeschlagen, Fehler " + Marshal.GetLastWin32Error());
        IntPtr dm = IntPtr.Zero;
        try
        {
            int size = DocumentProperties(IntPtr.Zero, hp, printer, IntPtr.Zero, IntPtr.Zero, 0);
            if (size <= 0) throw new Exception("DocumentProperties (Groesse) fehlgeschlagen");
            dm = Marshal.AllocHGlobal(size);
            if (DocumentProperties(IntPtr.Zero, hp, printer, dm, IntPtr.Zero, 2) != 1) throw new Exception("DocumentProperties fehlgeschlagen");
            byte[] buf = new byte[size];
            Marshal.Copy(dm, buf, 0, size);
            return buf;
        }
        finally
        {
            if (dm != IntPtr.Zero) Marshal.FreeHGlobal(dm);
            ClosePrinter(hp);
        }
    }

    public static string Caps(string printer)
    {
        IntPtr hdc = OpenDc(printer);
        try
        {
            int dx = GetDeviceCaps(hdc, 88), dy = GetDeviceCaps(hdc, 90);
            int pw = GetDeviceCaps(hdc, 110), ph = GetDeviceCaps(hdc, 111);
            return "DPI " + dx + " x " + dy
                + " | Seite physisch " + pw + " x " + ph + " px = "
                + (pw * 25.4 / dx).ToString("F2", CultureInfo.InvariantCulture) + " x " + (ph * 25.4 / dy).ToString("F2", CultureInfo.InvariantCulture) + " mm"
                + " | druckbar " + GetDeviceCaps(hdc, 8) + " x " + GetDeviceCaps(hdc, 10) + " px"
                + " | Offset " + GetDeviceCaps(hdc, 112) + "," + GetDeviceCaps(hdc, 113)
                + " | Technologie " + GetDeviceCaps(hdc, 2) + " BitsPixel " + GetDeviceCaps(hdc, 12) + " Planes " + GetDeviceCaps(hdc, 14)
                + " NumColors " + GetDeviceCaps(hdc, 24) + " RasterCaps 0x" + GetDeviceCaps(hdc, 38).ToString("X");
        }
        finally { DeleteDC(hdc); }
    }

    static double[] Nums(string s)
    {
        string[] t = s.Split(',');
        double[] v = new double[t.Length];
        for (int i = 0; i < t.Length; i++) v[i] = double.Parse(t[i], CultureInfo.InvariantCulture);
        return v;
    }

    static int Dev(double mm, double scale, int off) { return (int)Math.Round(mm * scale) - off; }

    // shapes: Teile getrennt durch '|'
    //   "x,y x,y x,y"      Polylinie in mm
    //   "C:cx,cy,r,n"      Kreis als Polygon mit n Segmenten
    //   "E:x1,y1,x2,y2"    GDI-Ellipse (nur Umriss)
    //   "#r,g,b"           Farbwechsel fuer die folgenden Teile
    //   "W:n"              Stiftbreite in Geraeteeinheiten (0 = Haarlinie)
    //   "S:n"              Stiftstil (0 = durchgezogen, 1 = gestrichelt, 2 = gepunktet)
    //   "F:h,x1,y1,x2,y2"  schraffiert gefuelltes Rechteck (h = 3: diagonal)
    //   "A:x0,y0,l1,l2,w"  zwei Schenkel mit Knickwinkel w
    public static string Print(string printer, string outFile, string title, int r, int g, int b, int penWidthPx, string shapes)
    {
        IntPtr hdc = OpenDc(printer);
        bool started = false;
        int nShapes = 0, nPts = 0;
        try
        {
            double sx = GetDeviceCaps(hdc, 88) / 25.4, sy = GetDeviceCaps(hdc, 90) / 25.4;
            int ox = GetDeviceCaps(hdc, 112), oy = GetDeviceCaps(hdc, 113);
            DOCINFO di = new DOCINFO();
            di.cbSize = Marshal.SizeOf(typeof(DOCINFO));
            di.lpszDocName = title;
            di.lpszOutput = (outFile == null || outFile.Length == 0) ? null : outFile;
            di.lpszDatatype = null;
            di.fwType = 0;
            if (StartDoc(hdc, ref di) <= 0) throw new Exception("StartDoc fehlgeschlagen, Fehler " + Marshal.GetLastWin32Error());
            started = true;
            if (StartPage(hdc) <= 0) throw new Exception("StartPage fehlgeschlagen");
            IntPtr oldBrush = SelectObject(hdc, GetStockObject(5));
            int cr = r, cg = g, cb = b, cw = penWidthPx, cst = 0;
            IntPtr pen = CreatePen(cst, cw, (uint)(cr | (cg << 8) | (cb << 16)));
            IntPtr oldPen = SelectObject(hdc, pen);
            foreach (string raw in shapes.Split('|'))
            {
                string s = raw.Trim();
                if (s.Length == 0) continue;
                if (s[0] == '#' || s.StartsWith("W:") || s.StartsWith("S:"))
                {
                    if (s[0] == '#') { double[] c = Nums(s.Substring(1)); cr = (int)c[0]; cg = (int)c[1]; cb = (int)c[2]; }
                    else if (s[0] == 'W') { cw = (int)Nums(s.Substring(2))[0]; }
                    else { cst = (int)Nums(s.Substring(2))[0]; }
                    IntPtr np = CreatePen(cst, cw, (uint)(cr | (cg << 8) | (cb << 16)));
                    SelectObject(hdc, np);
                    DeleteObject(pen);
                    pen = np;
                    continue;
                }
                if (s.StartsWith("F:"))
                {
                    // schraffiert gefuelltes Rechteck ohne Umriss: hatch,x1,y1,x2,y2
                    double[] v = Nums(s.Substring(2));
                    IntPtr hb = CreateHatchBrush((int)v[0], (uint)(cr | (cg << 8) | (cb << 16)));
                    IntPtr ob = SelectObject(hdc, hb);
                    IntPtr op = SelectObject(hdc, GetStockObject(8));
                    Rectangle(hdc, Dev(v[1], sx, ox), Dev(v[2], sy, oy), Dev(v[3], sx, ox), Dev(v[4], sy, oy));
                    SelectObject(hdc, op);
                    SelectObject(hdc, ob);
                    DeleteObject(hb);
                    nShapes++;
                    continue;
                }
                if (s.StartsWith("E:"))
                {
                    double[] v = Nums(s.Substring(2));
                    Ellipse(hdc, Dev(v[0], sx, ox), Dev(v[1], sy, oy), Dev(v[2], sx, ox), Dev(v[3], sy, oy));
                    nShapes++;
                    continue;
                }
                List<POINT> pts = new List<POINT>();
                if (s.StartsWith("A:"))
                {
                    // Zwei Schenkel: x0,y0,len1,len2,winkelGrad  (erster Schenkel waagrecht, zweiter um den Winkel abgeknickt)
                    double[] v = Nums(s.Substring(2));
                    double a = v[4] * Math.PI / 180.0;
                    pts.Add(new POINT(Dev(v[0], sx, ox), Dev(v[1], sy, oy)));
                    pts.Add(new POINT(Dev(v[0] + v[2], sx, ox), Dev(v[1], sy, oy)));
                    pts.Add(new POINT(Dev(v[0] + v[2] + v[3] * Math.Cos(a), sx, ox), Dev(v[1] + v[3] * Math.Sin(a), sy, oy)));
                }
                else if (s.StartsWith("Z:"))
                {
                    // Punktreihe: x0,y0,dx,dy,n  -> n+1 Punkte im Abstand dx, y springt zwischen y0 und y0+dy
                    double[] v = Nums(s.Substring(2));
                    int n = (int)v[4];
                    for (int i = 0; i <= n; i++)
                    {
                        double yy = ((i % 2) == 0) ? v[1] : v[1] + v[3];
                        pts.Add(new POINT(Dev(v[0] + v[2] * i, sx, ox), Dev(yy, sy, oy)));
                    }
                }
                else if (s.StartsWith("C:"))
                {
                    double[] v = Nums(s.Substring(2));
                    int n = (int)v[3];
                    for (int i = 0; i <= n; i++)
                    {
                        double a = 2 * Math.PI * i / n;
                        pts.Add(new POINT(Dev(v[0] + v[2] * Math.Cos(a), sx, ox), Dev(v[1] + v[2] * Math.Sin(a), sy, oy)));
                    }
                }
                else
                {
                    foreach (string p in s.Split(' '))
                    {
                        if (p.Length == 0) continue;
                        double[] v = Nums(p);
                        pts.Add(new POINT(Dev(v[0], sx, ox), Dev(v[1], sy, oy)));
                    }
                }
                if (!Polyline(hdc, pts.ToArray(), pts.Count)) throw new Exception("Polyline fehlgeschlagen");
                nShapes++;
                nPts += pts.Count;
            }
            SelectObject(hdc, oldPen);
            SelectObject(hdc, oldBrush);
            DeleteObject(pen);
            if (EndPage(hdc) <= 0) throw new Exception("EndPage fehlgeschlagen");
            if (EndDoc(hdc) <= 0) throw new Exception("EndDoc fehlgeschlagen");
            started = false;
        }
        finally
        {
            if (started) AbortDoc(hdc);
            DeleteDC(hdc);
        }
        return nShapes + " Formen, " + nPts + " Punkte";
    }
}
'@

try {
  Add-Type -TypeDefinition $src -Language CSharp
} catch {
  Write-Host ("FEHLER beim Kompilieren: " + $_.Exception.Message)
  try { Stop-Transcript | Out-Null } catch {}
  Read-Host "Enter zum Schliessen"
  return
}

try { Write-Host ("Geraet: " + [LsGdi]::Caps($Printer)) } catch { Write-Host ("Caps-FEHLER: " + $_.Exception.Message) }

function Read-LsHeader([string]$path) {
  # liefert die 44 Kopf-Felder einer Jobdatei (oder $null)
  try {
    $b = [System.IO.File]::ReadAllBytes($path)
    $n = [Math]::Min(80, $b.Length)
    $txt = [System.Text.Encoding]::ASCII.GetString($b, 0, $n)
    $i = $txt.IndexOf('!LA ')
    if ($i -lt 0) { return $null }
    $start = $txt.IndexOf(';', $i) + 1 + 16
    if ($b.Length -lt ($start + 176)) { return $null }
    $vals = New-Object 'int[]' 44
    for ($k = 0; $k -lt 44; $k++) {
      $o = $start + 4 * $k
      $vals[$k] = [BitConverter]::ToInt32([byte[]]($b[$o + 3], $b[$o + 2], $b[$o + 1], $b[$o]), 0)
    }
    return ,$vals
  } catch { return $null }
}

function Capture([string]$dir, $j) {
  $target = Join-Path $dir ($j.n + '.bin')
  if (Test-Path $target) { Remove-Item $target -Force }
  try {
    $info = [LsGdi]::Print($Printer, $target, ("LS100_" + $j.n), $j.r, $j.g, $j.b, $j.w, $j.s)
    if (Test-Path $target) { Write-Host ("{0,-10} OK  {1,7} Bytes  ({2})" -f $j.n, (Get-Item $target).Length, $info) }
    else { Write-Host ("{0,-10} Datei fehlt" -f $j.n) }
  } catch {
    $m = $_.Exception.Message
    if ($_.Exception.InnerException) { $m = $_.Exception.InnerException.Message }
    Write-Host ("{0,-10} FEHLER: {1}" -f $j.n, $m)
  }
}

# Testquadrat 12 x 12 mm in der Farbe Cyan (Zeile "Vektor" im Treiberdialog), Ecke bei x = 40 mm, y = 4 mm
$SQ = "40,4 52,4 52,16 40,16 40,4"
$C  = @{ r=0; g=255; b=255; w=0 }
function MkJob([string]$name, [string]$shapes) { return @{ n=$name; r=$C.r; g=$C.g; b=$C.b; w=$C.w; s=$shapes } }

# --- Probe: welche Maschine und welche Plattengroesse sind im Treiber eingestellt?
$probeDir = Join-Path $OutDir "_probe"
New-Item -ItemType Directory -Force -Path $probeDir | Out-Null
Capture $probeDir (MkJob 'test_sq' $SQ)
$h = Read-LsHeader (Join-Path $probeDir 'test_sq.bin')
if ($null -eq $h) {
  Write-Host "Die Probedatei konnte nicht gelesen werden - Abbruch."
  try { Stop-Transcript | Out-Null } catch {}
  Read-Host "Enter zum Schliessen"
  return
}
$mid = $h[3]
$pw  = $h[10] / 100.0
$ph  = $h[11] / 100.0
$mname = "unbekannt"
if ($mid -eq 270) { $mname = "LS100IQ" }
if ($mid -eq 257) { $mname = "LS100" }
Write-Host ("Treiber steht auf: Maschine {0} ({1}), Platte {2} x {3} mm, Kopf-Felder 21/24 = {4}/{5}" -f $mid, $mname, $pw, $ph, $h[21], $h[24])
$tag = "m{0}_{1}x{2}" -f $mid, [int][Math]::Round($pw), [int][Math]::Round($ph)
$dir = Join-Path $OutDir $tag
New-Item -ItemType Directory -Force -Path $dir | Out-Null

try {
  [System.IO.File]::WriteAllBytes((Join-Path $dir 'devmode.bin'), [LsGdi]::DevMode($Printer))
  Write-Host "devmode.bin geschrieben (Treiber-Einstellungen)"
} catch { Write-Host ("DevMode-FEHLER: " + $_.Exception.Message) }

# --- Teil 1: Mitschnitte in Dateien. Alles liegt zwischen y = 4 und 16 mm, passt also auch auf die 20-mm-Platte.
$jobs = @(
  (MkJob 'test_sq' $SQ),                                              # genau der Job fuer den Maschinentest
  (MkJob 'short'   "10,5 30,5|32,6 50,6"),                            # Leerfahrt 2,2 mm (ohne S-Kurve)
  (MkJob 'zero'    "10,5 30,5|30,5 30,15"),                           # zweiter Zug beginnt am Ende des ersten
  (MkJob 'far'     "10,10 20,10|380,10 390,10"),                      # Leerfahrt 360 mm
  (MkJob 'back'    "300,6 310,6|10,14 20,14"),                        # weite Leerfahrt zurueck
  (MkJob 'trav3'   "10,5 12,5|18,9 20,9|80,14 82,14|282,6 284,6"),    # Leerfahrten 6 / 60 / 200 mm
  (MkJob 'z6k'     "Z:10,8,0.06,0,6000"),                             # 6000 Teilstuecke auf einer Geraden (Pufferwechsel)
  (MkJob 'z6k1'    "Z:10,10,0.06,0.01,6000")                          # dasselbe mit 0,01 mm Welligkeit
)
if (($pw -ge 300) -and ($ph -ge 200)) {
  Write-Host "Grosse Platte eingestellt - zusaetzliche Formen ueber den ganzen Tisch."
  $jobs += @(
    (MkJob 'b_trav' "5,5 15,5|445,295 455,295"),                      # Leerfahrt quer ueber den Tisch
    (MkJob 'b_rect' "10,10 450,10 450,295 10,295 10,10"),             # Seiten laenger als ein Fahrsatz
    (MkJob 'b_diag' "10,10 450,295"),                                 # 524 mm schraeg
    (MkJob 'b_c720' "C:230,150,100,720"),                             # grosser Kreis
    (MkJob 'b_c3k'  "C:230,150,140,3000"),                            # sehr fein aufgeloester Kreis
    (MkJob 'b_back' "440,290 450,290|10,10 20,10|440,20 450,20|10,290 20,290")
  )
}
foreach ($j in $jobs) { Capture $dir $j }
Write-Host ""
Write-Host "Teil 1 fertig. Dateien liegen in: $dir"

# --- Teil 2: freiwilliger Maschinentest ueber den Originaltreiber
Write-Host ""
Write-Host "==================== Maschinentest (freiwillig) ===================="
if ($mid -ne 270) {
  Write-Host "Der Treiber steht auf '$mname' (Maschine $mid), nicht auf LS100IQ."
  Write-Host "Deshalb wird nichts an die Maschine geschickt."
  Write-Host "Zum Testen: Druckeinstellungen oeffnen, oben 'LS100IQ' waehlen, OK - dann dieses Skript noch einmal starten."
} else {
  Write-Host "Gesendet wuerde EIN Quadrat 12 x 12 mm, Zeile Cyan aus dem Treiberdialog (Leistung und Tempo wie dort eingestellt)."
  Write-Host "Lage: 40 bis 52 mm von links, 4 bis 16 mm von hinten - gemessen ab der Ecke hinten links des Tisches."
  Write-Host ""
  Write-Host "Vorher:  Reststueck (mind. 80 x 40 mm) in die Ecke hinten links legen und fokussieren,"
  Write-Host "         Deckel zu, Absaugung an, an der Maschine bleiben. Gestoppt wird an der Maschine."
  Write-Host "         Rechne damit, dass sie sofort losfahren kann, sobald der Job ankommt."
  Write-Host ""
  $ans = Read-Host "Zum Senden JA eintippen (nur Enter = nichts senden)"
  if ($ans -ceq 'JA') {
    try {
      $info = [LsGdi]::Print($Printer, "", "LS100_test_sq", $C.r, $C.g, $C.b, $C.w, $SQ)
      Write-Host "Gesendet ($info)."
      Write-Host "Bitte merken: Was zeigt das Display? Startet sie von selbst oder erst nach Start-Taste?"
      Write-Host "              Wo liegt das Quadrat (Abstand von links / von hinten), wie gross ist es, wie lange dauert es?"
    } catch {
      $m = $_.Exception.Message
      if ($_.Exception.InnerException) { $m = $_.Exception.InnerException.Message }
      Write-Host ("FEHLER beim Senden: " + $m)
    }
  } else {
    Write-Host "Nichts gesendet."
  }
}

try { Stop-Transcript | Out-Null } catch {}
try { Copy-Item (Join-Path $OutDir "log.txt") (Join-Path $dir "log.txt") -Force } catch {}
Write-Host ""
Write-Host "Fertig. Die Dateien liegen in $OutDir."
Read-Host "Enter zum Schliessen"
