"""Agenten-Schleife: Modell -> Werkzeugaufrufe -> Ergebnis, mit Freigabe-Stopp."""
from __future__ import annotations

import json

from .db import Database
from .tools.registry import Executor

MAX_STEPS = 6


class Agent:
    def __init__(self, db: Database, executor: Executor, provider):
        self.db, self.ex, self.provider = db, executor, provider

    def handle(self, text: str, session: str = "default") -> dict:
        if self.ex.estop:
            return {"reply": "NOT-AUS ist aktiv. Ich führe nichts aus, bis er aufgehoben wird.", "pending": [], "steps": []}
        self.db.add_message(session, "user", text)
        self.db.audit("user", "chat", {"text": text})
        history = [{"role": m["role"], "content": m["content"]}
                   for m in self.db.messages(session, 12) if m["role"] in ("user", "assistant")]
        messages = history
        pending, steps, reply = [], [], ""
        for _ in range(MAX_STEPS):
            out = self.provider.chat(messages, self.ex.schemas())
            if not out["tool_calls"]:
                reply = out["content"]
                break
            messages.append({"role": "assistant", "content": out["content"], "tool_calls": out["tool_calls"]})
            for c in out["tool_calls"]:
                res = self.ex.run(c["name"], c["arguments"])
                steps.append({"tool": c["name"], "args": c["arguments"], "status": res["status"]})
                if res["status"] == "approval_required":
                    pending.append(res["approval_id"])
                messages.append({"role": "tool", "tool_call_id": c["id"],
                                 "content": json.dumps(res, ensure_ascii=False, default=str)})
        else:
            reply = "Abgebrochen: zu viele Werkzeugschritte."
        self.db.add_message(session, "assistant", reply)
        return {"reply": reply, "pending": pending, "steps": steps}
