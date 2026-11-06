"""Tool-Registry und Executor mit Not-Aus, Freigabe-Pflicht und Audit-Log."""
from __future__ import annotations

import json
from dataclasses import dataclass
from typing import Any, Callable

from ..db import Database
from ..security import Risk, SecurityError

ALWAYS_APPROVE = {Risk.EXTERNAL, Risk.FINANCIAL}


@dataclass
class Tool:
    name: str
    description: str
    parameters: dict
    risk: Risk
    func: Callable[..., Any]

    def schema(self) -> dict:
        return {"type": "function", "function": {
            "name": self.name, "description": self.description, "parameters": self.parameters}}


class Executor:
    def __init__(self, db: Database, approve_writes: bool = True, on_event: Callable[[dict], None] | None = None):
        self.db = db
        self.tools: dict[str, Tool] = {}
        self.approve_writes = approve_writes
        self.on_event = on_event or (lambda e: None)
        self.estop = bool(db.get_state("estop", False))

    def register(self, tool: Tool):
        self.tools[tool.name] = tool

    def schemas(self) -> list[dict]:
        return [t.schema() for t in self.tools.values()]

    # ---- Not-Aus
    def set_estop(self, on: bool, actor="user"):
        self.estop = on
        self.db.set_state("estop", on)
        self.db.audit(actor, "estop", {"on": on})
        self.on_event({"type": "estop", "on": on})

    def _needs_approval(self, tool: Tool) -> bool:
        if tool.risk in ALWAYS_APPROVE:
            return True
        return tool.risk == Risk.WRITE and self.approve_writes

    # ---- Ausführung
    def run(self, name: str, args: dict | None, actor="agent", _approved=False) -> dict:
        args = args or {}
        tool = self.tools.get(name)
        if not tool:
            return {"status": "error", "error": f"Unbekanntes Werkzeug: {name}"}
        if self.estop:
            self.db.audit(actor, "blocked_estop", {"tool": name})
            return {"status": "blocked", "error": "NOT-AUS aktiv – keine Aktionen möglich."}
        if not _approved and self._needs_approval(tool):
            aid = self.db.approval_create(name, args, tool.risk.value)
            self.db.audit(actor, "approval_requested", {"id": aid, "tool": name, "args": args})
            self.on_event({"type": "approval", "id": aid, "tool": name, "args": args, "risk": tool.risk.value})
            return {"status": "approval_required", "approval_id": aid, "tool": name,
                    "risk": tool.risk.value, "args": args}
        try:
            result = tool.func(**args)
            self.db.audit(actor, "tool_ok", {"tool": name, "args": args, "approved": _approved})
            return {"status": "ok", "result": result}
        except SecurityError as e:
            self.db.audit(actor, "tool_denied", {"tool": name, "args": args, "error": str(e)})
            return {"status": "denied", "error": str(e)}
        except TypeError as e:
            return {"status": "error", "error": f"Ungültige Parameter: {e}"}
        except Exception as e:  # noqa: BLE001
            self.db.audit(actor, "tool_error", {"tool": name, "error": repr(e)})
            return {"status": "error", "error": str(e)}

    def decide(self, approval_id: int, approve: bool, actor="user") -> dict:
        a = self.db.approval_get(approval_id)
        if not a or a["status"] != "pending":
            return {"status": "error", "error": "Freigabe nicht gefunden oder bereits entschieden."}
        if not approve:
            self.db.approval_set(approval_id, "denied")
            self.db.audit(actor, "approval_denied", {"id": approval_id, "tool": a["tool"]})
            self.on_event({"type": "approval_done", "id": approval_id, "status": "denied"})
            return {"status": "denied"}
        self.db.audit(actor, "approval_granted", {"id": approval_id, "tool": a["tool"]})
        res = self.run(a["tool"], json.loads(a["args"]), actor=actor, _approved=True)
        self.db.approval_set(approval_id, "done" if res["status"] == "ok" else "failed", res)
        self.on_event({"type": "approval_done", "id": approval_id, "status": res["status"]})
        return res
