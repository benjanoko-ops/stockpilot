"""FastAPI-Server: REST + WebSocket + Dashboard. Nur lokal (127.0.0.1), Token-geschützt."""
from __future__ import annotations

import asyncio
import json
import secrets
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import Depends, FastAPI, Header, HTTPException, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse
from pydantic import BaseModel

from . import __version__
from .agent import Agent
from .config import Settings
from .db import Database
from .providers import make_provider
from .tools.builtin import register_builtin
from .tools.business import register_business
from .tools.documents import register_documents
from .tools.registry import Executor

DASHBOARD = Path(__file__).resolve().parent.parent / "dashboard"


class ChatIn(BaseModel):
    text: str
    session: str = "default"


class EstopIn(BaseModel):
    on: bool


def load_token(settings: Settings) -> str:
    f = settings.data_dir / "token"
    if not f.exists():
        f.write_text(secrets.token_urlsafe(24))
        try:
            f.chmod(0o600)
        except OSError:
            pass
    return f.read_text().strip()


def create_app(settings: Settings | None = None, provider=None) -> FastAPI:
    settings = settings or Settings.from_env()
    settings.ensure_dirs()
    db = Database(settings.data_dir / "jarvis.db")
    token = load_token(settings)
    clients: set[WebSocket] = set()
    loop_holder: dict = {}

    def broadcast(event: dict):
        loop = loop_holder.get("loop")
        if not loop:
            return
        for ws in list(clients):
            asyncio.run_coroutine_threadsafe(_safe_send(ws, event), loop)

    async def _safe_send(ws, event):
        try:
            await ws.send_json(event)
        except Exception:  # noqa: BLE001
            clients.discard(ws)

    ex = Executor(db, approve_writes=settings.approve_writes, on_event=broadcast)
    register_builtin(ex, settings, db)
    register_documents(ex, settings)
    register_business(ex, settings, db)
    agent = Agent(db, ex, provider or make_provider(settings))
    db.audit("system", "start", {"version": __version__, "provider": agent.provider.name})

    @asynccontextmanager
    async def lifespan(_app):
        loop_holder["loop"] = asyncio.get_running_loop()
        yield

    app = FastAPI(title="JARVIS", version=__version__, lifespan=lifespan)
    app.state.token, app.state.db, app.state.executor = token, db, ex

    def auth(authorization: str = Header(default="")):
        if not secrets.compare_digest(authorization.removeprefix("Bearer ").strip(), token):
            raise HTTPException(401, "Ungültiges Token")

    @app.get("/")
    def index():
        return FileResponse(DASHBOARD / "index.html")

    @app.get("/api/status", dependencies=[Depends(auth)])
    def status():
        ok, bad = db.audit_verify()
        return {"version": __version__, "provider": agent.provider.name, "estop": ex.estop,
                "tools": sorted(ex.tools), "pending": len(db.approvals("pending")),
                "audit_ok": ok, "audit_broken_at": bad,
                "agents": [{"name": "Allgemein", "state": "bereit"},
                           {"name": "Dateien", "state": "bereit"},
                           {"name": "Gedächtnis", "state": "bereit"}]}

    @app.post("/api/chat", dependencies=[Depends(auth)])
    async def chat(body: ChatIn):
        res = await asyncio.to_thread(agent.handle, body.text, body.session)
        broadcast({"type": "chat", "user": body.text, **res})
        return res

    @app.get("/api/history", dependencies=[Depends(auth)])
    def history(session: str = "default"):
        return db.messages(session)

    @app.get("/api/approvals", dependencies=[Depends(auth)])
    def approvals(status: str | None = None):
        return db.approvals(status)

    @app.post("/api/approvals/{aid}/{decision}", dependencies=[Depends(auth)])
    async def decide(aid: int, decision: str):
        if decision not in ("approve", "deny"):
            raise HTTPException(400, "approve|deny")
        return await asyncio.to_thread(ex.decide, aid, decision == "approve")

    @app.post("/api/estop", dependencies=[Depends(auth)])
    def estop(body: EstopIn):
        ex.set_estop(body.on)
        return {"estop": ex.estop}

    @app.get("/api/audit", dependencies=[Depends(auth)])
    def audit(limit: int = 100):
        return db.audit_list(limit)

    @app.get("/api/memory", dependencies=[Depends(auth)])
    def memory():
        return db.memory_list()

    @app.post("/api/backup", dependencies=[Depends(auth)])
    def backup():
        import time
        p = db.backup(settings.data_dir / f"backup-{int(time.time())}.db")
        db.audit("user", "backup", {"file": p.name})
        return {"file": str(p)}

    @app.websocket("/ws")
    async def ws_endpoint(ws: WebSocket, token_q: str = ""):
        if not secrets.compare_digest(ws.query_params.get("token", ""), token):
            await ws.close(code=4401)
            return
        await ws.accept()
        clients.add(ws)
        await ws.send_json({"type": "hello", "estop": ex.estop})
        try:
            while True:
                msg = json.loads(await ws.receive_text())
                if msg.get("type") == "chat":
                    res = await asyncio.to_thread(agent.handle, msg.get("text", ""), msg.get("session", "default"))
                    broadcast({"type": "chat", "user": msg.get("text", ""), **res})
                elif msg.get("type") == "estop":
                    ex.set_estop(bool(msg.get("on")))
        except WebSocketDisconnect:
            pass
        finally:
            clients.discard(ws)

    return app


def main():
    import uvicorn
    s = Settings.from_env()
    app = create_app(s)
    print(f"\nJARVIS läuft: http://{s.host}:{s.port}/#token={app.state.token}\n")
    uvicorn.run(app, host=s.host, port=s.port, log_level="warning")


if __name__ == "__main__":
    main()
