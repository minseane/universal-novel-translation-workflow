#!/usr/bin/env python3
"""Thin zero-dependency root CLI launcher for Universal Novel Translation Workflow (UNTW).

Pins repository root on sys.path[0], validates UNTW_ROOT fail-closed when set,
emits a soft warning on Windows if the workspace path exceeds 120 characters,
forces GIT_TERMINAL_PROMPT=0 on child git calls, and dispatches helper modules.
"""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path

DEFAULT_ROOT = Path(__file__).resolve().parent
WIN_SOFT_PATH_WARN_LEN = 120
SITE_PACKAGES_PARTS = frozenset({"site-packages", "dist-packages"})


def _is_site_packages_path(candidate: Path) -> bool:
    return any(part.lower() in SITE_PACKAGES_PARTS for part in candidate.parts)


def _extract_cli_path_arg(rest: list[str], flag: str) -> str | None:
    prefix = f"{flag}="
    for idx, tok in enumerate(rest):
        if tok == "--":
            break
        if tok == flag:
            return rest[idx + 1] if idx + 1 < len(rest) else ""
        if tok.startswith(prefix):
            return tok[len(prefix) :]
    return None


def _has_cli_flag(rest: list[str], flag: str) -> bool:
    prefix = f"{flag}="
    for tok in rest:
        if tok == "--":
            break
        if tok == flag or tok.startswith(prefix):
            return True
    return False


def _validate_workspace_marker(candidate: Path, label: str) -> None:
    if _is_site_packages_path(candidate):
        sys.stderr.write(
            f"ERROR: {label} resolves to Python site-packages, not a full UNTW workspace. "
            "Pass --workspace <path> or set UNTW_ROOT=<path> pointing to a git clone or extracted source ZIP.\n"
        )
        raise SystemExit(2)
    marker = candidate / "core" / "WORKSPACE.json"
    if not (candidate.is_dir() and marker.is_file()):
        sys.stderr.write(f"ERROR: {label} is not a valid UNTW workspace (missing core/WORKSPACE.json).\n")
        raise SystemExit(2)
    try:
        obj = json.loads(marker.read_text(encoding="utf-8"))
    except Exception as exc:
        sys.stderr.write(f"ERROR: {label} has corrupt core/WORKSPACE.json: {exc}\n")
        raise SystemExit(2)
    if (
        not isinstance(obj, dict)
        or type(obj.get("schema_version")) is not int
        or obj.get("schema_version") != 1
        or not isinstance(obj.get("workspace_id"), str)
        or not obj["workspace_id"].strip()
    ):
        sys.stderr.write(f"ERROR: {label} has invalid core/WORKSPACE.json schema.\n")
        raise SystemExit(2)


def resolve_untw_root() -> Path:
    env_val = os.environ.get("UNTW_ROOT")
    if env_val is not None and env_val != "":
        candidate = Path(env_val).resolve()
        _validate_workspace_marker(candidate, f"UNTW_ROOT={env_val!r}")
        return candidate
    if _is_site_packages_path(DEFAULT_ROOT):
        sys.stderr.write(
            f"ERROR: UNTW installation root {DEFAULT_ROOT} is inside Python site-packages, not a full UNTW workspace. "
            "Pass --workspace <path> or set UNTW_ROOT=<path> pointing to a git clone or extracted source ZIP.\n"
        )
        raise SystemExit(2)
    _validate_workspace_marker(DEFAULT_ROOT, f"UNTW installation root {DEFAULT_ROOT}")
    return DEFAULT_ROOT


def warn_if_long_windows_path(root: Path) -> None:
    if os.name == "nt":
        raw = str(root)
        if len(raw) > WIN_SOFT_PATH_WARN_LEN:
            sys.stderr.write(
                f"WARNING: Workspace path length ({len(raw)} chars) exceeds {WIN_SOFT_PATH_WARN_LEN} chars on Windows; "
                "consider moving the repository closer to drive root to avoid MAX_PATH issues.\n"
            )


def _print_help() -> None:
    sys.stdout.write(
        "Universal Novel Translation Workflow (UNTW v1.2.0)\n"
        "Zero-dependency Python 3.11-3.15 stdlib CLI launcher.\n\n"
        "Usage:\n"
        "  python -B untw.py <group> [args...]\n\n"
        "Groups:\n"
        "  batch      Novel onboarding, probing, converting, cleaning, W3 planning & batch lifecycle\n"
        "  integrity  Checksums, Data-Egress Gate, W2/W3/RAW0/A51 verification & Tier-3 patching\n"
        "  patch      Guarded Reader patching, Tier-2 7-file delta commits, /save-edits & compaction\n"
        "  export     W5 multi-format & EPUB 3 export, freeze-exports & spoiler-free /wiki export\n"
        "  radar      Deterministic Layer-1 multilang radar & Layer-3 family sweep\n"
        "  lint       Run harness integrity & leak sensor (tools/lint_harness.py)\n"
        "  bridges    Check or regenerate 5-ADE subagent bridges (tools/sync_agent_bridges.py)\n"
        "  --version  Print UNTW version\n"
    )


def main(argv: list[str] | None = None) -> int:
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            try:
                stream.reconfigure(encoding="utf-8", errors="replace")
            except Exception:
                pass

    os.environ["GIT_TERMINAL_PROMPT"] = "0"
    env_val = os.environ.get("UNTW_ROOT")
    env_root: Path | None = None
    if env_val is not None and env_val != "":
        env_root = Path(env_val).resolve()
        _validate_workspace_marker(env_root, f"UNTW_ROOT={env_val!r}")

    args = list(sys.argv[1:] if argv is None else argv)
    if not args or args[0] in {"-h", "--help", "help"}:
        _print_help()
        return 0
    if args[0] in {"-V", "--version", "version"}:
        from core import __version__ as _untw_version

        sys.stdout.write(f"untw {_untw_version}\n")
        return 0

    group = args[0]
    rest = args[1:]
    is_sub_help = "-h" in rest or "--help" in rest

    helper_map = {
        "batch": "core.workflow.helpers.batch",
        "integrity": "core.workflow.helpers.integrity",
        "patch": "core.workflow.helpers.guarded_patch",
        "export": "core.workflow.helpers.export",
        "radar": "core.workflow.helpers.radar",
    }
    if group not in {"lint", "bridges"} and group not in helper_map:
        sys.stderr.write(f"ERROR: Unknown UNTW command group {group!r}. Run 'python untw.py --help'.\n")
        return 2

    root: Path | None
    if env_root is not None:
        root = env_root
    elif is_sub_help:
        root = None
    elif group in {"lint", "bridges"}:
        explicit_root = _extract_cli_path_arg(rest, "--root")
        if explicit_root is not None:
            if not explicit_root.strip():
                sys.stderr.write("ERROR: --root requires a non-empty workspace path.\n")
                return 2
            cand = Path(explicit_root).resolve()
            if _is_site_packages_path(cand):
                sys.stderr.write(
                    f"ERROR: --root={explicit_root!r} resolves to Python site-packages, not a full UNTW workspace.\n"
                )
                return 2
            root = cand
        else:
            root = resolve_untw_root()
    else:
        explicit_ws = _extract_cli_path_arg(rest, "--workspace")
        if explicit_ws is not None:
            if not explicit_ws.strip():
                sys.stderr.write("ERROR: --workspace requires a non-empty workspace path.\n")
                return 2
            cand = Path(explicit_ws).resolve()
            if _is_site_packages_path(cand):
                sys.stderr.write(
                    f"ERROR: --workspace={explicit_ws!r} resolves to Python site-packages, not a full UNTW workspace.\n"
                )
                return 2
            root = cand if cand.is_dir() else None
        else:
            root = resolve_untw_root()

    if root is not None:
        warn_if_long_windows_path(root)

    default_str = str(DEFAULT_ROOT)
    if not sys.path or sys.path[0] != default_str:
        sys.path.insert(0, default_str)
    if root is not None and (root / "core" / "workflow").is_dir():
        root_str = str(root)
        if sys.path[0] != root_str:
            sys.path.insert(0, root_str)

    if group == "lint":
        from tools import lint_harness  # noqa: PLC0415

        if root is not None and not _has_cli_flag(rest, "--root") and not is_sub_help:
            rest = ["--root", str(root)] + rest
        return int(lint_harness.main(rest))
    if group == "bridges":
        from tools import sync_agent_bridges  # noqa: PLC0415

        if root is not None and not _has_cli_flag(rest, "--root") and not is_sub_help:
            rest = ["--root", str(root)] + rest
        return int(sync_agent_bridges.main(rest))

    mod_name = helper_map[group]
    if root is not None and not _has_cli_flag(rest, "--workspace") and not is_sub_help:
        rest = ["--workspace", str(root)] + rest

    import importlib  # noqa: PLC0415

    mod = importlib.import_module(mod_name)
    return int(mod.main(rest))


if __name__ == "__main__":
    raise SystemExit(main())
