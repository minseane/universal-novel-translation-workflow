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


def _validate_workspace_marker(candidate: Path, label: str) -> None:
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
        "Universal Novel Translation Workflow (UNTW v1.1.0)\n"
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
    root = resolve_untw_root()
    warn_if_long_windows_path(root)

    root_str = str(root)
    if not sys.path or sys.path[0] != root_str:
        sys.path.insert(0, root_str)

    args = list(sys.argv[1:] if argv is None else argv)
    if not args or args[0] in {"-h", "--help", "help"}:
        _print_help()
        return 0
    if args[0] in {"-V", "--version", "version"}:
        sys.stdout.write("untw 1.1.0\n")
        return 0

    group = args[0]
    rest = args[1:]

    if group == "lint":
        from tools import lint_harness  # noqa: PLC0415

        if "--root" not in rest and "-h" not in rest and "--help" not in rest:
            rest = ["--root", str(root)] + rest
        return int(lint_harness.main(rest))
    if group == "bridges":
        from tools import sync_agent_bridges  # noqa: PLC0415

        if "--root" not in rest and "-h" not in rest and "--help" not in rest:
            rest = ["--root", str(root)] + rest
        return int(sync_agent_bridges.main(rest))

    helper_map = {
        "batch": "core.workflow.helpers.batch",
        "integrity": "core.workflow.helpers.integrity",
        "patch": "core.workflow.helpers.guarded_patch",
        "export": "core.workflow.helpers.export",
        "radar": "core.workflow.helpers.radar",
    }
    mod_name = helper_map.get(group)
    if not mod_name:
        sys.stderr.write(f"ERROR: Unknown UNTW command group {group!r}. Run 'python untw.py --help'.\n")
        return 2

    if "--workspace" not in rest and "-h" not in rest and "--help" not in rest:
        rest = ["--workspace", str(root)] + rest

    import importlib  # noqa: PLC0415

    mod = importlib.import_module(mod_name)
    return int(mod.main(rest))


if __name__ == "__main__":
    raise SystemExit(main())
