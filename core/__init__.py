"""Universal Novel Translation Workflow (UNTW) Core Package."""

from __future__ import annotations

from importlib import metadata as _metadata
from pathlib import Path as _Path
import tomllib as _tomllib

_FALLBACK_VERSION = "1.5.13"


def _resolve_version() -> str:
    pyproject = _Path(__file__).resolve().parent.parent / "pyproject.toml"
    if pyproject.is_file():
        try:
            data = _tomllib.loads(pyproject.read_text(encoding="utf-8"))
            ver = data.get("project", {}).get("version")
            if isinstance(ver, str) and ver.strip():
                return ver.strip()
        except Exception:
            pass
    try:
        return _metadata.version("universal-novel-translation-workflow")
    except Exception:
        return _FALLBACK_VERSION


__version__ = _resolve_version()
