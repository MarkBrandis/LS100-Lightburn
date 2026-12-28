# LS100-Bridge auf dem Raspberry Pi einrichten

## Überblick

Am Ende hängt der Pi per USB am LS100, und LightBurn schickt Jobs über das Netzwerk an den Pi. Die Schritte 1 bis 5 brauchen den Laser nicht.

Du brauchst:

- Raspberry Pi 3 Model B mit Netzteil (5 V, 2,5 A, Micro-USB)
- microSD-Karte ab 8 GB und einen Kartenleser am PC
- den PC mit LightBurn, im selben Netz wie der Pi
- Internetzugang für den Pi, um das Programm zu laden
- für Schritt 6 das USB-Kabel des LS100, das bisher am Windows-PC steckt

In dieser Anleitung heisst der Pi `ls100` und der Benutzer `laser`. Wählst du andere Namen, ersetze sie in den Befehlen.

Zum Netz: Der Pi 3 Model B funkt nur im 2,4-GHz-Band. Mit einem Netzwerkkabel am Router entfällt das WLAN ganz.

Jeder Befehl gehört in eines von zwei Fenstern. «Am PC» heisst: PowerShell auf dem Windows-PC. «Auf dem Pi» heisst: das Fenster, in dem du per SSH auf dem Pi angemeldet bist.

## Schritt 1: SD-Karte beschreiben

Der Raspberry Pi Imager schreibt das Betriebssystem auf die Karte und trägt Name, Benutzer, WLAN und SSH gleich mit ein. Die Karte wird dabei vollständig gelöscht.

1. Am PC den Imager von [raspberrypi.com/software](https://www.raspberrypi.com/software/) laden, installieren und starten. SD-Karte in den Kartenleser stecken.
2. Reiter **Device**: Raspberry Pi 3 wählen, **Next**.
3. Reiter **OS**: in der Kategorie «Raspberry Pi OS (other)» den Eintrag **Raspberry Pi OS Lite (64-bit)** wählen, **Next**.
4. Reiter **Storage**: die SD-Karte wählen, **Next**. «Exclude system drives» bleibt angehakt.
5. Reiter **Customisation** ausfüllen:
   - Hostname: `ls100`
   - Localisation: deine Hauptstadt (Zeitzone und Tastatur werden vorgeschlagen)
   - User: `laser` und ein Passwort, das du dir merkst
   - Wi-Fi: Name und Passwort deines WLANs (leer lassen, wenn du ein Netzwerkkabel nimmst)
   - Remote access: **Enable SSH** einschalten, Anmeldung mit Passwort
6. Reiter **Writing**: **Write**, dann **I understand, erase and write**. Warten, bis **Done** erscheint, dann **Finish**.

Raspberry Pi Connect brauchst du nicht; den Reiter überspringen.

## Schritt 2: Pi starten und anmelden

Bedient wird der Pi vom PC aus über SSH. Bildschirm und Tastatur am Pi sind nicht nötig.

1. SD-Karte in den Pi stecken, Netzteil anschliessen (und das Netzwerkkabel, falls du eines nimmst). Der erste Start dauert ein paar Minuten.
2. Am PC die PowerShell öffnen: Startmenü, «PowerShell» eintippen, Enter.
3. Am PC anmelden:

   ```
   ssh laser@ls100.local
   ```
4. Beim ersten Mal fragt SSH, ob du dem Gerät vertraust: `yes` eintippen, Enter.
5. Passwort eintippen und Enter. Beim Tippen erscheinen keine Zeichen, das ist normal.

Steht am Zeilenanfang `laser@ls100:~ $`, bist du auf dem Pi. Dieses Fenster ist ab jetzt «Auf dem Pi».

Den Pi nie einfach ausstecken. Vorher herunterfahren und warten, bis die grüne Lampe nicht mehr blinkt:

```
sudo shutdown now
```

## Schritt 3: Programm auf den Pi laden

Das Programm kommt mit `git` direkt aus diesem Repository auf den Pi.

Auf dem Pi:

```
sudo apt update
sudo apt install -y git
git clone https://github.com/MarkBrandis/LS100-Lightburn.git ls100-bridge
cd ls100-bridge
ls
```

Das letzte Wort im `git clone`-Befehl legt den Ordnernamen fest: `ls100-bridge`, wie überall in dieser Anleitung.

`ls` zeigt unter anderem `README.md`, `lasfmt.py`, `ls100_bridge.py`, `ls100enc.py`, `ls100plan.py` und `tests`.

Eine neue Fassung holst du später mit `git pull` im Ordner `ls100-bridge`.

Nach jedem neuen Anmelden auf dem Pi zuerst wieder in den Ordner wechseln: `cd ls100-bridge`.

## Schritt 4: Rechentest

Der Test zeigt, ob der Pi dieselben Jobdateien errechnet wie der Windows-Treiber. Er dauert wenige Sekunden.

Auf dem Pi, im Ordner `ls100-bridge`:

```
python3 tests/test_driver_match.py
```

Die letzte Zeile muss lauten:

```
33 Dateien Byte fuer Byte identisch (14429 Fahrsaetze), 0 abweichend
```

Steht dort etwas anderes, nicht weitermachen und die Ausgabe als Issue im Repository melden.

## Schritt 5: Trockenlauf mit LightBurn

Im Trockenlauf nimmt die Bridge Jobs von LightBurn an und schreibt sie nur als Datei. An die Maschine geht nichts; das USB-Kabel des LS100 bleibt noch am Windows-PC.

1. Auf dem Pi die Netzwerkadresse anzeigen und notieren (zum Beispiel `192.168.1.57`):

   ```
   hostname -I
   ```
2. Auf dem Pi die Bridge starten und das Fenster offen lassen:

   ```
   python3 ls100_bridge.py serve
   ```

   Es erscheint `Bereit auf 0.0.0.0:2300 - TROCKENLAUF (kein --device)`.
3. In LightBurn im Fenster «Laser» unten links auf **Geräte** klicken und ein neues Gerät von Hand anlegen (englisch «Create Manually»). Im Assistenten **GRBL** wählen, den Eintrag ohne Zusatz. Mit **Next** weiter zu **Ethernet/TCP**, dann die Adresse des Pi eintragen.
4. Name `LS100`, Arbeitsfläche X 460 mm und Y 305 mm. Ursprung vorne links, Homing beim Start aus. **Finish**.

   Der LS100 selbst zählt von hinten links. Die Bridge erwartet die Koordinaten trotzdem von vorne links und rechnet um. Mit «hinten links» käme der Job von vorn nach hinten gespiegelt heraus.
5. Die Geräteeinstellungen öffnen: Symbol mit Schraubenschlüssel und Schraubendreher in der Symbolleiste (englisch «Device Settings»). Unten rechts den Netzwerk-Port (**Network Port**) von 23 auf 2300 stellen. Der S-Wert («S-value max») muss 1000 sein. OK.
6. Im Fenster «Laser» das Gerät `LS100` wählen. Auf dem Pi erscheint `LightBurn verbunden.`
7. Ein kleines Rechteck zeichnen. Ebene auf Modus «Linie» (englisch «Line»), 40 mm/s, 30 % Leistung. **Start**.

So sieht der Erfolg aus:

- Auf dem Pi steht eine Zusammenfassung des Jobs mit Leistung, Tempo und Länge.
- In der LightBurn-Konsole steht `[MSG:LS100: Trockenlauf, Datei job_... geschrieben]`.
- Im Ordner `jobs` auf dem Pi liegen die Jobdatei (`.las`) und eine Vorschau (`.svg`).

Beenden: im Pi-Fenster Strg+C.

Nicht vorgesehen in dieser Stufe: «Frame» und die Pfeiltasten in LightBurn bewegen die Maschine nicht, und Füllungen oder Bilder werden nicht unterstützt.

## Schritt 6: USB-Test an der Maschine

Dieser Schritt zeigt, ob der LS100 einen Job vom Pi annimmt, also ohne Windows. Gesendet wird ein Mitschnitt des Windows-Treibers: ein Quadrat mit 30 % Leistung und 20 % Tempo.

1. Auf dem Pi einmalig das Schreibrecht für den USB-Anschluss geben und abmelden:

   ```
   sudo usermod -aG lp $USER
   exit
   ```
2. Neu anmelden wie in Schritt 2 und in den Ordner wechseln: `cd ls100-bridge`.
3. LS100 einschalten. Das USB-Kabel vom Windows-PC abziehen und in den Pi stecken.
4. Auf dem Pi prüfen, ob sich die Maschine meldet:

   ```
   python3 ls100_bridge.py check
   ```

   Erwartet: eine Zeile mit `GRAVOGRAPH` und darunter `Das ist die Gravograph-Maschine.`
5. Maschine vorbereiten: Reststück in die Ecke hinten links, fokussieren, Tür zu, Absaugung an.
6. Auf dem Pi senden:

   ```
   python3 ls100_bridge.py send tests/captures/test_sq.bin --device /dev/usb/lp0
   ```
7. Am Display muss `LS100_test_sq` mit PUI 30 und VIT 20.0 erscheinen. Dann an der Maschine Start drücken und dabei bleiben.

Das Quadrat (12 × 12 mm) liegt 40 bis 52 mm von links und 4 bis 16 mm von hinten.

Meldet `check`, dass es `/dev/usb/lp0` nicht gibt, zeigen diese beiden Ausgaben, ob der Pi die Maschine am USB-Anschluss sieht:

```
lsusb
sudo dmesg | tail -20
```

Vor jedem Senden prüft die Bridge selbst, ob am Anschluss ein Gravograph-Gerät hängt. Meldet sich etwas anderes, sendet sie nichts.

Zeigt `check` ein anderes Gerät oder keine Kennung an, sende nichts.

## Schritt 7: Erster Job aus LightBurn an die Maschine

Erst nach bestandenem Schritt 6.

1. Auf dem Pi die Bridge mit Maschinenanschluss starten, für die ersten Versuche mit Leistungsgrenze 40 %:

   ```
   python3 ls100_bridge.py serve --device /dev/usb/lp0 --max-power 40
   ```
2. In LightBurn ein Quadrat 20 × 20 mm zeichnen und in die Ecke oben links der Arbeitsfläche schieben. Modus «Linie» (englisch «Line»), 40 mm/s, 30 % Leistung.
3. Reststück in die Ecke hinten links legen, fokussieren, Tür zu, Absaugung an.
4. In LightBurn **Start**. Am Display der Maschine erscheint ein Job, dessen Name mit `LB` beginnt, gefolgt von Datum und Uhrzeit.
5. An der Maschine Start drücken und dabei bleiben.

Oben links in LightBurn entspricht hinten links auf dem Tisch: Was auf dem Bildschirm oben liegt, liegt an der Maschine hinten.

Für den Betrieb gilt:

- Stopp und Pause in LightBurn wirken nicht mehr, sobald der Job gesendet ist. Angehalten wird an der Maschine.
- Tempo: 2 mm/s in LightBurn sind 1 % an der Maschine, 40 mm/s also 20 %. Mehr als 200 mm/s lehnt die Bridge ab.
- Leistung in Prozent wird 1:1 übernommen. `--max-power` setzt die Obergrenze.
- Der Laser läuft nie unbeaufsichtigt.

## Schritt 8: Bridge automatisch starten

Ein systemd-Dienst startet die Bridge bei jedem Einschalten des Pi von selbst, mit Maschinenanschluss und Leistung bis 100 %. Erst einrichten, wenn Schritt 7 geklappt hat.

1. Läuft die Bridge noch von Hand in einem Fenster, dort Strg+C drücken.
2. Auf dem Pi die Dienstdatei aus dem Ordner `ls100-bridge` an ihren Platz kopieren. Sie ist für den Benutzer `laser` und den Ordner `/home/laser/ls100-bridge` geschrieben; heisst dein Benutzer anders, vorher beides in der Datei anpassen.

   ```
   sudo cp ls100-bridge.service /etc/systemd/system/
   ```
3. Den Dienst einschalten und sofort starten:

   ```
   sudo systemctl daemon-reload
   sudo systemctl enable --now ls100-bridge
   ```
4. Prüfen, ob er läuft:

   ```
   sudo systemctl status ls100-bridge --no-pager
   ```

   Erwartet: `active (running)` und die Zeile `Bereit auf 0.0.0.0:2300 - Ausgabe an /dev/usb/lp0`.
5. Den Autostart testen: `sudo reboot` eingeben (die SSH-Verbindung bricht dabei ab), rund eine Minute warten, in LightBurn mit der rechten Maustaste auf **Geräte** klicken und einen Job senden.

| Zweck | Befehl auf dem Pi |
| --- | --- |
| Letzte Meldungen ansehen | `sudo journalctl -u ls100-bridge -n 20 --no-pager` |
| Meldungen mitlaufen lassen, Ende mit Strg+C | `sudo journalctl -u ls100-bridge -f` |
| Dienst anhalten bis zum nächsten Einschalten | `sudo systemctl stop ls100-bridge` |
| Dienst neu starten, etwa nach neuen Dateien | `sudo systemctl restart ls100-bridge` |
| Autostart wieder abschalten | `sudo systemctl disable --now ls100-bridge` |

- Leistung: Die Zahl hinter `--max-power` in der Dienstdatei ist die Obergrenze in Prozent. Zum Ändern die Zahl in `ls100-bridge.service` anpassen, Punkt 2 wiederholen, dann `sudo systemctl daemon-reload` und `sudo systemctl restart ls100-bridge`.
- Trockenlauf: Den Dienst anhalten, dann die Bridge wie in Schritt 5 von Hand starten.
- Adresse: Im Router für den Pi eine feste Adresse reservieren. Wechselt die Adresse, findet LightBurn den Pi nicht mehr.
- Maschine aus: Der Pi darf vor der Maschine laufen. Kommt ein Job, solange sie aus ist, meldet die LightBurn-Konsole «Senden fehlgeschlagen», und nichts wird gesendet.
- Netz: Der Dienst nimmt Jobs von jedem Gerät im Netz an. Ein Job läuft erst, wenn am Bedienfeld der Maschine Start gedrückt wird. Im Firmennetz erst nach Absprache mit der IT betreiben.
- Ausschalten: Den Pi weiterhin wie in Schritt 2 herunterfahren, nicht einfach ausstecken.

## Wenn etwas nicht klappt

| Was du siehst | Woran es liegt | Was hilft |
| --- | --- | --- |
| `ssh: Could not resolve hostname ls100.local` | Pi noch nicht hochgefahren, nicht im Netz, oder der PC findet den Namen nicht | Ein paar Minuten warten. Sonst im Router die Adresse des Pi nachsehen und `ssh laser@` mit dieser Adresse verwenden |
| `ssh` wird nicht erkannt | Der OpenSSH-Client fehlt in Windows | Einstellungen, Apps, Optionale Features: «OpenSSH-Client» hinzufügen |
| `Permission denied, please try again.` | Benutzername oder Passwort stimmen nicht | Benutzername aus dem Imager prüfen, Passwort neu eintippen |
| LightBurn bleibt bei «Auf Verbindung warten» | Bridge läuft nicht, Network Port steht nicht auf 2300, falsche Adresse, oder PC und Pi sind nicht im selben Netz | Pi-Fenster ansehen, dann Port und Adresse in LightBurn prüfen |
| `Address already in use` | Die Bridge läuft schon: in einem anderen Fenster oder als Dienst (Schritt 8) | Dort Strg+C drücken, oder den Dienst anhalten: `sudo systemctl stop ls100-bridge` |
| `/dev/usb/lp0 gibt es nicht` | Maschine aus, Kabel nicht am Pi, oder der Pi erkennt sie nicht als USB-Drucker | Maschine und Kabel prüfen, dann die zwei Ausgaben aus Schritt 6 ansehen |
| `Kein Schreibrecht auf /dev/usb/lp0` | Der Benutzer ist nicht in der Gruppe `lp` | Punkt 1 und 2 von Schritt 6 wiederholen |
| `Job abgelehnt` in der LightBurn-Konsole | Die Bridge hat den Job geprüft und verworfen | Der Text nennt den Grund: ausserhalb der Arbeitsfläche, zu schnell oder Leistung über der Grenze |
| Rechentest meldet abweichende Dateien | Der Pi rechnet an einer Stelle anders als der Treiber | Nichts senden und die Ausgabe als Issue im Repository melden |

## Quellen

- [Raspberry Pi Imager, Dokumentation](https://www.raspberrypi.com/documentation/computers/imager.html): Reiter und Beschriftungen in Schritt 1, Anmelden mit `ls100.local`
- [LightBurn: GRBL Network Connection Setup](https://docs.lightburnsoftware.com/Guides/GRBLNetworkConnection/): Gerät anlegen in Schritt 5
- [LightBurn: GRBL Communication Problems](https://docs.lightburnsoftware.com/Troubleshooting/GRBLCommunicationProblems.html): Network Port, Vorgabe 23

Stand 28.12.2026. Geprüft mit einem Raspberry Pi 3 Model B und LightBurn 1.5.01 (deutsche Oberfläche): Rechentest, Trockenlauf und Jobs aus LightBurn an die Maschine. Nicht geprüft: Schritt 3 mit `git` (im Test kam das Programm als ZIP-Datei auf den Pi) und der Dienst aus Schritt 8 (die Datei ist nur auf Schreibfehler geprüft).
