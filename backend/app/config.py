"""Настройки MAGI System. Всё, что зависит от окружения, читается отсюда."""

import os
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
DATA_DIR = Path(os.environ.get("MAGI_DATA_DIR", ROOT / "data"))
FRONTEND_DIR = ROOT / "frontend"

APP_NAME = "MAGI System"
VERSION = "0.2.0"
TEAM_NAME = os.environ.get("MAGI_TEAM_NAME", "Lazarus Group")

MAX_BODY_BYTES = 200_000
MAX_TEXT_CHARS = 20_000


def commit_sha() -> str:
    """Короткий хеш коммита, если платформа его передаёт (Render, Railway)."""
    for key in ("RENDER_GIT_COMMIT", "RAILWAY_GIT_COMMIT_SHA", "GIT_COMMIT"):
        value = os.environ.get(key, "").strip()
        if value:
            return value[:7]
    return ""
