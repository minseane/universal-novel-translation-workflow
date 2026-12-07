#!/usr/bin/env python3
"""Synchronize canonical subagent briefs into 5 ADE wrapper formats (zero symlinks).

Generates deterministic wrapper files with `# GENERATED FROM <relpath> sha256=<hex>`
headers into:
  1. .claude/agents/<role>.md
  2. .codex/agents/<role>.toml
  3. .opencode/agents/<role>.md
  4. .cursor/agents/<role>.md
  5. .github/agents/<role>.agent.md

Also validates thin root bridges (<= 20 lines each) in --check mode.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
import tomllib
from pathlib import Path

ROOT_BRIDGES = (
    "CLAUDE.md",
    ".cursor/rules/untw-core.mdc",
    ".github/copilot-instructions.md",
)
MAX_BRIDGE_LINES = 20

ADE_TARGETS = (
    (".claude/agents", ".md", "claude"),
    (".codex/agents", ".toml", "codex"),
    (".opencode/agents", ".md", "opencode"),
    (".cursor/agents", ".md", "cursor"),
    (".github/agents", ".agent.md", "github"),
)


def _sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _extract_summary(md_text: str, role: str) -> str:
    for line in md_text.splitlines():
        s = line.strip()
        if s.startswith("> "):
            return s[2:].strip()
        if s and not s.startswith("#") and not s.startswith("---"):
            return s[:180]
    return f"UNTW canonical subagent role {role}"


def _escape_toml_basic(value: str) -> str:
    return value.replace("\\", "\\\\").replace('"', '\\"').replace("\n", " ")


GENERATED_MARKER = "GENERATED FROM core/workflow/subagents/"
_TOML_GENERATED_RE = re.compile(r"\A# GENERATED FROM core/workflow/subagents/[A-Za-z0-9._-]+\.md sha256=[0-9a-f]{64}\Z")
_MD_GENERATED_RE = re.compile(r"\A<!-- GENERATED FROM core/workflow/subagents/[A-Za-z0-9._-]+\.md sha256=[0-9a-f]{64} -->\Z")


def _is_generated_wrapper(path: Path) -> bool:
    try:
        lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError:
        return False
    if not lines:
        return False
    if path.suffix.lower() == ".toml":
        return bool(_TOML_GENERATED_RE.fullmatch(lines[0]))
    if lines[0] != "---":
        return False
    end_idx = None
    for idx in range(1, min(len(lines), 15)):
        if lines[idx] == "---":
            end_idx = idx
            break
    if end_idx is None:
        return False
    for line in lines[end_idx + 1:]:
        if line.strip():
            return bool(_MD_GENERATED_RE.fullmatch(line))
    return False


def _render_wrapper(kind: str, role: str, rel_source: str, digest: str, body: str) -> str:
    summary = _extract_summary(body, role)
    header = f"# GENERATED FROM {rel_source} sha256={digest}"
    trimmed = body.strip()
    if kind == "codex":
        # Lossless TOML encoding: prefer multiline literal ''' when safe, else exact escaped basic string
        if "'''" not in trimmed and not trimmed.endswith("'"):
            instr_toml = f"'''\n{trimmed}\n'''"
        else:
            instr_toml = json.dumps(trimmed, ensure_ascii=False)
        return (
            f"{header}\n"
            f'name = "{_escape_toml_basic(role)}"\n'
            f'description = "{_escape_toml_basic(summary)}"\n'
            f'source = "{_escape_toml_basic(rel_source)}"\n'
            f"instructions = {instr_toml}\n"
        )
    if kind in {"github", "claude", "opencode", "cursor"}:
        return (
            f"---\n"
            f'name: "{_escape_toml_basic(role)}"\n'
            f'description: "{_escape_toml_basic(summary)}"\n'
            f"---\n"
            f"<!-- GENERATED FROM {rel_source} sha256={digest} -->\n\n"
            f"{trimmed}\n"
        )
    raise ValueError(f"Unknown ADE kind: {kind}")


def sync_bridges(repo_root: Path, *, apply: bool = False, check_root_bridges: bool = True) -> tuple[int, list[str]]:
    subagents_dir = repo_root / "core" / "workflow" / "subagents"
    errors: list[str] = []
    if not subagents_dir.is_dir():
        return 1, ["MISSING canonical subagents directory: core/workflow/subagents/"]
    canonical_files = sorted(subagents_dir.glob("*.md"))
    if not canonical_files:
        return 1, ["EMPTY canonical subagents directory: core/workflow/subagents/ contains 0 briefs"]

    expected_paths: dict[Path, tuple[str, str]] = {}
    for src in canonical_files:
        role = src.stem
        rel_src = src.relative_to(repo_root).as_posix()
        raw = src.read_bytes()
        digest = _sha256_bytes(raw)
        body = raw.decode("utf-8", errors="strict").replace("\r\n", "\n").replace("\r", "\n")
        for target_dir_rel, ext, kind in ADE_TARGETS:
            dest = repo_root / target_dir_rel / f"{role}{ext}"
            expected_paths[dest] = (_render_wrapper(kind, role, rel_src, digest, body), body.strip())

    if apply:
        # Refuse to overwrite user-authored files lacking the GENERATED FROM marker
        for dest in sorted(expected_paths):
            if dest.is_file() and not _is_generated_wrapper(dest):
                errors.append(
                    f"REFUSING to overwrite user-authored file without {GENERATED_MARKER!r}: {dest.relative_to(repo_root).as_posix()}"
                )
        if errors:
            return 1, errors

        # Remove ONLY stale generated wrappers (NEVER delete user-authored agent files)
        for target_dir_rel, ext, _kind in ADE_TARGETS:
            tdir = repo_root / target_dir_rel
            tdir.mkdir(parents=True, exist_ok=True)
            for existing in tdir.iterdir():
                if (
                    existing.is_file()
                    and existing.name.endswith(ext)
                    and existing not in expected_paths
                    and _is_generated_wrapper(existing)
                ):
                    existing.unlink()
        for dest, (content, _orig_body) in sorted(expected_paths.items()):
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_bytes(content.encode("utf-8"))
        return 0, []

    # Check mode
    for dest, (expected_content, orig_body) in sorted(expected_paths.items()):
        if not dest.is_file():
            errors.append(f"MISSING wrapper: {dest.relative_to(repo_root).as_posix()}")
            continue
        actual = dest.read_bytes().decode("utf-8", errors="replace")
        if actual != expected_content:
            errors.append(f"DRIFT in wrapper: {dest.relative_to(repo_root).as_posix()} (run 'python -B tools/sync_agent_bridges.py --apply')")
        if dest.suffix == ".toml":
            try:
                parsed = tomllib.loads(actual)
                if str(parsed.get("instructions", "")).strip() != orig_body:
                    errors.append(f"LOSSLESS_DRIFT in TOML wrapper: {dest.relative_to(repo_root).as_posix()}")
            except tomllib.TOMLDecodeError as exc:
                errors.append(f"INVALID TOML in wrapper: {dest.relative_to(repo_root).as_posix()}: {exc}")

    for target_dir_rel, ext, _kind in ADE_TARGETS:
        tdir = repo_root / target_dir_rel
        if tdir.is_dir():
            for existing in sorted(tdir.iterdir()):
                if (
                    existing.is_file()
                    and existing.name.endswith(ext)
                    and existing not in expected_paths
                    and _is_generated_wrapper(existing)
                ):
                    errors.append(f"ORPHAN wrapper: {existing.relative_to(repo_root).as_posix()}")

    if check_root_bridges:
        for rel in ROOT_BRIDGES:
            p = repo_root / rel
            if not p.is_file():
                errors.append(f"MISSING thin root bridge: {rel}")
                continue
            lines = p.read_text(encoding="utf-8").splitlines()
            if len(lines) > MAX_BRIDGE_LINES:
                errors.append(f"THIN BRIDGE TOO LONG ({len(lines)} > {MAX_BRIDGE_LINES} lines): {rel}")
            if "AGENTS.md" not in "\n".join(lines):
                errors.append(f"THIN BRIDGE missing AGENTS.md reference: {rel}")

    return (0 if not errors else 1), errors


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Sync or check 5-ADE subagent wrappers for UNTW.")
    parser.add_argument("--root", default=str(Path(__file__).resolve().parents[1]), help="UNTW repo root")
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--apply", action="store_true", help="Generate/update all 5 ADE wrapper trees")
    group.add_argument("--check", action="store_true", help="Verify zero drift across all 5 ADE wrappers and thin bridges")
    parser.add_argument("--skip-root-bridges", action="store_true", help="Skip thin root bridge check (core-only mode)")
    args = parser.parse_args(argv)

    root = Path(args.root).resolve()
    rc, errors = sync_bridges(root, apply=args.apply, check_root_bridges=not args.skip_root_bridges)
    if args.apply:
        if rc != 0:
            for err in errors:
                sys.stderr.write(f"ERROR: {err}\n")
            return 1
        print("sync_agent_bridges: APPLIED cleanly across 5 ADE formats.")
        return 0
    if rc == 0:
        print("sync_agent_bridges: CHECK PASS (0 drift across 5 ADE formats).")
        return 0
    for err in errors:
        sys.stderr.write(f"ERROR: {err}\n")
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
