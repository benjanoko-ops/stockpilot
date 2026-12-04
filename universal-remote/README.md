# Universal-Fernbedienung fürs Handy

Läuft auf einem Rechner/Raspberry Pi in deinem WLAN. Handy öffnet die Seite und sendet Tasten.

## Start
    python3 server.py
Dann am Handy (gleiches WLAN): `http://<IP-des-Rechners>:8080` → Browser-Menü → „Zum Startbildschirm".
PIN und Geräte in `config.json` anpassen (Standard-PIN 1234 – ändern!).

## Geräte-Typen
| type | für | Voraussetzung |
|---|---|---|
| `samsung` | Samsung Smart TV (Tizen, ca. 2016+) | IP eintragen; „Einstellungen > Allgemein > Externe Geräteverwaltung > Geräteverbindungsmanager" auf „Erste Mal fragen"; beim ersten Tastendruck am TV „Zulassen"; optional `mac` für Einschalten per WOL |
| `roku` | Roku-Geräte/TVs | IP eintragen |
| `adb` | Android TV, Fire TV, Shield | `adb` installiert, ADB-Debugging am Gerät an |
| `wol` | PC/TV einschalten | Wake-on-LAN am Gerät aktiv, MAC eintragen |
| `http` | alles andere: Home Assistant, IR-Bridge (Broadlink/Tasmota), Shelly … | URLs je Taste |
| `demo` | Test | – |

Samsung/LG/Sony/Infrarot-Geräte: über Home Assistant oder eine WLAN-IR-Bridge anbinden und als `http` eintragen.
Ein Handy kann selbst kein Infrarot senden (die meisten haben keinen IR-Sender).

## Sicherheit
Nur im Heimnetz betreiben, nicht ins Internet freigeben. Fernzugriff nur über VPN (z. B. WireGuard/Tailscale).
