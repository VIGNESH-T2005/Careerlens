"""Backend settings, read from environment variables (all optional).

CAREERLENS_CORS_ORIGINS   comma-separated browser origins allowed to call the API
                          (default: the Vite dev server on localhost:5173)
CAREERLENS_ADMIN_TOKEN    secret for POST /api/admin/refresh; if empty, that endpoint is disabled
CAREERLENS_DB_PATH        location of the live-jobs SQLite file (default: data/careerlens.db)
CAREERLENS_PRELOAD_MODEL  "0" to skip loading the AI model at startup (default: load it)
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

from src import config

DEFAULT_ORIGINS = ("http://localhost:5173", "http://127.0.0.1:5173")


@dataclass(frozen=True)
class Settings:
    cors_origins: tuple[str, ...] = DEFAULT_ORIGINS
    admin_token: str = ""
    db_path: Path = config.DB_PATH
    preload_model: bool = True

    @classmethod
    def from_env(cls, env=None) -> "Settings":
        env = os.environ if env is None else env
        origins = tuple(o.strip().rstrip("/") for o in env.get("CAREERLENS_CORS_ORIGINS", "").split(",") if o.strip())
        return cls(
            cors_origins=origins or DEFAULT_ORIGINS,
            admin_token=env.get("CAREERLENS_ADMIN_TOKEN", "").strip(),
            db_path=Path(env.get("CAREERLENS_DB_PATH") or config.DB_PATH),
            preload_model=env.get("CAREERLENS_PRELOAD_MODEL", "1").strip().lower() not in {"0", "false", "no"},
        )
