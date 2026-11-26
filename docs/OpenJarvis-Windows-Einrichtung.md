# OpenJarvis unter Windows einrichten (Schritt für Schritt)

Stand: 26.11.2026, geprüft gegen den OpenJarvis-Quellcode (Commit `556ddf3`).
Quelle: README und `docs/getting-started/windows-native.md` des Projekts
<https://github.com/open-jarvis/OpenJarvis>.

**Wichtig vorab**

- OpenJarvis ist ein eigenständiges Open-Source-Projekt (Stanford / Hazy Research,
  Apache 2.0). Es ersetzt unser JARVIS nicht, sondern kann als lokaler
  Modell-Baustein (Ollama) dienen.
- Das Preset `morning-digest-mac` ist für macOS gedacht. Unter Windows funktioniert
  es grundsätzlich, aber die Quelle `imessage` gibt es dort nicht und wird entfernt.
  Alternativ gibt es `morning-digest-minimal` (nur Gmail + Kalender).
- Das geführte Skript dafür liegt unter `scripts/openjarvis/Setup-OpenJarvis.ps1`.
  Es erklärt jeden Schritt in einem Satz, fragt vor jedem Schritt und **fragt
  gesondert mit „JA“, bevor etwas Admin-Rechte braucht**.
- Ehrlicher Hinweis: Das Skript wurde in einem Linux-Container geschrieben und
  konnte dort nicht unter Windows ausgeführt werden. Die `jarvis`-Befehle wurden mit
  demselben OpenJarvis-Code unter Linux geprüft (Preset, Zeitzone, Statistik aus).

## Start

Normale PowerShell öffnen (**nicht** „als Administrator“), in den Projektordner
wechseln und ausführen:

```powershell
powershell -ExecutionPolicy Bypass -File .\scripts\openjarvis\Setup-OpenJarvis.ps1
```

Optional: `-Timezone Europe/Berlin -Preset morning-digest-mac` (so ist der Standard).

## Die Schritte, jeweils mit Erklärung

| Nr. | Befehl | Was er macht (ein Satz) | Admin? |
|---|---|---|---|
| 1 | `ollama --version`, `ollama list` | Prüft, ob Ollama installiert ist und der Dienst antwortet. | nein |
| 2 | `python --version`, `git --version`, `winget --version`, `vswhere` | Prüft Python 3.11–3.13, git, winget und die MSVC Build Tools, ändert nichts. | nein |
| 2a | `winget install Python.Python.3.13` | Nur falls Python fehlt; Benutzer-Installation. | meist nein |
| 2b | `winget install Git.Git` | Nur falls git fehlt. | **ja (UAC)** |
| 2c | `winget install Microsoft.VisualStudio.2022.BuildTools --override "... VCTools ..."` | Nur falls die Build Tools fehlen; OpenJarvis kompiliert eine Rust-Erweiterung und braucht den Microsoft-Linker, sonst bricht der Installer ab. Mehrere GB. | **ja (UAC)** |
| 3 | `irm https://open-jarvis.github.io/OpenJarvis/install.ps1 -OutFile $env:TEMP\openjarvis-install.ps1` | Lädt den offiziellen Installer als Datei, zeigt Größe und SHA256 und bietet an, ihn vorher im Editor anzusehen. | nein |
| 4 | `& $env:TEMP\openjarvis-install.ps1 -SkipService` | Führt den offiziellen Installer **ohne Autostart-Aufgabe** aus: uv installieren, Repo nach `%LOCALAPPDATA%\OpenJarvis\src` klonen, Abhängigkeiten bauen, Ollama installieren falls nötig, Startmodell `qwen3.5:2b` (~1,5 GB) laden, `jarvis.cmd` anlegen. | nein |
| 4 | (im Installer) | Trägt `%LOCALAPPDATA%\OpenJarvis\bin` in den **Benutzer-PATH** ein (Registry `HKCU\Environment`), damit `jarvis` als Befehl geht. Einzige Registry-Änderung, wird vorher abgefragt. | nein |
| 5 | `jarvis doctor` | Zeigt den Zustand: Python, Konfiguration, erreichbare Engines, Modell. | nein |
| 6 | `jarvis init --preset morning-digest-mac --force --no-analytics` | Legt das Preset als `~\.openjarvis\config.toml` an (vorhandene Datei wird vorher als `.bak-<Datum>` gesichert) und lehnt die Nutzungsstatistik direkt ab. | nein |
| 7 | `jarvis config set digest.timezone Europe/Berlin` | Setzt die Zeitzone für den Morning Digest. | nein |
| 7 | `jarvis config set analytics.enabled false` | Schaltet die Nutzungsstatistik (PostHog) ausdrücklich aus. | nein |
| 8 | Textersetzung in `config.toml` | Entfernt `"imessage"` (nur macOS) und auf Nachfrage den Abschnitt `health` (braucht Oura-Ring). | nein |
| 9 | `ollama pull <modell>`, `jarvis config set intelligence.default_model <modell>` | Das Mac-Preset erwartet `qwen3.5:9b`, der Installer lädt nur `qwen3.5:2b`; das Skript schlägt nach RAM vor (ab 16 GB: 9b, sonst 4b) und du entscheidest. Downloadgröße zeigt `ollama pull` an. | nein |
| 10 | `jarvis doctor` | Abschlussprüfung, ob jetzt alles grün ist. | nein |
| 11 | `jarvis ask "..."` | Kurzer Test gegen das lokale Modell, ohne externe Dienste. | nein |

## Was danach noch offen ist (braucht deine Zugangsdaten)

1. **Google (Gmail, Kalender, Aufgaben):** `jarvis connect gdrive`. Braucht eine
   OAuth-Client-ID und ein Client-Secret aus der Google Cloud Console. Ohne das
   liefert der Digest keine Mails und Termine.
2. **Sprachausgabe (TTS):** Umgebungsvariable `CARTESIA_API_KEY` oder
   `OPENAI_API_KEY` setzen (`setx NAME "wert"`, nie in Dateien im Repo).
   Ohne Key: `jarvis digest --fresh --text-only`.
3. **Zeitplan 07:00:** steht im Preset (`schedule = "0 7 * * *"`). Er läuft aber nur,
   wenn OpenJarvis im Hintergrund läuft (`jarvis serve`). Eine Autostart-Aufgabe
   braucht Admin-Rechte und wird **nur auf deinen ausdrücklichen Wunsch** eingerichtet:
   `powershell -ExecutionPolicy Bypass -File "$env:LOCALAPPDATA\OpenJarvis\src\deploy\windows\jarvis-service.ps1" install`
   (aus einer Admin-PowerShell). Entfernen: gleicher Befehl mit `uninstall`.
4. **Weitere Quellen:** Wetter (OpenWeatherMap-Key), News-RSS, GitHub. Anleitung
   im Projekt: `docs/user-guide/morning-digest.md`.

## Was das Skript bewusst NICHT macht

- Keine Autostart-Aufgabe für OpenJarvis (Scheduled Task).
- Keine Installation mit Admin-Rechten ohne dein getipptes „JA“.
- Keine Registry-Änderung außer dem Benutzer-PATH durch den offiziellen Installer
  (vorher abgefragt).
- Keine Zugangsdaten abfragen oder speichern.
- Hinweis: Ollama selbst legt sich bei der Installation als Tray-App in den
  Autostart. Das macht der Ollama-Installer, nicht OpenJarvis; das Skript sagt es
  vorher und fragt.

## Rückgängig machen

- OpenJarvis: Ordner `%LOCALAPPDATA%\OpenJarvis` löschen, `%USERPROFILE%\.openjarvis`
  löschen, Eintrag `...\OpenJarvis\bin` aus dem Benutzer-PATH entfernen
  (Systemsteuerung → Umgebungsvariablen).
- Ollama: über „Apps & Features“ deinstallieren.
- Build Tools: über den Visual Studio Installer deinstallieren.
