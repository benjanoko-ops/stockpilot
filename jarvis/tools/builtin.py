"""Eingebaute Werkzeuge: Dateien (sandboxed), Gedächtnis, Zeit, Systeminfo."""
from __future__ import annotations

import datetime as dt
import os
import platform
import shutil

from ..config import Settings
from ..db import Database
from ..security import Risk, resolve_in_roots, wrap_untrusted
from .registry import Executor, Tool

MAX_READ = 200_000


def register_builtin(ex: Executor, settings: Settings, db: Database) -> None:
    roots = settings.allowed_roots

    def list_dir(path: str = ".") -> dict:
        p = resolve_in_roots(path, roots)
        if not p.is_dir():
            raise FileNotFoundError(f"Kein Ordner: {path}")
        items = [{"name": c.name, "dir": c.is_dir(), "size": c.stat().st_size if c.is_file() else None}
                 for c in sorted(p.iterdir())]
        return {"path": str(p), "items": items[:500]}

    def read_text(path: str) -> dict:
        p = resolve_in_roots(path, roots)
        if not p.is_file():
            raise FileNotFoundError(f"Keine Datei: {path}")
        data = p.read_bytes()[:MAX_READ].decode("utf-8", errors="replace")
        return wrap_untrusted(f"file:{p}", data)

    def write_text(path: str, content: str, overwrite: bool = False) -> dict:
        p = resolve_in_roots(path, roots)
        if p.exists() and not overwrite:
            raise FileExistsError(f"Datei existiert bereits (overwrite=true nötig): {p.name}")
        p.parent.mkdir(parents=True, exist_ok=True)
        if p.exists():  # Originalstand sichern
            shutil.copy2(p, p.with_suffix(p.suffix + ".bak"))
        p.write_text(content, encoding="utf-8")
        return {"path": str(p), "bytes": len(content.encode())}

    def remember(text: str, tags: str = "") -> dict:
        return {"id": db.remember(text, tags)}

    def recall(query: str) -> dict:
        return {"treffer": [{"id": r["id"], "text": r["text"]} for r in db.recall(query)]}

    def now() -> dict:
        n = dt.datetime.now()
        tage = ["Montag", "Dienstag", "Mittwoch", "Donnerstag", "Freitag", "Samstag", "Sonntag"]
        return {"iso": n.isoformat(timespec="seconds"), "wochentag": tage[n.weekday()],
                "text": n.strftime("%d.%m.%Y %H:%M")}

    def sysinfo() -> dict:
        total, used, free = shutil.disk_usage(settings.data_dir)
        return {"os": platform.platform(), "python": platform.python_version(),
                "cpus": os.cpu_count(), "disk_free_gb": round(free / 1e9, 1)}

    S = lambda props, req: {"type": "object", "properties": props, "required": req}  # noqa: E731
    str_ = {"type": "string"}
    for t in [
        Tool("files_list_dir", "Listet den Inhalt eines freigegebenen Ordners.", S({"path": str_}, []), Risk.READ, list_dir),
        Tool("files_read_text", "Liest eine Textdatei in einem freigegebenen Ordner.", S({"path": str_}, ["path"]), Risk.READ, read_text),
        Tool("files_write_text", "Schreibt eine Textdatei (nur nach Freigabe).",
             S({"path": str_, "content": str_, "overwrite": {"type": "boolean"}}, ["path", "content"]), Risk.WRITE, write_text),
        Tool("memory_remember", "Speichert eine Information im Langzeitgedächtnis.", S({"text": str_, "tags": str_}, ["text"]), Risk.READ, remember),
        Tool("memory_recall", "Sucht im Langzeitgedächtnis.", S({"query": str_}, ["query"]), Risk.READ, recall),
        Tool("time_now", "Aktuelles Datum und Uhrzeit.", S({}, []), Risk.READ, now),
        Tool("system_info", "Basisdaten zum Rechner.", S({}, []), Risk.READ, sysinfo),
    ]:
        ex.register(t)
