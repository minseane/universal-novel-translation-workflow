#!/usr/bin/env python3
"""Zero-dependency Harness Integrity, License & Leak Sensor for UNTW (< 2s).

Implements 5 deterministic sensors:
  S01_ENTRYPOINT             UTF-8 entry point and thin bridges
  S02_BRIDGE_SYNC_0_SYMLINK  0 symlinks/junctions (3.11-safe), 0 case collisions, bridge parity
  S03_NO_SHADOWING           Exactly two artwork skills at root .agents/skills/, 0 global shadowing
  S04_SURFACE_GUARD          harness_surfaces.json, THIRD_PARTY_NOTICES.json SPDX allowlist,
                             0 nested conflicting LICENSE*/COPYING*/NOTICE*, 0 >=3.12-only AST APIs
  S05_ZERO_STUBS_AND_LEAKS   Zero stubs, zero private/legacy/personal-path leaks on filenames & contents,
                             plus optional --scan-archive <whl_or_zip> artifact scanner.
"""

from __future__ import annotations

import argparse
import ast
import ctypes
import hashlib
import json
import os
import re
import subprocess
import sys
import time
import zipfile
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from tools import sync_agent_bridges  # noqa: E402

MAX_BRIDGE_LINES = 20

ALLOWED_ROOT_LICENSE_FILES = frozenset({"LICENSE", "NOTICE", "THIRD_PARTY_LICENSES.md", "THIRD_PARTY_NOTICES.json"})
FORBIDDEN_SPDX_MARKERS_RE = re.compile(
    r"(?i)\b(?:CC-BY-NC(?:-[A-Za-z0-9.]+)?|GPL-2\.0-only|GPLv2-only|LGPL-[23]\.[01](?:-only|-or-later)?)\b"
)
# Lowercased exact token SHA-256 digests so zero literal private/legacy identifiers appear in source code
FORBIDDEN_TOKEN_SHA256S = frozenset(
    {
        "3d7dd07e0152d1e527ac8caa9e92fbe9acac7e1fe9ae65ab8f652780a796e005",
        "420af3f23028acc96f85741adb8a87616a43c5eb7e544f96302272adb51a8bfb",
        "b87fd15e47995967a0cc7e2704aa0b6ba4123c05f3796d9d72aeb14db384d04b",
        "11f4e4e0f84c42b194ac2eb94981a502bfcc343e087f9bf2c14aa481321853eb",
        "36c875afd67d3a5ba3acdbc77a4dac0e87616e97bf5ba215729a7096497bf6a7",
        "fb54fa4898d04c18809206a434ff02c14de1cf42ba0a9fed44c8805dcb2c78fd",
        "31acf8b2293b993efca805e109e90fc4b71e80dd5eaf4fa4df28528a75b8832d",
        "30899cd3a10db4eed94c747080192cc84938b537c205992bb8f1cbff76e80ef0",
        "21add22b59b4fd6439a68e66af6fd1be226e1847bbca1e1113141c95130d3f01",
        "46d06d0a1b7cb876f17dfa9b3f2ba3bb702630204f2a40753b1077842738f90d",
        "fb9a406d7c351265ec959720dce3f57dcf4e0d1e2a94c96844384bc06970ce35",
        "060ed3653f921aa0bd2bf1fe82874262f043a703ada50db4f0ae622a4542cf35",
        "72bf7ef90e5e68063324e2d389a3a4711c44b5e07d0f51082ae610e14206fb83",
        "9580603569a7f5ec21facc8c5472931cf09446a4e2ff5ec3ce4c6476a734bdd8",
        "2023b4abe04061fb2e4042fa0af1f8b2b3045b657643b5a1b19bdcc20690f009",
        "cc2cb58824dbae58ed7367ea7081a38a0ee061f8c7023f03e0c34b285d6baa46",
        "3c01afd84f12333f3ba24e07e4839de1ca4640ab4f957f465d26731ed44d8fee",
    }
)
TOKEN_SPLIT_RE = re.compile(r"[A-Za-z0-9_-]{3,}")
STRUCTURAL_LEAK_PATTERNS = (
    ("personal_win_path", re.compile(r"(?i)[A-Z]:\\Users\\[A-Za-z0-9._-]+")),
    ("personal_mac_path", re.compile(r"/Users/[A-Za-z0-9._-]+")),
    ("personal_linux_path", re.compile(r"/home/(?!runner\b)[A-Za-z0-9._-]+")),
    ("local_file_uri", re.compile(r"(?i)file:///[A-Z]:/")),
    ("legacy_triple_star_vi", re.compile(r"\*{3}\s*Ch\u01b0\u01a1ng")),
)
STUB_RE = re.compile(r"(?:\[\[FILL:|\bTODO\s*:|\bFIXME\s*:|\bTBD\s*:)")

SHADOW_GLOBAL_SKILLS = frozenset(
    {
        "grilling",
        "verification-before-completion",
        "critical-thinking",
        "problem-solver",
        "poka-yoke",
        "brainstorming",
        "code-review",
        "research",
        "tdd",
        "systematic-debugging",
        "writing-plans",
    }
)

EXPECTED_STRICT_SKILLS = frozenset(
    {
        "untw-asset-localization",
        "untw-scene-illustrator",
    }
)

BINARY_EXTS = frozenset({".epub", ".zip", ".whl", ".png", ".jpg", ".jpeg", ".gif", ".ico", ".pdf"})
LEGACY_FIXTURE_PREFIX = "core/workflow/tests/fixtures/multilang/"
RETIRED_V210_DIRS = ("core/workflow/adapters", "core/workflow/subagents/qa")
RETIRED_V210_FILES = (
    "core/workflow/schemas/BATCH_GLOSSARY.schema.json",
    "core/workflow/publishers/base.py",
)
RETIRED_SKILL_NAMES = frozenset(
    "untw-" + key
    for key in ("direct-translate", "file-integrity", "lesson-repair", "reader-qa", "source", "terminology")
)
INERT_RETIRED_FILES = frozenset({"desktop.ini", "thumbs.db", ".ds_store"})
FORBIDDEN_BENCH_NAMES = frozenset({"bench_c1.py", "bench_report.json"})
DEAD_QA_ROUTE_RE = re.compile(r"core/workflow/subagents/qa/")


def is_reparse_or_symlink(path: Path) -> bool:
    """Python 3.11-compatible symlink/junction detector (never calls 3.12+ Path.is_junction)."""
    if os.path.islink(path):
        return True
    if os.name == "nt":
        attrs = ctypes.windll.kernel32.GetFileAttributesW(os.fspath(path))
        if attrs not in (-1, 0xFFFFFFFF) and bool(attrs & 0x0400):
            return True
    return False


def has_live_retired_entries(path: Path) -> bool:
    """Working tree only. Archive checks remain unconditional."""
    if is_reparse_or_symlink(path) or (os.path.lexists(path) and not path.is_dir()):
        return True
    for p in path.iterdir() if path.is_dir() else ():
        if is_reparse_or_symlink(p):
            return True
        if p.is_dir() and p.name == "__pycache__":
            if any(is_reparse_or_symlink(f) or not f.is_file() or (f.suffix.lower() not in (".pyc", ".pyo") and f.name.lower() not in INERT_RETIRED_FILES) for f in p.iterdir()):
                return True
        elif not p.is_file() or p.name.lower() not in INERT_RETIRED_FILES:
            return True
    return False


def _git_tracked_files(repo_root: Path) -> list[str]:
    env = dict(os.environ)
    env["GIT_TERMINAL_PROMPT"] = "0"
    try:
        proc = subprocess.run(
            ["git", "-C", str(repo_root), "ls-files", "-z"],
            stdin=subprocess.DEVNULL,
            capture_output=True,
            shell=False,
            env=env,
            timeout=10,
            check=False,
        )
    except OSError:
        proc = None
    if proc is not None and proc.returncode == 0 and proc.stdout:
        return [p for p in proc.stdout.decode("utf-8", errors="strict").split("\x00") if p]
    # Fallback before initial git commit: walk workspace skipping .git, novels/* (except _template), user_config/*
    files: list[str] = []
    for dirpath, dirnames, filenames in os.walk(repo_root):
        dirnames[:] = [
            d
            for d in dirnames
            if d not in {".git", "__pycache__", "build", "dist", ".pytest_cache", ".tmp.driveupload", ".tmp.drivedownload", "_drive_superseded", "_gemini_tasks"}
            and not d.endswith(".egg-info")
        ]
        rel_dir = Path(dirpath).relative_to(repo_root)
        if rel_dir.as_posix()=="core/shared/system_patches/backups":
            dirnames.clear()
            continue
        if rel_dir.parts and rel_dir.parts[0] == "novels":
            if len(rel_dir.parts) == 1:
                dirnames[:] = [d for d in dirnames if d == "_template"]
            elif rel_dir.parts[1] != "_template":
                dirnames[:] = []
                continue
        if rel_dir.parts and rel_dir.parts[0] == "user_config":
            dirnames[:] = []
            filenames = [f for f in filenames if f == ".gitkeep"]
        for fn in filenames:
            p = Path(dirpath) / fn
            if fn.lower() in INERT_RETIRED_FILES and not is_reparse_or_symlink(p):
                continue
            files.append(p.relative_to(repo_root).as_posix())
    return sorted(files)


def _check_tokens_for_leaks(label: str, text: str, errors: list[str]) -> None:
    for m in TOKEN_SPLIT_RE.finditer(text):
        tok = m.group(0).lower()
        digest = hashlib.sha256(tok.encode("utf-8")).hexdigest()
        if digest in FORBIDDEN_TOKEN_SHA256S:
            errors.append(f"S05_LEAK: forbidden identifier digest {digest[:12]} detected in {label}")
            break
    for pat_name, pat in STRUCTURAL_LEAK_PATTERNS:
        if pat.search(text):
            errors.append(f"S05_LEAK: pattern {pat_name} detected in {label}")


def _check_py_ast_311_compat(rel: str, text: str, errors: list[str]) -> None:
    try:
        tree = ast.parse(text, filename=rel, feature_version=(3, 11))
    except SyntaxError as exc:
        errors.append(f"S04_PY311_SYNTAX: {rel}: {exc}")
        return
    for node in ast.walk(tree):
        if isinstance(node, ast.Attribute):
            if node.attr == "is_junction":
                errors.append(f"S04_PY311_API: {rel}:{node.lineno} uses Python 3.12+ '.is_junction'")
            if node.attr in {"utcnow", "utcfromtimestamp"}:
                errors.append(f"S04_DEPRECATED_API: {rel}:{node.lineno} uses deprecated '.{node.attr}'")


def scan_archive(archive_path: Path) -> list[str]:
    errors: list[str] = []
    if not archive_path.is_file():
        return [f"S05_ARCHIVE: missing archive {archive_path}"]
    with zipfile.ZipFile(archive_path, "r") as zf:
        for info in zf.infolist():
            name = info.filename.replace("\\", "/")
            parts = tuple(p for p in Path(name).parts if p not in {"", "."})
            _check_tokens_for_leaks(f"archive:{name}", name, errors)
            # Reject private novels/<id> and user_config/<file> at ANY archive nesting depth (e.g. repo-v1.0/novels/...)
            for idx, seg in enumerate(parts):
                if seg == "novels" and idx + 1 < len(parts) and parts[idx + 1] != "_template":
                    errors.append(f"S05_ARCHIVE: private novel data packaged: {name}")
                    break
                if seg == "user_config" and idx + 1 < len(parts) and parts[idx + 1] != ".gitkeep":
                    errors.append(f"S05_ARCHIVE: private user_config packaged: {name}")
                    break
            joined = "/".join(parts)
            joined_low = joined.lower()
            for rdir in (*RETIRED_V210_DIRS, *(f".agents/skills/{sk}" for sk in RETIRED_SKILL_NAMES)):
                if f"/{rdir}/" in f"/{joined_low}/":
                    errors.append(f"S05_ARCHIVE_RETIRED: retired directory packaged: {name}")
                    break
            for rfile in RETIRED_V210_FILES:
                if joined == rfile or joined.endswith("/" + rfile):
                    errors.append(f"S05_ARCHIVE_RETIRED: retired file packaged: {name}")
                    break
            if parts and parts[-1] in FORBIDDEN_BENCH_NAMES:
                errors.append(f"S05_ARCHIVE_BENCH: benchmark artifact packaged: {name}")
            if info.is_dir():
                continue
            ext = Path(name).suffix.lower()
            is_legacy_fixture = LEGACY_FIXTURE_PREFIX in name
            if ext in BINARY_EXTS or is_legacy_fixture:
                continue
            raw = zf.read(info)
            try:
                text = raw.decode("utf-8", errors="strict")
            except UnicodeDecodeError as exc:
                errors.append(f"S05_ARCHIVE_ENCODING: non-UTF-8 text member {name}: {exc}")
                continue
            _check_tokens_for_leaks(f"archive:{name}", text, errors)
    return errors


def run_lint(repo_root: Path, *, strict: bool, scan_archives: list[Path] | None = None) -> tuple[int, list[str], dict[str, Any]]:
    t0 = time.perf_counter()
    errors: list[str] = []
    tracked = _git_tracked_files(repo_root)

    # S01: Instruction cap
    if strict:
        agents_md = repo_root / "AGENTS.md"
        if not agents_md.is_file():
            errors.append("S01_ENTRYPOINT: missing AGENTS.md")
        else:
            entry = agents_md.read_text(encoding="utf-8-sig").strip()
            if not entry or entry.startswith("---") or "\ufffd" in entry:
                errors.append("S01_ENTRYPOINT: expected readable AGENTS.md without frontmatter")

    # S02: 0 symlinks/junctions + 0 case-collisions on files AND directories + bridge sync
    seen_lower_paths: dict[str, str] = {}
    for rel in tracked:
        parts = Path(rel).parts
        for i in range(1, len(parts) + 1):
            sub_rel = "/".join(parts[:i])
            low = sub_rel.lower()
            if low in seen_lower_paths and seen_lower_paths[low] != sub_rel:
                errors.append(f"S02_CASE_COLLISION: {seen_lower_paths[low]!r} vs {sub_rel!r}")
            else:
                seen_lower_paths[low] = sub_rel
            full = repo_root / sub_rel
            if is_reparse_or_symlink(full):
                errors.append(f"S02_SYMLINK_FORBIDDEN: {sub_rel}")

    if strict:
        b_rc, b_errs = sync_agent_bridges.sync_bridges(repo_root, apply=False, check_root_bridges=True)
        if b_rc != 0:
            errors.extend(f"S02_BRIDGE: {e}" for e in b_errs)

    # S03: No shadowing
    if (repo_root / "core" / ".agents" / "skills").exists():
        errors.append("S03_NO_SHADOWING: forbidden core/.agents/skills/ directory exists")
    skills_dir = repo_root / ".agents" / "skills"
    if skills_dir.is_dir():
        # v1.5.13 retires managed files only; retired dirs with only OS/cache noise are inert.
        found_skills = {
            p.name
            for p in skills_dir.iterdir()
            if (has_live_retired_entries(p) if p.name in RETIRED_SKILL_NAMES else (p.is_dir() or is_reparse_or_symlink(p)))
        }
        for sk in sorted(found_skills):
            if sk in SHADOW_GLOBAL_SKILLS:
                errors.append(f"S03_NO_SHADOWING: forbidden shadowed global skill {sk!r}")
            if not sk.startswith("untw-"):
                errors.append(f"S03_NO_SHADOWING: skill {sk!r} must use 'untw-' prefix")
            sk_md = skills_dir / sk / "SKILL.md"
            if not sk_md.is_file() or sk_md.stat().st_size == 0:
                errors.append(f"S03_NO_SHADOWING: skill {sk!r} is missing a non-empty SKILL.md")
            else:
                front = sk_md.read_text(encoding="utf-8-sig").split("---",2)
                if (len(front)!=3 or front[0].strip() or not re.search(r"(?m)^name: +"+re.escape(sk)+r" *$",front[1])
                    or not re.search(r"(?m)^description: +\S",front[1])
                    or any(line.strip() and not re.match(r"^(?:[\w-]+:|#|\s)",line) for line in front[1].splitlines())):
                    errors.append(f"Invalid skill frontmatter: {sk}")
        if strict and found_skills != EXPECTED_STRICT_SKILLS:
            errors.append(
                f"S03_NO_SHADOWING: expected exactly {sorted(EXPECTED_STRICT_SKILLS)}, got {sorted(found_skills)}"
            )
    elif strict:
        errors.append("S03_NO_SHADOWING: missing root .agents/skills/ directory")

    if strict:
        stages = {"NEW", "W1_SOURCE", "W2_TERMINOLOGY", "W3_DIRECT_TRANSLATION",
                  "W4_READER_QA", "W5_CORRECTION_EXPORT", "W6_LEARNING"}
        roles = {"w1-source-auditor", "w2-glossary-miner", "w3-chunk-translator",
                 "w4-chunk-semantic-reviewer", "w4-failure-family-hunter", "independent-qa-reviewer"}
        for folder, stems in (("stages", stages), ("subagents", roles)):
            folder_path = repo_root / "core" / "workflow" / folder
            expected = {stem + ".md" for stem in stems}
            actual = {p.name for p in folder_path.glob("*.md") if p.is_file() and p.stat().st_size}
            if actual != expected:
                errors.append(f"S01_ENTRYPOINT: expected {sorted(expected)} in {folder}, got {sorted(actual)}")
        if agents_md.is_file():
            for stage in stages:
                target = f"core/workflow/stages/{stage}.md"
                if f"]({target})" not in entry:
                    errors.append(f"S01_ENTRYPOINT: missing stage route {target}")
            for name in EXPECTED_STRICT_SKILLS:
                target = f".agents/skills/{name}/SKILL.md"
                if f"]({target})" not in entry:
                    errors.append(f"S03_NO_SHADOWING: missing artwork route {target}")
            if "[`/clean-source`](core/workflow/stages/W1_SOURCE.md)" not in entry:
                errors.append("S01_ENTRYPOINT: missing standalone W1 clean-source route")
        for rdir in RETIRED_V210_DIRS:
            if has_live_retired_entries(repo_root / rdir):
                errors.append(f"S01_RETIRED_PATH: retired directory must not exist: {rdir}")
        for rfile in RETIRED_V210_FILES:
            rfp = repo_root / rfile
            if rfp.exists() or is_reparse_or_symlink(rfp):
                errors.append(f"S01_RETIRED_PATH: retired file must not exist: {rfile}")
        doc_targets: list[Path] = [
            repo_root / rel
            for rel in ("AGENTS.md", "UPGRADE.md", "README.md", "START_HERE.md", "docs/GEMINI_TASK_USER_SKILL.md")
        ]
        for folder in ("stages", "subagents"):
            fpath = repo_root / "core" / "workflow" / folder
            if fpath.is_dir():
                doc_targets.extend(sorted(fpath.glob("*.md")))
        for dp in doc_targets:
            if dp.is_file():
                dtext = dp.read_text(encoding="utf-8", errors="replace")
                if DEAD_QA_ROUTE_RE.search(dtext):
                    errors.append(f"S01_DEAD_QA_ROUTE: retired subagents/qa/ route referenced in {dp.relative_to(repo_root).as_posix()}")

    # S04: Surface guard, license/SPDX compliance, nested LICENSE* guard, Python 3.11 AST check
    surfaces_file = repo_root / "harness_surfaces.json"
    if not surfaces_file.is_file():
        errors.append("S04_SURFACE_GUARD: missing harness_surfaces.json")
    else:
        try:
            s_obj = json.loads(surfaces_file.read_text(encoding="utf-8"))
            if not isinstance(s_obj, dict):
                errors.append("S04_SURFACE_GUARD: harness_surfaces.json must be a JSON object")
                s_obj = {}
            surfaces_map = s_obj.get("surfaces")
            if not isinstance(surfaces_map, dict):
                errors.append("S04_SURFACE_GUARD: harness_surfaces.json missing surfaces object")
            else:
                for key in ("LOCKED", "GOVERNANCE", "MUTABLE", "DATA"):
                    entries = surfaces_map.get(key)
                    if not isinstance(entries, list) or not entries or not all(isinstance(x, str) and x.strip() for x in entries):
                        errors.append(f"S04_SURFACE_GUARD: harness_surfaces.json surface {key!r} must be a non-empty string list")
                    else:
                        for entry_pat in entries:
                            for retired_tok in (*RETIRED_V210_DIRS, *RETIRED_V210_FILES):
                                if retired_tok in entry_pat:
                                    errors.append(f"S04_SURFACE_GUARD: harness_surfaces.json references retired path {entry_pat!r}")
            prot = s_obj.get("protected_evaluators")
            required_evaluators = (
                ".agents/rules/untw-safety-invariants.md",
                "tools/lint_harness.py",
                "core/workflow/tests/",
                "core/workflow/schemas/",
            )
            if not isinstance(prot, list) or not prot or not all(isinstance(x, str) and x.strip() for x in prot):
                errors.append("S04_SURFACE_GUARD: harness_surfaces.json missing non-empty protected_evaluators list")
            else:
                prot_set = set(prot)
                for req_ev in required_evaluators:
                    if req_ev not in prot_set:
                        errors.append(f"S04_SURFACE_GUARD: harness_surfaces.json protected_evaluators missing {req_ev!r}")
        except Exception as exc:
            errors.append(f"S04_SURFACE_GUARD: invalid harness_surfaces.json ({exc})")

    tp_file = repo_root / "THIRD_PARTY_NOTICES.json"
    if not tp_file.is_file():
        errors.append("S04_LICENSE: missing THIRD_PARTY_NOTICES.json")
    else:
        try:
            tp = json.loads(tp_file.read_text(encoding="utf-8"))
            if not isinstance(tp, dict):
                errors.append("S04_LICENSE: THIRD_PARTY_NOTICES.json must be a JSON object")
                tp = {}
            raw_allowed = tp.get("allowed_bundled_spdx")
            raw_components = tp.get("components")
            if not isinstance(raw_allowed, list) or not raw_allowed:
                errors.append("S04_LICENSE: THIRD_PARTY_NOTICES.json missing non-empty allowed_bundled_spdx")
            if not isinstance(raw_components, list) or not raw_components:
                errors.append("S04_LICENSE: THIRD_PARTY_NOTICES.json missing non-empty components list")
            allowed_spdx = set(raw_allowed or [])
            for idx, comp in enumerate(raw_components or []):
                for req in ("component", "origin_url", "pinned_rev", "path", "spdx_id", "bundled", "license_file", "notice_required"):
                    if req not in comp:
                        errors.append(f"S04_LICENSE: THIRD_PARTY_NOTICES.json component[{idx}] missing {req!r}")
                if comp.get("bundled"):
                    if comp.get("spdx_id") not in allowed_spdx:
                        errors.append(f"S04_LICENSE: bundled component {comp.get('component')!r} has disallowed SPDX {comp.get('spdx_id')!r}")
                    lfile = comp.get("license_file")
                    if not lfile or not (repo_root / str(lfile)).is_file():
                        errors.append(f"S04_LICENSE: bundled component {comp.get('component')!r} missing license_file {lfile!r}")
        except Exception as exc:
            errors.append(f"S04_LICENSE: invalid THIRD_PARTY_NOTICES.json ({exc})")

    # Nested LICENSE*/COPYING*/NOTICE* check + private-data path guard + file content scans
    for rel in tracked:
        if rel.startswith("novels/") and not rel.startswith("novels/_template/"):
            errors.append(f"S05_PRIVATE_DATA_TRACKED: forbidden tracked path under novels/: {rel}")
        if rel.startswith("user_config/") and rel != "user_config/.gitkeep":
            errors.append(f"S05_PRIVATE_DATA_TRACKED: forbidden tracked path under user_config/: {rel}")
        if Path(rel).name in FORBIDDEN_BENCH_NAMES:
            errors.append(f"S05_BENCH_LEAK: forbidden benchmark artifact tracked: {rel}")
        p = repo_root / rel
        if not p.is_file():
            continue
        name_upper = p.name.upper()
        if "/" in rel and (
            name_upper.startswith("LICENSE") or name_upper.startswith("COPYING") or name_upper.startswith("NOTICE")
        ):
            errors.append(f"S04_NESTED_LICENSE: unexpected nested license/notice file {rel}")
        _check_tokens_for_leaks(f"path:{rel}", rel, errors)

        ext = p.suffix.lower()
        if ext in BINARY_EXTS or rel.startswith(LEGACY_FIXTURE_PREFIX):
            continue
        try:
            text = p.read_bytes().decode("utf-8", errors="strict")
        except UnicodeDecodeError as exc:
            errors.append(f"S05_ENCODING: non-UTF-8 tracked text file {rel}: {exc}")
            continue

        _check_tokens_for_leaks(f"content:{rel}", text, errors)
        if rel not in {"tools/lint_harness.py"} and not rel.startswith("core/workflow/tests/"):
            if STUB_RE.search(text):
                errors.append(f"S05_STUB: unresolved stub marker in {rel}")
            if rel not in ALLOWED_ROOT_LICENSE_FILES and FORBIDDEN_SPDX_MARKERS_RE.search(text):
                errors.append(f"S04_FORBIDDEN_LICENSE_REF: disallowed license token in {rel}")
        if ext == ".py":
            _check_py_ast_311_compat(rel, text, errors)

    for arch in scan_archives or []:
        errors.extend(scan_archive(arch))

    elapsed = round(time.perf_counter() - t0, 4)
    summary = {
        "mode": "strict" if strict else "core-only",
        "tracked_files_scanned": len(tracked),
        "errors_count": len(errors),
        "elapsed_s": elapsed,
    }
    return (0 if not errors else 1), errors, summary


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="UNTW Harness Integrity & Leak Sensor.")
    parser.add_argument("--root", default=str(REPO_ROOT), help="UNTW repo root")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--strict", action="store_true", help="Full strict gate (S01..S05)")
    mode.add_argument("--core-only", action="store_true", help="Core-only mode (skip strict bridge and doc caps)")
    parser.add_argument("--scan-archive", action="append", default=[], help="Optional .whl/.zip artifact to scan")
    parser.add_argument("--json", action="store_true", help="Emit JSON summary")
    args = parser.parse_args(argv)

    strict = not args.core_only
    root = Path(args.root).resolve()
    archives = [Path(a).resolve() for a in args.scan_archive]
    rc, errors, summary = run_lint(root, strict=strict, scan_archives=archives)
    if args.json:
        print(json.dumps({"ok": rc == 0, "summary": summary, "errors": errors}, indent=2))
    else:
        if rc == 0:
            print(
                f"lint_harness: PASS ({summary['mode']}, {summary['tracked_files_scanned']} files, "
                f"{summary['elapsed_s']:.3f}s)"
            )
        else:
            for e in errors:
                sys.stderr.write(f"ERROR: {e}\n")
            sys.stderr.write(f"lint_harness: FAIL ({len(errors)} errors in {summary['elapsed_s']:.3f}s)\n")
    return rc


if __name__ == "__main__":
    raise SystemExit(main())
