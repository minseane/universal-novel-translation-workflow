#!/usr/bin/env python3
"""Thin zero-dependency root CLI launcher for Universal Novel Translation Workflow (UNTW).

Pins repository root on sys.path[0], validates UNTW_ROOT fail-closed when set,
emits a soft warning on Windows if the workspace path exceeds 120 characters,
forces GIT_TERMINAL_PROMPT=0 on child git calls, and dispatches helper modules.
"""

from __future__ import annotations

import importlib
import json
import os
import stat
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
        or obj.get("schema_version") not in (1, 2)
        or obj.get("workspace_id") != "untw-universal-workspace"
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
    try:
        from core import __version__ as _ver
    except Exception:
        _ver = "2.1.12"
    sys.stdout.write(
        f"Universal Novel Translation Workflow (UNTW v{_ver})\n"
        "Zero-dependency Python 3.11-3.15 stdlib CLI launcher.\n\n"
        "Usage:\n"
        "  python -B untw.py <group> [args...]\n\n"
        "Groups:\n"
        "  batch      Novel onboarding, probing, converting, cleaning, drafting & bilingual review\n"
        "  integrity  Checksums, delivery, translation checks and upgrades\n"
        "  patch      term, relation, apply-reader, bulk-replace\n"
        "  export     W5 multi-format & EPUB 3 export\n"
        "  radar      Deterministic Layer-1 multilang radar & Layer-3 family sweep\n"
        "  publish    Fast Hako (map | pack | push | edit | pull | admin; optional Playwright)\n"
        "  hydrate    Verify an external manifest and extract Core into a clean folder\n"
        "  diagnose   Read-only workspace, Python, helper-import, WAL/lock & upgrade health check (0 writes)\n"
        "  lint       Run harness integrity & leak sensor (tools/lint_harness.py)\n"
        "  bridges    Check or regenerate 5-ADE subagent bridges (tools/sync_agent_bridges.py)\n"
        "  upgrade    In-place crash-safe zero-novel-copy Core upgrade from official Release ZIP\n"
        "  --version  Print UNTW version\n"
    )


def _is_reparse_or_symlink_safe(p: Path) -> bool:
    try:
        if p.is_symlink():
            return True
        st = os.lstat(p)
        attrs = getattr(st, "st_file_attributes", 0)
        return bool(attrs & 0x400)
    except OSError:
        return True


def _is_within_real(target: Path, base_real: str) -> bool:
    try:
        t_real = os.path.realpath(str(target))
        return os.path.commonpath([os.path.normcase(t_real), os.path.normcase(base_real)]) == os.path.normcase(base_real)
    except (OSError, ValueError):
        return False


def _run_diagnose(rest: list[str], env_val: str | None) -> int:
    """Read-only workspace & runtime diagnostic (strictly separated from recovery; 0 writes/locks/bytecode)."""
    sys.dont_write_bytecode = True
    as_json = "--json" in rest
    novel_filter = _extract_cli_path_arg(rest, "--novel")
    explicit_ws = _extract_cli_path_arg(rest, "--workspace")
    py_ver = f"{sys.version_info.major}.{sys.version_info.minor}.{sys.version_info.micro}"
    py_supported = (3, 11) <= sys.version_info[:2] <= (3, 15)
    issues: list[str] = []
    next_steps: list[str] = []
    if not py_supported:
        issues.append(f"PYTHON_VERSION_UNSUPPORTED:{py_ver} (supported: 3.11-3.15)")
        next_steps.append("Install or select Python 3.11-3.15 on PATH (see UPGRADE.md).")

    ws_root: Path | None = None
    ws_valid = False
    ws_err: str | None = None
    if explicit_ws is not None:
        cand = Path(explicit_ws).resolve()
    elif env_val is not None and env_val != "":
        cand = Path(env_val).resolve()
    else:
        cand = DEFAULT_ROOT
    marker = cand / "core" / "WORKSPACE.json"
    if _is_site_packages_path(cand):
        ws_err = f"SITE_PACKAGES_WORKSPACE_FORBIDDEN:{cand}"
    elif not cand.is_dir() or _is_reparse_or_symlink_safe(cand / "core") or _is_reparse_or_symlink_safe(marker) or not marker.is_file():
        ws_err = f"MISSING_WORKSPACE_JSON:{cand}"
    else:
        try:
            wdoc = json.loads(marker.read_text(encoding="utf-8"))
            if (
                isinstance(wdoc, dict)
                and type(wdoc.get("schema_version")) is int
                and type(wdoc.get("schema_version")) is int and wdoc["schema_version"] in (1, 2)
                and isinstance(wdoc.get("workspace_id"), str)
                and wdoc["workspace_id"].strip()
            ):
                ws_root = cand
                ws_valid = True
            else:
                ws_err = "INVALID_WORKSPACE_JSON_SCHEMA"
        except Exception as exc:
            ws_err = f"CORRUPT_WORKSPACE_JSON:{exc}"
    if ws_err:
        issues.append(ws_err)
        next_steps.append("Run from UNTW repo root or pass --workspace <path> (Class 0 bootstrap fallback).")

    default_str = str(DEFAULT_ROOT)
    if not sys.path or sys.path[0] != default_str:
        sys.path.insert(0, default_str)
    try:
        from core import __version__ as _untw_ver
    except Exception:
        _untw_ver = "unknown"

    helper_map = {
        "batch": "core.workflow.helpers.batch",
        "integrity": "core.workflow.helpers.integrity",
        "patch": "core.workflow.helpers.guarded_patch",
        "export": "core.workflow.helpers.export",
        "radar": "core.workflow.helpers.radar",
        "publish": "core.workflow.publishers.hako",
    }
    helper_imports: dict[str, str] = {}
    for h_key, mod_name in helper_map.items():
        try:
            importlib.import_module(mod_name)
            helper_imports[h_key] = "ok"
        except Exception as exc:
            helper_imports[h_key] = f"error:{type(exc).__name__}:{exc}"
            issues.append(f"HELPER_IMPORT_FAILED:{h_key}")

    sys_versions_ok = False
    upgrade_journal_pending = False
    novels_report: list[dict[str, object]] = []
    legacy = []
    preloaded_novels: dict[str, dict[str, object]] = {}
    if ws_root is not None:
        ws_real = os.path.realpath(str(ws_root))
        sp = ws_root / "core" / "shared" / "system_patches"
        sv_f = sp / "SYSTEM_VERSIONS.json"
        sys_versions_ok = (not _is_reparse_or_symlink_safe(sp)) and (not _is_reparse_or_symlink_safe(sv_f)) and sv_f.is_file() and _is_within_real(sv_f, ws_real)
        if not sys_versions_ok:
            issues.append("MISSING_SYSTEM_VERSIONS_JSON")
        pend_dir = sp / "pending"
        if not _is_reparse_or_symlink_safe(pend_dir) and pend_dir.is_dir() and _is_within_real(pend_dir, ws_real):
            try:
                p_items = [p for p in pend_dir.iterdir() if not _is_reparse_or_symlink_safe(p) and p.is_file() and _is_within_real(p, ws_real)]
            except OSError as exc:
                p_items = []
                issues.append(f"DIAGNOSE_IO_ERROR:pending:{exc}")
            upgrade_journal_pending = any(p.name.endswith("journal.json") for p in p_items)
            if upgrade_journal_pending:
                issues.append("UPGRADE_JOURNAL_PENDING")
                next_steps.append("Run 'python -B untw.py integrity upgrade-recover --patch-id <id> --json'.")
        novels_dir = ws_root / "novels"
        if not _is_reparse_or_symlink_safe(novels_dir) and novels_dir.is_dir() and _is_within_real(novels_dir, ws_real):
            try:
                novel_dirs = sorted(novels_dir.iterdir())
            except OSError as exc:
                novel_dirs = []
                issues.append(f"DIAGNOSE_IO_ERROR:novels:{exc}")
            for nd in novel_dirs:
                if _is_reparse_or_symlink_safe(nd) or not nd.is_dir() or nd.name == "_template" or not _is_within_real(nd, ws_real):
                    continue
                if novel_filter and nd.name.casefold() != novel_filter.casefold():
                    continue
                nd_real = os.path.realpath(str(nd))
                master_ver: int | None = None
                fgen_val: int | None = None
                life_val: str | None = None
                prof_ok = False
                prof_doc: dict | None = None
                master_ok = False
                master_doc: dict | None = None
                auth_err = False
                try:
                    from core.workflow.helpers import _common as store
                    try:
                        mp = store.assert_no_junction_escape(nd / "MASTER_GLOSSARY.json", nd)
                        mdoc = store.read_json_file(mp)
                        if isinstance(mdoc, dict):
                            master_ok = True
                            master_doc = mdoc
                            sv = mdoc.get("schema_version")
                            if type(sv) is int and sv in (1, 2):
                                master_ver = sv
                            else:
                                auth_err = True
                            if mdoc.get("novel_id") != nd.name:
                                auth_err = True
                        else:
                            auth_err = True
                    except (OSError, ValueError, AttributeError, store.UNTWError):
                        auth_err = True
                    try:
                        pp = store.assert_no_junction_escape(nd / "NOVEL_PROFILE.json", nd)
                        pdoc = store.read_json_file(pp)
                        if isinstance(pdoc, dict):
                            prof_ok = True
                            prof_doc = pdoc
                            psv = pdoc.get("schema_version")
                            if not (type(psv) is int and psv in (1, 2)):
                                auth_err = True
                            if pdoc.get("novel_id") != nd.name:
                                auth_err = True
                            fg = pdoc.get("foundation_gen")
                            if type(fg) is int and fg >= 1:
                                fgen_val = fg
                            ls = pdoc.get("lifecycle_status")
                            if isinstance(ls, str) and ls.strip():
                                life_val = ls
                        else:
                            auth_err = True
                    except (OSError, ValueError, AttributeError, store.UNTWError):
                        auth_err = True
                    if master_ok and type(master_doc.get("schema_version")) is int and master_doc.get("schema_version") == 1 and master_doc.get("novel_id") == nd.name:
                        prof_matches = prof_ok and prof_doc.get("novel_id") == nd.name
                        if not prof_matches or prof_doc.get("lifecycle_status") not in ("completed", "archived"):
                            legacy.append((prof_doc.get("display_title") if prof_matches else None) or nd.name)
                except Exception:
                    auth_err = True
                preloaded_novels[nd.name] = {
                    "profile_ok": prof_ok,
                    "profile": prof_doc,
                    "master_ok": master_ok,
                    "master": master_doc,
                }
                issues.extend(_novel_issues(nd, preloaded_novels[nd.name]))
                wal_intents: list[Path] = []
                wal_unverified = False
                hist_dirs: list[Path] = []
                nhist = nd / "history"
                if nhist.exists() or nhist.is_symlink():
                    if _is_reparse_or_symlink_safe(nhist) or not nhist.is_dir() or not _is_within_real(nhist, nd_real):
                        wal_unverified = True
                        issues.append(f"UNSAFE_WAL_DIR_LINK:{nd.name}:history")
                    else:
                        hist_dirs.append(nhist)
                batches_d = nd / "batches"
                if batches_d.exists() or batches_d.is_symlink():
                    if _is_reparse_or_symlink_safe(batches_d) or not batches_d.is_dir() or not _is_within_real(batches_d, nd_real):
                        wal_unverified = True
                        issues.append(f"UNSAFE_WAL_DIR_LINK:{nd.name}:batches")
                    else:
                        try:
                            b_children = sorted(batches_d.iterdir())
                        except OSError as exc:
                            b_children = []
                            wal_unverified = True
                            issues.append(f"DIAGNOSE_IO_ERROR:{nd.name}:batches:{exc}")
                        for bdir in b_children:
                            if bdir.name.casefold() in {".gitkeep", "desktop.ini"}:
                                try:
                                    st = bdir.lstat()
                                    if (stat.S_ISREG(st.st_mode) and st.st_nlink == 1
                                            and not getattr(st, "st_file_attributes", 0) & 1024):
                                        continue
                                except OSError as exc:
                                    issues.append(f"DIAGNOSE_IO_ERROR:{nd.name}:batches/{bdir.name}:{exc}")
                                wal_unverified = True
                                issues.append(f"UNSAFE_WAL_DIR_LINK:{nd.name}:batches/{bdir.name}")
                                continue
                            if _is_reparse_or_symlink_safe(bdir) or not bdir.is_dir() or not _is_within_real(bdir, nd_real):
                                wal_unverified = True
                                issues.append(f"UNSAFE_WAL_DIR_LINK:{nd.name}:batches/{bdir.name}")
                                continue
                            bhist = bdir / "history"
                            if bhist.exists() or bhist.is_symlink():
                                if _is_reparse_or_symlink_safe(bhist) or not bhist.is_dir() or not _is_within_real(bhist, nd_real):
                                    wal_unverified = True
                                    issues.append(f"UNSAFE_WAL_DIR_LINK:{nd.name}:batches/{bdir.name}/history")
                                else:
                                    hist_dirs.append(bhist)
                for hdir in hist_dirs:
                    try:
                        ip_list = sorted(hdir.glob("intent_*.json"))
                    except OSError as exc:
                        wal_unverified = True
                        issues.append(f"DIAGNOSE_IO_ERROR:{nd.name}:history:{exc}")
                        continue
                    for ip in ip_list:
                        if _is_reparse_or_symlink_safe(ip) or not ip.is_file() or not _is_within_real(ip, nd_real):
                            wal_unverified = True
                            issues.append(f"UNSAFE_WAL_FILE_LINK:{nd.name}:{ip.name}")
                            continue
                        wal_intents.append(ip)
                if wal_intents:
                    issues.append(f"PENDING_WAL_INTENTS:{nd.name}:{len(wal_intents)}")
                    next_steps.append(f"Run 'python -B untw.py batch recover --novel {nd.name} --intent <filename> --json' only after checking the unfinished write and its authorization.")
                if auth_err:
                    issues.append(f"CHECK_NOVEL_AUTHORITY:{nd.name}")
                novels_report.append({
                    "novel_id": nd.name,
                    "pending_wal_intents": None if wal_unverified else len(wal_intents),
                    "master_version": master_ver,
                    "foundation_gen": fgen_val,
                    "lifecycle_status": life_val,
                })

    pending_upgrades = {
        "legacy_master_novels": [],
        "legacy_config": [],
        "suggested_action": None,
        "current_foundation_gen": None,
        "foundation_review_novels": [],
    }
    if ws_valid and ws_root is not None:
        try:
            from core.workflow.helpers import integrity as _integ
            pending_upgrades = _integ._scan_pending_upgrades(
                ws_root, novel_filter=novel_filter, preloaded=preloaded_novels
            )
        except Exception:
            issues.append("PENDING_UPGRADES_SCAN_UNAVAILABLE")

    status = "OK" if not issues else ("ERROR" if (not py_supported or not ws_valid or any(v != "ok" for v in helper_imports.values())) else "WARN")
    payload = {
        "status": status,
        "read_only": True,
        "operation": "untw.diagnose",
        "untw_version": _untw_ver,
        "python_version": py_ver,
        "python_supported": py_supported,
        "platform": sys.platform,
        "workspace_root": str(ws_root) if ws_root is not None else str(cand),
        "workspace_valid": ws_valid,
        "system_versions_present": sys_versions_ok,
        "upgrade_recovery_pending": upgrade_journal_pending,
        "helper_imports": helper_imports,
        "novels": novels_report,
        "legacy_novels": legacy,
        "pending_upgrades": pending_upgrades,
        "issues": issues,
        "recommended_next_steps": next_steps,
    }
    if as_json:
        sys.stdout.write(json.dumps(payload, ensure_ascii=False, indent=2) + "\n")
    else:
        sys.stdout.write(f"UNTW diagnose [{status}] (read-only) | UNTW v{_untw_ver} | Python {py_ver} | workspace_valid={ws_valid} | issues={len(issues)}\n")
        for iss in issues:
            sys.stdout.write(f"  - ISSUE: {iss}\n")
        for step in next_steps:
            sys.stdout.write(f"  - NEXT:  {step}\n")
    return 0 if status != "ERROR" else 2


def hydrate(argv):
    import argparse, hashlib, stat, subprocess, zipfile
    parser = argparse.ArgumentParser(prog="untw.py hydrate")
    for key in ("zip","target-dir","live-system-versions"):
        parser.add_argument("--"+key,required=True,type=Path)
    parser.add_argument("--json",action="store_true")
    opt = parser.parse_args(argv)
    target = opt.target_dir.absolute()
    try:
        trusted = opt.live_system_versions.read_bytes()
        manifest = json.loads(trusted)
        files = manifest["tracked_files"].copy()
        if any(name.split("/")[0].casefold() == "user_config" or
               name.casefold() == "core/workspace.json" for name in files):
            raise ValueError("Workspace state is not part of the hydration cache")
        digest = lambda data: hashlib.sha256(data).hexdigest()
        files["core/shared/system_patches/SYSTEM_VERSIONS.json"] = {"bytes":len(trusted),"sha256":digest(trusted)}
        meta = "_CORE_HYDRATION_META.json"
        if any(p.is_symlink() or getattr(os.path,"isjunction",lambda _:False)(p) for p in (target,*target.parents)) or (target.exists() and any(target.iterdir())):
            raise ValueError("Choose an empty local directory")
        target = target.resolve()
        with zipfile.ZipFile(opt.zip) as z:
            if "untw.py" not in files or "core/workflow/helpers/integrity.py" not in files:
                raise ValueError("Incomplete Core manifest")
            names = z.namelist()
            if set(names)!=set(files)|{meta} or len(names)!=len(set(x.casefold() for x in names)):
                raise ValueError("Wrong archive members")
            for info in z.infolist():
                name = info.filename
                if (any(k in ("",".","..") or k.endswith((" ",".")) for k in name.split("/"))
                    or "\\" in name or ":" in name or stat.S_ISLNK(info.external_attr >> 16)
                    or info.file_size > 64*1024*1024):
                    raise ValueError("Unsafe archive member")
                if name==meta:
                    expected = dict(schema_version=1, workspace_kind="UNTW", rules_version=manifest["rules_version"],
                                    system_versions_sha256=digest(trusted), files=files, tracked_count=len(files)-1,
                                    extra_count=1,total_files=len(files),raw_total_bytes=sum(f["bytes"] for f in files.values()))
                    if json.loads(z.read(info)) != expected:
                        raise ValueError("Mixed generation")
                elif info.file_size!=files[name]["bytes"] or digest(z.read(info))!=files[name]["sha256"]:
                    raise ValueError(f"Content drift: {name}")
            target.mkdir(parents=True,exist_ok=True)
            for name in files:
                path = target/name
                path.parent.mkdir(parents=True,exist_ok=True)
                if path.resolve()!=path or not path.is_relative_to(target):
                    raise ValueError("Unsafe output")
                with path.open("xb") as stream:
                    stream.write(z.read(name))
        return subprocess.run([sys.executable,"-B",str(target/"untw.py"),"integrity","core-hydration-zip",
            "--action","check-live-manifest","--live-system-versions",str(opt.live_system_versions.resolve()),"--json"],
            cwd=target,env={**os.environ,"UNTW_ROOT":str(target)}).returncode
    except (OSError,KeyError,TypeError,ValueError,RuntimeError,zipfile.BadZipFile) as exc:
        if opt.json:
            print(json.dumps(dict(status="ERROR",code="HYDRATION_REJECTED",message=str(exc))))
        else:
            print("HYDRATION_REJECTED",exc,file=sys.stderr)
        return 2


def _novel_issues(nd, preloaded=None):
    junction = getattr(os.path,"isjunction",lambda p: bool(getattr(p.lstat(),"st_file_attributes",0)&1024))
    try:
        from core.workflow.helpers._common import drive_issues
    except ImportError:
        yield f"CHECK_PROJECT:{nd.name}"
        return
    if nd.is_symlink() or junction(nd):
        return
    try:
        style = nd / "CANON_STYLE.md"
        if style.is_file() and not style.is_symlink() and not junction(style):
            size = style.stat().st_size
            if size > 8192:
                yield f"CANON_STYLE_LARGE:{nd.name}:{size}"
        yield from drive_issues(nd, preloaded=preloaded)
        batches = nd/"batches"
        if batches.is_dir() and not batches.is_symlink() and not junction(batches):
            for folder in batches.iterdir():
                state = folder/"BATCH_STATE.json"
                if folder.is_symlink() or junction(folder) or not folder.is_dir() or state.is_symlink():
                    continue
                try:
                    info = json.loads(state.read_bytes()) if state.is_file() else {}
                    yield from (f"{issue.split(':',1)[0]}:{nd.name}/{issue.split(':',1)[1]}"
                                for issue in drive_issues(folder, info))
                except (OSError,ValueError,AttributeError):
                    yield f"CHECK_PROJECT:{nd.name}/{folder.name}"
    except (OSError,ValueError,AttributeError):
        yield f"CHECK_PROJECT:{nd.name}"


def main(argv: list[str] | None = None) -> int:
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            try:
                stream.reconfigure(encoding="utf-8", errors="replace")
            except Exception:
                pass

    command = list(sys.argv[1:] if argv is None else argv)
    if command[:1]==["hydrate"]:
        return hydrate(command[1:])
    # The Core archive deliberately omits the project marker. Only this read-only
    # parity check is meaningful before retrieving the independent workspace.
    if (len(command)==7 and command[:5]==["integrity","core-hydration-zip","--action",
            "check-live-manifest","--live-system-versions"] and command[-1]=="--json"
            and not (DEFAULT_ROOT/"core/WORKSPACE.json").exists()
            and (DEFAULT_ROOT/"core/workflow/helpers/integrity.py").is_file()):
        from core.workflow.helpers import integrity
        try:
            result = integrity.check_live_manifest_parity(DEFAULT_ROOT,live_system_versions_path=Path(command[5]))
        except (OSError,ValueError,integrity.c.UNTWError) as exc:
            print("HYDRATION_REJECTED",exc,file=sys.stderr)
            return 2
        print(json.dumps(result))
        return 0
    if not (Path(__file__).parent/"core/workflow/helpers/integrity.py").is_file() and not any(
            (Path(folder)/"core/workflow/helpers/integrity.py").is_file() for folder in sys.path if folder):
        print("CORE_NOT_HYDRATED: python -B untw.py hydrate --zip FILE --target-dir DIR --live-system-versions MANIFEST",file=sys.stderr)
        return 2
    os.environ["GIT_TERMINAL_PROMPT"] = "0"
    env_val = os.environ.get("UNTW_ROOT")
    args = list(sys.argv[1:] if argv is None else argv)
    if args and args[0] == "diagnose":
        return _run_diagnose(args[1:], env_val)
    env_root: Path | None = None
    if env_val is not None and env_val != "":
        env_root = Path(env_val).resolve()
        _validate_workspace_marker(env_root, f"UNTW_ROOT={env_val!r}")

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
        "publish": "core.workflow.publishers.hako",
    }
    if group not in {"lint", "bridges", "upgrade"} and group not in helper_map:
        sys.stderr.write(f"ERROR: Unknown UNTW command group {group!r}. Run 'python untw.py --help'.\n")
        return 2

    def _strip_flag(argv_list: list[str], flag: str) -> list[str]:
        out_l: list[str] = []
        i = 0
        while i < len(argv_list):
            tok = argv_list[i]
            if tok == flag:
                i += 2
                continue
            if tok.startswith(flag + "="):
                i += 1
                continue
            out_l.append(tok)
            i += 1
        return out_l

    root: Path | None
    target_flag = "--root" if group in {"lint", "bridges"} else "--workspace"
    explicit_cli = _extract_cli_path_arg(rest, target_flag)
    if is_sub_help:
        root = None
    elif explicit_cli is not None:
        if not explicit_cli.strip():
            sys.stderr.write(f"ERROR: {target_flag} requires a non-empty workspace path.\n")
            return 2
        cand = Path(explicit_cli).resolve()
        if _is_site_packages_path(cand):
            sys.stderr.write(
                f"ERROR: {target_flag}={explicit_cli!r} resolves to Python site-packages, not a full UNTW workspace.\n"
            )
            return 2
        root = cand if cand.is_dir() else None
        if root is not None:
            rest = _strip_flag(rest, target_flag)
    elif env_root is not None:
        root = env_root
    else:
        root = resolve_untw_root()

    if root is not None:
        warn_if_long_windows_path(root)

    default_str = str(DEFAULT_ROOT)
    if not sys.path or sys.path[0] != default_str:
        sys.path.insert(0, default_str)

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

    if group == "upgrade":
        mod = importlib.import_module("core.workflow.helpers.integrity")
        pre_flags: list[str] = []
        if root is not None and not _has_cli_flag(rest, "--workspace") and not is_sub_help:
            pre_flags.extend(["--workspace", str(root)])
        up_tail: list[str] = []
        for tok in rest:
            if tok == "--json":
                pre_flags.append("--json")
            else:
                up_tail.append(tok)
        up_rest = pre_flags + ["upgrade-zip"] + up_tail
        return int(mod.main(up_rest))

    mod_name = helper_map[group]
    if "--json" in rest and "--" not in rest:
        rest = ["--json", *[arg for arg in rest if arg != "--json"]]
    if root is not None and not _has_cli_flag(rest, "--workspace") and not is_sub_help:
        rest = ["--workspace", str(root)] + rest

    try:
        mod = importlib.import_module(mod_name)
    except Exception:
        if group == "integrity" and "upgrade-recover" in rest:
            import subprocess as _sp
            integ_py = (root or Path(__file__).resolve().parent) / "core" / "workflow" / "helpers" / "integrity.py"
            return int(_sp.run([sys.executable, "-B", str(integ_py), *rest], check=False).returncode)
        raise
    return int(mod.main(rest))


if __name__ == "__main__":
    raise SystemExit(main())
