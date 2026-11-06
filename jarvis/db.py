"""SQLite-Speicher: Audit-Log (Hash-Kette), Gedächtnis, Verlauf, Freigaben, Zustand."""
from __future__ import annotations

import hashlib
import json
import sqlite3
import threading
import time
from pathlib import Path

SCHEMA = """
CREATE TABLE IF NOT EXISTS audit(
  id INTEGER PRIMARY KEY AUTOINCREMENT, ts REAL, actor TEXT, action TEXT,
  detail TEXT, prev_hash TEXT, hash TEXT);
CREATE TABLE IF NOT EXISTS memory(
  id INTEGER PRIMARY KEY AUTOINCREMENT, ts REAL, text TEXT, tags TEXT);
CREATE TABLE IF NOT EXISTS messages(
  id INTEGER PRIMARY KEY AUTOINCREMENT, ts REAL, session TEXT, role TEXT, content TEXT);
CREATE TABLE IF NOT EXISTS approvals(
  id INTEGER PRIMARY KEY AUTOINCREMENT, ts REAL, tool TEXT, args TEXT, risk TEXT,
  status TEXT, result TEXT);
CREATE TABLE IF NOT EXISTS state(key TEXT PRIMARY KEY, value TEXT);
"""


def _sanitize(obj):
    """Entfernt offensichtliche Geheimnisse aus Log-Daten."""
    if isinstance(obj, dict):
        return {
            k: ("***" if any(w in k.lower() for w in ("key", "token", "passwor", "secret")) else _sanitize(v))
            for k, v in obj.items()
        }
    if isinstance(obj, list):
        return [_sanitize(v) for v in obj]
    if isinstance(obj, str) and len(obj) > 2000:
        return obj[:2000] + "…[gekürzt]"
    return obj


class Database:
    def __init__(self, path: Path):
        self.path = Path(path)
        self._lock = threading.RLock()
        self.conn = sqlite3.connect(str(self.path), check_same_thread=False)
        self.conn.row_factory = sqlite3.Row
        with self._lock:
            self.conn.executescript(SCHEMA)
            self.conn.commit()

    # ---- allgemein
    def _exec(self, sql, params=()):
        with self._lock:
            cur = self.conn.execute(sql, params)
            self.conn.commit()
            return cur

    def _all(self, sql, params=()):
        with self._lock:
            return [dict(r) for r in self.conn.execute(sql, params).fetchall()]

    # ---- Audit (manipulationssichere Hash-Kette)
    def audit(self, actor: str, action: str, detail: dict | None = None) -> int:
        detail_s = json.dumps(_sanitize(detail or {}), ensure_ascii=False, sort_keys=True)
        with self._lock:
            row = self.conn.execute("SELECT hash FROM audit ORDER BY id DESC LIMIT 1").fetchone()
            prev = row["hash"] if row else "GENESIS"
            ts = time.time()
            h = hashlib.sha256(f"{prev}|{ts}|{actor}|{action}|{detail_s}".encode()).hexdigest()
            cur = self.conn.execute(
                "INSERT INTO audit(ts,actor,action,detail,prev_hash,hash) VALUES(?,?,?,?,?,?)",
                (ts, actor, action, detail_s, prev, h),
            )
            self.conn.commit()
            return cur.lastrowid

    def audit_verify(self) -> tuple[bool, int | None]:
        prev = "GENESIS"
        for r in self._all("SELECT * FROM audit ORDER BY id"):
            h = hashlib.sha256(
                f"{prev}|{r['ts']}|{r['actor']}|{r['action']}|{r['detail']}".encode()
            ).hexdigest()
            if r["prev_hash"] != prev or r["hash"] != h:
                return False, r["id"]
            prev = r["hash"]
        return True, None

    def audit_list(self, limit=100):
        return self._all("SELECT id,ts,actor,action,detail FROM audit ORDER BY id DESC LIMIT ?", (limit,))

    # ---- Gedächtnis
    def remember(self, text: str, tags: str = "") -> int:
        return self._exec("INSERT INTO memory(ts,text,tags) VALUES(?,?,?)", (time.time(), text, tags)).lastrowid

    def recall(self, query: str, limit=5):
        words = [w for w in query.lower().split() if len(w) > 2]
        rows = self._all("SELECT * FROM memory ORDER BY id DESC")
        scored = []
        for r in rows:
            hay = (r["text"] + " " + r["tags"]).lower()
            score = sum(hay.count(w) for w in words)
            if score:
                scored.append((score, r))
        scored.sort(key=lambda x: (-x[0], -x[1]["id"]))
        return [r for _, r in scored[:limit]]

    def memory_list(self, limit=100):
        return self._all("SELECT * FROM memory ORDER BY id DESC LIMIT ?", (limit,))

    # ---- Verlauf
    def add_message(self, session: str, role: str, content: str):
        self._exec("INSERT INTO messages(ts,session,role,content) VALUES(?,?,?,?)",
                   (time.time(), session, role, content))

    def messages(self, session: str, limit=50):
        rows = self._all("SELECT * FROM messages WHERE session=? ORDER BY id DESC LIMIT ?", (session, limit))
        return list(reversed(rows))

    # ---- Freigaben
    def approval_create(self, tool, args, risk) -> int:
        return self._exec(
            "INSERT INTO approvals(ts,tool,args,risk,status) VALUES(?,?,?,?, 'pending')",
            (time.time(), tool, json.dumps(args, ensure_ascii=False), risk),
        ).lastrowid

    def approval_get(self, aid: int):
        rows = self._all("SELECT * FROM approvals WHERE id=?", (aid,))
        return rows[0] if rows else None

    def approval_set(self, aid: int, status: str, result=None):
        self._exec("UPDATE approvals SET status=?, result=? WHERE id=?",
                   (status, json.dumps(result, ensure_ascii=False, default=str) if result is not None else None, aid))

    def approvals(self, status: str | None = None):
        if status:
            return self._all("SELECT * FROM approvals WHERE status=? ORDER BY id DESC", (status,))
        return self._all("SELECT * FROM approvals ORDER BY id DESC LIMIT 100")

    # ---- Zustand
    def set_state(self, key, value):
        self._exec("INSERT OR REPLACE INTO state(key,value) VALUES(?,?)", (key, json.dumps(value)))

    def get_state(self, key, default=None):
        rows = self._all("SELECT value FROM state WHERE key=?", (key,))
        return json.loads(rows[0]["value"]) if rows else default

    def backup(self, target: Path) -> Path:
        target = Path(target)
        with self._lock:
            dst = sqlite3.connect(str(target))
            self.conn.backup(dst)
            dst.close()
        return target
