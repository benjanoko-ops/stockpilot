"""JARVIS Systemanalyse – NUR LESEND. Auf dem Windows-PC ausführen:  py scripts\\analyze_system.py
Ändert nichts (keine Registry, kein Autostart, keine Installation). Schreibt jarvis_system_report.json."""
from __future__ import annotations

import json
import os
import platform
import shutil
import subprocess
import sys
from pathlib import Path

TOOLS = ["python", "py", "git", "node", "npm", "ollama", "ffmpeg", "tesseract"]
# Typische Installationsorte (nur Existenzprüfung, nichts wird geöffnet)
APP_HINTS = {
    "Autodesk Inventor 2022": [r"C:\Program Files\Autodesk\Inventor 2022"],
    "Lexware": [r"C:\Program Files (x86)\Lexware", r"C:\Program Files\Lexware"],
    "Thunderbird": [r"C:\Program Files\Mozilla Thunderbird", r"C:\Program Files (x86)\Mozilla Thunderbird"],
    "Google Chrome": [r"C:\Program Files\Google\Chrome\Application", r"C:\Program Files (x86)\Google\Chrome\Application"],
    "Spotify": [os.path.expandvars(r"%APPDATA%\Spotify")],
    "Google Earth Pro": [r"C:\Program Files\Google\Google Earth Pro"],
}


def ram_gb() -> float | None:
    try:
        if os.name == "nt":
            import ctypes

            class MS(ctypes.Structure):
                _fields_ = [("l", ctypes.c_ulong), ("m", ctypes.c_ulong), ("total", ctypes.c_ulonglong)] + \
                           [(n, ctypes.c_ulonglong) for n in ("ap", "tv", "av", "x")]
            ms = MS(); ms.l = ctypes.sizeof(MS)
            ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(ms))
            return round(ms.total / 1e9, 1)
        return round(os.sysconf("SC_PAGE_SIZE") * os.sysconf("SC_PHYS_PAGES") / 1e9, 1)
    except Exception:  # noqa: BLE001
        return None


def tool_version(name: str) -> str | None:
    exe = shutil.which(name)
    if not exe:
        return None
    try:
        out = subprocess.run([exe, "--version"], capture_output=True, text=True, timeout=10)
        return (out.stdout or out.stderr).strip().splitlines()[0][:80] if (out.stdout or out.stderr) else exe
    except Exception:  # noqa: BLE001
        return exe


def main() -> None:
    drives = {}
    roots = [f"{c}:\\" for c in "CDEFG" if Path(f"{c}:\\").exists()] if os.name == "nt" else ["/"]
    for r in roots:
        t, u, f = shutil.disk_usage(r)
        drives[r] = {"total_gb": round(t / 1e9), "free_gb": round(f / 1e9)}
    report = {
        "os": platform.platform(), "machine": platform.machine(), "python": sys.version.split()[0],
        "cpus": os.cpu_count(), "ram_gb": ram_gb(), "drives": drives,
        "tools": {t: tool_version(t) for t in TOOLS},
        "apps": {n: any(Path(p).exists() for p in paths) for n, paths in APP_HINTS.items()},
        "env_keys_present": {k: bool(os.environ.get(k)) for k in ("OPENAI_API_KEY", "GOOGLE_MAPS_API_KEY")},  # nur ja/nein
    }
    out = Path("jarvis_system_report.json")
    out.write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
    print(json.dumps(report, indent=2, ensure_ascii=False))
    print(f"\nGespeichert: {out.resolve()}")


if __name__ == "__main__":
    main()
