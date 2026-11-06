from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path


@dataclass
class Settings:
    data_dir: Path
    allowed_roots: list[Path]
    provider: str = "offline"  # offline | openai | ollama
    openai_key: str = ""
    openai_model: str = "gpt-4.1-mini"
    openai_base: str = "https://api.openai.com/v1"
    ollama_url: str = "http://127.0.0.1:11434"
    ollama_model: str = "llama3.1"
    # Schreibende Aktionen immer bestätigen lassen (empfohlen)
    approve_writes: bool = True
    host: str = "127.0.0.1"
    port: int = 8765
    extra: dict = field(default_factory=dict)

    @classmethod
    def from_env(cls) -> "Settings":
        home = Path.home()
        data_dir = Path(os.environ.get("JARVIS_DATA_DIR", home / ".jarvis"))
        roots_env = os.environ.get("JARVIS_ALLOWED_ROOTS")
        roots = (
            [Path(p) for p in roots_env.split(os.pathsep) if p]
            if roots_env
            else [home / "JarvisWorkspace"]
        )
        s = cls(
            data_dir=data_dir,
            allowed_roots=roots,
            provider=os.environ.get("JARVIS_PROVIDER", "offline").lower(),
            openai_key=os.environ.get("OPENAI_API_KEY", ""),
            openai_model=os.environ.get("JARVIS_OPENAI_MODEL", "gpt-4.1-mini"),
            ollama_url=os.environ.get("OLLAMA_URL", "http://127.0.0.1:11434"),
            ollama_model=os.environ.get("JARVIS_OLLAMA_MODEL", "llama3.1"),
            approve_writes=os.environ.get("JARVIS_APPROVE_WRITES", "1") != "0",
            port=int(os.environ.get("JARVIS_PORT", "8765")),
        )
        s.ensure_dirs()
        return s

    def ensure_dirs(self) -> None:
        self.data_dir.mkdir(parents=True, exist_ok=True)
        for r in self.allowed_roots:
            r.mkdir(parents=True, exist_ok=True)
        self.allowed_roots = [r.resolve() for r in self.allowed_roots]
