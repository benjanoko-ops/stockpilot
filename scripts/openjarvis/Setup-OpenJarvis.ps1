<#
.SYNOPSIS
    Geführte Einrichtung von OpenJarvis unter Windows (für JARVIS / BB-Metallwerk).

.DESCRIPTION
    Regeln dieses Skripts:
      * Jeder Schritt wird VORHER in einem Satz erklärt und einzeln bestätigt.
      * Nichts, was Admin-Rechte (UAC) braucht, läuft ohne ausdrückliches "JA".
      * Es wird KEINE Autostart-Aufgabe (Scheduled Task) für OpenJarvis angelegt.
      * Eine vorhandene ~/.openjarvis/config.toml wird vor dem Überschreiben gesichert.
      * Es wird der OFFIZIELLE Installer der OpenJarvis-Autoren benutzt, aber als
        Datei heruntergeladen (prüfbar), nicht blind per "irm | iex".

    Was der offizielle Installer selbst tut (zur Transparenz):
      - uv installieren (Benutzerordner), Repo nach %LOCALAPPDATA%\OpenJarvis\src klonen,
        Abhängigkeiten bauen (braucht MSVC Build Tools), Ollama installieren falls es fehlt,
        Startmodell qwen3.5:2b (~1,5 GB) laden, jarvis.cmd anlegen und
        %LOCALAPPDATA%\OpenJarvis\bin in den BENUTZER-PATH eintragen (Registry HKCU\Environment).
        Das ist die einzige Registry-Änderung; sie wird vorher abgefragt.

    HINWEIS: Dieses Skript wurde in einem Linux-Container geschrieben und dort nicht
    unter Windows ausgeführt. Die jarvis-Befehle darin wurden unter Linux mit dem
    gleichen OpenJarvis-Code geprüft. Bitte jeden Schritt lesen und bestätigen.

.EXAMPLE
    In einer NORMALEN PowerShell (NICHT "als Administrator"):
      powershell -ExecutionPolicy Bypass -File .\Setup-OpenJarvis.ps1
#>
[CmdletBinding()]
param(
    [string] $Timezone = 'Europe/Berlin',
    [string] $Preset   = 'morning-digest-mac',
    [switch] $Yes      # Nicht-Admin-Schritte ohne Rückfrage; Admin-Schritte fragen IMMER.
)

$ErrorActionPreference = 'Stop'

# ---------------------------------------------------------------- Hilfsfunktionen
function Schritt($nr, $erklaerung, $befehl) {
    Write-Host ""
    Write-Host "[$nr] $erklaerung" -ForegroundColor Cyan
    if ($befehl) { Write-Host "     > $befehl" -ForegroundColor DarkGray }
}
function Frage($text) {
    if ($Yes) { return $true }
    $r = Read-Host "     $text [J/n]"
    if ([string]::IsNullOrWhiteSpace($r)) { return $true }
    return ($r -match '^[jJyY]')
}
function FrageNein($text) {   # Standard = Nein
    $r = Read-Host "     $text [j/N]"
    return ($r -match '^[jJyY]')
}
function FrageAdmin($text) {  # wird NIE durch -Yes übersprungen
    Write-Host ""
    Write-Host "     ADMIN-RECHTE / UAC NÖTIG: $text" -ForegroundColor Yellow
    $r = Read-Host "     Ausdrücklich erlauben? (tippe JA)"
    return ($r -eq 'JA')
}
function Stopp($text) {
    Write-Host ""
    Write-Host "ABBRUCH: $text" -ForegroundColor Red
    exit 1
}
function Hat($cmd) { return [bool](Get-Command $cmd -ErrorAction SilentlyContinue) }
function PfadAktualisieren {
    $m = [System.Environment]::GetEnvironmentVariable('Path', 'Machine')
    $u = [System.Environment]::GetEnvironmentVariable('Path', 'User')
    $env:Path = [System.Environment]::ExpandEnvironmentVariables("$m;$u")
}
function MsvcVorhanden {
    if (-not ${env:ProgramFiles(x86)}) { return $false }
    $vswhere = Join-Path ${env:ProgramFiles(x86)} 'Microsoft Visual Studio\Installer\vswhere.exe'
    if (-not (Test-Path -LiteralPath $vswhere)) { return $false }
    $found = & $vswhere -latest -products * `
        -requires Microsoft.VisualStudio.Component.VC.Tools.x86.x64 `
        -find 'VC\Tools\MSVC\**\bin\Host*\*\link.exe' 2>$null
    if ($LASTEXITCODE -ne 0) { return $false }
    foreach ($l in $found) { if (Test-Path -LiteralPath $l -PathType Leaf) { return $true } }
    return $false
}
function Jarvis {
    # Direkter Pfad zur jarvis.cmd, damit es ohne neue PowerShell funktioniert.
    $shim = Join-Path $env:LOCALAPPDATA 'OpenJarvis\bin\jarvis.cmd'
    if (-not (Test-Path $shim)) { Stopp "jarvis.cmd nicht gefunden unter $shim – Installation unvollständig." }
    & $shim @args
}

Write-Host "OpenJarvis – geführte Windows-Einrichtung" -ForegroundColor Green
Write-Host "Preset: $Preset   Zeitzone: $Timezone"

# ---------------------------------------------------------------- 0. Keine Admin-Shell
$istAdmin = ([Security.Principal.WindowsPrincipal] [Security.Principal.WindowsIdentity]::GetCurrent()
            ).IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)
if ($istAdmin) {
    Stopp "Diese PowerShell läuft als Administrator. Bitte eine normale PowerShell öffnen und erneut starten, damit nichts unbeabsichtigt mit Admin-Rechten passiert."
}

# ---------------------------------------------------------------- 1. Ollama prüfen (zuerst)
Schritt 1 "Ich prüfe, ob Ollama schon installiert ist und ob der Ollama-Dienst antwortet." "ollama --version ; ollama list"
$ollamaDa = Hat 'ollama'
if ($ollamaDa) {
    $v = (& ollama --version 2>&1 | Out-String).Trim()
    Write-Host "     Ollama gefunden: $v" -ForegroundColor Green
    $modelle = (& ollama list 2>&1 | Out-String)
    if ($LASTEXITCODE -eq 0) { Write-Host "     Vorhandene Modelle:"; Write-Host ($modelle -replace '(?m)^', '       ') }
    else { Write-Host "     Ollama-Dienst antwortet gerade nicht (der Installer startet ihn später selbst)." -ForegroundColor Yellow }
} else {
    Write-Host "     Ollama ist NICHT installiert." -ForegroundColor Yellow
    Write-Host "     Der offizielle Installer würde OllamaSetup.exe (~150 MB) laden und für deinen Benutzer installieren."
    Write-Host "     Ollama richtet sich dabei als Tray-App im AUTOSTART ein (das macht Ollama selbst, nicht OpenJarvis)."
    if (-not (Frage "Darf Ollama so installiert werden?")) {
        Stopp "Ollama bitte manuell von https://ollama.com installieren, dann dieses Skript erneut starten."
    }
}

# ---------------------------------------------------------------- 2. Voraussetzungen
Schritt 2 "Ich prüfe Python (3.11–3.13), git, winget und die MSVC Build Tools; das Skript ändert hier nichts, es liest nur." "python --version ; git --version ; winget --version ; vswhere"
$py = $null
foreach ($name in @('python', 'python3')) {
    if (Hat $name) {
        $out = (& $name --version 2>&1 | Out-String)
        if ($out -match 'Python 3\.(1[123])\.') { $py = "$name ($($out.Trim()))"; break }
    }
}
$gitDa  = Hat 'git'
$wgDa   = Hat 'winget'
$msvcDa = MsvcVorhanden
Write-Host ("     Python 3.11–3.13 : " + $(if ($py) { "ja – $py" } else { "NEIN" }))
Write-Host ("     git              : " + $(if ($gitDa) { 'ja' } else { 'NEIN' }))
Write-Host ("     winget           : " + $(if ($wgDa) { 'ja' } else { 'NEIN' }))
Write-Host ("     MSVC Build Tools : " + $(if ($msvcDa) { 'ja' } else { 'NEIN' }))
$ram = [math]::Round((Get-CimInstance Win32_ComputerSystem).TotalPhysicalMemory / 1GB, 1)
Write-Host "     Arbeitsspeicher  : $ram GB"

if (-not $py) {
    Write-Host "     Python fehlt. Der Installer würde es per winget installieren (Benutzer-Installation, normalerweise ohne UAC)."
    if (-not (Frage "Python 3.13 per winget installieren lassen?")) { Stopp "Python 3.11–3.13 bitte von https://python.org installieren (Haken 'Add python.exe to PATH')." }
}
if (-not $gitDa) {
    if (-not (FrageAdmin "git fehlt; 'winget install Git.Git' löst in der Regel eine UAC-Abfrage aus.")) {
        Stopp "git bitte selbst installieren (https://git-scm.com), dann erneut starten."
    }
    & winget install --id Git.Git --silent --accept-source-agreements --accept-package-agreements
    PfadAktualisieren
    if (-not (Hat 'git')) { Stopp "git ist nach der Installation nicht im PATH. Neue PowerShell öffnen und erneut starten." }
}
if (-not $msvcDa) {
    Write-Host ""
    Write-Host "     Die MSVC Build Tools fehlen. OpenJarvis kompiliert eine Rust-Erweiterung und braucht dafür den Microsoft-Linker." -ForegroundColor Yellow
    Write-Host "     Ohne sie bricht der Installer ab. Die Installation ist mehrere GB groß und fragt per UAC nach Admin-Rechten."
    if (-not (FrageAdmin "Build Tools für Visual Studio 2022 (Workload 'Desktop development with C++') per winget installieren?")) {
        Stopp "Ohne MSVC Build Tools geht es nicht weiter. Alternativ manuell: https://visualstudio.microsoft.com/downloads/ -> 'Build Tools for Visual Studio' -> 'Desktopentwicklung mit C++'."
    }
    & winget install --id Microsoft.VisualStudio.2022.BuildTools --silent --accept-source-agreements --accept-package-agreements `
        --override "--wait --quiet --add Microsoft.VisualStudio.Workload.VCTools --includeRecommended"
    if (-not (MsvcVorhanden)) { Stopp "Build Tools wurden nicht gefunden. Bitte Rechner neu starten und Skript erneut ausführen." }
}

# ---------------------------------------------------------------- 3. Installer herunterladen
$installer = Join-Path $env:TEMP 'openjarvis-install.ps1'
Schritt 3 "Ich lade den offiziellen OpenJarvis-Installer als Datei herunter, damit du ihn vor dem Ausführen ansehen kannst." "irm https://open-jarvis.github.io/OpenJarvis/install.ps1 -OutFile $installer"
if (-not (Frage "Herunterladen?")) { Stopp "Abgebrochen." }
Invoke-RestMethod -Uri 'https://open-jarvis.github.io/OpenJarvis/install.ps1' -OutFile $installer -UseBasicParsing
$hash = (Get-FileHash $installer -Algorithm SHA256).Hash
$groesse = (Get-Item $installer).Length
Write-Host "     Gespeichert: $installer ($groesse Bytes, SHA256 $hash)"
if (FrageNein "Installer jetzt im Editor ansehen?") { Start-Process notepad $installer -Wait }

# ---------------------------------------------------------------- 4. Installer ausführen
Schritt 4 "Ich führe den Installer OHNE Autostart-Aufgabe aus; er installiert uv, klont OpenJarvis nach %LOCALAPPDATA%\OpenJarvis\src, baut die Abhängigkeiten (einige Minuten), installiert Ollama falls nötig, lädt das Startmodell qwen3.5:2b (~1,5 GB) und trägt %LOCALAPPDATA%\OpenJarvis\bin in deinen BENUTZER-PATH ein (Registry HKCU\Environment, einzige Registry-Änderung)." "& $installer -SkipService"
if (-not (Frage "Installer so ausführen?")) { Stopp "Abgebrochen." }
$env:OPENJARVIS_SKIP_SERVICE = '1'    # doppelte Sicherung: kein Scheduled Task
& $installer -SkipService
PfadAktualisieren

# ---------------------------------------------------------------- 5. Doctor
Schritt 5 "Ich starte 'jarvis doctor', das zeigt den Zustand von Python, Konfiguration, Engines und Modell." "jarvis doctor"
Jarvis doctor

# ---------------------------------------------------------------- 6. Preset
$cfg = Join-Path $env:USERPROFILE '.openjarvis\config.toml'
Schritt 6 "Ich lege das Preset '$Preset' als Konfiguration an und lehne die optionale Nutzungsstatistik (PostHog) dabei direkt ab." "jarvis init --preset $Preset --force --no-analytics"
if (Test-Path $cfg) {
    $bak = "$cfg.bak-" + (Get-Date -Format 'yyyyMMdd-HHmmss')
    Copy-Item $cfg $bak
    Write-Host "     Vorhandene Konfiguration gesichert: $bak"
}
if (-not (Frage "Preset anlegen?")) { Stopp "Abgebrochen." }
Jarvis init --preset $Preset --force --no-analytics

# ---------------------------------------------------------------- 7. Zeitzone + Statistik
Schritt 7 "Ich setze die Zeitzone des Morning Digest auf $Timezone und schalte die Nutzungsstatistik ausdrücklich aus." "jarvis config set digest.timezone $Timezone ; jarvis config set analytics.enabled false"
Jarvis config set digest.timezone $Timezone
Jarvis config set analytics.enabled false

# ---------------------------------------------------------------- 8. Windows-Anpassung des Mac-Presets
Schritt 8 "Das Mac-Preset enthält die Quelle 'imessage', die es unter Windows nicht gibt; ich entferne sie aus der Konfiguration (Textersetzung, Rest bleibt unverändert)." "config.toml: ,\"imessage\" entfernen"
$text = Get-Content -Raw -Encoding UTF8 $cfg
$text = $text -replace ',\s*"imessage"', ''
if (FrageNein "Hast du einen Oura-Ring (Abschnitt 'health' braucht ihn)?") {
    Write-Host "     'health' bleibt drin; später: jarvis connect oura"
} else {
    Write-Host "     Ich entferne den Abschnitt 'health' aus der Reihenfolge der Sektionen."
    $text = $text -replace '"health",\s*', ''
}
Set-Content -Path $cfg -Value $text -Encoding UTF8
Write-Host "     Konfiguration angepasst: $cfg"

# ---------------------------------------------------------------- 9. Modell passend zum RAM
Schritt 9 "Das Mac-Preset erwartet das Modell qwen3.5:9b, der Installer hat aber nur qwen3.5:2b geladen; ich schlage dir ein Modell passend zu deinem RAM ($ram GB) vor." "ollama pull <modell> ; jarvis config set intelligence.default_model <modell>"
if ($ram -ge 16) { $modell = 'qwen3.5:9b'; $hinweis = 'Download mehrere GB' }
else             { $modell = 'qwen3.5:4b'; $hinweis = 'kleiner und schneller, Download mehrere GB' }
Write-Host "     Vorschlag: $modell ($hinweis). Alternativ sofort nutzbar ohne Download: qwen3.5:2b."
$antw = Read-Host "     Modell wählen [Enter = $modell | 2b | 4b | 9b]"
switch ($antw.Trim().ToLower()) {
    '2b' { $modell = 'qwen3.5:2b' }
    '4b' { $modell = 'qwen3.5:4b' }
    '9b' { $modell = 'qwen3.5:9b' }
    default { }
}
if ($modell -ne 'qwen3.5:2b') {
    if (Frage "Modell $modell jetzt mit 'ollama pull' laden?") { & ollama pull $modell }
}
Jarvis config set intelligence.default_model $modell

# ---------------------------------------------------------------- 10. Abschlussprüfung
Schritt 10 "Ich starte 'jarvis doctor' noch einmal, damit du siehst, ob Konfiguration, Ollama und Modell jetzt grün sind." "jarvis doctor"
Jarvis doctor

Schritt 11 "Kurzer Funktionstest ohne externe Dienste: eine Frage an das lokale Modell." "jarvis ask 'Antworte mit einem Satz auf Deutsch: Wer bist du?'"
if (Frage "Test ausführen?") { Jarvis ask 'Antworte mit einem Satz auf Deutsch: Wer bist du?' }

# ---------------------------------------------------------------- Zusammenfassung
Write-Host ""
Write-Host "FERTIG – Zusammenfassung" -ForegroundColor Green
Write-Host "  Konfiguration : $cfg"
Write-Host "  Zeitzone      : $Timezone (Digest um 07:00, Zeile 'schedule' in der config.toml)"
Write-Host "  Modell        : $modell"
Write-Host "  Statistik     : aus (analytics.enabled = false)"
Write-Host "  Autostart     : NICHT eingerichtet (bewusst)."
Write-Host ""
Write-Host "NOCH OFFEN (braucht deine Zugangsdaten, hier bewusst nicht automatisiert):" -ForegroundColor Yellow
Write-Host "  1. Google (Gmail, Kalender, Aufgaben):  jarvis connect gdrive"
Write-Host "     -> braucht OAuth-Client-ID und -Secret aus der Google Cloud Console."
Write-Host "  2. Sprachausgabe: CARTESIA_API_KEY oder OPENAI_API_KEY als Umgebungsvariable setzen,"
Write-Host "     sonst Digest ohne Ton testen:  jarvis digest --fresh --text-only"
Write-Host "  3. Automatischer Digest um 07:00 läuft nur, wenn OpenJarvis im Hintergrund läuft"
Write-Host "     (jarvis serve). Eine Autostart-Aufgabe braucht Admin-Rechte und wird nur auf"
Write-Host "     ausdrücklichen Wunsch eingerichtet:  deploy\windows\jarvis-service.ps1 install"
Write-Host "  4. Wetter/News-Quellen: siehe docs\OpenJarvis-Windows-Einrichtung.md"
Write-Host ""
Write-Host "Neue PowerShell öffnen, dann funktioniert 'jarvis' direkt als Befehl."
