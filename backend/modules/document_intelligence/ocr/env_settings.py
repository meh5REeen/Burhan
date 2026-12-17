"""Reads a setting from the environment, then from the repo-root .env (no python-dotenv dependency)."""

import os
from pathlib import Path
from typing import Optional

_REPO_ENV_FILE = Path(__file__).resolve().parents[4] / ".env"


def _read_env_file(name: str) -> Optional[str]:
    try:
        for line in _REPO_ENV_FILE.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if line and not line.startswith("#") and "=" in line:
                key, _, value = line.partition("=")
                if key.strip() == name:
                    return value.strip().strip('"').strip("'") or None
    except FileNotFoundError:
        pass
    return None


def _setting(name: str) -> Optional[str]:
    return os.environ.get(name) or _read_env_file(name)
