"""Configuración leída del entorno (.env opcional). Sin claves en el código."""
from __future__ import annotations

import os
from pathlib import Path


def _load_dotenv(path: Path = Path(".env")) -> None:
    if not path.exists():
        return
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        os.environ.setdefault(key.strip(), value.strip())


_load_dotenv()


def data_dir() -> Path:
    return Path(os.environ.get("SHOWCASE_DATA_DIR", "./data")).resolve()


def hourly_rate_eur() -> float:
    return float(os.environ.get("SHOWCASE_HOURLY_RATE_EUR", "20"))
