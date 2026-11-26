# JARVIS (v0.1 – Fundament)

Modularer deutschsprachiger Desktop-Assistent. Lokal (127.0.0.1), Token-geschützt.

## Start (Windows)
1. `py scripts\analyze_system.py` – schreibt `jarvis_system_report.json` (nur lesend).
2. `start_jarvis.bat` – installiert Abhängigkeiten, startet Server, zeigt die Dashboard-URL mit Token.
3. Tests: `python -m pytest -q`

## Was in v0.1 funktioniert (getestet, 23 Tests)
- FastAPI-Server, REST + WebSocket, SQLite, Dashboard (dunkel, Konsole, Freigaben, Agenten, Audit, Not-Aus)
- Sicherheit: Token-Auth, Ordner-Sandbox (inkl. Symlink-Schutz), Freigabepflicht für Schreiben/Extern/Finanziell,
  Not-Aus (persistent), manipulationssicheres Audit-Log (Hash-Kette), Secret-Schwärzung, Prompt-Injection-Erkennung,
  Backup-Endpoint
- Werkzeuge: Dateien (listen/lesen/schreiben mit .bak), Gedächtnis, Zeit, Systeminfo
- Dokumente: PDF/Word/Excel lesen, NEUE Dateien erzeugen (nie überschreiben)
- BB-Metallwerk: Materialdatenbank (ohne Standardpreise), Kalkulation mit Decimal (Netto/USt/Brutto), Angebots-ENTWURF als PDF nur bei vollständigen Preisen, E-Mail-Entwurf (.eml, kein Versand)
- Modelle: Offline-Regelparser; OpenAI- und Ollama-Function-Calling (nur gegen simulierte API getestet)

## Noch NICHT vorhanden
Hey-Jarvis/Realtime-Sprache, Agents SDK, UI-Automation/Maus/Tastatur, Bildschirmverständnis, PDF/Excel/Word,
Playwright, E-Mail, Lexware/Kalkulation, Maps, Shopify, Spotify/YouTube, n8n/MCP, React-Dashboard, PostgreSQL.
Siehe ROADMAP.md.

## OpenJarvis (optionaler lokaler Modell-Baustein)
Geführte Windows-Einrichtung: `scripts/openjarvis/Setup-OpenJarvis.ps1`, Anleitung in
`docs/OpenJarvis-Windows-Einrichtung.md` (jeder Schritt erklärt, Admin-Schritte nur mit „JA“,
kein Autostart, Nutzungsstatistik aus).
