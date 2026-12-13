#!/usr/bin/env python3
"""UNTW Integrity, Data-Egress Gate (P0-1), 8-Script 2-Stage Verifier, Lane B F5/F6 & Hardened Tier-3 (P0-3)."""

from __future__ import annotations

import importlib
import io
import json
import math
import os
import re
import shutil
import stat
import subprocess
import sys
import tempfile
import unicodedata
import zipfile
from pathlib import Path
from typing import Any

_REPO_ROOT = Path(__file__).resolve().parents[3]
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))


def _stdlib_emergency_untw_recover(argv: list[str]) -> int:
    """Stdlib-only emergency upgrade_zip recovery if _common.py is broken mid-upgrade.

    Enforces OS-local system lock, --patch-id check, full pre-write backup + live SHA validation,
    and post-rollback manifest verification before unlinking the swap journal.
    """
    import hashlib as _hl
    import tempfile as _tf

    ws = _REPO_ROOT
    as_json = "--json" in argv
    req_pid: str | None = None
    if "--workspace" in argv:
        wi = argv.index("--workspace")
        if wi + 1 < len(argv):
            ws = Path(argv[wi + 1]).resolve()
    if "--patch-id" in argv:
        pi = argv.index("--patch-id")
        if pi + 1 < len(argv):
            req_pid = str(argv[pi + 1]).strip()

    ws_real = os.path.realpath(str(ws))
    ws_norm = os.path.normcase(ws_real) if os.name == "nt" else ws_real
    lock_dir = Path(_tf.gettempdir()) / f"untw_locks_{_hl.sha256(ws_norm.encode('utf-8')).hexdigest()[:12]}"
    lock_dir.mkdir(parents=True, exist_ok=True)
    lock_p = lock_dir / "system.lock"
    lfd = os.open(str(lock_p), os.O_CREAT | os.O_RDWR)
    locked = False
    try:
        if os.name == "nt":
            import msvcrt as _ms
            try:
                os.lseek(lfd, 0, os.SEEK_SET)
                _ms.locking(lfd, _ms.LK_NBLCK, 1)
                locked = True
            except OSError:
                sys.stderr.write("ERROR [LOCK_BUSY]: Could not acquire OS-local system lock for emergency recovery.\n")
                return 4
        else:
            import fcntl as _fc
            try:
                _fc.flock(lfd, _fc.LOCK_EX | _fc.LOCK_NB)
                locked = True
            except OSError:
                sys.stderr.write("ERROR [LOCK_BUSY]: Could not acquire OS-local system lock for emergency recovery.\n")
                return 4

        sys_dir = ws / "core" / "shared" / "system_patches"
        jp = sys_dir / "pending" / ".tier3_swap_journal.json"
        if not jp.is_file():
            out = {"status": "NOOP", "emergency_stdlib": True, "message": "No pending swap journal."}
            sys.stdout.write((json.dumps(out, indent=2) if as_json else "[NOOP] No pending swap journal.") + "\n")
            return 0
        journal = json.loads(jp.read_text(encoding="utf-8"))
        pid = str(journal.get("patch_id") or "")
        if req_pid and req_pid != pid:
            sys.stderr.write(f"ERROR [TIER3_PATCH_ID_MISMATCH]: Requested {req_pid!r} != journal {pid!r}.\n")
            return 5
        bdir = sys_dir / "backups" / pid
        changes = list(journal.get("changes", []))

        # Phase 1: Validate 100% of paths, live SHAs, and backup SHAs BEFORE mutating ANY file!
        prepared_ops: list[tuple[str, Path, bytes | None, str | None]] = []
        ws_rp = Path(ws_real)
        for chg in reversed(changes):
            rel = str(chg.get("target_relpath", "")).replace("\\", "/")
            if not rel or rel.startswith("/") or ".." in Path(rel).parts:
                sys.stderr.write(f"ERROR [PATH_CONTAINMENT_VIOLATION]: Unsafe journal path {rel!r}\n")
                return 5
            dest = (ws_rp / rel).resolve()
            try:
                dest.relative_to(ws_rp)
            except ValueError:
                sys.stderr.write(f"ERROR [PATH_CONTAINMENT_VIOLATION]: Journal path escapes workspace {rel!r}\n")
                return 5
            base_sha = chg.get("base_sha256")
            res_sha = chg.get("result_sha256")
            if dest.is_file():
                live_sha = _hl.sha256(dest.read_bytes()).hexdigest()
                allowed = {s for s in (base_sha, res_sha) if s}
                if allowed and live_sha not in allowed:
                    sys.stderr.write(f"ERROR [TARGET_MODIFIED_SINCE_APPLY]: Refusing to overwrite modified {rel}\n")
                    return 5
            if chg.get("existed_before"):
                bak = bdir / str(chg.get("backup_name") or "")
                if not bak.is_file():
                    if dest.is_file() and _hl.sha256(dest.read_bytes()).hexdigest() == base_sha:
                        prepared_ops.append((rel, dest, None, base_sha))
                        continue
                    sys.stderr.write(f"ERROR [TIER3_BACKUP_MISSING]: {rel}\n")
                    return 6
                raw = bak.read_bytes()
                if _hl.sha256(raw).hexdigest() != base_sha:
                    sys.stderr.write(f"ERROR [TIER3_BACKUP_CORRUPT]: {rel}\n")
                    return 6
                prepared_ops.append((rel, dest, raw, base_sha))
            else:
                prepared_ops.append((rel, dest, None, None))

        sv_p = sys_dir / "SYSTEM_VERSIONS.json"
        sv_existed = bool(journal.get("sv_existed_before", True))
        sv_base = journal.get("sv_base_sha256")
        sv_res = journal.get("sv_result_sha256")
        if sv_p.is_file():
            live_sv_sha = _hl.sha256(sv_p.read_bytes()).hexdigest()
            allowed_sv = {s for s in (sv_base, sv_res) if s}
            if allowed_sv and live_sv_sha not in allowed_sv:
                sys.stderr.write("ERROR [TARGET_MODIFIED_SINCE_APPLY]: SYSTEM_VERSIONS.json modified externally.\n")
                return 5
        sv_raw: bytes | None = None
        if sv_existed:
            sv_bak = bdir / "SYSTEM_VERSIONS.json.bak"
            if not sv_bak.is_file():
                if not (sv_p.is_file() and _hl.sha256(sv_p.read_bytes()).hexdigest() == sv_base):
                    sys.stderr.write("ERROR [TIER3_BACKUP_MISSING]: SYSTEM_VERSIONS.json.bak\n")
                    return 6
            else:
                sv_raw = sv_bak.read_bytes()
                if _hl.sha256(sv_raw).hexdigest() != sv_base:
                    sys.stderr.write("ERROR [TIER3_BACKUP_CORRUPT]: SYSTEM_VERSIONS.json.bak\n")
                    return 6

        # Phase 2: All backups & live SHAs verified -> perform atomic rollback
        for rel, dest, raw, expected_sha in prepared_ops:
            if raw is not None:
                dest.parent.mkdir(parents=True, exist_ok=True)
                tmp = dest.with_name(f".{dest.name}.emg_tmp")
                tmp.write_bytes(raw)
                os.replace(tmp, dest)
            elif expected_sha is None and dest.is_file():
                dest.unlink()
        if sv_existed and sv_raw is not None:
            tmp_sv = sv_p.with_name(".SYSTEM_VERSIONS.json.emg_tmp")
            tmp_sv.write_bytes(sv_raw)
            os.replace(tmp_sv, sv_p)
        elif not sv_existed and sv_p.is_file():
            sv_p.unlink()

        # Phase 3: Verify post-rollback tracked manifest BEFORE unlinking swap journal
        if sv_p.is_file():
            sv_doc = json.loads(sv_p.read_text(encoding="utf-8"))
            for trel, meta in (sv_doc.get("tracked_files") or {}).items():
                tp = (ws_rp / trel).resolve()
                if not tp.is_file() or _hl.sha256(tp.read_bytes()).hexdigest() != meta.get("sha256"):
                    sys.stderr.write(f"ERROR [POST_ROLLBACK_MANIFEST_DRIFT]: {trel}\n")
                    return 5

        jp.unlink()
        out = {"status": "RECOVERED_ROLLED_BACK", "emergency_stdlib": True, "patch_id": pid}
        sys.stdout.write((json.dumps(out, indent=2) if as_json else f"[OK] Emergency rolled back {pid}") + "\n")
        return 0
    finally:
        if locked:
            try:
                if os.name == "nt":
                    import msvcrt as _ms
                    os.lseek(lfd, 0, os.SEEK_SET)
                    _ms.locking(lfd, _ms.LK_UNLCK, 1)
                else:
                    import fcntl as _fc
                    _fc.flock(lfd, _fc.LOCK_UN)
            except OSError:
                pass
        os.close(lfd)


try:
    from core.workflow.helpers import _common as c  # noqa: E402
    from core.workflow.helpers import _os_lock  # noqa: E402
    from core.workflow.tests import validate_schemas as vs  # noqa: E402
except Exception:
    if __name__ == "__main__" and "system-recover" in sys.argv[1:]:
        raise SystemExit(_stdlib_emergency_untw_recover(sys.argv[1:]))
    raise

HAN_RE = re.compile(r"[\u4e00-\u9fff\u3400-\u4dbf]")
KANA_RE = re.compile(r"[\u3040-\u30ff\u31f0-\u31ff]")
HANGUL_RE = re.compile(r"[\uac00-\ud7af\u1100-\u11ff\u3130-\u318f]")
LATIN_RE = re.compile(r"[A-Za-z\u00C0-\u024F\u1E00-\u1EFF]")
CYRILLIC_RE = re.compile(r"[\u0400-\u04FF]")
THAI_RE = re.compile(r"[\u0E00-\u0E7F]")
ARABIC_RE = re.compile(r"[\u0600-\u06FF\u0750-\u077F\u08A0-\u08FF]")
DEVANAGARI_RE = re.compile(r"[\u0900-\u097F]")
ARABIC_TASHKEEL_RE = re.compile(r"[\u064B-\u065F\u0670]")
BRACKET_TAG_RE = re.compile(r"\[[^\]\n]{1,120}\]")

_SCRIPT_TO_KEY = {
    "cjk_han": "han",
    "japanese": "kana",
    "hangul": "hangul",
    "latin": "latin",
    "cyrillic": "cyrillic",
    "thai": "thai",
    "arabic": "arabic",
    "devanagari": "devanagari",
}

_TIER3_STUB_RE = re.compile(r"(?:\[\[FILL:|\bTODO\s*:|\bFIXME\s*:|\bTBD\s*:)")

# In-process-only anti-recursion guard set strictly by the spawned staging dry-run wrapper.
# Never read from environment variables (blocks external UNTW_TIER3_DRY_RUN=1 bypasses).
_IN_STAGING_UNITTEST_EVAL = False


# ---------------------------------------------------------------------------
# P0-1: Data-Egress Gate (Offline Code-Enforced Consent Check)
# ---------------------------------------------------------------------------

_EGRESS_RESERVED_NAMES = frozenset({
    "WORKFLOW_FEEDBACK_QUEUE.jsonl",
    "QA_LEDGER.jsonl",
    "egress_consent.json",
    "slice_manifest.json",
    "W3_MANIFEST.json",
    "review_pkg_manifest.json",
})


def _is_safe_relpath(raw: str) -> bool:
    if not isinstance(raw, str) or not raw.strip():
        return False
    s = raw.strip()
    if "\x00" in s or ":" in s or s.startswith(("/", "\\")):
        return False
    norm = s.replace("\\", "/")
    p = Path(norm)
    if p.is_absolute() or not p.parts or any(part in {"..", ""} for part in p.parts):
        return False
    return True


def _path_is_within(child: Path, parent: Path) -> bool:
    try:
        c_nc = os.path.normcase(os.path.realpath(child))
        p_nc = os.path.normcase(os.path.realpath(parent))
        return os.path.commonpath([c_nc, p_nc]) == p_nc
    except ValueError:
        return False


def verify_egress_consent_for_files(
    novel_dir: Path,
    novel_id: str,
    service: str,
    target_files: list[Path],
) -> tuple[dict[str, Any], str, list[tuple[str, bytes, str]]]:
    staging_raw = novel_dir / "staging"
    if c.is_reparse_or_symlink(staging_raw):
        raise c.UNTWError(c.EXIT_CONFLICT, "PATH_CONTAINMENT_VIOLATION", f"Novel staging/ cannot be a symlink/junction: {staging_raw}")
    staging_root = c.assert_no_junction_escape(staging_raw, novel_dir)
    consent_path = c.assert_no_junction_escape(staging_root / "egress_consent.json", novel_dir)
    if not consent_path.is_file():
        raise c.UNTWError(
            c.EXIT_GATE_BLOCKED,
            "EGRESS_CONSENT_REQUIRED",
            f"Missing explicit Data-Egress consent receipt at {consent_path}. Cloud upload/staging blocked.",
        )
    consent_raw = c.read_bytes_strict(consent_path)
    consent_sha = c.sha256_bytes(consent_raw)
    try:
        consent_text = consent_raw.decode("utf-8", errors="strict")
    except UnicodeDecodeError as exc:
        raise c.UNTWError(c.EXIT_IO, "UTF8_DECODE_ERROR", f"Invalid UTF-8 in {consent_path}: {exc}") from exc
    if "\ufffd" in consent_text:
        raise c.UNTWError(c.EXIT_IO, "REPLACEMENT_CHAR_ERROR", f"U+FFFD found in {consent_path}")
    receipt = vs.strict_json_loads(consent_text)
    errs = vs.validate_document("EGRESS_CONSENT", receipt)
    if errs:
        raise c.UNTWError(c.EXIT_USAGE, "SCHEMA_ERROR", f"{consent_path.name}: {errs[0]}", {"errors": errs})
    if receipt["novel_id"] != novel_id or receipt.get("approved") is not True:
        raise c.UNTWError(
            c.EXIT_GATE_BLOCKED,
            "EGRESS_CONSENT_REQUIRED",
            "Data-Egress consent receipt is not approved for this novel.",
        )
    if receipt["service"] != service:
        raise c.UNTWError(
            c.EXIT_GATE_BLOCKED,
            "EGRESS_SCOPE_MISMATCH",
            f"Consent service mismatch: receipt allows {receipt['service']!r}, requested {service!r}.",
        )

    allowed_map: dict[str, str] = {}
    for entry in receipt["allowed_files"]:
        rel_norm = Path(entry["relpath"].replace("\\", "/")).as_posix()
        allowed_map[rel_norm] = entry["sha256"]

    verified: list[dict[str, str]] = []
    snapshots: list[tuple[str, bytes, str]] = []
    nd_real = Path(os.path.realpath(novel_dir))
    for tf in target_files:
        resolved = c.assert_no_junction_escape(tf, novel_dir)
        if not resolved.is_file():
            raise c.UNTWError(c.EXIT_IO, "EGRESS_FILE_MISSING", f"Requested egress file missing: {resolved}")
        rel = resolved.relative_to(nd_real).as_posix()
        if rel not in allowed_map:
            raise c.UNTWError(
                c.EXIT_GATE_BLOCKED,
                "EGRESS_SCOPE_MISMATCH",
                f"File {rel!r} is NOT in allowed_files of egress_consent.json.",
            )
        raw_bytes = c.read_bytes_strict(resolved)
        live_sha = c.sha256_bytes(raw_bytes)
        if live_sha != allowed_map[rel]:
            raise c.UNTWError(
                c.EXIT_GATE_BLOCKED,
                "EGRESS_SCOPE_MISMATCH",
                f"SHA-256 drift detected on {rel!r}: expected {allowed_map[rel]}, live {live_sha}.",
            )
        verified.append({"relpath": rel, "sha256": live_sha})
        snapshots.append((rel, raw_bytes, live_sha))
    return {"status": "OK", "service": service, "novel_id": novel_id, "verified_files": verified}, consent_sha, snapshots


def cmd_check_egress_consent(args: Any, workspace: Path) -> dict[str, Any]:
    nd = c.get_novel_dir(workspace, args.novel)
    targets = [c.check_input_path(f, workspace, novel_id=args.novel, allowed_root=nd) for f in args.files]

    def _run_egress() -> dict[str, Any]:
        res, consent_sha, snapshots = verify_egress_consent_for_files(nd, args.novel, args.service, targets)
        staging_raw = nd / "staging"
        if c.is_reparse_or_symlink(staging_raw):
            raise c.UNTWError(c.EXIT_CONFLICT, "PATH_CONTAINMENT_VIOLATION", f"Novel staging/ cannot be a symlink/junction: {staging_raw}")
        staging_root = c.assert_no_junction_escape(staging_raw, nd)

        # Pre-validate ALL output paths BEFORE any delete or write!
        chunks_dir: Path | None = None
        if args.stage_chunks_dir:
            chunks_dir = c.check_input_path(args.stage_chunks_dir, workspace, novel_id=args.novel, allowed_root=staging_root)
            if os.path.normcase(os.path.realpath(chunks_dir)) == os.path.normcase(os.path.realpath(staging_root)):
                raise c.UNTWError(
                    c.EXIT_USAGE,
                    "EGRESS_STAGE_DIR_INVALID",
                    "--stage-chunks-dir must point to a dedicated subdirectory inside staging/, not staging/ itself.",
                )
            if chunks_dir.exists() or os.path.islink(chunks_dir):
                if c.is_reparse_or_symlink(chunks_dir) or not chunks_dir.is_dir():
                    raise c.UNTWError(c.EXIT_CONFLICT, "PATH_CONTAINMENT_VIOLATION", f"--stage-chunks-dir is not a clean directory: {chunks_dir}")
            for t in targets:
                if _path_is_within(t, chunks_dir):
                    raise c.UNTWError(
                        c.EXIT_CONFLICT,
                        "EGRESS_STAGE_OVERLAPS_INPUT",
                        f"--stage-chunks-dir {chunks_dir} overlaps consented input file {t}; choose a disjoint staging subdirectory.",
                    )

        bind_path: Path | None = None
        if args.write_binding:
            bind_path = c.check_input_path(args.write_binding, workspace, novel_id=args.novel, allowed_root=staging_root)
            if bind_path.name in _EGRESS_RESERVED_NAMES:
                raise c.UNTWError(
                    c.EXIT_CONFLICT,
                    "EGRESS_BINDING_OVERWRITES_PROTECTED",
                    f"--write-binding cannot overwrite reserved workflow file: {bind_path.name}",
                )
            for t in targets:
                if os.path.normcase(os.path.realpath(bind_path)) == os.path.normcase(os.path.realpath(t)):
                    raise c.UNTWError(
                        c.EXIT_CONFLICT,
                        "EGRESS_BINDING_OVERLAPS_INPUT",
                        "--write-binding cannot overwrite a consented source file.",
                    )
            if bind_path.is_dir():
                raise c.UNTWError(
                    c.EXIT_CONFLICT,
                    "EGRESS_BINDING_IS_DIRECTORY",
                    "--write-binding cannot target an existing directory.",
                )
            if chunks_dir is not None and (_path_is_within(bind_path, chunks_dir) or _path_is_within(chunks_dir, bind_path)):
                raise c.UNTWError(
                    c.EXIT_CONFLICT,
                    "EGRESS_BINDING_INSIDE_STAGE_DIR",
                    "--write-binding cannot overlap or be an ancestor of --stage-chunks-dir.",
                )

        existing_doc: dict[str, Any] = {}
        if bind_path is not None and bind_path.is_file():
            try:
                parsed_prev = vs.strict_json_loads(c.read_bytes_strict(bind_path).decode("utf-8"))
            except (OSError, ValueError, UnicodeDecodeError) as exc:
                raise c.UNTWError(
                    c.EXIT_IO,
                    "INVALID_EXISTING_EGRESS_BINDING",
                    f"Existing egress binding is unreadable or invalid JSON ({bind_path}): {exc}",
                ) from exc
            if not isinstance(parsed_prev, dict):
                raise c.UNTWError(
                    c.EXIT_IO,
                    "INVALID_EXISTING_EGRESS_BINDING",
                    f"Existing egress binding must be a JSON object: {bind_path}",
                )
            if parsed_prev.get("archived_bindings") is not None and not isinstance(parsed_prev.get("archived_bindings"), list):
                raise c.UNTWError(
                    c.EXIT_IO,
                    "INVALID_EXISTING_EGRESS_BINDING",
                    f"Existing egress binding has non-list archived_bindings: {bind_path}",
                )
            if parsed_prev.get("remote_sources") is not None and not isinstance(parsed_prev.get("remote_sources"), dict):
                raise c.UNTWError(
                    c.EXIT_IO,
                    "INVALID_EXISTING_EGRESS_BINDING",
                    f"Existing egress binding has non-object remote_sources: {bind_path}",
                )
            if parsed_prev.get("query_receipts") is not None and not isinstance(parsed_prev.get("query_receipts"), list):
                raise c.UNTWError(
                    c.EXIT_IO,
                    "INVALID_EXISTING_EGRESS_BINDING",
                    f"Existing egress binding has non-list query_receipts: {bind_path}",
                )
            prev_nid = parsed_prev.get("novel_id")
            prev_svc = parsed_prev.get("service")
            if (prev_nid is not None and prev_nid != args.novel) or (prev_svc is not None and prev_svc != args.service):
                raise c.UNTWError(
                    c.EXIT_CONFLICT,
                    "EGRESS_BINDING_SCOPE_CONFLICT",
                    f"Existing egress binding {bind_path} belongs to ({prev_nid!r}, {prev_svc!r}), refusing to overwrite with ({args.novel!r}, {args.service!r}). Use a separate binding file path.",
                )
            existing_doc = parsed_prev

        if chunks_dir is not None:
            if chunks_dir.is_dir():
                existing_entries = sorted(chunks_dir.iterdir(), key=lambda p: p.name)
                if existing_entries:
                    for entry in existing_entries:
                        if c.is_reparse_or_symlink(entry):
                            raise c.UNTWError(c.EXIT_CONFLICT, "PATH_CONTAINMENT_VIOLATION", f"Symlink/junction inside stage dir: {entry}")
                    if not getattr(args, "clean_stage", False):
                        raise c.UNTWError(
                            c.EXIT_CONFLICT,
                            "EGRESS_STAGE_DIR_NOT_EMPTY",
                            f"--stage-chunks-dir {chunks_dir} contains unapproved leftover entries; use a fresh directory or pass --clean-stage.",
                            {"existing_entries": [e.name for e in existing_entries[:50]]},
                        )
                    for cur_root, dirs, files in os.walk(chunks_dir, followlinks=False):
                        cp = Path(cur_root)
                        for nm in (*dirs, *files):
                            c.assert_no_junction_escape(cp / nm, chunks_dir)
                        for fn in files:
                            if fn in _EGRESS_RESERVED_NAMES:
                                raise c.UNTWError(
                                    c.EXIT_CONFLICT,
                                    "EGRESS_STAGE_CONTAINS_PROTECTED",
                                    f"Refusing to clean --stage-chunks-dir containing reserved workflow file: {fn}",
                                )
                    for entry in existing_entries:
                        if entry.is_dir():
                            shutil.rmtree(entry)
                        else:
                            entry.unlink()
            chunks_dir.mkdir(parents=True, exist_ok=True)
            basenames = [Path(rel).name for rel, _raw, _sha in snapshots]
            has_dup_basename = len({b.lower() for b in basenames}) != len(basenames)
            staged_targets: list[str] = []
            staged_manifest: list[dict[str, Any]] = []
            expected_staged_map: dict[str, tuple[str, int]] = {}
            for idx, (rel, raw_bytes, f_sha) in enumerate(snapshots):
                rel_dest = Path(rel) if has_dup_basename else Path(Path(rel).name)
                dest = c.assert_no_junction_escape(chunks_dir / rel_dest, chunks_dir)
                c.atomic_write_bytes(dest, raw_bytes, allowed_root=nd)
                staged_rel = rel_dest.as_posix()
                expected_staged_map[os.path.normcase(staged_rel)] = (f_sha, len(raw_bytes))
                res["verified_files"][idx]["staged_relpath"] = staged_rel
                staged_targets.append(staged_rel)
                staged_manifest.append(
                    {"relpath": rel, "staged_relpath": staged_rel, "sha256": f_sha, "bytes": len(raw_bytes)}
                )
            actual_entries = [p for p in chunks_dir.rglob("*") if p.is_file() or p.is_symlink()]
            actual_map: dict[str, tuple[str, int]] = {}
            for ap in actual_entries:
                if c.is_reparse_or_symlink(ap) or not ap.is_file():
                    raise c.UNTWError(c.EXIT_CONFLICT, "EGRESS_STAGE_DIR_CONTAMINATED", f"Non-regular file inside stage dir: {ap.name}")
                ap_rel = os.path.normcase(ap.relative_to(chunks_dir).as_posix())
                ap_bytes = c.read_bytes_strict(ap)
                actual_map[ap_rel] = (c.sha256_bytes(ap_bytes), len(ap_bytes))
            if actual_map != expected_staged_map:
                raise c.UNTWError(
                    c.EXIT_CONFLICT,
                    "EGRESS_STAGE_DIR_CONTAMINATED",
                    f"Staged directory contents/digests drifted from verified manifest (expected {len(expected_staged_map)}, found {len(actual_map)}).",
                )
            res["staged_chunks_dir"] = str(chunks_dir)
            res["staged_files"] = staged_targets
            res["staged_manifest"] = staged_manifest
        if bind_path is not None:
            req_nb_id = str(args.notebook_id or "").strip()
            prev_same_scope = (
                existing_doc.get("novel_id") == args.novel
                and existing_doc.get("service") == args.service
            )
            prev_nb_id = str(existing_doc.get("notebook_id") or "").strip() if prev_same_scope else ""
            effective_nb_id = req_nb_id or prev_nb_id
            remote_sources: dict[str, Any] = {}
            query_receipts: list[Any] = []
            archived_bindings: list[Any] = list(existing_doc.get("archived_bindings") or []) if prev_same_scope else []
            if prev_same_scope:
                prev_remote = existing_doc.get("remote_sources")
                prev_queries = existing_doc.get("query_receipts")
                if not prev_nb_id or not req_nb_id or prev_nb_id == req_nb_id:
                    if isinstance(prev_remote, dict):
                        remote_sources = dict(prev_remote)
                    if isinstance(prev_queries, list):
                        query_receipts = list(prev_queries)
                elif isinstance(prev_remote, dict) or isinstance(prev_queries, list):
                    archived_bindings.append({
                        "notebook_id": prev_nb_id,
                        "bound_at": existing_doc.get("bound_at"),
                        "remote_sources": dict(prev_remote) if isinstance(prev_remote, dict) else {},
                        "query_receipts": list(prev_queries) if isinstance(prev_queries, list) else [],
                    })
            binding_doc: dict[str, Any] = dict(existing_doc) if prev_same_scope else {}
            binding_doc.update(
                {
                    "schema_version": 1,
                    "novel_id": args.novel,
                    "service": args.service,
                    "notebook_id": effective_nb_id,
                    "consent_sha256": consent_sha,
                    "verified_files": res["verified_files"],
                    "remote_sources": remote_sources,
                    "query_receipts": query_receipts,
                    "bound_at": c.utc_now_iso(),
                }
            )
            if archived_bindings:
                binding_doc["archived_bindings"] = archived_bindings
            c.atomic_write_json(bind_path, binding_doc, allowed_root=nd)
            res["binding_path"] = str(bind_path)
            res["binding_merged_existing"] = bool(prev_same_scope and (remote_sources or query_receipts))
        return res

    if args.stage_chunks_dir or args.write_binding:
        with c.novel_commit_lock(nd, op="check_egress_consent"):
            return _run_egress()
    return _run_egress()


# ---------------------------------------------------------------------------
# Adapter Loader & W2 Delivery Gate
# ---------------------------------------------------------------------------

def load_adapter(adapter_id: str) -> Any:
    mapping = {
        "tbl": ("core.workflow.adapters.tbl", "TBLAdapter"),
        "ainiee": ("core.workflow.adapters.ainiee", "AiNieeAdapter"),
        "linguagacha": ("core.workflow.adapters.linguagacha", "LinguaGachaAdapter"),
        "galtransl": ("core.workflow.adapters.galtransl", "GalTranslAdapter"),
        "generic_csv_md": ("core.workflow.adapters.generic_csv_md", "GenericCsvMdAdapter"),
        "agent_direct": ("core.workflow.adapters.agent_direct", "AgentDirectAdapter"),
        "custom": ("core.workflow.adapters.custom", "CustomDeclarativeAdapter"),
    }
    if adapter_id not in mapping:
        raise c.UNTWError(c.EXIT_USAGE, "UNKNOWN_ADAPTER", f"Unsupported w3_adapter: {adapter_id!r}")
    mod_name, cls_name = mapping[adapter_id]
    mod = importlib.import_module(mod_name)
    return getattr(mod, cls_name)()


def _style_priority_for_lane(w3_lane: str) -> tuple[str, ...]:
    if w3_lane == "agent_direct":
        return ("W3_DIRECT_BRIEF.md", "STYLE.yaml", "TRANSLATOR_BRIEF.md", "style_brief.md")
    return ("STYLE.yaml", "W3_DIRECT_BRIEF.md", "TRANSLATOR_BRIEF.md", "style_brief.md")


def cmd_verify_w2_delivery(args: Any, workspace: Path) -> dict[str, Any]:
    nd = c.get_novel_dir(workspace, args.novel)
    bd = c.get_batch_dir(nd, args.batch)
    out_dir = c.check_input_path(args.out_dir, workspace, novel_id=args.novel, allowed_root=bd / "deliveries")
    rcpt_path = c.check_input_path(args.delivery_receipt, workspace, novel_id=args.novel, allowed_root=nd)
    dec_path = c.check_input_path(args.w2_decisions, workspace, novel_id=args.novel, allowed_root=nd)

    with c.novel_commit_lock(nd, op="verify_w2_delivery"):
        profile = c.load_json_validated(nd / "NOVEL_PROFILE.json", "NOVEL_PROFILE")
        bstate = c.load_json_validated(bd / "BATCH_STATE.json", "BATCH_STATE")
        mg = c.load_json_validated(nd / "MASTER_GLOSSARY.json", "MASTER_GLOSSARY")
        live_master_sha = c.sha256_file(nd / "MASTER_GLOSSARY.json")

        if (
            bstate.get("raw0_sha")
            or bstate.get("raw0_origin")
            or bstate.get("stage") in {"W4", "W5", "CLOSED"}
            or bstate.get("lifecycle_flags", {}).get("posted")
        ):
            raise c.UNTWError(
                c.EXIT_CONFLICT,
                "DELIVERY_POST_RAW0_FORBIDDEN",
                f"Cannot verify or re-pin W2 delivery after stage {bstate.get('stage')!r} / RAW0 intake.",
            )
        active_gen = int(bstate.get("w3_lane_generation", 1))
        if bstate["w3_lane"] == "agent_direct" and any(
            int(ch.get("attempt_id", 0)) > 0 or ch.get("status") != "pending"
            for ch in bstate.get("w3_chunks", [])
        ):
            raise c.UNTWError(
                c.EXIT_CONFLICT,
                "DELIVERY_W3_ACTIVE",
                "Cannot re-pin W2 delivery while agent_direct W3 chunks have active attempts.",
            )

        rcpt = vs.strict_json_loads(c.read_utf8_strict(rcpt_path))
        decisions = vs.strict_json_loads(c.read_utf8_strict(dec_path))
        if rcpt.get("lineage_proven") is not True or rcpt.get("master_sha256") != live_master_sha:
            raise c.UNTWError(c.EXIT_GATE_BLOCKED, "LINEAGE_UNPROVEN", "delivery_receipt must prove lineage against live master_sha256.")
        if rcpt.get("lane_generation") is not None and int(rcpt["lane_generation"]) != active_gen:
            raise c.UNTWError(
                c.EXIT_CONFLICT,
                "STALE_LANE_GENERATION",
                f"delivery_receipt lane_generation {rcpt.get('lane_generation')} != active w3_lane_generation {active_gen}.",
            )

        adapter = load_adapter(bstate["w3_adapter"])
        # Guard fixed custom manifest path and snapshot pre-verification SHAs to prevent TOCTOU between verify and SHA/ZIP pin
        manifest_cand = out_dir / "custom_adapter_manifest.json"
        if manifest_cand.exists() or os.path.islink(manifest_cand):
            c.assert_no_junction_escape(manifest_cand, out_dir)
        pre_names = adapter.expected_delivery_files(out_dir)
        pre_shas: dict[str, str] = {}
        for fname in pre_names:
            fp_pre = c.assert_no_junction_escape(out_dir / fname, out_dir)
            if c.is_reparse_or_symlink(fp_pre):
                raise c.UNTWError(c.EXIT_CONFLICT, "PATH_CONTAINMENT_VIOLATION", f"Invalid delivery file: {fname!r}")
            if fp_pre.is_file():
                pre_shas[fname] = c.sha256_bytes(c.read_bytes_strict(fp_pre))

        errs = adapter.verify_delivery(
            delivery_dir=out_dir,
            master_glossary=mg,
            novel_profile=profile,
            w2_decisions=decisions,
            expected_source_sha=bstate.get("source_clean_sha"),
        )
        if errs:
            raise c.UNTWError(c.EXIT_GATE_BLOCKED, "W2_DELIVERY_INVALID", errs[0], {"errors": errs})

        declared_names = adapter.expected_delivery_files(out_dir)
        declared_payloads: list[tuple[str, Path, bytes]] = []
        file_shas: dict[str, str] = {}
        for fname in declared_names:
            fp = c.assert_no_junction_escape(out_dir / fname, out_dir)
            if c.is_reparse_or_symlink(fp) or not fp.is_file():
                raise c.UNTWError(c.EXIT_CONFLICT, "PATH_CONTAINMENT_VIOLATION", f"Invalid delivery file: {fname!r}")
            raw_b = c.read_bytes_strict(fp)
            declared_payloads.append((fp.name, fp, raw_b))
            file_shas[fname] = c.sha256_bytes(raw_b)
        if declared_names != pre_names or file_shas != pre_shas:
            raise c.UNTWError(
                c.EXIT_CONFLICT,
                "DELIVERY_CONCURRENT_MODIFICATION",
                "Delivery files changed on disk during W2 verification; re-run verify-w2-delivery after edits finish.",
            )

        expected_src_sha = bstate.get("source_clean_sha")
        if expected_src_sha and "SOURCE_CLEAN.txt" in file_shas and file_shas["SOURCE_CLEAN.txt"] != expected_src_sha:
            raise c.UNTWError(
                c.EXIT_GATE_BLOCKED,
                "SOURCE_CLEAN_SHA_MISMATCH",
                f"Delivery SOURCE_CLEAN.txt SHA ({file_shas['SOURCE_CLEAN.txt']}) does not match locked batch source_clean_sha ({expected_src_sha}).",
            )

        style_fname: str | None = None
        for style_key in _style_priority_for_lane(bstate["w3_lane"]):
            if style_key in file_shas:
                style_fname = style_key
                break
        style_sha = file_shas[style_fname] if style_fname else None

        bd_real = Path(os.path.realpath(bd))
        out_real = Path(os.path.realpath(out_dir))
        rcpt_real = Path(os.path.realpath(rcpt_path))
        new_dir_rel = out_real.relative_to(bd_real).as_posix()
        try:
            new_rcpt_rel = rcpt_real.relative_to(bd_real).as_posix()
        except ValueError:
            new_rcpt_rel = rcpt_real.relative_to(Path(os.path.realpath(nd))).as_posix()
        delivery_id = str(rcpt.get("delivery_id") or out_dir.name)

        if rcpt.get("verified_pass") is True:
            if (
                rcpt.get("novel_id") != args.novel
                or rcpt.get("batch_id") != args.batch
                or str(rcpt.get("delivery_id") or delivery_id) != delivery_id
                or rcpt.get("file_shas") != file_shas
                or rcpt.get("style_projection_filename") != style_fname
                or rcpt.get("style_projection_sha") != style_sha
            ):
                raise c.UNTWError(
                    c.EXIT_CONFLICT,
                    "DELIVERY_PIN_DRIFT",
                    f"Already-verified delivery_receipt for {delivery_id!r} does not match current delivery files/style projection.",
                )

        existing_did = bstate.get("delivery_id")
        if existing_did:
            if existing_did == delivery_id:
                pin_drifted = False
                if bstate.get("delivery_dir_relpath") and bstate["delivery_dir_relpath"] != new_dir_rel:
                    pin_drifted = True
                if bstate.get("style_projection_filename") and bstate.get("style_projection_sha"):
                    if style_fname != bstate["style_projection_filename"] or style_sha != bstate["style_projection_sha"]:
                        pin_drifted = True
                if bstate.get("batch_glossary_sha") and "BATCH_GLOSSARY.json" in file_shas:
                    if file_shas["BATCH_GLOSSARY.json"] != bstate["batch_glossary_sha"]:
                        pin_drifted = True
                if bstate.get("master_sha256") and bstate["master_sha256"] != live_master_sha:
                    pin_drifted = True
                if pin_drifted:
                    raise c.UNTWError(
                        c.EXIT_CONFLICT,
                        "DELIVERY_PIN_DRIFT",
                        f"Re-verification of delivery {delivery_id!r} detected drift against existing pinned delivery/style hashes.",
                    )
            else:
                prev_gen: int | None = None
                prev_rcpt_rel = bstate.get("delivery_receipt_relpath")
                if prev_rcpt_rel:
                    cand_prev = bd / prev_rcpt_rel
                    if not cand_prev.is_file():
                        cand_prev = nd / prev_rcpt_rel
                    if cand_prev.is_file():
                        prev_obj = vs.strict_json_loads(c.read_utf8_strict(c.assert_no_junction_escape(cand_prev, nd)))
                        if prev_obj.get("lane_generation") is not None:
                            prev_gen = int(prev_obj["lane_generation"])
                authority_bumped = bstate.get("master_sha256") != live_master_sha
                lane_switched = prev_gen is not None and prev_gen != active_gen
                if not (authority_bumped or lane_switched):
                    raise c.UNTWError(
                        c.EXIT_CONFLICT,
                        "DELIVERY_ALREADY_PINNED",
                        f"Batch already pinned delivery {existing_did!r} for current master_sha256 & w3_lane_generation {active_gen}.",
                    )

        zpath: Path | None = None
        zip_bytes: bytes | None = None
        zip_sha: str | None = None
        if args.out_zip:
            zpath = c.check_input_path(args.out_zip, workspace, novel_id=args.novel, allowed_root=bd / "deliveries")
            if (zpath.exists() or os.path.islink(zpath)) and c.is_reparse_or_symlink(zpath):
                raise c.UNTWError(c.EXIT_CONFLICT, "PATH_CONTAINMENT_VIOLATION", f"Cannot overwrite symlink/junction ZIP: {zpath}")
            z_res = zpath.resolve()
            out_res = out_dir.resolve()
            deliv_conflicts = {p.resolve() for _arc, p, _raw in declared_payloads} | {
                rcpt_path.resolve(),
                dec_path.resolve(),
                (bd / "BATCH_STATE.json").resolve(),
            }
            if (
                zpath.is_dir()
                or z_res == out_res
                or z_res in out_res.parents
                or any(z_res == cp or z_res in cp.parents or cp in z_res.parents for cp in deliv_conflicts)
            ):
                raise c.UNTWError(c.EXIT_CONFLICT, "ZIP_ALIAS_COLLISION", "--out-zip cannot alias a delivery directory, file, or receipt.")
            zip_bytes, zip_sha = c.build_zip_bytes([(arc, raw_b) for arc, _fp, raw_b in declared_payloads])

        if style_fname is not None:
            bstate["style_projection_filename"] = style_fname
            bstate["style_projection_sha"] = style_sha

        bstate["delivery_dir_relpath"] = new_dir_rel
        bstate["delivery_receipt_relpath"] = new_rcpt_rel

        rcpt["verified_pass"] = True
        rcpt["lane_generation"] = active_gen
        rcpt["file_shas"] = file_shas
        rcpt["style_projection_filename"] = style_fname
        rcpt["style_projection_sha"] = bstate.get("style_projection_sha")
        rcpt["zip_sha256"] = zip_sha
        rcpt["novel_id"] = args.novel
        rcpt["edition_id"] = bstate["edition_id"]
        rcpt["batch_id"] = args.batch
        rcpt["verified_at"] = c.utc_now_iso()

        bstate["master_sha256"] = live_master_sha
        bstate["lineage_proven"] = True
        bstate["delivery_id"] = delivery_id
        bstate["w4_watchlist"] = list(decisions.get("w4_watchlist", []))
        if "BATCH_GLOSSARY.json" in file_shas:
            bstate["batch_glossary_sha"] = file_shas["BATCH_GLOSSARY.json"]
        bstate["stage"] = "W3_DIRECT" if bstate["w3_lane"] == "agent_direct" else "W3_EXTERNAL"
        bstate["current_gate"] = "W2_DELIVERED"
        bstate["lifecycle_flags"]["batch_effective"] = True
        bstate["updated_at"] = c.utc_now_iso()

        wal_writes: list[tuple[Path, bytes]] = [
            (rcpt_path, (json.dumps(rcpt, ensure_ascii=False, indent=2) + "\n").encode("utf-8")),
            (bd / "BATCH_STATE.json", (json.dumps(bstate, ensure_ascii=False, indent=2) + "\n").encode("utf-8")),
        ]
        if zpath is not None and zip_bytes is not None:
            wal_writes.append((zpath, zip_bytes))
        c.run_wal_transaction(
            nd,
            bd / "history",
            wal_writes,
            op_name="verify_w2_delivery",
        )
    return {"status": "OK", "delivery_id": bstate["delivery_id"], "file_shas": file_shas, "zip_sha256": zip_sha}


# ---------------------------------------------------------------------------
# 8-Script 2-Stage Zero-Dependency Language Verifier (NFC + Hangul Particles + INCONCLUSIVE)
# ---------------------------------------------------------------------------

def _strip_exemptions(text: str, master_terms: list[dict[str, Any]]) -> str:
    cleaned = BRACKET_TAG_RE.sub(" ", unicodedata.normalize("NFC", text))
    exempt_tokens: list[str] = []
    for t in master_terms:
        if t.get("decision_status") == "deprecated":
            continue
        for tok in [t.get("source", ""), t.get("target", "")] + list(t.get("source_variants", [])):
            s = unicodedata.normalize("NFC", str(tok))
            if not s:
                continue
            if len(s) >= 2 or (len(s) == 1 and ord(s) > 127):
                exempt_tokens.append(s)
    for tok in sorted(set(exempt_tokens), key=len, reverse=True):
        cleaned = cleaned.replace(tok, " ")
    return cleaned


def _script_profile(text: str) -> dict[str, float]:
    norm = unicodedata.normalize("NFC", text)
    han = len(HAN_RE.findall(norm))
    kana = len(KANA_RE.findall(norm))
    hangul = len(HANGUL_RE.findall(norm))
    latin = len(LATIN_RE.findall(norm))
    cyrillic = len(CYRILLIC_RE.findall(norm))
    thai = len(THAI_RE.findall(norm))
    arabic = len(ARABIC_RE.findall(norm))
    devanagari = len(DEVANAGARI_RE.findall(norm))
    script_sum = han + kana + hangul + latin + cyrillic + thai + arabic + devanagari
    alnum_total = sum(1 for ch in norm if not ch.isspace() and ch.isalnum())
    total = max(script_sum, alnum_total)
    if total == 0:
        return {
            "han": 0.0,
            "kana": 0.0,
            "hangul": 0.0,
            "latin": 0.0,
            "cyrillic": 0.0,
            "thai": 0.0,
            "arabic": 0.0,
            "devanagari": 0.0,
            "total": 0,
        }
    return {
        "han": han / total,
        "kana": kana / total,
        "hangul": hangul / total,
        "latin": latin / total,
        "cyrillic": cyrillic / total,
        "thai": thai / total,
        "arabic": arabic / total,
        "devanagari": devanagari / total,
        "total": total,
    }


def _fold_case_for_lang(text: str, lang: str = "") -> str:
    norm = unicodedata.normalize("NFC", text)
    base = lang.split("-", 1)[0].lower() if lang else ""
    if base == "tr":
        return norm.replace("İ", "i").replace("I", "ı").lower()
    return norm.casefold()


def _stopword_hits(text: str, markers: dict[str, Any], *, lang: str = "") -> int:
    raw_sws = [unicodedata.normalize("NFC", str(w)).strip() for w in markers.get("stopwords", []) if str(w).strip()]
    if not raw_sws:
        return 0
    norm = unicodedata.normalize("NFC", text)
    script = str(markers.get("script", "latin")).lower()
    word_spaced = markers.get("word_spaced")
    if not isinstance(word_spaced, bool):
        word_spaced = script not in {"cjk_han", "japanese", "thai"}

    if script == "hangul":
        tokens = re.findall(r"[\uac00-\ud7af]+", norm)
        if not tokens:
            return 0
        hits = 0
        for w in raw_sws:
            if len(w) <= 2:
                # Agglutinative Korean particles attach as suffixes onto stems (e.g., 그는 -> 는, 검을 -> 을, 으로)
                hits += sum(1 for tok in tokens if tok == w or (len(tok) > len(w) and tok.endswith(w)))
            else:
                hits += sum(1 for tok in tokens if tok == w or tok.startswith(w))
        return hits

    if script == "latin":
        # Filter 1-char Latin stopwords that cross-interfere across en/es/pt/it/fr (a/i/o/e/y)
        sw_set = {_fold_case_for_lang(w, lang) for w in raw_sws if len(w) >= 2}
        if not sw_set:
            return 0
        words = re.findall(r"[A-Za-z\u00C0-\u024F\u1E00-\u1EFF]+", _fold_case_for_lang(norm, lang))
        return sum(1 for w in words if w in sw_set)

    if word_spaced and script == "cyrillic":
        sw_set = {w.casefold() for w in raw_sws}
        words = re.findall(r"[\u0400-\u04FF]+", norm.casefold())
        return sum(1 for w in words if w in sw_set)

    if word_spaced and script == "arabic":
        clean_norm = ARABIC_TASHKEEL_RE.sub("", norm)
        sw_set = {ARABIC_TASHKEEL_RE.sub("", w) for w in raw_sws}
        words = re.findall(r"[\u0600-\u06FF\u0750-\u077F\u08A0-\u08FF]+", clean_norm)
        return sum(1 for w in words if w in sw_set)

    if word_spaced and script == "devanagari":
        sw_set = set(raw_sws)
        words = re.findall(r"[\u0900-\u097F]+", norm)
        return sum(1 for w in words if w in sw_set)

    # Unspaced scripts (cjk_han, japanese, thai)
    return sum(norm.count(w) for w in raw_sws)


def discriminate_latin_target(
    text: str,
    target_profiles: dict[str, dict[str, Any]],
) -> dict[str, Any]:
    """Score candidate Latin target languages using stopword + NFC diacritic signals."""
    norm = unicodedata.normalize("NFC", text)
    scores: dict[str, float] = {}
    details: dict[str, dict[str, int]] = {}
    for lang_code, markers in sorted(target_profiles.items()):
        sw_hits = _stopword_hits(norm, markers, lang=lang_code)
        diac = unicodedata.normalize("NFC", str(markers.get("diacritic_chars", "")))
        diac_hits = sum(1 for ch in norm if ch in diac) if diac else 0
        scores[lang_code] = round(sw_hits * 3.0 + diac_hits * 0.8, 3)
        details[lang_code] = {"stopword_hits": sw_hits, "diacritic_hits": diac_hits}
    predicted = max(scores, key=lambda k: (scores[k], k)) if scores else ""
    return {"predicted": predicted, "scores": scores, "details": details}


def _infer_script_from_lang(lang: str, explicit_script: str | None) -> str:
    if explicit_script:
        s = str(explicit_script).strip().lower()
        if s in _SCRIPT_TO_KEY:
            return s
    base = str(lang or "").split("-", 1)[0].lower()
    return {
        "zh": "cjk_han",
        "ja": "japanese",
        "ko": "hangul",
        "ru": "cyrillic",
        "th": "thai",
        "ar": "arabic",
        "hi": "devanagari",
    }.get(base, "latin")


_LATIN_PRESET_MARKERS_CACHE: dict[str, dict[str, Any]] | None = None


def _load_latin_preset_markers() -> dict[str, dict[str, Any]]:
    global _LATIN_PRESET_MARKERS_CACHE
    if _LATIN_PRESET_MARKERS_CACHE is not None:
        return _LATIN_PRESET_MARKERS_CACHE
    loaded: dict[str, dict[str, Any]] = {}
    tdir = _REPO_ROOT / "presets" / "target_languages"
    if tdir.is_dir():
        for prof_p in sorted(tdir.glob("*/profile.json")):
            if prof_p.parent.name.startswith("_"):
                continue
            try:
                obj = vs.strict_json_loads(c.read_utf8_strict(prof_p))
            except Exception:
                continue
            dm = obj.get("detection_markers")
            if isinstance(dm, dict) and str(dm.get("script", "")).lower() == "latin":
                base = str(prof_p.parent.name).split("-", 1)[0].lower()
                loaded[base] = dm
    _LATIN_PRESET_MARKERS_CACHE = loaded
    return loaded


def verify_target_language_2stage(
    text: str,
    *,
    source_lang: str,
    target_lang: str,
    source_markers: dict[str, Any],
    target_markers: dict[str, Any],
    master_terms: list[dict[str, Any]],
) -> tuple[bool, dict[str, Any]]:
    stripped = _strip_exemptions(text, master_terms)
    sp = _script_profile(stripped)
    src_script = _infer_script_from_lang(source_lang, source_markers.get("script"))
    dst_script = _infer_script_from_lang(target_lang, target_markers.get("script"))
    dst_base = str(target_lang or "").split("-", 1)[0].lower()

    diag: dict[str, Any] = {
        "script_profile": sp,
        "source_lang": source_lang,
        "target_lang": target_lang,
        "source_script": src_script,
        "target_script": dst_script,
    }
    if sp["total"] == 0:
        return False, {**diag, "stage": 1, "verdict": "FAIL", "reason": "empty_after_stripping"}

    # Check if a clear non-target script dominates (rejects untranslated source even on short snippets!)
    non_target_checks = [
        ("han", "source_cjk_dominant", 0.25),
        ("kana", "source_japanese_dominant", 0.15),
        ("hangul", "source_hangul_dominant", 0.25),
        ("cyrillic", "non_target_cyrillic_dominant", 0.25),
        ("thai", "non_target_thai_dominant", 0.25),
        ("arabic", "non_target_arabic_dominant", 0.25),
        ("devanagari", "non_target_devanagari_dominant", 0.25),
    ]

    # Stage 1: Positive Script Signature across all 8 supported scripts
    if dst_base == "ja" or dst_script == "japanese":
        if sp["kana"] >= 0.08:
            return True, {**diag, "stage": 1, "verdict": "PASS", "detail": "japanese_kana_confirmed"}
        if sp["total"] < 12 and sp["kana"] > 0:
            return True, {**diag, "stage": 1, "verdict": "INCONCLUSIVE", "reason": "short_japanese_text"}
        return False, {**diag, "stage": 1, "verdict": "FAIL", "reason": "missing_kana_for_japanese_target"}

    if dst_base == "ko" or dst_script == "hangul":
        if sp["hangul"] >= 0.15:
            return True, {**diag, "stage": 1, "verdict": "PASS", "detail": "korean_hangul_confirmed"}
        return False, {**diag, "stage": 1, "verdict": "FAIL", "reason": "missing_hangul_for_korean_target"}

    if dst_script == "cyrillic":
        if sp["cyrillic"] >= 0.25:
            if src_script != dst_script:
                return True, {**diag, "stage": 1, "verdict": "PASS", "detail": "cyrillic_confirmed"}
        else:
            if sp["total"] < 12 and sp["cyrillic"] == 0 and max(sp[k] for k in ("han", "kana", "hangul", "latin", "thai", "arabic", "devanagari")) < 0.25:
                return True, {**diag, "stage": 1, "verdict": "INCONCLUSIVE", "reason": "insufficient_script_signal"}
            return False, {**diag, "stage": 1, "verdict": "FAIL", "reason": "missing_cyrillic_for_target"}

    if dst_script == "thai":
        if sp["thai"] >= 0.25:
            if src_script != dst_script:
                return True, {**diag, "stage": 1, "verdict": "PASS", "detail": "thai_confirmed"}
        else:
            if sp["total"] < 12 and sp["thai"] == 0 and max(sp[k] for k in ("han", "kana", "hangul", "latin", "cyrillic", "arabic", "devanagari")) < 0.25:
                return True, {**diag, "stage": 1, "verdict": "INCONCLUSIVE", "reason": "insufficient_script_signal"}
            return False, {**diag, "stage": 1, "verdict": "FAIL", "reason": "missing_thai_for_target"}

    if dst_script == "arabic":
        if sp["arabic"] >= 0.25:
            if src_script != dst_script:
                return True, {**diag, "stage": 1, "verdict": "PASS", "detail": "arabic_confirmed"}
        else:
            if sp["total"] < 12 and sp["arabic"] == 0 and max(sp[k] for k in ("han", "kana", "hangul", "latin", "cyrillic", "thai", "devanagari")) < 0.25:
                return True, {**diag, "stage": 1, "verdict": "INCONCLUSIVE", "reason": "insufficient_script_signal"}
            return False, {**diag, "stage": 1, "verdict": "FAIL", "reason": "missing_arabic_for_target"}

    if dst_script == "devanagari":
        if sp["devanagari"] >= 0.25:
            if src_script != dst_script:
                return True, {**diag, "stage": 1, "verdict": "PASS", "detail": "devanagari_confirmed"}
        else:
            if sp["total"] < 12 and sp["devanagari"] == 0 and max(sp[k] for k in ("han", "kana", "hangul", "latin", "cyrillic", "thai", "arabic")) < 0.25:
                return True, {**diag, "stage": 1, "verdict": "INCONCLUSIVE", "reason": "insufficient_script_signal"}
            return False, {**diag, "stage": 1, "verdict": "FAIL", "reason": "missing_devanagari_for_target"}

    if dst_script == "cjk_han":
        if sp["kana"] >= 0.08:
            return False, {**diag, "stage": 1, "verdict": "FAIL", "reason": "source_japanese_dominant"}
        if sp["hangul"] >= 0.15:
            return False, {**diag, "stage": 1, "verdict": "FAIL", "reason": "source_hangul_dominant"}
        if sp["han"] < 0.20:
            if sp["total"] < 12 and max(sp[k] for k in ("latin", "cyrillic", "thai", "arabic", "devanagari")) < 0.25:
                return True, {**diag, "stage": 1, "verdict": "INCONCLUSIVE", "reason": "insufficient_script_signal"}
            return False, {**diag, "stage": 1, "verdict": "FAIL", "reason": "missing_han_for_cjk_target"}

    if dst_script == "latin":
        if src_script == "japanese" and (sp["kana"] + sp["han"]) > 0.25 and sp["latin"] < 0.45:
            return False, {**diag, "stage": 1, "verdict": "FAIL", "reason": "source_japanese_dominant"}
        for skey, reason, thresh in non_target_checks:
            if sp[skey] > thresh and sp["latin"] < 0.45:
                return False, {**diag, "stage": 1, "verdict": "FAIL", "reason": reason}
        if sp["latin"] < 0.45:
            if sp["total"] < 12:
                return True, {**diag, "stage": 1, "verdict": "INCONCLUSIVE", "reason": "insufficient_script_signal"}
            return False, {**diag, "stage": 1, "verdict": "FAIL", "reason": "missing_latin_for_target"}

    # Stage 2: Same-script / Diacritic + Stopword Scorer (e.g., en <-> vi, en <-> es, en <-> fr)
    if src_script == dst_script:
        src_hits = _stopword_hits(stripped, source_markers, lang=source_lang)
        dst_hits = _stopword_hits(stripped, target_markers, lang=target_lang)
        diacritics = unicodedata.normalize("NFC", str(target_markers.get("diacritic_chars", "")))
        diacritic_hits = sum(1 for ch in stripped if ch in diacritics) if diacritics else 0
        total_hits = src_hits + dst_hits + diacritic_hits
        diag.update({"src_stopword_hits": src_hits, "dst_stopword_hits": dst_hits, "dst_diacritic_hits": diacritic_hits})
        if total_hits >= 3:
            src_share = src_hits / total_hits
            dst_share = (dst_hits + diacritic_hits) / total_hits
            diag.update({"src_share": round(src_share, 4), "dst_share": round(dst_share, 4)})
            if src_share > 0.70 and dst_share < 0.10:
                return False, {**diag, "stage": 2, "verdict": "FAIL", "reason": "same_script_source_language_detected"}
        elif dst_script != "latin":
            return True, {**diag, "stage": 2, "verdict": "INCONCLUSIVE", "reason": "insufficient_same_script_markers"}

    # Stage 2b: Cross-Language Latin Rival Scorer (strictly excludes dst_base from rivals; respects INCONCLUSIVE floor)
    if dst_script == "latin":
        latin_words = re.findall(r"[A-Za-z\u00C0-\u024F\u1E00-\u1EFF]+", _fold_case_for_lang(stripped, target_lang))
        latin_tok_cnt = len(latin_words)
        diag["latin_token_count"] = latin_tok_cnt
        if latin_tok_cnt < 15:
            return True, {**diag, "stage": 2, "verdict": "INCONCLUSIVE", "reason": "insufficient_latin_tokens"}
        dst_sw = _stopword_hits(stripped, target_markers, lang=target_lang)
        dst_diac_chars = unicodedata.normalize("NFC", str(target_markers.get("diacritic_chars", "")))
        dst_diac = sum(1 for ch in stripped if ch in dst_diac_chars) if dst_diac_chars else 0
        dst_score = round(dst_sw * 3.0 + dst_diac * 0.8, 3)

        rival_markers = {k: v for k, v in _load_latin_preset_markers().items() if k != dst_base}
        if src_script == "latin":
            src_base = str(source_lang or "").split("-", 1)[0].lower()
            if src_base and src_base != dst_base and src_base not in rival_markers:
                rival_markers[src_base] = source_markers
        if rival_markers:
            rival_res = discriminate_latin_target(stripped, rival_markers)
            best_rival = rival_res["predicted"]
            best_rival_score = rival_res["scores"].get(best_rival, 0.0) if best_rival else 0.0
            best_rival_sw = rival_res["details"].get(best_rival, {}).get("stopword_hits", 0) if best_rival else 0
            diag.update(
                {
                    "dst_latin_score": dst_score,
                    "best_rival": best_rival,
                    "best_rival_score": best_rival_score,
                    "best_rival_sw": best_rival_sw,
                }
            )
            if best_rival_sw >= 4 and best_rival_score > dst_score * 1.5 and (best_rival_score - dst_score) >= 6.0:
                return False, {**diag, "stage": 2, "verdict": "FAIL", "reason": "wrong_latin_target_language"}
            if dst_sw == 0 and dst_diac == 0 and best_rival_sw < 4:
                return True, {**diag, "stage": 2, "verdict": "INCONCLUSIVE", "reason": "weak_latin_language_signal"}
        elif dst_sw == 0 and dst_diac == 0:
            return True, {**diag, "stage": 2, "verdict": "INCONCLUSIVE", "reason": "weak_latin_language_signal"}
        return True, {**diag, "stage": 2, "verdict": "PASS"}

    if sp["total"] < 12:
        return True, {**diag, "stage": 1, "verdict": "INCONCLUSIVE", "reason": "short_text_length"}
    return True, {**diag, "stage": 2, "verdict": "PASS"}


# ---------------------------------------------------------------------------
# Lane B W3_DIRECT: validate-w3-chunk (F5) & merge-w3-direct (F1/F6)
# ---------------------------------------------------------------------------

def _parse_newterms_tsv(raw_text: str, label: str) -> list[tuple[str, str, str]]:
    """Strictly parse 3-column newterms TSV (source\\ttarget\\tcategory), rejecting malformed rows."""
    rows: list[tuple[str, str, str]] = []
    for lineno, line in enumerate(raw_text.splitlines(), start=1):
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        cols = line.split("\t")
        if len(cols) != 3:
            raise c.UNTWError(
                c.EXIT_CONFLICT,
                "MALFORMED_NEWTERMS_TSV",
                f"{label}:{lineno}: expected 3 tab-separated columns (source, target, category), got {len(cols)}.",
            )
        src_t, dst_t, cat_t = cols[0].strip(), cols[1].strip(), cols[2].strip()
        if lineno == 1 and src_t.lower() == "source" and dst_t.lower() == "target":
            continue
        if not src_t or not dst_t or not cat_t:
            raise c.UNTWError(
                c.EXIT_CONFLICT,
                "MALFORMED_NEWTERMS_TSV",
                f"{label}:{lineno}: empty source, target, or category column.",
            )
        rows.append((src_t, dst_t, cat_t))
    return rows


def _chunk_sort_key(chunk_obj: dict[str, Any]) -> tuple[int, str, str]:
    cid = str(chunk_obj.get("chunk_id", ""))
    m = re.search(r"(\d+)([a-z]*)$", cid)
    return (int(m.group(1)) if m else 0, m.group(2) if m else "", cid)


def _max_consecutive_block_repeats(text: str, *, min_chars: int = 80) -> tuple[int, str]:
    """Detect consecutive duplicated paragraphs/lines (>= min_chars) indicative of LLM repetition loops."""
    blocks = [re.sub(r"\s+", " ", ln).strip() for ln in text.splitlines() if ln.strip()]
    max_run = 1
    sample = ""
    i = 0
    while i < len(blocks):
        if len(blocks[i]) >= min_chars:
            run = 1
            while i + run < len(blocks) and blocks[i + run] == blocks[i]:
                run += 1
            if run > max_run:
                max_run = run
                sample = blocks[i][:120]
            i += run
        else:
            i += 1
    return max_run, sample


def _source_slice_for_chunk(bd: Path, profile: dict[str, Any], chunk_obj: dict[str, Any]) -> str:
    sc_path = bd / "SOURCE_CLEAN.txt"
    if not sc_path.is_file():
        return ""
    sc_bytes = c.read_bytes_strict(sc_path)
    sb = chunk_obj.get("split_byte_start")
    eb = chunk_obj.get("split_byte_end")
    if isinstance(sb, int) and isinstance(eb, int) and 0 <= sb < eb <= len(sc_bytes):
        return sc_bytes[sb:eb].decode("utf-8", errors="strict")
    spans = {
        s.chapter_num: s.normalized_text
        for s in c.parse_chapters_from_bytes(
            sc_bytes,
            profile["chapter_heading_regex"],
            false_heading_guards=profile.get("false_heading_guards", []),
            dialogue_openers=c.get_dialogue_openers(profile),
        )
    }
    return "\n\n".join(spans.get(int(ch), "") for ch in chunk_obj.get("chapters", []) if int(ch) in spans)


def _has_pending_wal_intents_readonly(nd: Path, bd: Path) -> bool:
    for hdir in (nd / "history", bd / "history"):
        if hdir.is_dir() and any(hdir.glob(".wal_intent_*.json")):
            return True
    return False


def _validate_w3_chunk_core(
    nd: Path,
    bd: Path,
    profile: dict[str, Any],
    bstate: dict[str, Any],
    mg: dict[str, Any],
    chunk_obj: dict[str, Any],
    *,
    chunk_id: str,
    attempt_id: int | None,
    lane_generation: int | None,
) -> dict[str, Any]:
    """Pure read-only content/structure/script/newterms validator shared by validate-w3-chunk and batch.w3-record."""
    active_gen = int(bstate.get("w3_lane_generation", 1))
    chunk_gen = int(chunk_obj.get("lane_generation", active_gen))
    if chunk_gen != active_gen:
        raise c.UNTWError(
            c.EXIT_CONFLICT,
            "STALE_LANE_GENERATION",
            f"Chunk {chunk_id!r} belongs to lane generation {chunk_gen}, active generation is {active_gen}.",
        )
    if lane_generation is not None and int(lane_generation) != active_gen:
        raise c.UNTWError(
            c.EXIT_CONFLICT,
            "STALE_LANE_GENERATION",
            f"Submitted lane_generation {lane_generation} != active w3_lane_generation {active_gen}.",
        )

    active_attempt = int(chunk_obj["attempt_id"])
    if chunk_obj.get("status") not in {"claimed", "validated"} or active_attempt < 1:
        raise c.UNTWError(
            c.EXIT_GATE_BLOCKED,
            "CHUNK_NOT_CLAIMED",
            f"Chunk {chunk_id!r} must be claimed via w3-next before validation (status={chunk_obj.get('status')!r}, attempt={active_attempt}).",
        )
    submitted_attempt = int(attempt_id) if attempt_id is not None else active_attempt
    if submitted_attempt != active_attempt:
        raise c.UNTWError(
            c.EXIT_CONFLICT,
            "STALE_ATTEMPT_REJECTED",
            f"Chunk {chunk_id!r} active attempt is {active_attempt}; late/stale attempt {submitted_attempt} rejected.",
        )

    w3_dir = bd / "staging" / "w3_chunks"
    out_file = c.assert_no_junction_escape(w3_dir / f"{chunk_id}_{active_attempt}.txt", bd / "staging")
    if not out_file.is_file():
        raise c.UNTWError(c.EXIT_IO, "CHUNK_OUTPUT_MISSING", f"Missing worker output: {out_file}")
    return {"active_gen": active_gen, "active_attempt": active_attempt, "w3_dir": w3_dir, "out_file": out_file}


def _run_validate_w3_chunk_impl(
    nd: Path,
    bd: Path,
    profile: dict[str, Any],
    bstate: dict[str, Any],
    mg: dict[str, Any],
    args: Any,
) -> tuple[dict[str, Any], dict[str, Any]]:
    chunk_obj = next((x for x in bstate.get("w3_chunks", []) if x["chunk_id"] == args.chunk), None)
    if not chunk_obj:
        raise c.UNTWError(c.EXIT_USAGE, "CHUNK_NOT_FOUND", f"Unknown chunk: {args.chunk!r}")

    meta = _validate_w3_chunk_core(
        nd, bd, profile, bstate, mg, chunk_obj,
        chunk_id=args.chunk,
        attempt_id=getattr(args, "attempt_id", None),
        lane_generation=getattr(args, "lane_generation", None),
    )
    active_gen = meta["active_gen"]
    active_attempt = meta["active_attempt"]
    w3_dir = meta["w3_dir"]
    out_file = meta["out_file"]
    if True:

        out_bytes = c.read_bytes_strict(out_file)
        try:
            out_text = out_bytes.decode("utf-8", errors="strict")
        except UnicodeDecodeError as exc:
            raise c.UNTWError(c.EXIT_IO, "UTF8_DECODE_ERROR", f"Invalid UTF-8 in chunk output: {exc}") from exc
        if "\ufffd" in out_text:
            raise c.UNTWError(c.EXIT_IO, "REPLACEMENT_CHAR_ERROR", "Chunk output contains U+FFFD replacement character.")
        if not out_text.strip():
            raise c.UNTWError(c.EXIT_GATE_BLOCKED, "CHUNK_EMPTY", "Translated chunk output is empty.")

        warnings: list[str] = []
        eff = profile["effective_config"]
        dst_spans = c.parse_chapters_from_bytes(
            out_bytes,
            c.get_target_heading_regex(profile),
            dialogue_openers=c.get_dialogue_openers(profile),
            target_number_regex=c.get_target_number_regex(profile),
        )
        got_chs = [s.chapter_num for s in dst_spans]
        want_chs = list(chunk_obj["chapters"])
        sub_idx = chunk_obj.get("sub_chunk_index")
        verified_title_only_set = (
            {int(x) for x in bstate.get("verified_title_only_chapters", [])}
            if (bstate.get("verified_title_only_source_sha") and bstate.get("verified_title_only_source_sha") == bstate.get("source_clean_sha"))
            else set()
        )
        nk_items: list[dict[str, Any]] = []
        nk_p = nd / "NEGATIVE_KEEP.jsonl"
        if nk_p.is_file():
            for ln in c.read_utf8_strict(nk_p).splitlines():
                if ln.strip():
                    nk_items.append(vs.strict_json_loads(ln))

        def _nk_terms_for_ch(ch_id: int | None) -> list[dict[str, Any]]:
            return [
                {"source": item.get("source_exact", ""), "target": item.get("chosen_target", "")}
                for item in nk_items
                if item.get("chapter_id") is None or (ch_id is not None and int(item["chapter_id"]) == ch_id)
            ]

        def _check_leftover_script_for_ch(ch_id: int | None, text_body: str) -> None:
            exempted = _strip_exemptions(text_body, list(mg.get("terms", [])) + _nk_terms_for_ch(ch_id))
            src_base_l = str(profile["source_language"]).split("-", 1)[0].lower()
            dst_base_l = str(profile["target_language"]).split("-", 1)[0].lower()
            if src_base_l == "zh" and dst_base_l not in {"zh", "ja"}:
                hits = HAN_RE.findall(exempted)
                if hits:
                    raise c.UNTWError(c.EXIT_GATE_BLOCKED, "CHUNK_LEFTOVER_SOURCE_SCRIPT", f"Chapter {ch_id} contains unexempted leftover Han chars: {hits[:5]}")
            elif src_base_l == "ko" and dst_base_l != "ko":
                hits = HANGUL_RE.findall(exempted)
                if hits:
                    raise c.UNTWError(c.EXIT_GATE_BLOCKED, "CHUNK_LEFTOVER_SOURCE_SCRIPT", f"Chapter {ch_id} contains unexempted leftover Hangul chars: {hits[:5]}")
            elif src_base_l == "ja" and dst_base_l != "ja":
                hits = KANA_RE.findall(exempted)
                if hits:
                    raise c.UNTWError(c.EXIT_GATE_BLOCKED, "CHUNK_LEFTOVER_SOURCE_SCRIPT", f"Chapter {ch_id} contains unexempted leftover Kana chars: {hits[:5]}")

        def _run_chunk_lang_check(lang_txt: str) -> tuple[bool, dict[str, Any]]:
            return verify_target_language_2stage(
                lang_txt,
                source_lang=profile["source_language"],
                target_lang=profile["target_language"],
                source_markers=eff["source_detection_markers"],
                target_markers=eff["target_detection_markers"],
                master_terms=mg.get("terms", []),
            )

        language_warning: str | None = None
        if sub_idx is not None and int(sub_idx) >= 2:
            if got_chs:
                raise c.UNTWError(
                    c.EXIT_GATE_BLOCKED,
                    "SUBCHUNK_DUPLICATE_HEADING",
                    f"Continuation sub-chunk {args.chunk!r} (part {sub_idx}) must NOT repeat chapter heading {got_chs}.",
                )
            ch0 = want_chs[0] if want_chs else None
            ok_lang, lang_diag = _run_chunk_lang_check(_strip_exemptions(out_text, _nk_terms_for_ch(ch0)))
            if not ok_lang:
                raise c.UNTWError(c.EXIT_GATE_BLOCKED, "CHUNK_LANG_MISMATCH", f"Chunk failed 2-stage language check: {lang_diag}", lang_diag)
            if lang_diag.get("verdict") == "INCONCLUSIVE":
                language_warning = f"INCONCLUSIVE_LANGUAGE_CHECK: {lang_diag.get('reason')}"
                warnings.append(language_warning)
        else:
            if got_chs != want_chs:
                if not got_chs:
                    want_set = set(want_chs)
                    chunk_wide_nk = [
                        {"source": item.get("source_exact", ""), "target": item.get("chosen_target", "")}
                        for item in nk_items
                        if item.get("chapter_id") is None or int(item["chapter_id"]) in want_set
                    ]
                    ok_lang, lang_diag = _run_chunk_lang_check(_strip_exemptions(out_text, chunk_wide_nk))
                    if not ok_lang:
                        raise c.UNTWError(c.EXIT_GATE_BLOCKED, "CHUNK_LANG_MISMATCH", f"Chunk failed 2-stage language check: {lang_diag}", lang_diag)
                raise c.UNTWError(
                    c.EXIT_GATE_BLOCKED,
                    "CHUNK_CHAPTER_MISMATCH",
                    f"Chunk {args.chunk!r} expected chapters {want_chs}, got {got_chs}.",
                )
            non_title_parts: list[str] = []
            for sp in dst_spans:
                if sp.body_nonempty_lines == 0 and sp.chapter_num not in verified_title_only_set:
                    raise c.UNTWError(c.EXIT_GATE_BLOCKED, "CHUNK_EMPTY_CHAPTER", f"Chapter {sp.chapter_num} has empty body.")
                if sp.chapter_num in verified_title_only_set and sp.body_nonempty_lines == 0:
                    continue
                non_title_parts.append(_strip_exemptions(sp.normalized_text, _nk_terms_for_ch(sp.chapter_num)))
            if not non_title_parts:
                ok_lang, lang_diag = True, {"stage": 1, "verdict": "INCONCLUSIVE", "reason": "verified_title_only_chunk"}
            else:
                ok_lang, lang_diag = _run_chunk_lang_check("\n\n".join(non_title_parts))
            if not ok_lang:
                raise c.UNTWError(c.EXIT_GATE_BLOCKED, "CHUNK_LANG_MISMATCH", f"Chunk failed 2-stage language check: {lang_diag}", lang_diag)
            if lang_diag.get("verdict") == "INCONCLUSIVE":
                language_warning = f"INCONCLUSIVE_LANGUAGE_CHECK: {lang_diag.get('reason')}"
                warnings.append(language_warning)

        def _check_ratio_pair(src_txt: str, dst_txt: str, label: str) -> None:
            src_base_r = str(profile["source_language"]).split("-", 1)[0].lower()
            dst_base_r = str(profile["target_language"]).split("-", 1)[0].lower()
            min_ratio_chars = max(int(eff.get("min_ratio_chars", 80)), 200)
            src_nws = len(re.sub(r"\s+", "", src_txt))
            dst_nws = len(re.sub(r"\s+", "", dst_txt))
            if src_base_r == "zh" and dst_base_r == "vi":
                zh_han_cnt = len(HAN_RE.findall(src_txt))
                if zh_han_cnt >= 300:
                    zh_vi_ratio = len(dst_txt.strip()) / float(zh_han_cnt)
                    if zh_vi_ratio < 2.15 or zh_vi_ratio > 4.90:
                        raise c.UNTWError(
                            c.EXIT_GATE_BLOCKED,
                            "CHUNK_LENGTH_RATIO_OUT_OF_BOUNDS",
                            f"{label} zh->vi ratio {zh_vi_ratio:.2f} outside hard bounds [2.15, 4.90] (src_han={zh_han_cnt}).",
                        )
                    if zh_vi_ratio < 2.55 or zh_vi_ratio > 4.15:
                        warnings.append(f"CHUNK_LENGTH_RATIO_WARNING ({label}): zh->vi ratio {zh_vi_ratio:.2f} outside soft band [2.55, 4.15].")
            elif src_nws >= min_ratio_chars:
                expected_r = float(eff["target_density_factor"]) / max(0.1, float(eff["source_density_factor"]))
                ratio = dst_nws / float(src_nws)
                if ratio < expected_r * 0.30 or ratio > expected_r * 3.50:
                    raise c.UNTWError(
                        c.EXIT_GATE_BLOCKED,
                        "CHUNK_LENGTH_RATIO_OUT_OF_BOUNDS",
                        f"{label} length ratio {ratio:.2f} outside density bounds around expected {expected_r:.2f}.",
                    )
                if ratio < expected_r * 0.50 or ratio > expected_r * 2.20:
                    warnings.append(f"CHUNK_LENGTH_RATIO_WARNING ({label}): ratio {ratio:.2f} vs expected {expected_r:.2f}.")

        src_ch_spans: dict[int, str] = {}
        sc_p = bd / "SOURCE_CLEAN.txt"
        if sc_p.is_file():
            src_ch_spans = {
                s.chapter_num: s.normalized_text
                for s in c.parse_chapters_from_bytes(
                    c.read_bytes_strict(sc_p),
                    profile["chapter_heading_regex"],
                    false_heading_guards=profile.get("false_heading_guards", []),
                    dialogue_openers=c.get_dialogue_openers(profile),
                )
            }

        src_slice = _source_slice_for_chunk(bd, profile, chunk_obj)
        if sub_idx is not None and int(sub_idx) >= 2:
            _check_leftover_script_for_ch(want_chs[0] if want_chs else None, out_text)
            if src_slice:
                _check_ratio_pair(src_slice, out_text, args.chunk)
        else:
            split_part1 = len(dst_spans) == 1 and int(chunk_obj.get("sub_chunk_total") or 1) > 1
            for sp in dst_spans:
                _check_leftover_script_for_ch(sp.chapter_num, sp.normalized_text)
                if sp.chapter_num in verified_title_only_set and sp.body_nonempty_lines == 0:
                    continue
                ch_src_text = src_slice if (split_part1 and src_slice) else src_ch_spans.get(sp.chapter_num, "")
                if ch_src_text:
                    _check_ratio_pair(ch_src_text, sp.normalized_text, f"{args.chunk} ch.{sp.chapter_num}")

        if src_slice:
            dst_run, dst_sample = _max_consecutive_block_repeats(out_text, min_chars=80)
            if dst_run >= 2:
                src_run, _ = _max_consecutive_block_repeats(src_slice, min_chars=40)
                if src_run < dst_run:
                    if dst_run >= 3:
                        raise c.UNTWError(
                            c.EXIT_GATE_BLOCKED,
                            "CHUNK_REPETITION_LOOP",
                            f"Detected {dst_run}x consecutive duplicated block (>=80 chars) absent from source: {dst_sample!r}",
                        )
                    warnings.append(f"CHUNK_REPETITION_WARNING: {dst_run}x consecutive block repeat not matched in source.")

        # High-precision W3 advisory sentinels (<1% FP: odd straight quote, trailing bracket truncation, large para delta)
        if src_slice:
            _dq_cnt_u = out_text.count('"')
            if _dq_cnt_u % 2 == 1:
                warnings.append(f"W3_ODD_DOUBLE_QUOTE_ADVISORY:{args.chunk}:count={_dq_cnt_u}")
            _sb_ne_u = [ln.strip() for ln in src_slice.splitlines() if ln.strip()]
            _ob_ne_u = [ln.strip() for ln in out_text.splitlines() if ln.strip()]
            if _sb_ne_u and _ob_ne_u:
                _src_tail_u = _sb_ne_u[-1]
                _out_tail_u = _ob_ne_u[-1]
                if _src_tail_u and _src_tail_u[-1] in {"】", "」", "』", "》"}:
                    if not any(_out_tail_u.endswith(ch_end) for ch_end in ("]", '"', "'", "”", "’", ")", ".", "!", "?", "…", "】", "」", "』", "》")):
                        warnings.append(f"W3_TRAILING_BRACKET_TRUNCATION_ADVISORY:{args.chunk}")
                _sn_u, _on_u = len(_sb_ne_u), len(_ob_ne_u)
                if abs(_on_u - _sn_u) > max(3, int(_sn_u * 0.15)):
                    warnings.append(f"W3_LARGE_PARAGRAPH_DELTA_ADVISORY:{args.chunk}:src={_sn_u}:out={_on_u}")

        # Optional newterms TSV check (strict 3-column schema + SHA lock)
        nt_file = c.assert_no_junction_escape(w3_dir / f"newterms_{args.chunk}_{active_attempt}.tsv", bd / "staging")
        nt_sha: str | None = None
        if nt_file.is_file():
            nt_raw = c.read_bytes_strict(nt_file)
            _parse_newterms_tsv(nt_raw.decode("utf-8", errors="strict"), nt_file.name)
            nt_sha = c.sha256_bytes(nt_raw)

        new_out_sha = c.sha256_bytes(out_bytes)
        res_chk: dict[str, Any] = {
            "status": "OK",
            "check_only": bool(getattr(args, "check_only", False)),
            "chunk_id": args.chunk,
            "attempt_id": active_attempt,
            "lane_generation": active_gen,
            "output_sha256": new_out_sha,
            "newterms_sha256": nt_sha,
            "warnings": warnings,
        }
        if language_warning:
            res_chk["language_warning"] = language_warning
        return res_chk, chunk_obj


def cmd_validate_w3_chunk(args: Any, workspace: Path) -> dict[str, Any]:
    nd = c.get_novel_dir(workspace, args.novel)
    bd = c.get_batch_dir(nd, args.batch)
    if getattr(args, "check_only", False):
        if _has_pending_wal_intents_readonly(nd, bd):
            raise c.UNTWError(
                c.EXIT_LOCK_BUSY,
                "WAL_RECOVERY_REQUIRED",
                "Pending WAL transaction detected; run a normal Main command to recover before read-only --check-only.",
            )
        profile = c.load_json_validated(nd / "NOVEL_PROFILE.json", "NOVEL_PROFILE")
        bstate = c.load_json_validated(bd / "BATCH_STATE.json", "BATCH_STATE")
        mg = c.load_json_validated(nd / "MASTER_GLOSSARY.json", "MASTER_GLOSSARY")
        res_chk, _chunk_obj = _run_validate_w3_chunk_impl(nd, bd, profile, bstate, mg, args)
        return res_chk

    with c.novel_commit_lock(nd, op="validate_w3_chunk"):
        profile = c.load_json_validated(nd / "NOVEL_PROFILE.json", "NOVEL_PROFILE")
        bstate = c.load_json_validated(bd / "BATCH_STATE.json", "BATCH_STATE")
        mg = c.load_json_validated(nd / "MASTER_GLOSSARY.json", "MASTER_GLOSSARY")
        res_chk, chunk_obj = _run_validate_w3_chunk_impl(nd, bd, profile, bstate, mg, args)
        active_gen = int(res_chk["lane_generation"])
        active_attempt = int(res_chk["attempt_id"])
        new_out_sha = str(res_chk["output_sha256"])
        nt_sha = res_chk["newterms_sha256"]
        warnings = list(res_chk.get("warnings") or [])
        language_warning = res_chk.get("language_warning")
        w3_dir = bd / "staging" / "w3_chunks"
        prev_out_sha = chunk_obj.get("output_sha256")
        prev_nt_sha = chunk_obj.get("newterms_sha256")
        chunk_obj["status"] = "validated"
        chunk_obj["output_sha256"] = new_out_sha
        chunk_obj["newterms_sha256"] = nt_sha
        chunk_obj["lane_generation"] = active_gen
        # Invalidate any previously merged RAW0 binding if chunk output/newterms changed
        if prev_out_sha != new_out_sha or prev_nt_sha != nt_sha:
            bstate["w3_merged_raw0_sha"] = None
        bstate["updated_at"] = c.utc_now_iso()

        manifest_path = w3_dir / "W3_MANIFEST.json"
        manifest = vs.strict_json_loads(c.read_utf8_strict(manifest_path)) if manifest_path.is_file() else {"schema_version": 1}
        manifest["chunks"] = bstate["w3_chunks"]
        manifest["updated_at"] = bstate["updated_at"]

        c.run_wal_transaction(
            nd,
            bd / "history",
            [
                (bd / "BATCH_STATE.json", (json.dumps(bstate, ensure_ascii=False, indent=2) + "\n").encode("utf-8")),
                (manifest_path, (json.dumps(manifest, ensure_ascii=False, indent=2) + "\n").encode("utf-8")),
            ],
            op_name="validate_w3_chunk",
        )
    res: dict[str, Any] = {
        "status": "OK",
        "chunk_id": args.chunk,
        "attempt_id": active_attempt,
        "lane_generation": active_gen,
        "output_sha256": chunk_obj["output_sha256"],
        "warnings": warnings,
    }
    if language_warning:
        res["language_warning"] = language_warning
    return res


def cmd_merge_w3_direct(args: Any, workspace: Path) -> dict[str, Any]:
    nd = c.get_novel_dir(workspace, args.novel)
    bd = c.get_batch_dir(nd, args.batch)
    with c.novel_commit_lock(nd, op="merge_w3_direct"):
        bstate = c.load_json_validated(bd / "BATCH_STATE.json", "BATCH_STATE")
        if bstate["w3_lane"] != "agent_direct":
            raise c.UNTWError(c.EXIT_GATE_BLOCKED, "NOT_AGENT_DIRECT_LANE", f"Batch lane is {bstate['w3_lane']!r}, not 'agent_direct'.")
        c.require_verified_w2_delivery(bstate, args.batch)
        active_gen = int(bstate.get("w3_lane_generation", 1))
        chunks = sorted(bstate.get("w3_chunks", []), key=_chunk_sort_key)
        if not chunks:
            raise c.UNTWError(c.EXIT_GATE_BLOCKED, "W3_NOT_PLANNED", "No w3_chunks planned.")

        w3_dir = bd / "staging" / "w3_chunks"
        seen_chapters: list[int] = []
        merged_parts: list[str] = []
        newterm_map: dict[str, set[str]] = {}
        newterm_records: list[dict[str, Any]] = []
        subchunk_groups: dict[str, list[dict[str, Any]]] = {}

        # First pass: verify all chunks validated, generation matches, SHA intact, and gather sub-chunk groups
        chunk_texts: dict[str, str] = {}
        for ch in chunks:
            ch_gen = int(ch.get("lane_generation", active_gen))
            if ch_gen != active_gen:
                raise c.UNTWError(
                    c.EXIT_CONFLICT,
                    "STALE_LANE_GENERATION",
                    f"Chunk {ch['chunk_id']!r} lane_generation {ch_gen} != active {active_gen}.",
                )
            if ch["status"] != "validated" or not ch["output_sha256"]:
                raise c.UNTWError(c.EXIT_GATE_BLOCKED, "CHUNK_NOT_VALIDATED", f"Chunk {ch['chunk_id']!r} is not validated (status={ch['status']!r}).")
            ofile = c.assert_no_junction_escape(w3_dir / f"{ch['chunk_id']}_{ch['attempt_id']}.txt", bd / "staging")
            raw = c.read_bytes_strict(ofile)
            if c.sha256_bytes(raw) != ch["output_sha256"]:
                raise c.UNTWError(c.EXIT_CONFLICT, "CHUNK_SHA_DRIFT", f"Chunk {ch['chunk_id']!r} modified after validation.")
            chunk_texts[ch["chunk_id"]] = raw.decode("utf-8", errors="strict").strip()

            nt_file = c.assert_no_junction_escape(w3_dir / f"newterms_{ch['chunk_id']}_{ch['attempt_id']}.tsv", bd / "staging")
            want_nt_sha = ch.get("newterms_sha256")
            if want_nt_sha is None:
                if nt_file.is_file():
                    raise c.UNTWError(
                        c.EXIT_CONFLICT,
                        "NEWTERMS_SHA_DRIFT",
                        f"Unvalidated newterms TSV appeared after validation for chunk {ch['chunk_id']!r}; re-run validate-w3-chunk.",
                    )
            else:
                if not nt_file.is_file():
                    raise c.UNTWError(
                        c.EXIT_CONFLICT,
                        "NEWTERMS_SHA_DRIFT",
                        f"Validated newterms TSV missing for chunk {ch['chunk_id']!r}; re-run validate-w3-chunk.",
                    )
                nt_raw = c.read_bytes_strict(nt_file)
                if c.sha256_bytes(nt_raw) != want_nt_sha:
                    raise c.UNTWError(
                        c.EXIT_CONFLICT,
                        "NEWTERMS_SHA_DRIFT",
                        f"newterms TSV for chunk {ch['chunk_id']!r} modified after validation; re-run validate-w3-chunk.",
                    )
                for src_t, dst_t, cat_t in _parse_newterms_tsv(nt_raw.decode("utf-8", errors="strict"), nt_file.name):
                    newterm_map.setdefault(src_t, set()).add(dst_t)
                    newterm_records.append(
                        {"source": src_t, "target": dst_t, "category": cat_t, "chunk_id": ch["chunk_id"], "chapters": list(ch["chapters"])}
                    )

            p_id = ch.get("parent_chunk_id")
            if p_id and ch.get("sub_chunk_index") is not None:
                subchunk_groups.setdefault(str(p_id), []).append(ch)

        emitted_groups: set[str] = set()
        for ch in chunks:
            p_id = ch.get("parent_chunk_id")
            if p_id and ch.get("sub_chunk_index") is not None:
                gp = str(p_id)
                if gp in emitted_groups:
                    continue
                emitted_groups.add(gp)
                grp = sorted(subchunk_groups[gp], key=lambda x: int(x["sub_chunk_index"]))
                want_total = int(grp[0].get("sub_chunk_total") or len(grp))
                got_indices = [int(x["sub_chunk_index"]) for x in grp]
                if got_indices != list(range(1, want_total + 1)):
                    raise c.UNTWError(
                        c.EXIT_CONFLICT,
                        "INCOMPLETE_MEGA_SUBCHUNKS",
                        f"Sub-chunks for {gp!r} incomplete: got indices {got_indices}, expected 1..{want_total}.",
                    )
                for num in grp[0]["chapters"]:
                    if num in seen_chapters:
                        raise c.UNTWError(c.EXIT_CONFLICT, "DUPLICATE_CHUNK_CHAPTER", f"Duplicate chapter {num} across chunks.")
                    seen_chapters.append(num)
                merged_parts.append("\n\n".join(chunk_texts[x["chunk_id"]] for x in grp))
            else:
                for num in ch["chapters"]:
                    if num in seen_chapters:
                        raise c.UNTWError(c.EXIT_CONFLICT, "DUPLICATE_CHUNK_CHAPTER", f"Duplicate chapter {num} across chunks.")
                    seen_chapters.append(num)
                merged_parts.append(chunk_texts[ch["chunk_id"]])

        if sorted(seen_chapters) != sorted(bstate["active_chapters"]):
            raise c.UNTWError(
                c.EXIT_GATE_BLOCKED,
                "MISSING_CHUNK_CHAPTERS",
                f"Merged chapters {sorted(seen_chapters)} != active_chapters {sorted(bstate['active_chapters'])}.",
            )

        newterm_chunks: dict[str, set[str]] = {}
        for rec in newterm_records:
            newterm_chunks.setdefault(rec["source"], set()).add(str(rec["chunk_id"]))
        recurring_or_conflicting_newterms: list[dict[str, Any]] = []
        for src_k in sorted(newterm_map):
            tgts_s = sorted(newterm_map[src_k])
            chks_s = sorted(newterm_chunks.get(src_k, set()))
            if len(tgts_s) > 1 or len(chks_s) >= 2:
                recurring_or_conflicting_newterms.append(
                    {
                        "source": src_k,
                        "targets": tgts_s,
                        "chunks": chks_s,
                        "chunk_count": len(chks_s),
                        "conflicting": len(tgts_s) > 1,
                    }
                )

        conflicts = {k: sorted(v) for k, v in newterm_map.items() if len(v) > 1}
        if conflicts:
            raise c.UNTWError(
                c.EXIT_CONFLICT,
                "NEWTERMS_CONFLICT",
                f"Conflicting new-term translations across W3 chunks: {conflicts}",
                {"conflicts": conflicts, "recurring_or_conflicting_newterms": recurring_or_conflicting_newterms},
            )

        merged_bytes = ("\n\n".join(merged_parts) + "\n").encode("utf-8")
        out_raw = c.assert_no_junction_escape(bd / "staging" / "W3_DIRECT_MERGED_RAW0.txt", bd / "staging")
        sha = c.atomic_write_bytes(out_raw, merged_bytes, allowed_root=nd)

        # F6: Preserve collected W3 newterms to w3_newterms_merged.json & WORKFLOW_FEEDBACK_QUEUE.jsonl (idempotent!)
        newterms_merged_path: str | None = None
        feedback_items_added = 0
        if newterm_records:
            merged_nt_file = c.assert_no_junction_escape(bd / "staging" / "w3_newterms_merged.json", bd / "staging")
            dedup_terms: list[dict[str, Any]] = []
            seen_src: set[str] = set()
            for rec in newterm_records:
                if rec["source"] not in seen_src:
                    seen_src.add(rec["source"])
                    dedup_terms.append(rec)
            c.atomic_write_json(
                merged_nt_file,
                {
                    "schema_version": 1,
                    "novel_id": args.novel,
                    "batch_id": args.batch,
                    "lane_generation": active_gen,
                    "term_count": len(dedup_terms),
                    "collected_at": c.utc_now_iso(),
                    "terms": dedup_terms,
                    "recurring_or_conflicting_newterms": recurring_or_conflicting_newterms,
                },
                allowed_root=nd,
            )
            newterms_merged_path = str(merged_nt_file)

            qpath = c.assert_no_junction_escape(bd / "staging" / "WORKFLOW_FEEDBACK_QUEUE.jsonl", bd / "staging")
            existing_ids: set[str] = set()
            existing_lines: list[str] = []
            if qpath.is_file():
                for ln in c.read_utf8_strict(qpath).splitlines():
                    if ln.strip():
                        existing_lines.append(ln)
                        try:
                            obj = vs.strict_json_loads(ln)
                            if isinstance(obj, dict) and obj.get("item_id"):
                                existing_ids.add(str(obj["item_id"]))
                        except Exception:
                            pass
            now = c.utc_now_iso()
            for rec in dedup_terms:
                item_id = f"w3_newterm:{args.batch}:g{active_gen}:{rec['chunk_id']}:{c.sha256_bytes(rec['source'].encode('utf-8'))[:10]}"
                if item_id in existing_ids:
                    continue
                existing_ids.add(item_id)
                existing_lines.append(
                    json.dumps(
                        {
                            "item_id": item_id,
                            "target_stage": "W4",
                            "status": "PENDING",
                            "kind": "w3_newterm_candidate",
                            "source": rec["source"],
                            "target": rec["target"],
                            "category": rec["category"],
                            "chunk_id": rec["chunk_id"],
                            "chapters": rec["chapters"],
                            "lane_generation": active_gen,
                            "created_at": now,
                        },
                        ensure_ascii=False,
                    )
                )
                feedback_items_added += 1
            if feedback_items_added > 0:
                c.atomic_write_bytes(qpath, ("\n".join(existing_lines) + "\n").encode("utf-8"), allowed_root=nd)
                for ch in chunks:
                    if ch.get("newterms_sha256"):
                        ch["feedback_emitted_gen"] = active_gen
        bstate["w3_merged_raw0_sha"] = sha
        bstate["updated_at"] = c.utc_now_iso()
        c.run_wal_transaction(
            nd,
            bd / "history",
            [(bd / "BATCH_STATE.json", (json.dumps(bstate, ensure_ascii=False, indent=2) + "\n").encode("utf-8"))],
            op_name="merge_w3_direct",
        )
    return {
        "status": "OK",
        "merged_raw0_path": str(out_raw),
        "sha256": sha,
        "chapters_merged": len(seen_chapters),
        "new_terms_collected": len(newterm_map),
        "newterms_merged_path": newterms_merged_path,
        "recurring_or_conflicting_newterms": recurring_or_conflicting_newterms,
        "feedback_queue_items_added": feedback_items_added,
        "next_step": "Run integrity.py intake-raw0 -> radar.py scan -> independent W4 review.",
    }


# ---------------------------------------------------------------------------
# Gate W4 Intake: intake-raw0
# ---------------------------------------------------------------------------

def cmd_intake_raw0(args: Any, workspace: Path) -> dict[str, Any]:
    nd = c.get_novel_dir(workspace, args.novel)
    bd = c.get_batch_dir(nd, args.batch)
    raw0_src = c.check_input_path(args.raw0, workspace, novel_id=args.novel, allow_external=True)
    raw_bytes = c.read_bytes_strict(raw0_src)
    try:
        raw_text = raw_bytes.decode("utf-8", errors="strict")
    except UnicodeDecodeError as exc:
        raise c.UNTWError(c.EXIT_IO, "UTF8_DECODE_ERROR", f"RAW0 must be valid UTF-8: {exc}") from exc
    if "\ufffd" in raw_text:
        raise c.UNTWError(c.EXIT_IO, "REPLACEMENT_CHAR_ERROR", "RAW0 contains U+FFFD.")
    raw_sha = c.sha256_bytes(raw_bytes)

    with c.novel_commit_lock(nd, op="intake_raw0"):
        profile = c.load_json_validated(nd / "NOVEL_PROFILE.json", "NOVEL_PROFILE")
        bstate = c.load_json_validated(bd / "BATCH_STATE.json", "BATCH_STATE")
        mg = c.load_json_validated(nd / "MASTER_GLOSSARY.json", "MASTER_GLOSSARY")

        if bstate["w3_lane"] == "external_adapter":
            if (
                bstate.get("lifecycle_flags", {}).get("batch_effective") is not True
                or not bstate.get("delivery_id")
                or bstate["delivery_id"] != args.delivery_id
            ):
                raise c.UNTWError(c.EXIT_GATE_BLOCKED, "DELIVERY_UNVERIFIED", f"Delivery {args.delivery_id!r} not verified for batch {args.batch!r}.")
            pinned_rcpt_rel = bstate.get("delivery_receipt_relpath")
            pinned_dir_rel = bstate.get("delivery_dir_relpath")
            if pinned_rcpt_rel:
                rcpt_cand = bd / pinned_rcpt_rel
                if not rcpt_cand.is_file():
                    rcpt_cand = nd / pinned_rcpt_rel
                if not rcpt_cand.is_file():
                    raise c.UNTWError(c.EXIT_GATE_BLOCKED, "DELIVERY_UNVERIFIED", f"Pinned W2 delivery receipt missing: {pinned_rcpt_rel!r}.")
                pinned_rcpt = vs.strict_json_loads(c.read_utf8_strict(c.assert_no_junction_escape(rcpt_cand, nd)))
                live_master_sha = c.sha256_file(nd / "MASTER_GLOSSARY.json")
                if (
                    pinned_rcpt.get("verified_pass") is not True
                    or pinned_rcpt.get("delivery_id", bstate.get("delivery_id")) != args.delivery_id
                    or pinned_rcpt.get("master_sha256") != live_master_sha
                ):
                    raise c.UNTWError(c.EXIT_GATE_BLOCKED, "DELIVERY_UNVERIFIED", "Pinned W2 delivery receipt failed lineage/delivery verification.")
            pinned_style_name = bstate.get("style_projection_filename")
            pinned_style_sha = bstate.get("style_projection_sha")
            if pinned_dir_rel and pinned_style_name and pinned_style_sha:
                style_p = c.assert_no_junction_escape(bd / pinned_dir_rel / pinned_style_name, bd / "deliveries")
                if not style_p.is_file() or c.sha256_file(style_p) != pinned_style_sha:
                    raise c.UNTWError(c.EXIT_GATE_BLOCKED, "DELIVERY_STYLE_DRIFT", "Pinned W2 delivery style projection modified or missing.")
        else:
            verified_did = c.require_verified_w2_delivery(bstate, args.batch)
            if args.delivery_id != verified_did:
                raise c.UNTWError(
                    c.EXIT_GATE_BLOCKED,
                    "DELIVERY_UNVERIFIED",
                    f"Delivery {args.delivery_id!r} does not match verified W2 delivery {verified_did!r} for batch {args.batch!r}.",
                )
            merged_sha = bstate.get("w3_merged_raw0_sha")
            if not isinstance(merged_sha, str) or not vs.HEX64_RE.fullmatch(merged_sha):
                raise c.UNTWError(
                    c.EXIT_GATE_BLOCKED,
                    "W3_MERGE_REQUIRED",
                    f"Batch {args.batch!r} (agent_direct) requires integrity.py merge-w3-direct before intake-raw0.",
                )
            if raw_sha != merged_sha:
                raise c.UNTWError(
                    c.EXIT_CONFLICT,
                    "W3_MERGED_RAW0_MISMATCH",
                    f"Incoming RAW0 SHA {raw_sha} does not match verified w3_merged_raw0_sha {merged_sha}.",
                )

        if bstate.get("raw0_sha"):
            if bstate["raw0_sha"] == raw_sha and (bstate.get("delivery_id") == args.delivery_id or bstate["w3_lane"] == "agent_direct"):
                return {"status": "NOOP", "raw0_sha": raw_sha, "delivery_id": args.delivery_id}
            raise c.UNTWError(c.EXIT_CONFLICT, "RAW0_ALREADY_BOUND", "RAW0.txt is immutable and already bound to a different SHA.")

        eff = profile["effective_config"]
        ok_lang, lang_diag = verify_target_language_2stage(
            raw_text,
            source_lang=profile["source_language"],
            target_lang=profile["target_language"],
            source_markers=eff["source_detection_markers"],
            target_markers=eff["target_detection_markers"],
            master_terms=mg.get("terms", []),
        )
        if not ok_lang:
            raise c.UNTWError(
                c.EXIT_GATE_BLOCKED,
                "RAW0_WRONG_LANGUAGE",
                f"RAW0 failed 2-Stage Language Verifier ({lang_diag.get('reason')}); filename never overrides content.",
                lang_diag,
            )

        spans = c.parse_chapters_from_bytes(
            raw_bytes,
            c.get_target_heading_regex(profile),
            dialogue_openers=c.get_dialogue_openers(profile),
            target_number_regex=c.get_target_number_regex(profile),
        )
        got_chs = [s.chapter_num for s in spans]
        if sorted(got_chs) != sorted(bstate["active_chapters"]):
            raise c.UNTWError(
                c.EXIT_GATE_BLOCKED,
                "RAW0_CHAPTER_PARITY",
                f"RAW0 chapters {sorted(got_chs)} != active_chapters {sorted(bstate['active_chapters'])}.",
            )

        bstate["raw0_sha"] = raw_sha
        bstate["raw0_origin"] = "w3_direct" if bstate["w3_lane"] == "agent_direct" else "external_adapter"
        bstate["lifecycle_flags"]["gui_imported"] = bstate["w3_lane"] == "external_adapter"
        bstate["reader_current_sha"] = raw_sha
        bstate["delivery_id"] = args.delivery_id
        bstate["style_projection_sha_at_raw0"] = bstate.get("style_projection_sha")
        bstate["stage"] = "W4"
        bstate["current_gate"] = "W4_INTAKE_PASS"
        bstate["updated_at"] = c.utc_now_iso()
        for ch in bstate["active_chapters"]:
            bstate["chapters"][str(ch)]["input_sha256"] = raw_sha

        writes = [
            (bd / "RAW0.txt", raw_bytes),
            (bd / "Reader_CURRENT.txt", raw_bytes),
            (bd / "history" / "Reader_LAST_COMMITTED.txt", raw_bytes),
            (bd / "BATCH_STATE.json", (json.dumps(bstate, ensure_ascii=False, indent=2) + "\n").encode("utf-8")),
        ]
        c.run_wal_transaction(nd, bd / "history", writes, op_name="intake_raw0")
    out: dict[str, Any] = {"status": "OK", "raw0_sha": raw_sha, "raw0_origin": bstate["raw0_origin"], "language_check": lang_diag}
    if lang_diag.get("verdict") == "INCONCLUSIVE":
        out["language_warning"] = f"INCONCLUSIVE_LANGUAGE_CHECK: {lang_diag.get('reason')}"
    return out


# ---------------------------------------------------------------------------
# Gate W4 Close: check-a51 (SEMANTIC_VERIFIED vs SPOT_CHECKED + Feedback Queue)
# ---------------------------------------------------------------------------

def _check_feedback_queue_zero_pending(queue_path: Path, target_stage: str) -> list[str]:
    if not queue_path.is_file():
        return []
    raw_lines = c.read_utf8_strict(queue_path).splitlines()
    latest_by_key: dict[tuple[str, str], str] = {}
    for idx, line in enumerate(raw_lines, start=1):
        if not line.strip():
            continue
        try:
            obj = vs.strict_json_loads(line)
        except Exception as exc:
            raise c.UNTWError(c.EXIT_IO, "INVALID_FEEDBACK_QUEUE", f"Corrupt JSONL line {idx} in {queue_path}: {exc}") from exc
        if not isinstance(obj, dict) or not obj.get("item_id"):
            raise c.UNTWError(c.EXIT_IO, "INVALID_FEEDBACK_QUEUE", f"Missing item_id at line {idx} in {queue_path}")
        stg = str(obj.get("target_stage", "ANY"))
        key = (stg, str(obj["item_id"]))
        latest_by_key[key] = str(obj.get("status", "PENDING"))
    pending = [f"{k[0]}:{k[1]}" for k, st in latest_by_key.items() if k[0] == target_stage and st == "PENDING"]
    return sorted(pending)


def _chapter_unchanged_since_reader_sha(
    nd: Path,
    bd: Path,
    profile: dict[str, Any],
    live_bytes: bytes,
    ch: int,
    prior_sha: str | None,
) -> bool:
    """Return True iff chapter ch's exact bytes in Reader_CURRENT.txt match a historical Reader snapshot with SHA prior_sha."""
    if not prior_sha or not vs.HEX64_RE.fullmatch(prior_sha):
        return False
    h_re = c.get_target_heading_regex(profile)
    openers = c.get_dialogue_openers(profile)
    num_re = c.get_target_number_regex(profile)
    live_spans = {s.chapter_num: s for s in c.parse_chapters_from_bytes(live_bytes, h_re, dialogue_openers=openers, target_number_regex=num_re)}
    if ch not in live_spans:
        return False
    live_ch_sha = live_spans[ch].byte_sha256
    cand_paths: list[Path] = [bd / "RAW0.txt", bd / "history" / "Reader_LAST_COMMITTED.txt"]
    for hist_dir in (bd / "history", nd / "history" / "posted_readers"):
        if hist_dir.is_dir():
            cand_paths.extend(sorted(hist_dir.glob("*.txt")))
    for cp in cand_paths:
        if not cp.is_file() or c.is_reparse_or_symlink(cp):
            continue
        b = c.read_bytes_strict(cp)
        if c.sha256_bytes(b) == prior_sha:
            p_spans = {s.chapter_num: s for s in c.parse_chapters_from_bytes(b, h_re, dialogue_openers=openers, target_number_regex=num_re)}
            return ch in p_spans and p_spans[ch].byte_sha256 == live_ch_sha
    return False


def check_a51_scoped(
    workspace: Path,
    nd: Path,
    bd: Path,
    *,
    scope_chapters: set[int],
) -> dict[str, Any]:
    """Read-only scoped A51 verification for --publish-only --chapters (never mutates/inflates batch release_ready)."""
    if not scope_chapters:
        raise c.UNTWError(c.EXIT_USAGE, "EMPTY_SCOPE_CHAPTERS", "scope_chapters must be non-empty.")
    profile = c.load_json_validated(nd / "NOVEL_PROFILE.json", "NOVEL_PROFILE")
    bstate = c.load_json_validated(bd / "BATCH_STATE.json", "BATCH_STATE")
    live_ver = c.get_live_authority_version(nd)
    if bstate["contamination_flag"] == "CONTAMINATED":
        raise c.UNTWError(c.EXIT_GATE_BLOCKED, "BLIND_CONTEXT_CONTAMINATED", "Batch is permanently marked CONTAMINATED.")
    reader_path = bd / "Reader_CURRENT.txt"
    if not reader_path.is_file():
        raise c.UNTWError(c.EXIT_GATE_BLOCKED, "READER_MISSING", "Missing Reader_CURRENT.txt.")
    live_bytes = c.read_bytes_strict(reader_path)
    live_reader_sha = c.sha256_bytes(live_bytes)
    if bstate.get("reader_current_sha") != live_reader_sha:
        raise c.UNTWError(c.EXIT_CONFLICT, "UNSYNCED_MANUAL_EDIT", "Reader_CURRENT.txt SHA drifted; run sync-manual-edit first.")

    ledger_entries: list[dict[str, Any]] = []
    ledger_path = bd / "QA_LEDGER.jsonl"
    if ledger_path.is_file():
        for ln in c.read_utf8_strict(ledger_path).splitlines():
            if ln.strip():
                ledger_entries.append(vs.strict_json_loads(ln))

    releasable_set = set(bstate["releasable_chapters"])
    for ch in sorted(scope_chapters):
        if ch not in releasable_set:
            raise c.UNTWError(c.EXIT_GATE_BLOCKED, "HOLD_OR_EXCLUDED_CHAPTER", f"Chapter {ch} is HOLD or not releasable.")
        cobj = bstate["chapters"].get(str(ch))
        if not isinstance(cobj, dict):
            raise c.UNTWError(c.EXIT_GATE_BLOCKED, "CHAPTER_NOT_IN_BATCH", f"Chapter {ch} not found in BATCH_STATE.")
        if cobj.get("state") == "stale":
            raise c.UNTWError(c.EXIT_GATE_BLOCKED, "STALE_CHAPTER_REMAINS", f"Scoped chapter {ch} is stale.")
        ch_sha_ok = cobj.get("input_sha256") == live_reader_sha or _chapter_unchanged_since_reader_sha(
            nd, bd, profile, live_bytes, ch, cobj.get("input_sha256")
        )
        if not ch_sha_ok:
            raise c.UNTWError(c.EXIT_GATE_BLOCKED, "CHAPTER_INPUT_SHA_STALE", f"Scoped chapter {ch} input_sha256 is stale.")
        if int(cobj.get("reviewed_authority_version", 0)) != live_ver:
            raise c.UNTWError(c.EXIT_GATE_BLOCKED, "CHAPTER_AUTHORITY_STALE", f"Scoped chapter {ch} authority version stale.")
        if cobj.get("state") not in {"verified", "spot_checked"}:
            raise c.UNTWError(c.EXIT_GATE_BLOCKED, "SEMANTIC_REVIEW_REQUIRED", f"Scoped chapter {ch} is not verified.")

    # Check open/blocking ledger items ONLY inside scope_chapters (closing PASS MUST appear AFTER blocking finding!)
    for idx_e, e in enumerate(ledger_entries):
        ch = e.get("chapter_id")
        if ch is None or int(ch) not in scope_chapters:
            continue
        if e.get("action_status") == "OPEN":
            raise c.UNTWError(c.EXIT_GATE_BLOCKED, "OPEN_WARNING_REMAINS", f"Open finding on scoped chapter {ch}.")
        if e.get("blocking_level") in {"A", "B"} and e.get("verdict") in {"FAIL", "BLOCKED", "HOLD"}:
            fid = e.get("finding_id")
            closed = any(
                e2.get("chapter_id") == ch
                and e2.get("finding_id") == fid
                and e2.get("verdict") == "PASS"
                and (
                    e2.get("reader_readback_sha") == live_reader_sha
                    or _chapter_unchanged_since_reader_sha(nd, bd, profile, live_bytes, int(ch), e2.get("reader_readback_sha"))
                )
                for e2 in ledger_entries[idx_e + 1 :]
            )
            if not closed:
                raise c.UNTWError(c.EXIT_GATE_BLOCKED, "UNRESOLVED_SCOPED_BLOCKING_FINDING", f"Unresolved blocking finding {fid!r} on scoped chapter {ch}.")

    unrelated_warnings: list[str] = []
    for ch in sorted(releasable_set - scope_chapters):
        cobj = bstate["chapters"].get(str(ch), {})
        if cobj.get("state") != "verified":
            unrelated_warnings.append(f"chapter {ch} state={cobj.get('state')!r} (outside publish scope)")

    return {
        "status": "OK",
        "gate": "A51_SCOPED_PASS",
        "scope_chapters": sorted(scope_chapters),
        "release_ready_unchanged": True,
        "unrelated_batch_warnings": unrelated_warnings,
    }


def cmd_check_a51(args: Any, workspace: Path) -> dict[str, Any]:
    nd = c.get_novel_dir(workspace, args.novel)
    bd = c.get_batch_dir(nd, args.batch)
    if getattr(args, "chapters", None):
        scoped = set(c.parse_chapter_selection(args.chapters))
        with c.novel_commit_lock(nd, op="check_a51_scoped"):
            return check_a51_scoped(workspace, nd, bd, scope_chapters=scoped)
    with c.novel_commit_lock(nd, op="check_a51"):
        bstate = c.load_json_validated(bd / "BATCH_STATE.json", "BATCH_STATE")
        live_ver = c.get_live_authority_version(nd)

        if bstate["contamination_flag"] == "CONTAMINATED":
            raise c.UNTWError(c.EXIT_GATE_BLOCKED, "BLIND_CONTEXT_CONTAMINATED", "Batch is permanently marked CONTAMINATED.")

        if int(bstate.get("authority_version", 0)) != live_ver or int(bstate.get("last_diffed_authority_version", 0)) != live_ver:
            raise c.UNTWError(c.EXIT_GATE_BLOCKED, "AUTHORITY_DIFF_STALE", "Run batch.py diff-master before check-a51.")

        ledger_entries: list[dict[str, Any]] = []
        ledger_path = bd / "QA_LEDGER.jsonl"
        if ledger_path.is_file():
            for idx, ln in enumerate(c.read_utf8_strict(ledger_path).splitlines(), start=1):
                if not ln.strip():
                    continue
                obj = vs.strict_json_loads(ln)
                errs = vs.validate_document("QA_LEDGER", obj)
                if errs:
                    raise c.UNTWError(c.EXIT_USAGE, "QA_LEDGER_INVALID", f"Line {idx}: {errs[0]}")
                ledger_entries.append(obj)

        if any(e["review_mode"] == "BLIND_CONTEXT_CONTAMINATED" for e in ledger_entries):
            bstate["contamination_flag"] = "CONTAMINATED"
            bstate["updated_at"] = c.utc_now_iso()
            c.run_wal_transaction(
                nd,
                bd / "history",
                [(bd / "BATCH_STATE.json", (json.dumps(bstate, ensure_ascii=False, indent=2) + "\n").encode("utf-8"))],
                op_name="mark_contaminated",
            )
            raise c.UNTWError(c.EXIT_GATE_BLOCKED, "BLIND_CONTEXT_CONTAMINATED", "BLIND_CONTEXT_CONTAMINATED entry found; batch marked CONTAMINATED.")

        reader_path = bd / "Reader_CURRENT.txt"
        if not reader_path.is_file():
            raise c.UNTWError(c.EXIT_GATE_BLOCKED, "READER_MISSING", f"Missing Reader_CURRENT.txt in batch {args.batch!r}.")
        live_reader_sha = c.sha256_file(reader_path)
        pinned_rdr = bstate.get("reader_current_sha")
        if not isinstance(pinned_rdr, str) or not pinned_rdr or pinned_rdr != live_reader_sha:
            raise c.UNTWError(
                c.EXIT_CONFLICT,
                "UNSYNCED_MANUAL_EDIT",
                "Reader_CURRENT.txt SHA missing or differs from BATCH_STATE.json; run 'guarded_patch.py sync-manual-edit' (/save-edits) first.",
            )

        # Fail-closed RAW0.txt, SOURCE_CLEAN.txt, and pinned W2 delivery_receipt parity (agent_direct + external adapters)
        pinned_raw0 = bstate.get("raw0_sha")
        raw0_p = bd / "RAW0.txt"
        if isinstance(pinned_raw0, str) and pinned_raw0.strip():
            if c.is_reparse_or_symlink(raw0_p) or not raw0_p.is_file() or c.sha256_file(c.assert_no_junction_escape(raw0_p, bd)) != pinned_raw0:
                raise c.UNTWError(
                    c.EXIT_GATE_BLOCKED,
                    "RAW0_SHA_MISMATCH",
                    "RAW0.txt is missing, symlinked, or SHA differs from pinned BATCH_STATE.raw0_sha.",
                )
        elif raw0_p.exists() or c.is_reparse_or_symlink(raw0_p):
            raise c.UNTWError(
                c.EXIT_GATE_BLOCKED,
                "RAW0_SHA_MISMATCH",
                "RAW0.txt is present on disk while BATCH_STATE.raw0_sha is unpinned.",
            )
        pinned_sc = bstate.get("source_clean_sha")
        sc_p_a51 = bd / "SOURCE_CLEAN.txt"
        if isinstance(pinned_sc, str) and pinned_sc.strip():
            if c.is_reparse_or_symlink(sc_p_a51) or not sc_p_a51.is_file() or c.sha256_file(c.assert_no_junction_escape(sc_p_a51, bd)) != pinned_sc:
                raise c.UNTWError(
                    c.EXIT_GATE_BLOCKED,
                    "SOURCE_CLEAN_SHA_MISMATCH",
                    "SOURCE_CLEAN.txt is missing, symlinked, or SHA differs from pinned BATCH_STATE.source_clean_sha.",
                )
        pinned_rcpt_rel = bstate.get("delivery_receipt_relpath")
        if isinstance(pinned_rcpt_rel, str) and pinned_rcpt_rel.strip():
            if not _is_safe_relpath(pinned_rcpt_rel):
                raise c.UNTWError(c.EXIT_GATE_BLOCKED, "DELIVERY_RECEIPT_DRIFT", f"Unsafe delivery_receipt_relpath: {pinned_rcpt_rel!r}.")
            rcpt_cand = bd / pinned_rcpt_rel
            if not rcpt_cand.exists():
                rcpt_cand = nd / pinned_rcpt_rel
            if c.is_reparse_or_symlink(rcpt_cand) or not rcpt_cand.is_file():
                raise c.UNTWError(c.EXIT_GATE_BLOCKED, "DELIVERY_RECEIPT_DRIFT", f"Pinned W2 delivery receipt missing: {pinned_rcpt_rel!r}.")
            rcpt_safe = c.assert_no_junction_escape(rcpt_cand, nd)
            try:
                rcpt_doc = vs.strict_json_loads(c.read_utf8_strict(rcpt_safe))
            except Exception as exc:
                raise c.UNTWError(c.EXIT_GATE_BLOCKED, "DELIVERY_RECEIPT_DRIFT", f"Corrupt W2 delivery receipt: {exc}") from exc
            if not isinstance(rcpt_doc, dict) or rcpt_doc.get("verified_pass") is not True:
                raise c.UNTWError(c.EXIT_GATE_BLOCKED, "DELIVERY_RECEIPT_DRIFT", "Pinned W2 delivery receipt lacks verified_pass=true.")
            if bstate.get("delivery_id") and str(rcpt_doc.get("delivery_id") or "") != str(bstate["delivery_id"]):
                raise c.UNTWError(c.EXIT_GATE_BLOCKED, "DELIVERY_RECEIPT_DRIFT", "Pinned W2 delivery receipt delivery_id mismatch.")
            if bstate.get("master_sha256") and rcpt_doc.get("master_sha256") is not None and rcpt_doc.get("master_sha256") != bstate.get("master_sha256"):
                raise c.UNTWError(c.EXIT_GATE_BLOCKED, "DELIVERY_RECEIPT_DRIFT", "Pinned W2 delivery receipt master_sha256 mismatch.")
            if pinned_sc and rcpt_doc.get("source_clean_sha") is not None and rcpt_doc.get("source_clean_sha") != pinned_sc:
                raise c.UNTWError(c.EXIT_GATE_BLOCKED, "DELIVERY_RECEIPT_DRIFT", "Pinned W2 delivery receipt source_clean_sha mismatch.")
            deliv_dir_rel = bstate.get("delivery_dir_relpath")
            fshas = rcpt_doc.get("file_shas")
            if not isinstance(fshas, dict) or not fshas:
                raise c.UNTWError(
                    c.EXIT_GATE_BLOCKED,
                    "DELIVERY_RECEIPT_DRIFT",
                    "Pinned W2 delivery receipt must declare non-empty file_shas.",
                )
            if not isinstance(deliv_dir_rel, str) or not deliv_dir_rel.strip() or not _is_safe_relpath(deliv_dir_rel):
                raise c.UNTWError(c.EXIT_GATE_BLOCKED, "DELIVERY_RECEIPT_DRIFT", "Pinned W2 delivery_dir_relpath missing or unsafe.")
            deliv_dir_p = c.assert_no_junction_escape(bd / deliv_dir_rel, bd / "deliveries")
            if not deliv_dir_p.is_dir():
                raise c.UNTWError(c.EXIT_GATE_BLOCKED, "DELIVERY_RECEIPT_DRIFT", f"Pinned W2 delivery directory missing: {deliv_dir_rel!r}.")
            for rel_f, exp_fsha in fshas.items():
                if not isinstance(rel_f, str) or not _is_safe_relpath(rel_f) or not isinstance(exp_fsha, str) or not vs.HEX64_RE.fullmatch(exp_fsha):
                    raise c.UNTWError(c.EXIT_GATE_BLOCKED, "DELIVERY_RECEIPT_DRIFT", f"Invalid file_shas entry in W2 delivery receipt: {rel_f!r}.")
                df_p = deliv_dir_p / rel_f
                if c.is_reparse_or_symlink(df_p) or not df_p.is_file() or c.sha256_file(c.assert_no_junction_escape(df_p, deliv_dir_p)) != exp_fsha:
                    raise c.UNTWError(
                        c.EXIT_GATE_BLOCKED,
                        "DELIVERY_RECEIPT_DRIFT",
                        f"Pinned W2 delivery file {rel_f!r} missing or SHA drifted from verified receipt.",
                    )
            # T2-P1-1: Also verify BATCH_STATE pinned style_projection_sha and batch_glossary_sha even if omitted from receipt file_shas
            pin_st_fn = bstate.get("style_projection_filename")
            pin_st_sha = bstate.get("style_projection_sha")
            if isinstance(pin_st_fn, str) and pin_st_fn.strip() and isinstance(pin_st_sha, str) and pin_st_sha.strip():
                if not _is_safe_relpath(pin_st_fn) or fshas.get(pin_st_fn) != pin_st_sha:
                    raise c.UNTWError(c.EXIT_GATE_BLOCKED, "DELIVERY_RECEIPT_DRIFT", f"Pinned style projection {pin_st_fn!r} missing or mismatched in W2 receipt file_shas.")
                st_p = deliv_dir_p / pin_st_fn
                if c.is_reparse_or_symlink(st_p) or not st_p.is_file() or c.sha256_file(c.assert_no_junction_escape(st_p, deliv_dir_p)) != pin_st_sha:
                    raise c.UNTWError(c.EXIT_GATE_BLOCKED, "DELIVERY_RECEIPT_DRIFT", f"Pinned style projection {pin_st_fn!r} drifted on disk.")
            pin_bg_sha = bstate.get("batch_glossary_sha")
            if isinstance(pin_bg_sha, str) and pin_bg_sha.strip():
                if fshas.get("BATCH_GLOSSARY.json") != pin_bg_sha:
                    raise c.UNTWError(c.EXIT_GATE_BLOCKED, "DELIVERY_RECEIPT_DRIFT", "Pinned BATCH_GLOSSARY.json missing or mismatched in W2 receipt file_shas.")
                bg_p = deliv_dir_p / "BATCH_GLOSSARY.json"
                if c.is_reparse_or_symlink(bg_p) or not bg_p.is_file() or c.sha256_file(c.assert_no_junction_escape(bg_p, deliv_dir_p)) != pin_bg_sha:
                    raise c.UNTWError(c.EXIT_GATE_BLOCKED, "DELIVERY_RECEIPT_DRIFT", "Pinned BATCH_GLOSSARY.json drifted on disk.")

        releasable = list(bstate["releasable_chapters"])
        radar_done_chs = {
            e["chapter_id"]
            for e in ledger_entries
            if e["state"] == "radar_done"
            and e["chapter_id"] is not None
            and (e.get("input_sha256") == live_reader_sha or e.get("reader_readback_sha") == live_reader_sha)
        }
        latest_sem_by_key: dict[tuple[int, str], dict[str, Any]] = {}
        translator_sessions: set[str] = {
            str(s).strip()
            for s in (bstate.get("w3_translator_sessions") or [])
            if isinstance(s, str) and s.strip()
        }
        for c_item in bstate.get("w3_chunks") or []:
            if isinstance(c_item, dict):
                wref = str(c_item.get("worker_session_ref") or "").strip()
                if wref:
                    translator_sessions.add(wref)

        # Collect verified wave package SHAs and optional expected_reviewers/dual_review_scope from review_pkg_manifest.json
        manifest_pkg_shas: set[str] = set()
        manifest_pkg_chapters: dict[str, set[int] | None] = {}
        manifest_docs_loaded: list[dict[str, Any]] = []
        has_review_pkg_manifest = False
        st_root_a51 = bd / "staging"
        if st_root_a51.is_dir():
            for mp in sorted(st_root_a51.rglob("review_pkg_manifest.json")):
                if c.is_reparse_or_symlink(mp) or not mp.is_file():
                    raise c.UNTWError(
                        c.EXIT_GATE_BLOCKED,
                        "INVALID_REVIEW_PKG_MANIFEST",
                        f"review_pkg_manifest.json must be a regular non-symlink file: {mp}",
                    )
                c.assert_no_junction_escape(mp, st_root_a51)
                has_review_pkg_manifest = True
                try:
                    mdoc = vs.strict_json_loads(c.read_utf8_strict(mp))
                except Exception as exc:
                    raise c.UNTWError(c.EXIT_GATE_BLOCKED, "INVALID_REVIEW_PKG_MANIFEST", f"Corrupt {mp.name}: {exc}") from exc
                if not isinstance(mdoc, dict):
                    raise c.UNTWError(c.EXIT_GATE_BLOCKED, "INVALID_REVIEW_PKG_MANIFEST", f"{mp.name} root must be JSON object.")
                if "expected_reviewers" in mdoc and mdoc["expected_reviewers"] is not None:
                    exp_r_val = mdoc["expected_reviewers"]
                    if not vs.is_strict_int(exp_r_val) or exp_r_val < 1:
                        raise c.UNTWError(
                            c.EXIT_GATE_BLOCKED,
                            "INVALID_REVIEW_PKG_MANIFEST",
                            f"{mp.name} expected_reviewers must be integer >= 1 (got {exp_r_val!r}).",
                        )
                dscope_val = mdoc.get("dual_review_scope")
                if dscope_val is not None and dscope_val != "all" and not isinstance(dscope_val, dict):
                    raise c.UNTWError(
                        c.EXIT_GATE_BLOCKED,
                        "INVALID_REVIEW_PKG_MANIFEST",
                        f"{mp.name} dual_review_scope must be 'all', object, or null.",
                    )
                manifest_docs_loaded.append(mdoc)
                # P1-5: Verify shared_authority_compact.json SHA declared in review_pkg_manifest.json
                sa_sha = mdoc.get("shared_authority_compact_sha256")
                if sa_sha is not None:
                    sa_sha_s = str(sa_sha).strip().lower()
                    if not isinstance(sa_sha, str) or not vs.HEX64_RE.fullmatch(sa_sha_s):
                        raise c.UNTWError(
                            c.EXIT_GATE_BLOCKED,
                            "INVALID_REVIEW_PKG_MANIFEST",
                            f"{mp.name} has invalid shared_authority_compact_sha256.",
                        )
                    sa_rel = str(mdoc.get("shared_authority_compact") or "shared_authority_compact.json").strip()
                    if not _is_safe_relpath(sa_rel):
                        raise c.UNTWError(c.EXIT_GATE_BLOCKED, "REVIEW_PACKAGE_SHA_MISMATCH", f"Unsafe shared authority path: {sa_rel!r}.")
                    sa_p = mp.parent / sa_rel.replace("\\", "/")
                    if c.is_reparse_or_symlink(sa_p) or not sa_p.is_file() or c.sha256_file(c.assert_no_junction_escape(sa_p, bd)) != sa_sha_s:
                        raise c.UNTWError(
                            c.EXIT_GATE_BLOCKED,
                            "REVIEW_PACKAGE_SHA_MISMATCH",
                            f"Shared authority file {sa_rel!r} missing or SHA drifted from {sa_sha_s}.",
                        )
                # F3: Fail-closed validation of qa2_waves on v2 manifests (type, non-empty, dict entries, SHA, relpath, items)
                is_v2_manifest = (
                    isinstance(dscope_val, dict)
                    and vs.is_strict_int(dscope_val.get("scope_version"))
                    and int(dscope_val["scope_version"]) >= 2
                ) or ("qa2_waves" in mdoc)
                if is_v2_manifest:
                    qa2_w_raw = mdoc.get("qa2_waves")
                    if dscope_val is not None and not isinstance(dscope_val, dict):
                        raise c.UNTWError(
                            c.EXIT_GATE_BLOCKED,
                            "INVALID_REVIEW_PKG_MANIFEST",
                            f"{mp.name} v2 manifest requires dual_review_scope to be an object.",
                        )
                    scope_fids_v2: set[str] = set()
                    if isinstance(dscope_val, dict):
                        if "finding_ids" in dscope_val:
                            raw_sfids = dscope_val.get("finding_ids")
                            if not isinstance(raw_sfids, list) or any(not isinstance(x, str) or not x.strip() for x in raw_sfids):
                                raise c.UNTWError(
                                    c.EXIT_GATE_BLOCKED,
                                    "INVALID_REVIEW_PKG_MANIFEST",
                                    f"{mp.name} v2 dual_review_scope.finding_ids must be a list of non-empty strings.",
                                )
                            scope_fids_v2 = {x.strip() for x in raw_sfids}
                        if "chapters" in dscope_val:
                            raw_schs = dscope_val.get("chapters")
                            if not isinstance(raw_schs, list) or any(not vs.is_strict_int(xc) for xc in raw_schs):
                                raise c.UNTWError(
                                    c.EXIT_GATE_BLOCKED,
                                    "INVALID_REVIEW_PKG_MANIFEST",
                                    f"{mp.name} v2 dual_review_scope.chapters must be a list of integers.",
                                )
                    if not isinstance(qa2_w_raw, list):
                        raise c.UNTWError(
                            c.EXIT_GATE_BLOCKED,
                            "INVALID_REVIEW_PKG_MANIFEST",
                            f"{mp.name} v2 manifest requires qa2_waves to be a list.",
                        )
                    if scope_fids_v2 and not qa2_w_raw:
                        raise c.UNTWError(
                            c.EXIT_GATE_BLOCKED,
                            "INVALID_REVIEW_PKG_MANIFEST",
                            f"{mp.name} qa2_waves cannot be empty when dual_review_scope.finding_ids is non-empty.",
                        )
                    qa2_covered_fids: set[str] = set()
                    for qw_idx, qw in enumerate(qa2_w_raw):
                        if not isinstance(qw, dict):
                            raise c.UNTWError(
                                c.EXIT_GATE_BLOCKED,
                                "INVALID_REVIEW_PKG_MANIFEST",
                                f"{mp.name} qa2_waves[{qw_idx}] must be an object.",
                            )
                        qw_sha = str(qw.get("review_package_sha256") or qw.get("sha256") or "").strip().lower()
                        qw_rel = str(qw.get("relpath") or qw.get("file") or qw.get("path") or "").strip()
                        if not vs.HEX64_RE.fullmatch(qw_sha):
                            raise c.UNTWError(
                                c.EXIT_GATE_BLOCKED,
                                "INVALID_REVIEW_PKG_MANIFEST",
                                f"{mp.name} qa2_waves[{qw_idx}] has invalid review_package_sha256: {qw_sha!r}.",
                            )
                        if not _is_safe_relpath(qw_rel):
                            raise c.UNTWError(
                                c.EXIT_GATE_BLOCKED,
                                "REVIEW_PACKAGE_SHA_MISMATCH",
                                f"{mp.name} qa2_waves[{qw_idx}] has unsafe relpath: {qw_rel!r}.",
                            )
                        qwp1 = c.assert_no_junction_escape(mp.parent / qw_rel.replace("\\", "/"), bd)
                        qwp_res = qwp1 if qwp1.is_file() else c.assert_no_junction_escape(bd / qw_rel.replace("\\", "/"), bd)
                        if not qwp_res.is_file() or c.sha256_file(qwp_res) != qw_sha:
                            raise c.UNTWError(
                                c.EXIT_GATE_BLOCKED,
                                "REVIEW_PACKAGE_SHA_MISMATCH",
                                f"{mp.name} qa2_waves[{qw_idx}] file {qw_rel!r} missing or SHA drifted from {qw_sha}.",
                            )
                        try:
                            qw_obj = vs.strict_json_loads(c.read_utf8_strict(qwp_res))
                        except Exception as exc:
                            raise c.UNTWError(
                                c.EXIT_GATE_BLOCKED,
                                "INVALID_REVIEW_PKG_MANIFEST",
                                f"Corrupt QA2 wave package JSON {qw_rel!r}: {exc}",
                            ) from exc
                        if not isinstance(qw_obj, dict) or not isinstance(qw_obj.get("items"), list):
                            raise c.UNTWError(
                                c.EXIT_GATE_BLOCKED,
                                "INVALID_REVIEW_PKG_MANIFEST",
                                f"QA2 wave package {qw_rel!r} must be a JSON object with an items list.",
                            )
                        for qit in qw_obj["items"]:
                            if isinstance(qit, dict):
                                qfid = str(qit.get("finding_id") or qit.get("item_id") or qit.get("id") or "").strip()
                                if qfid:
                                    qa2_covered_fids.add(qfid)
                    if scope_fids_v2 and not scope_fids_v2.issubset(qa2_covered_fids):
                        raise c.UNTWError(
                            c.EXIT_GATE_BLOCKED,
                            "INVALID_REVIEW_PKG_MANIFEST",
                            f"{mp.name} qa2_waves items do not cover all dual_review_scope.finding_ids.",
                        )

                all_wave_lists = [mdoc.get("waves"), mdoc.get("qa2_waves")]
                for waves in all_wave_lists:
                    if isinstance(waves, list):
                        for w in waves:
                            if not isinstance(w, dict):
                                continue
                            w_sha = str(w.get("review_package_sha256") or w.get("sha256") or "").strip().lower()
                            w_rel = str(w.get("relpath") or w.get("file") or w.get("path") or "").strip()
                            if vs.HEX64_RE.fullmatch(w_sha):
                                if not _is_safe_relpath(w_rel):
                                    raise c.UNTWError(
                                        c.EXIT_GATE_BLOCKED,
                                        "REVIEW_PACKAGE_SHA_MISMATCH",
                                        f"review_pkg_manifest.json wave entry for {w_sha} must declare a safe relative relpath (got {w_rel!r}).",
                                    )
                                rel_posix = w_rel.replace("\\", "/")
                                wp1 = c.assert_no_junction_escape(mp.parent / rel_posix, bd)
                                wp_res = wp1 if wp1.is_file() else c.assert_no_junction_escape(bd / rel_posix, bd)
                                if not wp_res.is_file() or c.sha256_file(wp_res) != w_sha:
                                    raise c.UNTWError(
                                        c.EXIT_GATE_BLOCKED,
                                        "REVIEW_PACKAGE_SHA_MISMATCH",
                                        f"review_pkg_manifest.json wave file {w_rel!r} missing or SHA drifted from {w_sha}.",
                                    )
                                # T2-P1-6: Fail closed on corrupt/non-object wave JSON or shared_authority mismatch before registering wave SHA
                                try:
                                    w_obj = vs.strict_json_loads(c.read_utf8_strict(wp_res))
                                except Exception as exc:
                                    raise c.UNTWError(
                                        c.EXIT_GATE_BLOCKED,
                                        "INVALID_REVIEW_PKG_MANIFEST",
                                        f"Corrupt wave package JSON {w_rel!r}: {exc}",
                                    ) from exc
                                if not isinstance(w_obj, dict):
                                    raise c.UNTWError(
                                        c.EXIT_GATE_BLOCKED,
                                        "INVALID_REVIEW_PKG_MANIFEST",
                                        f"Wave package {w_rel!r} root must be a JSON object.",
                                    )
                                if w_obj.get("shared_authority_sha256") is not None or sa_sha is not None:
                                    w_sa_sha = str(w_obj.get("shared_authority_sha256") or "").strip().lower()
                                    w_sa_ref = str(w_obj.get("shared_authority_ref") or "shared_authority_compact.json").strip()
                                    if not vs.HEX64_RE.fullmatch(w_sa_sha) or not _is_safe_relpath(w_sa_ref):
                                        raise c.UNTWError(c.EXIT_GATE_BLOCKED, "REVIEW_PACKAGE_SHA_MISMATCH", f"Wave {w_rel!r} declares invalid shared authority binding.")
                                    if sa_sha is not None and w_sa_sha != str(sa_sha).strip().lower():
                                        raise c.UNTWError(c.EXIT_GATE_BLOCKED, "REVIEW_PACKAGE_SHA_MISMATCH", f"Wave {w_rel!r} shared_authority_sha256 disagrees with review_pkg_manifest.json.")
                                    w_sa_p = wp_res.parent / w_sa_ref.replace("\\", "/")
                                    if c.is_reparse_or_symlink(w_sa_p) or not w_sa_p.is_file() or c.sha256_file(c.assert_no_junction_escape(w_sa_p, bd)) != w_sa_sha:
                                        raise c.UNTWError(
                                            c.EXIT_GATE_BLOCKED,
                                            "REVIEW_PACKAGE_SHA_MISMATCH",
                                            f"Wave {w_rel!r} shared authority {w_sa_ref!r} missing or SHA drifted from {w_sa_sha}.",
                                        )
                                manifest_pkg_shas.add(w_sha)
                                w_chs_raw = w.get("chapters")
                                if isinstance(w_chs_raw, list) and all(isinstance(x, int) and not isinstance(x, bool) for x in w_chs_raw):
                                    prev_set = manifest_pkg_chapters.get(w_sha)
                                    if prev_set is None and w_sha in manifest_pkg_chapters:
                                        pass
                                    else:
                                        manifest_pkg_chapters[w_sha] = (prev_set or set()) | set(w_chs_raw)
                                else:
                                    manifest_pkg_chapters[w_sha] = None

        def _expected_reviewers_for_finding(ch_n: int, fid_s: str) -> tuple[int, bool]:
            req_n = 1
            require_phase2a = False
            for mdoc in manifest_docs_loaded:
                exp_r = int(mdoc.get("expected_reviewers") or 1)
                if exp_r < 2:
                    continue
                scope = mdoc.get("dual_review_scope")
                in_scope = False
                scope_req_p2a = bool(mdoc.get("require_phase2a_independent", False))
                if scope is None or scope == "all":
                    in_scope = True
                elif isinstance(scope, dict):
                    scope_req_p2a = scope_req_p2a or bool(scope.get("require_phase2a_independent", False))
                    s_fids = scope.get("finding_ids")
                    s_chs = scope.get("chapters")
                    scope_v = scope.get("scope_version", 1)
                    explicit_empty_ok = bool(scope.get("explicit_empty_ok", False)) or (
                        vs.is_strict_int(scope_v) and scope_v >= 2
                    )
                    if isinstance(s_fids, list):
                        if fid_s in s_fids:
                            in_scope = True
                        elif not explicit_empty_ok and isinstance(s_chs, list) and ch_n in s_chs and not s_fids:
                            in_scope = True
                    elif isinstance(s_chs, list) and ch_n in s_chs:
                        in_scope = True
                if in_scope:
                    if exp_r > req_n:
                        req_n = exp_r
                    if scope_req_p2a:
                        require_phase2a = True
            return req_n, require_phase2a

        def _evidence_binds_session(
            entry: dict[str, Any],
            *,
            expected_verdicts: set[str] | None = None,
            expected_review_modes: set[str] | None = None,
            require_explicit_review_mode: bool = False,
        ) -> bool:
            sid_chk = str(entry.get("session_id") or "").strip()
            ev_ref = entry.get("evidence_ref")
            fid_e = entry.get("finding_id")
            ch_e = entry.get("chapter_id")
            if not sid_chk or not fid_e or ch_e is None or not isinstance(ev_ref, str) or not ev_ref.strip() or not _is_safe_relpath(ev_ref):
                return False
            ev_norm = ev_ref.strip().replace("\\", "/")
            ev_p = c.assert_no_junction_escape(bd / ev_norm, bd)
            if not ev_p.is_file():
                ev_p = c.assert_no_junction_escape(st_root_a51 / ev_norm, bd)
            if not ev_p.is_file() or c.is_reparse_or_symlink(ev_p):
                return False
            # If review_package_sha256 is declared on the ledger record and doesn't match manifest wave, it must match ev_p
            raw_pkg_s = entry.get("review_package_sha256")
            if isinstance(raw_pkg_s, str) and raw_pkg_s.strip():
                pkg_l = raw_pkg_s.strip().lower()
                if pkg_l not in manifest_pkg_shas and c.sha256_file(ev_p) != pkg_l:
                    return False
            try:
                raw_txt = c.read_utf8_strict(ev_p).strip()
            except Exception:
                return False
            recs: list[dict[str, Any]] = []
            try:
                if raw_txt.startswith("["):
                    parsed = vs.strict_json_loads(raw_txt)
                    if isinstance(parsed, list):
                        recs = [x for x in parsed if isinstance(x, dict)]
                elif raw_txt.startswith("{") and "\n" not in raw_txt:
                    parsed = vs.strict_json_loads(raw_txt)
                    if isinstance(parsed, dict):
                        recs = [parsed]
                else:
                    for ln in raw_txt.splitlines():
                        if ln.strip():
                            obj = vs.strict_json_loads(ln)
                            if isinstance(obj, dict):
                                recs.append(obj)
            except Exception:
                return False
            for r_item in recs:
                # T2-P1-3: Require explicit finding_id + session_id + chapter_id + live reader_readback_sha + matching verdict
                if str(r_item.get("finding_id") or "").strip() != str(fid_e).strip():
                    continue
                if str(r_item.get("session_id") or "").strip() != sid_chk:
                    continue
                if not vs.is_strict_int(r_item.get("chapter_id")) or int(r_item["chapter_id"]) != int(ch_e):
                    continue
                if str(r_item.get("reader_readback_sha") or "") != live_reader_sha:
                    continue
                if expected_verdicts is not None and str(r_item.get("verdict") or "") not in expected_verdicts:
                    continue
                if expected_review_modes is not None:
                    r_ev_mode = str(r_item.get("review_mode") or "").strip()
                    if r_ev_mode:
                        if r_ev_mode not in expected_review_modes:
                            continue
                    elif require_explicit_review_mode:
                        continue
                return True
            return False

        def _verify_independent_record_integrity(entry: dict[str, Any]) -> None:
            sid_chk = str(entry.get("session_id") or "").strip()
            if sid_chk and sid_chk in translator_sessions:
                raise c.UNTWError(
                    c.EXIT_GATE_BLOCKED,
                    "TRANSLATOR_SELF_REVIEW_FORBIDDEN",
                    f"Session {sid_chk!r} translated W3 chunks and cannot record review_mode={entry.get('review_mode')!r} verdict (chapter {entry.get('chapter_id')}).",
                )
            if entry.get("review_mode") == "REDTEAM_CHALLENGE":
                if entry.get("state") == "verified" or entry.get("action_status") in {"FIX", "KEEP"}:
                    raise c.UNTWError(
                        c.EXIT_GATE_BLOCKED,
                        "REDTEAM_SELF_CLOSE_FORBIDDEN",
                        f"REDTEAM_CHALLENGE record on chapter {entry.get('chapter_id')} cannot self-certify verified/FIX/KEEP; INDEPENDENT PASS is required.",
                    )
                return
            raw_pkg_sha = entry.get("review_package_sha256")
            if raw_pkg_sha is not None:
                pkg_sha_s = str(raw_pkg_sha).strip().lower()
                if not isinstance(raw_pkg_sha, str) or not vs.HEX64_RE.fullmatch(pkg_sha_s):
                    raise c.UNTWError(
                        c.EXIT_GATE_BLOCKED,
                        "INVALID_REVIEW_PACKAGE_SHA",
                        f"INDEPENDENT record has invalid review_package_sha256={raw_pkg_sha!r} (chapter {entry.get('chapter_id')}).",
                    )
                ev_ref = entry.get("evidence_ref")
                matched_ev = False
                if isinstance(ev_ref, str) and ev_ref.strip():
                    if not _is_safe_relpath(ev_ref):
                        raise c.UNTWError(c.EXIT_GATE_BLOCKED, "REVIEW_PACKAGE_SHA_MISMATCH", f"Unsafe evidence_ref {ev_ref!r}.")
                    ev_norm = ev_ref.strip().replace("\\", "/")
                    ev_p = c.assert_no_junction_escape(bd / ev_norm, bd)
                    if not ev_p.is_file():
                        ev_p = c.assert_no_junction_escape(st_root_a51 / ev_norm, bd)
                    if ev_p.is_file() and c.sha256_file(ev_p) == pkg_sha_s:
                        matched_ev = True
                matched_manifest = False
                if pkg_sha_s in manifest_pkg_shas:
                    allowed_chs = manifest_pkg_chapters.get(pkg_sha_s)
                    ent_ch = entry.get("chapter_id")
                    if allowed_chs is None or ent_ch is None or int(ent_ch) in allowed_chs:
                        matched_manifest = True
                # T2-P1-2: When review_pkg_manifest.json exists, review_package_sha256 MUST match a wave covering this chapter (evidence_ref SHA alone cannot substitute)
                if has_review_pkg_manifest:
                    if not matched_manifest:
                        raise c.UNTWError(
                            c.EXIT_GATE_BLOCKED,
                            "REVIEW_PACKAGE_SHA_MISMATCH",
                            f"Declared review_package_sha256 {pkg_sha_s} does not match wave-scoped review_pkg_manifest.json (chapter {entry.get('chapter_id')}).",
                        )
                elif not matched_ev:
                    raise c.UNTWError(
                        c.EXIT_GATE_BLOCKED,
                        "REVIEW_PACKAGE_SHA_MISMATCH",
                        f"Declared review_package_sha256 {pkg_sha_s} does not match on-disk evidence_ref (chapter {entry.get('chapter_id')}).",
                    )
            elif (
                has_review_pkg_manifest
                and entry.get("blocking_level") in {"A", "B"}
                and entry.get("verdict") == "PASS"
            ):
                raise c.UNTWError(
                    c.EXIT_GATE_BLOCKED,
                    "REVIEW_PACKAGE_SHA_REQUIRED",
                    f"review_pkg_manifest.json is present; blocking INDEPENDENT PASS on chapter {entry.get('chapter_id')} must declare matching review_package_sha256.",
                )

        _Q2_ALLOWED_SUBJECTIVE_CATEGORIES = {"CANON_OR_STYLE_JUDGMENT", "SOURCE_AUTHOR_TYPO"}
        _Q2_OBJECTIVE_DEFECT_MARKERS = {
            "untranslated", "leftover_han", "leftover_source_script", "corrupted_text",
            "missing_chapter", "wrong_number", "dropped_paragraph", "broken_formatting", "objective_defect",
        }
        has_legacy_qa2_manifest = any(
            (vs.is_strict_int(md.get("expected_reviewers")) and int(md["expected_reviewers"]) >= 2)
            or bool(md.get("dual_review_scope"))
            for md in manifest_docs_loaded
        )

        def _verify_q1_adjudication_receipt(
            ch_n: int,
            fid_s: str,
            receipt_refs: list[str],
            failing_sessions: set[str],
            passing_indep_live_sessions: set[str],
            orig_finding_recs: list[dict[str, Any]] | None = None,
        ) -> tuple[bool, str | None, dict[str, Any] | None]:
            last_err: str | None = None
            for rref in reversed(receipt_refs):
                if not isinstance(rref, str) or not rref.strip() or not _is_safe_relpath(rref):
                    last_err = f"ADJUDICATION_RECEIPT_INVALID: unsafe receipt path {rref!r} on finding {fid_s!r}."
                    continue
                rc_norm = rref.strip().replace("\\", "/")
                rp = bd / rc_norm
                if c.is_reparse_or_symlink(rp) or not rp.is_file():
                    last_err = f"ADJUDICATION_RECEIPT_NOT_FOUND: {rref!r} missing for finding {fid_s!r}."
                    continue
                rp_safe = c.assert_no_junction_escape(rp, bd)
                try:
                    rdoc = vs.strict_json_loads(c.read_utf8_strict(rp_safe))
                except Exception:
                    last_err = f"ADJUDICATION_RECEIPT_INVALID: corrupt JSON in {rref!r}."
                    continue
                if not isinstance(rdoc, dict):
                    last_err = f"ADJUDICATION_RECEIPT_INVALID: {rref!r} root must be object."
                    continue
                disp_raw = rdoc.get("disputing_sessions")
                disp_set = {str(s).strip() for s in disp_raw if isinstance(s, str) and s.strip()} if isinstance(disp_raw, list) else set()
                ev_sum = rdoc.get("primary_evidence_summary")
                dec_basis = rdoc.get("decision_basis")
                # Astra P1-4: Cross-check original FAIL ledger entries for objective defects BEFORE choosing Q1 vs Q2
                obj_defect_hit = False
                for frec in (orig_finding_recs or []):
                    if str(frec.get("verdict") or "") in {"FAIL", "BLOCKED", "HOLD"}:
                        ftags = {
                            str(frec.get(k) or "").strip().lower()
                            for k in ("category", "issue_type", "root_issue_id", "defect_class", "dispute_category")
                            if frec.get(k)
                        }
                        if ftags & _Q2_OBJECTIVE_DEFECT_MARKERS:
                            obj_defect_hit = True
                            break
                if obj_defect_hit:
                    last_err = f"ADJUDICATION_OBJECTIVE_DEFECT_FORBIDDEN: finding {fid_s!r} ch {ch_n} has objective defect tag in ledger."
                    continue
                # P1-2 + Astra P1-4: Legacy Q1 branch requires 2+ disputing sessions with a live INDEPENDENT PASS session in ledger
                # (or verified legacy QA2 manifest); single-QA receipts must always satisfy the strict Q2 firewall.
                is_legacy_dual_dispute = (
                    (has_legacy_qa2_manifest or (len(disp_set) >= 2 and bool(passing_indep_live_sessions & disp_set)))
                    and bool(passing_indep_live_sessions)
                    and rdoc.get("receipt_kind") != "single_qa_adjudication_receipt"
                    and "dispute_category" not in rdoc
                )
                is_single_qa_receipt = not is_legacy_dual_dispute
                if is_single_qa_receipt:
                    raw_cat = str(rdoc.get("dispute_category") or "").strip()
                    if not raw_cat and rdoc.get("receipt_kind") != "single_qa_adjudication_receipt" and not passing_indep_live_sessions:
                        last_err = f"ADJUDICATION_MISSING_INDEPENDENT_PASS: finding {fid_s!r} ch {ch_n} requires live QA 1 INDEPENDENT PASS on live Reader SHA."
                        continue
                    if rdoc.get("receipt_kind") != "single_qa_adjudication_receipt":
                        last_err = f"ADJUDICATION_RECEIPT_INVALID: {rref!r} requires receipt_kind='single_qa_adjudication_receipt'."
                        continue
                    if raw_cat == "OBJECTIVE_DEFECT" or raw_cat not in _Q2_ALLOWED_SUBJECTIVE_CATEGORIES:
                        last_err = f"ADJUDICATION_OBJECTIVE_DEFECT_FORBIDDEN: finding {fid_s!r} ch {ch_n} category {raw_cat or 'missing'!r} cannot be overridden by CEO signoff."
                        continue
                    rounds = rdoc.get("counter_evidence_rounds")
                    if not vs.is_strict_int(rounds) or not (1 <= int(rounds) <= 2):
                        last_err = f"ADJUDICATION_RECEIPT_INVALID: {rref!r} counter_evidence_rounds must be 1..2."
                        continue
                    if (
                        rdoc.get("ceo_approved") is True
                        and str(rdoc.get("novel_id") or "").casefold() == str(bstate["novel_id"]).casefold()
                        and str(rdoc.get("batch_id") or "").casefold() == str(bstate["batch_id"]).casefold()
                        and vs.is_strict_int(rdoc.get("chapter_id")) and int(rdoc["chapter_id"]) == ch_n
                        and str(rdoc.get("finding_id") or "") == fid_s
                        and str(rdoc.get("live_reader_sha") or "") == live_reader_sha
                        and isinstance(ev_sum, str) and len(ev_sum.strip()) >= 10
                        and isinstance(dec_basis, str) and bool(dec_basis.strip())
                        and len(disp_set) >= 1
                        and failing_sessions.issubset(disp_set)
                    ):
                        return True, None, {
                            "chapter_id": ch_n,
                            "finding_id": fid_s,
                            "receipt_ref": rref,
                            "receipt_kind": "single_qa_adjudication_receipt",
                            "dispute_category": raw_cat,
                            "counter_evidence_rounds": int(rounds),
                            "adjudicated_subjective_exception": True,
                            "failing_sessions": sorted(failing_sessions),
                            "passing_independent_sessions": sorted(passing_indep_live_sessions),
                            "live_reader_sha": live_reader_sha,
                        }
                    last_err = f"ADJUDICATION_RECEIPT_INVALID: {rref!r} field/scope/SHA/session binding mismatch on finding {fid_s!r}."
                    continue
                if not passing_indep_live_sessions:
                    return False, f"ADJUDICATION_MISSING_INDEPENDENT_PASS: finding {fid_s!r} ch {ch_n} requires live QA 1 INDEPENDENT PASS on live Reader SHA.", None
                if (
                    rdoc.get("ceo_approved") is True
                    and str(rdoc.get("novel_id") or "").casefold() == str(bstate["novel_id"]).casefold()
                    and str(rdoc.get("batch_id") or "").casefold() == str(bstate["batch_id"]).casefold()
                    and vs.is_strict_int(rdoc.get("chapter_id")) and int(rdoc["chapter_id"]) == ch_n
                    and str(rdoc.get("finding_id") or "") == fid_s
                    and str(rdoc.get("live_reader_sha") or "") == live_reader_sha
                    and isinstance(ev_sum, str) and len(ev_sum.strip()) >= 10
                    and isinstance(dec_basis, str) and bool(dec_basis.strip())
                    and len(disp_set) >= 2
                    and failing_sessions.issubset(disp_set)
                    and bool(passing_indep_live_sessions & disp_set)
                ):
                    return True, None, {
                        "chapter_id": ch_n,
                        "finding_id": fid_s,
                        "receipt_ref": rref,
                        "failing_sessions": sorted(failing_sessions),
                        "passing_independent_sessions": sorted(passing_indep_live_sessions),
                        "live_reader_sha": live_reader_sha,
                    }
                last_err = f"ADJUDICATION_RECEIPT_INVALID: {rref!r} field/scope/SHA/session binding mismatch on finding {fid_s!r}."
            return False, last_err, None

        sem_sessions_by_ch: dict[tuple[int, str], dict[str, str]] = {}
        flagged_chs: set[int] = set()
        for e in ledger_entries:
            ch_id = e["chapter_id"]
            on_live_sha = e.get("input_sha256") == live_reader_sha or e.get("reader_readback_sha") == live_reader_sha
            if on_live_sha and ch_id is not None:
                if e.get("review_mode") in {"INDEPENDENT", "REDTEAM_CHALLENGE"} and int(ch_id) in releasable:
                    _verify_independent_record_integrity(e)
                if (
                    e.get("blocking_level") in {"A", "B"}
                    or (e.get("review_mode") == "RADAR" and e.get("verdict") in {"FAIL", "BLOCKED", "HOLD"})
                    or e.get("action_status") in {"OPEN", "UNRESOLVED"}
                ):
                    flagged_chs.add(int(ch_id))
            if (
                e["state"] == "semantic_reviewed"
                and ch_id is not None
                and e.get("review_mode") not in {"BLIND_READER", "RADAR", "BLIND_CONTEXT_CONTAMINATED", "REDTEAM_CHALLENGE"}
                and on_live_sha
            ):
                k = (int(ch_id), live_reader_sha)
                latest_sem_by_key[k] = e
                sem_sessions_by_ch.setdefault(k, {})[str(e.get("session_id", ""))] = str(e.get("verdict", ""))

        sem_done_chs = {
            ch_id
            for (ch_id, _rsha), last_e in latest_sem_by_key.items()
            if last_e.get("verdict") == "PASS"
            and all(v == "PASS" for v in sem_sessions_by_ch.get((ch_id, live_reader_sha), {}).values())
        }
        has_summary = any(e["state"] == "summary" and e["action_status"] == "SUMMARY" for e in ledger_entries)
        if not has_summary:
            raise c.UNTWError(c.EXIT_GATE_BLOCKED, "MISSING_W1_W4_SUMMARY", "QA_LEDGER.jsonl missing W1-W4 summary record.")

        # Two-pass blocking capture keyed by (chapter_id, finding_id) with trimmed session_id (P1-2/P1-3/P1-4)
        # and F02-closed per-((ch, finding), session, mode) tracking so rsha=None HOLD/FAIL/REJECT can never be masked.
        live_finding_sessions: dict[tuple[int, str, str], dict[str, Any]] = {}
        live_unresolved_sessions: dict[tuple[int, str, str], dict[str, Any]] = {}
        indep_recs_by_key_sess: dict[tuple[int, str, str], list[dict[str, Any]]] = {}
        redteam_recs_by_key_sess: dict[tuple[int, str, str], list[dict[str, Any]]] = {}
        adj_refs_by_key: dict[tuple[int, str], list[str]] = {}
        blocking_keys: set[tuple[int, str]] = set()
        anon_entries: list[dict[str, Any]] = []

        for e in ledger_entries:
            ch = e["chapter_id"]
            if ch is None or ch not in releasable:
                continue
            ch_i = int(ch)
            fid = e.get("finding_id")
            if not fid:
                anon_entries.append(e)
                continue
            fid_s = str(fid).strip()
            sid = str(e.get("session_id") or "").strip()
            rsha = e.get("reader_readback_sha")
            isha = e.get("input_sha256")
            on_live = rsha == live_reader_sha
            on_live_null_rsha = rsha is None and isha == live_reader_sha
            if on_live or on_live_null_rsha:
                if e.get("blocking_level") in {"A", "B"}:
                    blocking_keys.add((ch_i, fid_s))
                aref = e.get("adjudication_receipt_ref")
                if isinstance(aref, str) and aref.strip():
                    adj_refs_by_key.setdefault((ch_i, fid_s), []).append(aref.strip())
            if on_live:
                live_finding_sessions[(ch_i, fid_s, sid)] = e
                live_unresolved_sessions[(ch_i, fid_s, sid)] = e
                if e["review_mode"] == "INDEPENDENT":
                    indep_recs_by_key_sess.setdefault((ch_i, fid_s, sid), []).append(e)
                elif e["review_mode"] == "REDTEAM_CHALLENGE":
                    redteam_recs_by_key_sess.setdefault((ch_i, fid_s, sid), []).append(e)
            elif on_live_null_rsha:
                if e["action_status"] != "KEEP" or e.get("verdict") in {"FAIL", "BLOCKED", "HOLD"}:
                    live_unresolved_sessions[(ch_i, fid_s, sid)] = e
                if e["review_mode"] == "INDEPENDENT" and e.get("verdict") in {"FAIL", "BLOCKED", "HOLD"}:
                    indep_recs_by_key_sess.setdefault((ch_i, fid_s, sid), []).append(e)
                elif e["review_mode"] == "REDTEAM_CHALLENGE" and e.get("verdict") in {"FAIL", "BLOCKED", "HOLD"}:
                    redteam_recs_by_key_sess.setdefault((ch_i, fid_s, sid), []).append(e)
            elif e["review_mode"] in {"INDEPENDENT", "REDTEAM_CHALLENGE"} and e.get("verdict") in {"FAIL", "BLOCKED", "HOLD"}:
                # P1-7: Keep prior-revision open Independent QA FAIL sticky across Reader SHA edits
                # until explicitly closed by a newer live-SHA INDEPENDENT PASS or valid Q2 receipt.
                if e.get("blocking_level") in {"A", "B"}:
                    blocking_keys.add((ch_i, fid_s))
                live_unresolved_sessions[(ch_i, fid_s, sid)] = e
                if e["review_mode"] == "INDEPENDENT":
                    indep_recs_by_key_sess.setdefault((ch_i, fid_s, sid), []).append(e)
                else:
                    redteam_recs_by_key_sess.setdefault((ch_i, fid_s, sid), []).append(e)

        # F08: Enforce light_mode -> Independent QA OFF and compute effective independent_qa_enabled BEFORE anon_entries check
        if bstate["qa_mode"] == "light_mode" and bstate.get("independent_qa_enabled") is True:
            raise c.UNTWError(
                c.EXIT_GATE_BLOCKED,
                "LIGHT_MODE_INDEPENDENT_QA_CONFLICT",
                "light_mode (all or flagged_only) requires Independent QA OFF for both W4 and W6.",
            )
        independent_qa_enabled = False if bstate["qa_mode"] == "light_mode" else bool(bstate.get("independent_qa_enabled", True))
        has_adjudicated_subjective_exception = False

        for e in anon_entries:
            ch = e["chapter_id"]
            if e["action_status"] == "OPEN":
                raise c.UNTWError(c.EXIT_GATE_BLOCKED, "OPEN_WARNING_REMAINS", f"Open finding None on chapter {ch}.")
            # Astra R2 P1-2: Enforce closing PASS on ALL anonymous blocking A/B findings (including KEEP and FAIL verdicts!)
            if e["blocking_level"] in {"A", "B"}:
                if e.get("verdict") in {"FAIL", "BLOCKED", "HOLD"}:
                    raise c.UNTWError(c.EXIT_GATE_BLOCKED, "INDEPENDENT_PASS_REQUIRED", f"Blocking finding on chapter {ch} has unresolved FAIL/BLOCKED/HOLD verdict.")
                if independent_qa_enabled:
                    if not (e["review_mode"] == "INDEPENDENT" and e["verdict"] == "PASS" and e["reader_readback_sha"] == live_reader_sha):
                        raise c.UNTWError(c.EXIT_GATE_BLOCKED, "INDEPENDENT_PASS_REQUIRED", f"Blocking finding on chapter {ch} lacks current INDEPENDENT PASS.")
                else:
                    if not (
                        e["review_mode"] in {"INDEPENDENT", "SELF_REVIEW"}
                        and e["verdict"] == "PASS"
                        and e["reader_readback_sha"] == live_reader_sha
                        and str(e.get("session_id") or "").strip() not in translator_sessions
                    ):
                        raise c.UNTWError(c.EXIT_GATE_BLOCKED, "MAIN_RESOLUTION_REQUIRED", f"Blocking finding on chapter {ch} lacks current Main SELF_REVIEW PASS.")
            if e["fix_loop_count"] >= 2 and e["verdict"] != "PASS":
                raise c.UNTWError(c.EXIT_GATE_BLOCKED, "FIX_LOOP_CAP_REACHED", f"Unresolved fix_loop_count>=2 on chapter {ch}.")

        adjudicated_findings: list[dict[str, Any]] = []
        live_keys = sorted({(ch_i, f) for (ch_i, f, _s) in live_finding_sessions} | {(ch_i, f) for (ch_i, f, _s) in live_unresolved_sessions})
        for ch_lbl, fid_s in live_keys:
            sess_unres = [(sid, e) for (ck, f, sid), e in live_unresolved_sessions.items() if ck == ch_lbl and f == fid_s]
            sess_live = [(sid, e) for (ck, f, sid), e in live_finding_sessions.items() if ck == ch_lbl and f == fid_s]
            is_blocking_key = (ch_lbl, fid_s) in blocking_keys

            # Separate per-session INDEPENDENT vs REDTEAM_CHALLENGE outcomes
            fid_sids = sorted(
                {sid for (ck, f, sid) in indep_recs_by_key_sess if ck == ch_lbl and f == fid_s}
                | {sid for (ck, f, sid) in redteam_recs_by_key_sess if ck == ch_lbl and f == fid_s}
            )
            passing_indep_live_sessions: set[str] = set()
            passing_indep_bound_sessions: set[str] = set()
            redteam_cleared_bound_sessions: set[str] = set()
            failing_sessions: set[str] = set()
            failing_bound_sessions: set[str] = set()
            indep_failing_bound_sessions: set[str] = set()
            req_rev, require_p2a = _expected_reviewers_for_finding(ch_lbl, fid_s)
            for sid in fid_sids:
                i_recs = indep_recs_by_key_sess.get((ch_lbl, fid_s, sid)) or []
                if i_recs:
                    i_last = i_recs[-1]
                    if i_last.get("verdict") == "PASS" and i_last.get("reader_readback_sha") == live_reader_sha:
                        # P1-4: Aggregated blocking key requires review_package_sha256 when manifest exists (even if PASS row had blocking_level='C')
                        if is_blocking_key and has_review_pkg_manifest and not i_last.get("review_package_sha256"):
                            raise c.UNTWError(
                                c.EXIT_GATE_BLOCKED,
                                "REVIEW_PACKAGE_SHA_REQUIRED",
                                f"review_pkg_manifest.json is present; aggregated blocking finding {fid_s!r} on chapter {ch_lbl} requires review_package_sha256 on INDEPENDENT PASS.",
                            )
                        passing_indep_live_sessions.add(sid)
                        if _evidence_binds_session(
                            i_last,
                            expected_verdicts={"PASS"},
                            expected_review_modes={"INDEPENDENT"},
                            require_explicit_review_mode=require_p2a,
                        ):
                            passing_indep_bound_sessions.add(sid)
                    elif i_last.get("verdict") in {"FAIL", "BLOCKED", "HOLD"}:
                        failing_sessions.add(sid)
                        if _evidence_binds_session(
                            i_last,
                            expected_verdicts={"FAIL", "BLOCKED", "HOLD"},
                            expected_review_modes={"INDEPENDENT"},
                            require_explicit_review_mode=True,
                        ):
                            failing_bound_sessions.add(sid)
                            indep_failing_bound_sessions.add(sid)
                rt_recs = redteam_recs_by_key_sess.get((ch_lbl, fid_s, sid)) or []
                if rt_recs:
                    rt_last = rt_recs[-1]
                    if rt_last.get("verdict") in {"FAIL", "BLOCKED", "HOLD"}:
                        failing_sessions.add(sid)
                        if _evidence_binds_session(rt_last, expected_verdicts={"FAIL", "BLOCKED", "HOLD"}, expected_review_modes={"REDTEAM_CHALLENGE"}):
                            failing_bound_sessions.add(sid)
                    elif rt_last.get("verdict") == "PASS" and rt_last.get("reader_readback_sha") == live_reader_sha:
                        # T2-P1-5: Evidence-bound withdrawn REDTEAM_CHALLENGE counts toward 2-reviewer participation
                        # (still NEVER clears an INDEPENDENT FAIL or satisfies the INDEPENDENT PASS requirement alone!)
                        if _evidence_binds_session(rt_last, expected_verdicts={"PASS"}, expected_review_modes={"REDTEAM_CHALLENGE"}):
                            redteam_cleared_bound_sessions.add(sid)

            # Also capture any non-PASS rsha=None session in sess_unres (F02: HOLD/REJECT/FAIL on live input_sha256)
            for sid, e in sess_unres:
                if e.get("action_status") != "KEEP" and e.get("verdict") in {"FAIL", "BLOCKED", "HOLD"}:
                    failing_sessions.add(sid)

            passing_indep_live_sessions -= failing_sessions
            passing_indep_bound_sessions -= failing_sessions
            redteam_cleared_bound_sessions -= failing_sessions

            # Attempt strict Q1/Q2 adjudication_receipt verification
            adjudicated_fail_sessions: set[str] = set()
            is_single_qa_subjective_exc = False
            adj_err_msg: str | None = None
            if failing_sessions and adj_refs_by_key.get((ch_lbl, fid_s)):
                orig_f_recs = [
                    r for sid_k in fid_sids
                    for r in (indep_recs_by_key_sess.get((ch_lbl, fid_s, sid_k)) or [])
                    + (redteam_recs_by_key_sess.get((ch_lbl, fid_s, sid_k)) or [])
                ]
                adj_ok, adj_err_msg, adj_info = _verify_q1_adjudication_receipt(
                    ch_lbl,
                    fid_s,
                    adj_refs_by_key[(ch_lbl, fid_s)],
                    failing_sessions,
                    passing_indep_live_sessions,
                    orig_finding_recs=orig_f_recs,
                )
                if adj_ok and adj_info is not None:
                    adjudicated_findings.append(adj_info)
                    adjudicated_fail_sessions.update(failing_sessions)
                    if adj_info.get("adjudicated_subjective_exception") is True:
                        is_single_qa_subjective_exc = True
                        has_adjudicated_subjective_exception = True

            for sid, e in sess_unres:
                ch = e["chapter_id"]
                if e["action_status"] == "OPEN" and sid not in adjudicated_fail_sessions:
                    raise c.UNTWError(c.EXIT_GATE_BLOCKED, "OPEN_WARNING_REMAINS", f"Open finding {fid_s} on chapter {ch} (session {sid!r}).")
            for sid, e in sess_unres:
                ch = e["chapter_id"]
                if int(e["fix_loop_count"]) >= 2 and e["verdict"] != "PASS" and sid not in adjudicated_fail_sessions:
                    raise c.UNTWError(c.EXIT_GATE_BLOCKED, "FIX_LOOP_CAP_REACHED", f"Unresolved fix_loop_count>=2 on finding {fid_s} chapter {ch}.")

            has_blocking_keep = is_blocking_key and any(
                e["action_status"] == "KEEP" for _sid, e in sess_live
            )
            unresolved_fail_sessions = failing_sessions - adjudicated_fail_sessions
            if has_blocking_keep and unresolved_fail_sessions:
                raise c.UNTWError(
                    c.EXIT_GATE_BLOCKED,
                    "INDEPENDENT_PASS_REQUIRED",
                    adj_err_msg or f"Cross-session conflict on blocking finding {fid_s!r}: KEEP cannot override unresolved session failure ({sorted(unresolved_fail_sessions)}).",
                )
            # Astra P1-1: Enforce closing PASS on ALL blocking (A/B) findings, including KEEP-only items!
            if is_blocking_key:
                if unresolved_fail_sessions:
                    err_code_u = "ADJUDICATION_OBJECTIVE_DEFECT_FORBIDDEN" if (adj_err_msg and "ADJUDICATION_OBJECTIVE_DEFECT_FORBIDDEN" in adj_err_msg) else (
                        "UNRESOLVED_INDEPENDENT_QA_FAIL" if not independent_qa_enabled else "INDEPENDENT_PASS_REQUIRED"
                    )
                    raise c.UNTWError(
                        c.EXIT_GATE_BLOCKED,
                        err_code_u,
                        adj_err_msg
                        or f"Blocking finding {fid_s!r} on chapter {ch_lbl} has unresolved reviewer failure ({sorted(unresolved_fail_sessions)}).",
                    )
                # Astra R2 P1-1: KEEP on blocking A/B finding requires explicit verdict=='PASS' (never 'INFO')
                has_indep_keep_pass = any(
                    e.get("action_status") == "KEEP"
                    and e.get("review_mode") == "INDEPENDENT"
                    and e.get("verdict") == "PASS"
                    and e.get("reader_readback_sha") == live_reader_sha
                    for _sid, e in sess_live
                )
                if not passing_indep_live_sessions and not is_single_qa_subjective_exc and not has_indep_keep_pass:
                    if not independent_qa_enabled:
                        has_main_res = any(
                            e.get("review_mode") == "SELF_REVIEW"
                            and e.get("verdict") == "PASS"
                            and e.get("reader_readback_sha") == live_reader_sha
                            and str(e.get("session_id") or "").strip() not in translator_sessions
                            for _sid, e in sess_live
                        )
                        if not has_main_res:
                            raise c.UNTWError(
                                c.EXIT_GATE_BLOCKED,
                                "MAIN_RESOLUTION_REQUIRED",
                                f"Blocking finding {fid_s!r} on chapter {ch_lbl} requires Main SELF_REVIEW PASS on live Reader SHA when Independent QA is OFF.",
                            )
                    else:
                        raise c.UNTWError(
                            c.EXIT_GATE_BLOCKED,
                            "INDEPENDENT_PASS_REQUIRED",
                            adj_err_msg or f"Blocking finding {fid_s!r} on chapter {ch_lbl} lacks current INDEPENDENT PASS on live Reader SHA.",
                        )
            elif unresolved_fail_sessions:
                # Astra P1-2: Block ALL remaining unresolved FAIL sessions unconditionally (ON or OFF, with or without PASS)
                raise c.UNTWError(
                    c.EXIT_GATE_BLOCKED,
                    "UNRESOLVED_INDEPENDENT_QA_FAIL" if not independent_qa_enabled else "INDEPENDENT_PASS_REQUIRED",
                    adj_err_msg
                    or f"Finding {fid_s!r} on chapter {ch_lbl} has unresolved reviewer failure ({sorted(unresolved_fail_sessions)}).",
                )

            # T2-P1-4 & Q2 (F08): Enforce expected_reviewers for ANY blocking/in-scope finding regardless of KEEP vs FIX.
            # On new redteam manifests (require_phase2a_independent=True), QA2 MUST provide a Phase 2a INDEPENDENT blind receipt
            # (withdrawn REDTEAM_CHALLENGE alone does NOT count); legacy manifests retain 100% backward compatibility.
            if req_rev >= 2:
                keep_bound_sessions = {
                    sid
                    for sid, e in sess_live
                    if e.get("action_status") == "KEEP"
                    and e.get("review_mode") == "INDEPENDENT"
                    and sid not in failing_sessions
                    and _evidence_binds_session(
                        e,
                        expected_verdicts={"PASS", "INFO"},
                        expected_review_modes={"INDEPENDENT"},
                        require_explicit_review_mode=require_p2a,
                    )
                }
                rt_credit = set() if require_p2a else redteam_cleared_bound_sessions
                adj_credit = (
                    (adjudicated_fail_sessions & indep_failing_bound_sessions)
                    if require_p2a
                    else (adjudicated_fail_sessions & failing_bound_sessions)
                )
                distinct_covered = (
                    passing_indep_bound_sessions
                    | rt_credit
                    | keep_bound_sessions
                    | adj_credit
                )
                if len(distinct_covered) < req_rev:
                    raise c.UNTWError(
                        c.EXIT_GATE_BLOCKED,
                        "INSUFFICIENT_DISTINCT_REVIEWERS",
                        f"Finding {fid_s!r} on chapter {ch_lbl} requires {req_rev} distinct evidence-bound reviewers, got {len(distinct_covered)}.",
                    )

        spot_mode = bstate["qa_mode"] == "light_mode" and bstate["review_scope"] == "flagged_only"
        any_spot_ch = False
        for ch in releasable:
            cobj = bstate["chapters"][str(ch)]
            if cobj["state"] == "stale":
                raise c.UNTWError(c.EXIT_GATE_BLOCKED, "STALE_CHAPTER_REMAINS", f"Chapter {ch} is stale.")
            if cobj.get("input_sha256") != live_reader_sha:
                raise c.UNTWError(
                    c.EXIT_GATE_BLOCKED,
                    "CHAPTER_INPUT_SHA_STALE",
                    f"Chapter {ch} reviewed input_sha256 does not match live Reader_CURRENT.txt SHA; re-review required.",
                )
            if int(cobj["reviewed_authority_version"]) != live_ver:
                raise c.UNTWError(c.EXIT_GATE_BLOCKED, "CHAPTER_AUTHORITY_STALE", f"Chapter {ch} reviewed_authority_version != live {live_ver}.")
            if ch not in radar_done_chs:
                raise c.UNTWError(c.EXIT_GATE_BLOCKED, "RADAR_REQUIRED", f"Chapter {ch} missing radar_done in QA_LEDGER.jsonl.")
            if cobj["state"] == "spot_checked":
                if not spot_mode:
                    raise c.UNTWError(c.EXIT_GATE_BLOCKED, "SPOT_CHECKED_DISALLOWED", f"Chapter {ch} spot_checked outside light_mode+flagged_only.")
                any_spot_ch = True
            elif cobj["state"] != "verified" or ch not in sem_done_chs:
                raise c.UNTWError(
                    c.EXIT_GATE_BLOCKED,
                    "SEMANTIC_REVIEW_REQUIRED",
                    f"Chapter {ch} requires semantic_reviewed + verified state (light_mode+all still requires Tier-1 semantic review).",
                )

        live_indep_pass_chs_u: set[int] = set()
        if any_spot_ch or bstate["spot_checked"]:
            if not spot_mode:
                raise c.UNTWError(c.EXIT_GATE_BLOCKED, "SPOT_CHECKED_DISALLOWED", "spot_checked requires light_mode + flagged_only.")
            verified_chs = {
                ch
                for ch in releasable
                if bstate["chapters"][str(ch)]["state"] == "verified" and ch in sem_done_chs
            }
            audited = set(bstate.get("audited_chapters", [])).intersection(verified_chs)
            min_sample = max(1, math.ceil(len(releasable) * 0.10)) if releasable else 0
            if len(audited) < min_sample:
                raise c.UNTWError(
                    c.EXIT_GATE_BLOCKED,
                    "SPOT_CHECK_SAMPLE_TOO_SMALL",
                    f"SPOT_CHECKED requires >= 10% verified+semantic_reviewed audited chapters ({min_sample}), got {len(audited)}.",
                )
            for fch in sorted(flagged_chs.intersection(releasable)):
                if fch not in audited:
                    raise c.UNTWError(
                        c.EXIT_GATE_BLOCKED,
                        "FLAGGED_CHAPTER_UNAUDITED",
                        f"Flagged/blocking chapter {fch} MUST be verified with semantic_reviewed PASS (cannot remain spot_checked).",
                    )
            if bstate.get("w4_watchlist"):
                src_clean_p = bd / "SOURCE_CLEAN.txt"
                if not src_clean_p.is_file():
                    raise c.UNTWError(
                        c.EXIT_GATE_BLOCKED,
                        "SOURCE_CLEAN_MISSING_FOR_WATCHLIST",
                        "Cannot verify W4_WATCHLIST coverage because SOURCE_CLEAN.txt is missing.",
                    )
                profile = c.load_json_validated(nd / "NOVEL_PROFILE.json", "NOVEL_PROFILE")
                src_spans = {
                    s.chapter_num: s.normalized_text
                    for s in c.parse_chapters_from_bytes(
                        c.read_bytes_strict(src_clean_p),
                        profile["chapter_heading_regex"],
                        false_heading_guards=profile.get("false_heading_guards", []),
                        dialogue_openers=c.get_dialogue_openers(profile),
                    )
                }
                for ch in releasable:
                    if ch not in src_spans:
                        raise c.UNTWError(
                            c.EXIT_GATE_BLOCKED,
                            "SOURCE_CLEAN_CHAPTER_MISSING",
                            f"Chapter {ch} missing from SOURCE_CLEAN.txt; cannot verify W4_WATCHLIST coverage.",
                        )
                    txt = src_spans[ch]
                    for w in bstate["w4_watchlist"]:
                        if w["term_source"] in txt and ch not in audited:
                            raise c.UNTWError(
                                c.EXIT_GATE_BLOCKED,
                                "WATCHLIST_CHAPTER_UNAUDITED",
                                f"Chapter {ch} hits W4_WATCHLIST term {w['term_source']!r} and MUST be verified + semantic_reviewed.",
                            )
            bstate["audited_chapters"] = sorted(audited)
            bstate["spot_checked"] = True
            bstate["lifecycle_flags"]["semantic_verified"] = False
            verification_level = "SPOT_CHECKED"
        else:
            bstate["spot_checked"] = False
            bstate["lifecycle_flags"]["semantic_verified"] = True
            # A51 Evidence Integrity: Only emit INDEPENDENT_VERIFIED when verified, SHA-bound reviewer verdict
            # artifacts back live-SHA non-translator/non-SELF_REVIEW INDEPENDENT PASS records covering the actual
            # required independent scope (never vacuous when negative_space_manifest is empty; manifest alone != verdict).
            self_review_sessions_u: set[str] = {
                str(_sr.get("session_id") or "").strip()
                for _sr in ledger_entries
                if _sr.get("review_mode") == "SELF_REVIEW" and str(_sr.get("session_id") or "").strip()
            }
            _ev_art_cache_u: dict[tuple[str, str], list[dict[str, Any]] | None] = {}

            def _load_verified_indep_art_u(ev_ref_v: Any, pkg_sha_v: Any, ch_int: int, input_sha: Any) -> list[dict[str, Any]] | None:
                if not isinstance(pkg_sha_v, str) or not vs.HEX64_RE.fullmatch(pkg_sha_v.strip().lower()):
                    return None
                if not isinstance(ev_ref_v, str) or not ev_ref_v.strip() or not _is_safe_relpath(ev_ref_v):
                    return None
                ps_norm = pkg_sha_v.strip().lower()
                ev_norm_u = ev_ref_v.strip().replace("\\", "/")
                # A separate result may be the reviewed input recorded by the ledger.
                expected = input_sha if ps_norm in manifest_pkg_shas else ps_norm
                if not isinstance(expected, str) or not vs.HEX64_RE.fullmatch(expected):
                    return None
                ck = (ev_norm_u, ps_norm + expected)
                if ck in _ev_art_cache_u:
                    art_c = _ev_art_cache_u[ck]
                    if art_c is None:
                        return None
                    if has_review_pkg_manifest and ps_norm in manifest_pkg_shas:
                        allowed_c = manifest_pkg_chapters.get(ps_norm)
                        if allowed_c is not None and ch_int not in allowed_c:
                            return None
                    return art_c
                raw_ev_u = bd / ev_norm_u
                if c.is_reparse_or_symlink(raw_ev_u):
                    _ev_art_cache_u[ck] = None
                    return None
                ev_p_u = c.assert_no_junction_escape(raw_ev_u, bd)
                if not ev_p_u.is_file():
                    raw_ev_st = st_root_a51 / ev_norm_u
                    if c.is_reparse_or_symlink(raw_ev_st):
                        _ev_art_cache_u[ck] = None
                        return None
                    ev_p_u = c.assert_no_junction_escape(raw_ev_st, bd)
                if not ev_p_u.is_file() or ev_p_u.name == "review_pkg_manifest.json":
                    _ev_art_cache_u[ck] = None
                    return None
                # A manifest digest authenticates the package, not a mutable verdict file.
                result_bytes = ev_p_u.read_bytes()
                if c.sha256_bytes(result_bytes) not in (ps_norm, expected):
                    _ev_art_cache_u[ck] = None
                    return None
                parsed_u: list[dict[str, Any]] = []
                try:
                    raw_s_u = result_bytes.decode("utf-8-sig").strip()
                    if not raw_s_u:
                        _ev_art_cache_u[ck] = None
                        return None
                    if raw_s_u.startswith("["):
                        arr_u = vs.strict_json_loads(raw_s_u)
                        if not isinstance(arr_u, list) or not all(isinstance(x, dict) for x in arr_u):
                            _ev_art_cache_u[ck] = None
                            return None
                        parsed_u = arr_u
                    elif raw_s_u.startswith("{") and "\n" not in raw_s_u:
                        obj_u = vs.strict_json_loads(raw_s_u)
                        if not isinstance(obj_u, dict):
                            _ev_art_cache_u[ck] = None
                            return None
                        parsed_u = [obj_u]
                    else:
                        for ln_u in raw_s_u.splitlines():
                            if ln_u.strip():
                                it_u = vs.strict_json_loads(ln_u)
                                if not isinstance(it_u, dict):
                                    _ev_art_cache_u[ck] = None
                                    return None
                                parsed_u.append(it_u)
                except Exception:
                    _ev_art_cache_u[ck] = None
                    return None
                _ev_art_cache_u[ck] = parsed_u if parsed_u else None
                return _ev_art_cache_u[ck]

            verified_findings: set[tuple[int, str]] = set()
            live_indep_pass_chs_u: set[int] = set()
            unverified_indep_ops_u: list[str] = []
            for _eu in ledger_entries:
                if _eu.get("review_mode") != "INDEPENDENT" or _eu.get("verdict") != "PASS":
                    continue
                _chu = _eu.get("chapter_id")
                if not vs.is_strict_int(_chu) or int(_chu) not in releasable:
                    continue
                _ch_int_u = int(_chu)
                _sidu = str(_eu.get("session_id") or "").strip()
                _on_live_u = (_eu.get("reader_readback_sha") or _eu.get("readback_sha") or _eu.get("input_sha256")) == live_reader_sha
                if not _on_live_u:
                    continue
                if not _sidu or _sidu in translator_sessions or _sidu in self_review_sessions_u:
                    unverified_indep_ops_u.append(str(_eu.get("operation_id") or f"ch{_ch_int_u}"))
                    continue
                _art_u = _load_verified_indep_art_u(_eu.get("evidence_ref"), _eu.get("review_package_sha256"), _ch_int_u, _eu.get("input_sha256"))
                if not _art_u:
                    unverified_indep_ops_u.append(str(_eu.get("operation_id") or f"ch{_ch_int_u}"))
                    continue
                _rfid_u = str(_eu.get("finding_id") or "").strip()
                if any(
                    d.get("verdict") == "BLIND_CONTEXT_CONTAMINATED"
                    and (
                        (vs.is_strict_int(d.get("chapter_id")) and int(d["chapter_id"]) == _ch_int_u)
                        or (_rfid_u and d.get("finding_id") == _rfid_u)
                    )
                    for d in _art_u
                ):
                    unverified_indep_ops_u.append(str(_eu.get("operation_id") or f"ch{_ch_int_u}"))
                    continue
                _ok_art_u = False
                for _du in _art_u:
                    if _du.get("review_mode") != "INDEPENDENT" or _du.get("verdict") != "PASS":
                        continue
                    _dchu = _du.get("chapter_id")
                    # Legacy finding-only results require a unique ledger chapter.
                    if _dchu is None:
                        if not _rfid_u or {r.get("chapter_id") for r in ledger_entries
                                         if r.get("finding_id") == _rfid_u} != {_ch_int_u}:
                            continue
                    elif not vs.is_strict_int(_dchu) or _dchu != _ch_int_u:
                        continue
                    if _du.get("finding_id") != (_rfid_u or None):
                        continue
                    if _du.get("session_id") != _sidu:
                        continue
                    _drshau = _du.get("reader_readback_sha") or _du.get("readback_sha")
                    if not _drshau or _drshau != live_reader_sha:
                        continue
                    _ok_art_u = True
                    break
                if _ok_art_u:
                    live_indep_pass_chs_u.add(_ch_int_u)
                    verified_findings.add((_ch_int_u, _rfid_u))
                else:
                    unverified_indep_ops_u.append(str(_eu.get("operation_id") or f"ch{_ch_int_u}"))
            neg_req_chs_u: set[int] = set()
            manifest_wave_chs_u: set[int] = set()
            for _mdu in manifest_docs_loaded:
                _nsmu = _mdu.get("negative_space_manifest")
                if isinstance(_nsmu, dict) and isinstance(_nsmu.get("chapters"), list):
                    for _ncu in _nsmu["chapters"]:
                        if vs.is_strict_int(_ncu) and int(_ncu) in releasable:
                            neg_req_chs_u.add(int(_ncu))
                _waves_u = _mdu.get("waves")
                if isinstance(_waves_u, list):
                    for _wu in _waves_u:
                        if isinstance(_wu, dict) and isinstance(_wu.get("chapters"), list):
                            for _wcu in _wu["chapters"]:
                                if vs.is_strict_int(_wcu) and int(_wcu) in releasable:
                                    manifest_wave_chs_u.add(int(_wcu))
            adj_keys_u: set[tuple[int, str]] = {
                (int(a["chapter_id"]), str(a["finding_id"]))
                for a in adjudicated_findings
                if vs.is_strict_int(a.get("chapter_id")) and a.get("finding_id")
            }
            blocking_non_adj_chs_u: set[int] = {
                int(bch)
                for (bch, bfid) in blocking_keys
                if vs.is_strict_int(bch) and int(bch) in releasable and (int(bch), str(bfid)) not in adj_keys_u
            }
            for key in blocking_keys:
                if key not in adj_keys_u and key not in verified_findings:
                    live_indep_pass_chs_u.discard(key[0])
            adj_only_chs_u: set[int] = {
                a_ch for (a_ch, _a_fid) in adj_keys_u if a_ch in releasable
            } - blocking_non_adj_chs_u
            scoped_req_chs_u: set[int] = blocking_non_adj_chs_u | (manifest_wave_chs_u - adj_only_chs_u) | neg_req_chs_u
            required_indep_chs_u: set[int] = scoped_req_chs_u if scoped_req_chs_u else (set(releasable) - adj_only_chs_u)
            if independent_qa_enabled and neg_req_chs_u and not neg_req_chs_u.issubset(live_indep_pass_chs_u):
                _miss_ns_u = sorted(neg_req_chs_u - live_indep_pass_chs_u)
                raise c.UNTWError(
                    c.EXIT_GATE_BLOCKED,
                    "NEGATIVE_SPACE_UNVERIFIED",
                    f"negative_space_manifest chapter(s) {_miss_ns_u} lack verified artifact-backed INDEPENDENT PASS on live Reader SHA.",
                )
            indep_scope_cov_u = bool(required_indep_chs_u) and required_indep_chs_u.issubset(live_indep_pass_chs_u)
            # Astra P1-7: NEVER elevate batch to INDEPENDENT_VERIFIED from Q2 exceptions alone without actual live INDEPENDENT PASS!
            if independent_qa_enabled and bool(live_indep_pass_chs_u) and indep_scope_cov_u:
                verification_level = "INDEPENDENT_VERIFIED"
            else:
                verification_level = "FULL_SEMANTIC_MAIN_ONLY"

        # P1-5 + Astra P1-3: W3_DIRECT non-translator W4 guard across OFF and ON modes
        # Fail-closed if contaminated batch lacks translator provenance; require INDEPENDENT PASS in ON mode if contaminated.
        is_w3_contam = bstate.get("w3_contamination_flag") == "CONTAMINATED"
        if bstate.get("raw0_origin") == "w3_direct" and (is_w3_contam or translator_sessions):
            if not translator_sessions:
                raise c.UNTWError(
                    c.EXIT_GATE_BLOCKED,
                    "W3_MISSING_TRANSLATOR_SESSION_PROVENANCE",
                    "Contaminated W3_DIRECT batch is missing translator session provenance in BATCH_STATE.json.",
                )
            check_chs_w3 = (
                list(bstate.get("audited_chapters") or [])
                if bstate.get("spot_checked")
                else releasable
            )
            for rch in check_chs_w3:
                # Astra R2 P1-3: Always verify non-translator W4 semantic_reviewed PASS on live Reader SHA;
                # when contaminated AND Independent QA is ON, ALSO require fresh non-translator INDEPENDENT PASS on live SHA.
                sem_sids = sem_sessions_by_ch.get((rch, live_reader_sha), {})
                has_fresh_sem = any(
                    s_id.strip() and s_id.strip() not in translator_sessions and v == "PASS"
                    for s_id, v in sem_sids.items()
                )
                if not has_fresh_sem:
                    raise c.UNTWError(
                        c.EXIT_GATE_BLOCKED,
                        "W3_CONTAMINATED_REQUIRES_FRESH_W4",
                        f"W3_DIRECT chapter {rch} requires fresh non-translator W4 semantic_reviewed PASS on live Reader SHA.",
                    )
                if is_w3_contam and independent_qa_enabled and rch not in live_indep_pass_chs_u:
                    raise c.UNTWError(
                        c.EXIT_GATE_BLOCKED,
                        "W3_CONTAMINATED_MISSING_FRESH_INDEPENDENT_QA",
                        f"Contaminated W3_DIRECT chapter {rch} requires fresh non-translator INDEPENDENT PASS on live Reader SHA.",
                    )
        has_adjudicated_subjective_exception = has_adjudicated_subjective_exception or any(
            a.get("adjudicated_subjective_exception") is True for a in adjudicated_findings
        )
        bstate["independent_qa_enabled"] = independent_qa_enabled
        bstate["verification_level"] = verification_level
        bstate["adjudicated_subjective_exception"] = has_adjudicated_subjective_exception

        pending_w4 = _check_feedback_queue_zero_pending(bd / "staging" / "WORKFLOW_FEEDBACK_QUEUE.jsonl", "W4")
        pending_w4 += _check_feedback_queue_zero_pending(nd / "staging" / "WORKFLOW_FEEDBACK_QUEUE.jsonl", "W4")
        if pending_w4:
            raise c.UNTWError(
                c.EXIT_GATE_BLOCKED,
                "PENDING_W4_FEEDBACK_QUEUE",
                f"Unresolved PENDING W4 feedback queue items: {pending_w4}",
                {"pending": pending_w4},
            )

        bstate["lifecycle_flags"]["release_ready"] = True
        bstate["stage"] = "W5"
        bstate["current_gate"] = "A51_PASS"
        bstate["updated_at"] = c.utc_now_iso()
        c.run_wal_transaction(
            nd,
            bd / "history",
            [(bd / "BATCH_STATE.json", (json.dumps(bstate, ensure_ascii=False, indent=2) + "\n").encode("utf-8"))],
            op_name="check_a51",
        )
    out_a51: dict[str, Any] = {
        "status": "OK",
        "gate": "A51_PASS",
        "verification_level": verification_level,
        "independent_qa_enabled": independent_qa_enabled,
        "independent_verified": (verification_level == "INDEPENDENT_VERIFIED"),
        "independent_qa_verified_chapters": sorted(live_indep_pass_chs_u) if not bstate.get("spot_checked") else [],
        "independent_qa_required_scope": sorted(required_indep_chs_u) if (not bstate.get("spot_checked") and independent_qa_enabled) else [],
        "independent_qa_unverified_claims": len(unverified_indep_ops_u) if not bstate.get("spot_checked") else 0,
        "adjudicated_subjective_exception": has_adjudicated_subjective_exception,
        "semantic_verified": bstate["lifecycle_flags"]["semantic_verified"],
        "audited_chapters": bstate["audited_chapters"],
    }
    if adjudicated_findings:
        out_a51["adjudicated_findings"] = adjudicated_findings
    return out_a51


# ---------------------------------------------------------------------------
# P0-3: Hardened Tier-3 Preset Self-Evolution, Surface Policy & TOCTOU Defense
# ---------------------------------------------------------------------------

def _glob_to_regex(pattern: str) -> re.Pattern[str]:
    """Convert POSIX path glob (supporting **, *, trailing / prefix) to case-insensitive regex."""
    pat = pattern.replace("\\", "/").strip()
    if pat.endswith("/"):
        pat = pat + "**"
    out: list[str] = ["^"]
    i = 0
    n = len(pat)
    while i < n:
        if pat[i : i + 3] == "**/":
            out.append("(?:.*/)?")
            i += 3
        elif pat[i : i + 2] == "**":
            out.append(".*")
            i += 2
        elif pat[i] == "*":
            out.append("[^/]*")
            i += 1
        elif pat[i] == "?":
            out.append("[^/]")
            i += 1
        else:
            out.append(re.escape(pat[i]))
            i += 1
    out.append("$")
    return re.compile("".join(out), re.IGNORECASE)


def _matches_any_surface(relpath: str, patterns: list[str]) -> bool:
    norm = relpath.replace("\\", "/")
    return any(_glob_to_regex(p).match(norm) for p in patterns)


def _load_harness_surfaces(workspace: Path) -> dict[str, Any]:
    sf = workspace / "harness_surfaces.json"
    if not sf.is_file():
        raise c.UNTWError(c.EXIT_GATE_BLOCKED, "HARNESS_SURFACES_MISSING", f"Missing harness_surfaces.json at {sf}")
    try:
        obj = vs.strict_json_loads(c.read_utf8_strict(sf))
    except Exception as exc:
        raise c.UNTWError(c.EXIT_GATE_BLOCKED, "HARNESS_SURFACES_INVALID", f"Invalid harness_surfaces.json: {exc}") from exc
    if not isinstance(obj, dict) or not isinstance(obj.get("surfaces"), dict):
        raise c.UNTWError(c.EXIT_GATE_BLOCKED, "HARNESS_SURFACES_INVALID", "harness_surfaces.json missing surfaces object.")
    return obj


def _normalize_tier3_relpath(raw_rel: str) -> str:
    """Strictly normalize and validate a Tier-3 relative Core path (rejects absolute/drive/traversal/novel paths)."""
    raw = str(raw_rel).replace("\\", "/")
    if not raw or raw.startswith("/") or re.match(r"^[A-Za-z]:", raw) or Path(raw).is_absolute():
        raise c.UNTWError(c.EXIT_CONFLICT, "PATH_CONTAINMENT_VIOLATION", f"Tier-3 target_relpath must be relative: {raw_rel!r}")
    while raw.startswith("./"):
        raw = raw[2:]
    parts = [p for p in raw.split("/") if p]
    if not parts or any(p in {".", ".."} for p in parts):
        raise c.UNTWError(c.EXIT_CONFLICT, "PATH_CONTAINMENT_VIOLATION", f"Unsafe Tier-3 target_relpath: {raw_rel!r}")
    norm = "/".join(parts)
    if norm.startswith("core/shared/system_patches/"):
        raise c.UNTWError(c.EXIT_CONFLICT, "TIER3_TARGET_FORBIDDEN", f"Cannot target internal patch directory: {norm!r}")
    allowed = any(norm == root or norm.startswith(root + "/") for root in c.CORE_TRACKED_ROOTS)
    if not allowed:
        raise c.UNTWError(
            c.EXIT_CONFLICT,
            "TIER3_TARGET_OUTSIDE_CORE",
            f"Tier-3 target {norm!r} is outside tracked Core/Preset roots (novel/user data forbidden).",
        )
    return norm


def _is_protected_or_code(relpath: str) -> bool:
    norm = relpath.replace("\\", "/")
    while norm.startswith("./"):
        norm = norm[2:]
    norm_l = norm.lower()
    if norm_l.endswith(".py") or norm_l.endswith(".schema.json"):
        return True
    for pref in c.PROTECTED_EVALUATOR_PREFIXES:
        pref_l = pref.lower()
        if norm_l == pref_l or norm_l.startswith(pref_l):
            return True
    return False


def _classify_tier3_target(relpath: str, surfaces_doc: dict[str, Any]) -> tuple[str, bool]:
    """Return (surface_class, requires_human_review). Hard-blocks LOCKED / protected_evaluators."""
    surfaces = surfaces_doc.get("surfaces", {})
    locked = list(surfaces.get("LOCKED", []))
    protected = list(surfaces_doc.get("protected_evaluators", []))
    governance = list(surfaces.get("GOVERNANCE", []))

    if _matches_any_surface(relpath, locked) or _matches_any_surface(relpath, protected):
        raise c.UNTWError(
            c.EXIT_GATE_BLOCKED,
            "TIER3_LOCKED_SURFACE_FORBIDDEN",
            f"Tier-3 target {relpath!r} lies on a LOCKED / protected_evaluator surface and is hard-blocked.",
        )
    norm_l = relpath.lower()
    if norm_l.startswith("presets/"):
        if not (norm_l.endswith(".md") or norm_l.endswith(".json")):
            raise c.UNTWError(
                c.EXIT_GATE_BLOCKED,
                "TIER3_PRESET_EXT_FORBIDDEN",
                f"Preset target {relpath!r} must be .md or .json.",
            )
        return "PRESET", True
    if _matches_any_surface(relpath, governance) or _is_protected_or_code(relpath):
        return "GOVERNANCE", True
    return "MUTABLE", False


def _resolve_tier3_candidate(workspace: Path, raw_cand: str) -> tuple[str, Path]:
    """Resolve candidate_relpath strictly relative to workspace inside core/shared/system_patches/staging/."""
    raw = str(raw_cand or "").replace("\\", "/").strip()
    if not raw or raw.startswith("/") or re.match(r"^[A-Za-z]:", raw) or Path(raw).is_absolute():
        raise c.UNTWError(
            c.EXIT_CONFLICT,
            "CANDIDATE_PATH_FORBIDDEN",
            f"candidate_relpath must be a workspace-relative path inside core/shared/system_patches/staging/: {raw_cand!r}",
        )
    while raw.startswith("./"):
        raw = raw[2:]
    parts = [p for p in raw.split("/") if p]
    if not parts or any(p in {".", ".."} for p in parts):
        raise c.UNTWError(c.EXIT_CONFLICT, "CANDIDATE_PATH_FORBIDDEN", f"Unsafe candidate_relpath: {raw_cand!r}")
    norm = "/".join(parts)
    staging_root = workspace / "core" / "shared" / "system_patches" / "staging"
    staging_root.mkdir(parents=True, exist_ok=True)
    resolved = c.assert_no_junction_escape(workspace / norm, staging_root)
    if not resolved.is_file():
        raise c.UNTWError(c.EXIT_IO, "CANDIDATE_MISSING", f"Candidate file missing: {norm!r}")
    return norm, resolved


def _compute_candidate_bundle_sha256(changes: list[dict[str, Any]]) -> str:
    """Compute canonical digest binding all (target_relpath, op, base_sha256, result_sha256)."""
    rows = sorted(
        [
            [
                str(chg["target_relpath"]),
                str(chg.get("op") or "replace"),
                chg.get("base_sha256"),
                str(chg["result_sha256"]),
            ]
            for chg in changes
        ],
        key=lambda x: x[0],
    )
    return c.sha256_bytes(json.dumps(rows, separators=(",", ":"), ensure_ascii=False).encode("utf-8"))


def _validate_preset_create_path(relpath: str) -> None:
    parts = relpath.split("/")
    if len(parts) < 3 or parts[0] != "presets":
        raise c.UNTWError(c.EXIT_USAGE, "INVALID_PRESET_PATH", f"Preset create path must be under presets/<kind>/...: {relpath!r}")
    kind = parts[1]
    if kind == "source_languages" and len(parts) == 4:
        c.validate_bcp47_tag(parts[2], "source_language")
        if parts[3] not in {"hygiene_patterns.json", "qa_guide.md"}:
            raise c.UNTWError(c.EXIT_USAGE, "INVALID_PRESET_FILE", f"Unexpected source preset filename: {parts[3]!r}")
    elif kind == "target_languages" and len(parts) == 4:
        c.validate_bcp47_tag(parts[2], "target_language")
        if not (parts[3] in {"profile.json", "style_guide.md"} or parts[3].endswith(".json")):
            raise c.UNTWError(c.EXIT_USAGE, "INVALID_PRESET_FILE", f"Unexpected target preset filename: {parts[3]!r}")
    elif kind == "genres" and len(parts) == 3 and parts[2].endswith(".md"):
        c.validate_preset_slug(parts[2][:-3], "genre")
    else:
        raise c.UNTWError(c.EXIT_USAGE, "INVALID_PRESET_PATH", f"Disallowed preset create path: {relpath!r}")


def _has_disk_case_collision(dest: Path) -> bool:
    parent = dest.parent
    if not parent.is_dir():
        return False
    low = dest.name.lower()
    for entry in parent.iterdir():
        if entry.name.lower() == low:
            return True
    return False


def _compute_core_manifest(workspace: Path) -> dict[str, dict[str, Any]]:
    tracked: dict[str, dict[str, Any]] = {}
    for root_rel in c.CORE_TRACKED_ROOTS:
        p = workspace / root_rel
        if not p.exists():
            continue
        c.assert_no_junction_escape(p, workspace)
        if p.is_file():
            data = c.read_bytes_strict(p)
            tracked[root_rel] = {"sha256": c.sha256_bytes(data), "bytes": len(data)}
        elif p.is_dir():
            for fp in sorted(p.rglob("*")):
                if fp.is_file() and "__pycache__" not in fp.parts and fp.suffix != ".pyc":
                    c.assert_no_junction_escape(fp, workspace)
                    rel = fp.relative_to(workspace).as_posix()
                    if rel.startswith("core/shared/system_patches/"):
                        continue
                    data = c.read_bytes_strict(fp)
                    tracked[rel] = {"sha256": c.sha256_bytes(data), "bytes": len(data)}
    return tracked


def _extract_preset_regex_items(rel: str, obj: dict[str, Any]) -> list[tuple[str, str]]:
    items: list[tuple[str, str]] = []
    if rel.startswith("presets/source_languages/") and rel.endswith("hygiene_patterns.json"):
        if obj.get("heading_regex"):
            items.append((f"{rel}:heading_regex", str(obj["heading_regex"])))
        for idx, pat in enumerate(obj.get("noise_line_patterns") or []):
            items.append((f"{rel}:noise[{idx}]", str(pat)))
        for idx, pat in enumerate(obj.get("author_note_patterns") or []):
            items.append((f"{rel}:author_note[{idx}]", str(pat)))
    elif rel.startswith("presets/target_languages/") and rel.endswith("profile.json"):
        if obj.get("chapter_heading_regex"):
            items.append((f"{rel}:chapter_heading_regex", str(obj["chapter_heading_regex"])))
        elif obj.get("heading_regex"):
            items.append((f"{rel}:heading_regex", str(obj["heading_regex"])))
        if obj.get("chapter_number_regex"):
            items.append((f"{rel}:chapter_number_regex", str(obj["chapter_number_regex"])))
        cp = obj.get("capitalization_policy")
        if isinstance(cp, dict) and cp.get("mid_sentence_prefix_regex"):
            items.append((f"{rel}:mid_sentence_prefix_regex", str(cp["mid_sentence_prefix_regex"])))
    return items


def _check_staged_retention_zero_fp(workspace: Path, rel: str, src_obj: dict[str, Any]) -> list[str]:
    """Run 0% FP retention check on staged source hygiene regexes against multilang retention fixtures."""
    fix_path = workspace / "core" / "workflow" / "tests" / "fixtures" / "multilang" / "source_retention_fixtures.json"
    if not fix_path.is_file():
        return []
    fixtures = vs.strict_json_loads(c.read_utf8_strict(fix_path))
    lang_code = str(src_obj.get("lang_code", "")).split("-", 1)[0].lower()
    lang_block = fixtures.get("languages", {}).get(lang_code) if isinstance(fixtures, dict) else None
    if not isinstance(lang_block, dict):
        return []
    openers = tuple(src_obj.get("dialogue_quote_openers") or ["“", "「", "『", '"'])
    all_res = [re.compile(p) for p in list(src_obj.get("noise_line_patterns") or []) + list(src_obj.get("author_note_patterns") or [])]
    errs: list[str] = []
    prose_items = lang_block.get("clean_prose_must_not_match_noise_or_author") or lang_block.get("retain_must_not_strip") or []
    for item in prose_items:
        line = str(item.get("line", "")) if isinstance(item, dict) else str(item)
        if not c.is_hygiene_candidate_line(line, openers, position_zone="boundary"):
            continue
        for nr in all_res:
            if nr.search(line.strip()):
                errs.append(f"RETENTION_FP [{rel}]: pattern {nr.pattern!r} matched retained prose {line[:60]!r}")
                break
    return errs


def _check_candidate_leaks(workspace: Path, rel: str, text: str) -> list[str]:
    from tools import lint_harness  # noqa: E402

    errs: list[str] = []
    lint_harness._check_tokens_for_leaks(f"tier3_candidate:{rel}", text, errs)
    if _TIER3_STUB_RE.search(text):
        errs.append(f"STAGING_STUB: unresolved stub marker in {rel}")
    # Scan for private local novel IDs (skip short <= 3 char names to avoid false hits)
    novels_root = workspace / "novels"
    if novels_root.is_dir():
        for nd in novels_root.iterdir():
            if not nd.is_dir() or nd.name == "_template" or c.is_reparse_or_symlink(nd):
                continue
            if len(nd.name) >= 5 and nd.name.lower() in text.lower():
                errs.append(f"STAGING_LOCAL_NOVEL_LEAK: local novel id {nd.name!r} leaked into {rel}")
    return errs


def _copy_workspace_for_tier3_staging(workspace: Path, stage_root: Path) -> None:
    skip_dirs = {".git", "__pycache__", "build", "dist", ".pytest_cache", ".tmp.driveupload", ".tmp.drivedownload", "_drive_superseded", "_gemini_tasks"}
    for entry in sorted(workspace.iterdir()):
        name = entry.name
        if name in skip_dirs or name.endswith(".egg-info") or c.is_reparse_or_symlink(entry):
            continue
        dest = stage_root / name
        if name == "novels":
            tpl = entry / "_template"
            if tpl.is_dir():
                shutil.copytree(tpl, dest / "_template", ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
        elif name == "user_config":
            dest.mkdir(parents=True, exist_ok=True)
            gk = entry / ".gitkeep"
            if gk.is_file():
                shutil.copy2(gk, dest / ".gitkeep")
        elif entry.is_dir():
            def _ign(cur_dir: str, names: list[str]) -> set[str]:
                p = Path(cur_dir)
                out = {n for n in names if n == "__pycache__" or n.endswith(".pyc") or n.endswith(".lock")}
                if p.name == "system_patches" and p.parent.name == "shared":
                    out.update({"backups", "pending", "applied", "staging", c.SYSTEM_LOCK_NAME, c.ACTIVE_HELPERS_NAME, c.TIER3_SWAP_JOURNAL_NAME})
                return out
            shutil.copytree(entry, dest, ignore=_ign)
            if name == "core":
                for sub_d in ("backups", "pending", "applied", "staging"):
                    (dest / "shared" / "system_patches" / sub_d).mkdir(parents=True, exist_ok=True)
        elif entry.is_file():
            shutil.copy2(entry, dest)


def _verify_live_tracked_manifest(workspace: Path, sv: dict[str, Any]) -> None:
    """Verify 100% of tracked_files in SYSTEM_VERSIONS.json match live workspace bytes before dry-run/swap."""
    tracked = sv.get("tracked_files", {})
    for rel, meta in tracked.items():
        fp = c.assert_no_junction_escape(workspace / rel, workspace)
        if not fp.is_file():
            raise c.UNTWError(c.EXIT_CONFLICT, "SYSTEM_MANIFEST_DRIFT", f"Tracked file missing in live workspace: {rel}")
        live_sha = c.sha256_file(fp)
        if live_sha != meta.get("sha256"):
            raise c.UNTWError(c.EXIT_CONFLICT, "SYSTEM_MANIFEST_DRIFT", f"SYSTEM_VERSIONS.json out of sync for {rel}.")
    live_manifest = _compute_core_manifest(workspace)
    untracked = sorted(set(live_manifest) - set(tracked))
    if untracked:
        raise c.UNTWError(
            c.EXIT_CONFLICT,
            "SYSTEM_MANIFEST_DRIFT",
            f"Untracked core files not registered in SYSTEM_VERSIONS.json: {untracked[:5]}",
        )


def _run_tier3_staging_dry_run(
    workspace: Path,
    norm_changes: list[dict[str, Any]],
    *,
    in_memory_candidates: dict[str, bytes] | None = None,
) -> None:
    """Validate UTF-8, preset schemas, Anti-ReDoS, Retention 0% FP, leak scan, lint, bridges, and unittest in temp staging."""
    preset_regexes: list[tuple[str, str]] = []
    staged_source_presets: list[tuple[str, dict[str, Any]]] = []
    cand_bytes_map: dict[str, bytes] = {}

    for chg in norm_changes:
        rel = chg["target_relpath"]
        if in_memory_candidates is not None and rel in in_memory_candidates:
            new_bytes = in_memory_candidates[rel]
        else:
            _c_norm, cand = _resolve_tier3_candidate(workspace, chg["candidate_relpath"])
            new_bytes = c.read_bytes_strict(cand)
        if c.sha256_bytes(new_bytes) != chg["result_sha256"]:
            raise c.UNTWError(c.EXIT_CONFLICT, "CANDIDATE_SHA_MISMATCH", f"Candidate SHA mismatch for {rel}")
        cand_bytes_map[rel] = new_bytes

        try:
            text = new_bytes.decode("utf-8", errors="strict")
        except UnicodeDecodeError as exc:
            raise c.UNTWError(c.EXIT_GATE_BLOCKED, "STAGING_UTF8_ERROR", f"Staged file invalid UTF-8 for {rel}: {exc}") from exc
        if "\ufffd" in text:
            raise c.UNTWError(c.EXIT_GATE_BLOCKED, "STAGING_REPLACEMENT_CHAR", f"U+FFFD found in staged {rel}")

        leak_errs = _check_candidate_leaks(workspace, rel, text)
        if leak_errs:
            raise c.UNTWError(c.EXIT_GATE_BLOCKED, "STAGING_LEAK_DETECTED", leak_errs[0], {"errors": leak_errs})

        if rel.lower().endswith(".json"):
            try:
                parsed = vs.strict_json_loads(text)
            except Exception as exc:
                raise c.UNTWError(c.EXIT_GATE_BLOCKED, "STAGING_JSON_INVALID", f"Staged JSON invalid for {rel}: {exc}") from exc
            if rel.startswith("presets/source_languages/") and rel.endswith("hygiene_patterns.json"):
                errs = vs.validate_document("PRESET_SOURCE_LANGUAGE", parsed, apply_defaults=False)
                if errs:
                    raise c.UNTWError(c.EXIT_GATE_BLOCKED, "STAGING_PRESET_SCHEMA_INVALID", errs[0], {"errors": errs})
                preset_regexes.extend(_extract_preset_regex_items(rel, parsed))
                staged_source_presets.append((rel, parsed))
            elif rel.startswith("presets/target_languages/") and rel.endswith("profile.json"):
                errs = vs.validate_document("PRESET_TARGET_LANGUAGE", parsed, apply_defaults=False)
                if errs:
                    raise c.UNTWError(c.EXIT_GATE_BLOCKED, "STAGING_PRESET_SCHEMA_INVALID", errs[0], {"errors": errs})
                preset_regexes.extend(_extract_preset_regex_items(rel, parsed))
        elif rel.lower().endswith(".py"):
            try:
                compile(text, rel, "exec")
            except SyntaxError as exc:
                raise c.UNTWError(c.EXIT_GATE_BLOCKED, "STAGING_SYNTAX_ERROR", f"Staged Python syntax error in {rel}: {exc}") from exc

    # OS-enforced Anti-ReDoS gate BEFORE retention corpus execution
    if preset_regexes:
        redos_errs = c.run_regex_redos_gate(preset_regexes)
        if redos_errs:
            raise c.UNTWError(c.EXIT_GATE_BLOCKED, "STAGING_REDOS_FAILED", redos_errs[0], {"errors": redos_errs})

    # 0% FP Retention check for source presets
    for rel, src_obj in staged_source_presets:
        ret_errs = _check_staged_retention_zero_fp(workspace, rel, src_obj)
        if ret_errs:
            raise c.UNTWError(c.EXIT_GATE_BLOCKED, "STAGING_RETENTION_FAILED", ret_errs[0], {"errors": ret_errs})

    # Full isolated staging dry-run: lint_harness --strict + sync_agent_bridges --check + unittest
    with tempfile.TemporaryDirectory(prefix="untw_tier3_stage_") as tmp_stage:
        stage_root = Path(tmp_stage)
        _copy_workspace_for_tier3_staging(workspace, stage_root)
        for rel, new_bytes in cand_bytes_map.items():
            st_dest = c.assert_no_junction_escape(stage_root / rel, stage_root)
            st_dest.parent.mkdir(parents=True, exist_ok=True)
            st_dest.write_bytes(new_bytes)
        stage_sv_p = stage_root / "core" / "shared" / "system_patches" / "SYSTEM_VERSIONS.json"
        if stage_sv_p.is_file():
            stage_sv = vs.strict_json_loads(c.read_utf8_strict(stage_sv_p))
            tf = stage_sv.get("tracked_files")
            if isinstance(tf, dict):
                for rel, new_bytes in cand_bytes_map.items():
                    tf[rel] = {"sha256": c.sha256_bytes(new_bytes), "bytes": len(new_bytes)}
                stage_sv_p.write_text(json.dumps(stage_sv, ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n")

        # Run lint_harness --strict & sync_agent_bridges --check on staged tree
        from tools import lint_harness, sync_agent_bridges  # noqa: E402

        l_rc, l_errs, _l_sum = lint_harness.run_lint(stage_root, strict=True)
        if l_rc != 0:
            raise c.UNTWError(c.EXIT_GATE_BLOCKED, "STAGING_LINT_FAILED", f"lint_harness --strict failed: {l_errs[0]}", {"errors": l_errs})
        b_rc, b_errs = sync_agent_bridges.sync_bridges(stage_root, apply=False, check_root_bridges=True)
        if b_rc != 0:
            raise c.UNTWError(c.EXIT_GATE_BLOCKED, "STAGING_BRIDGE_DRIFT", f"sync_agent_bridges --check failed: {b_errs[0]}", {"errors": b_errs})

        # Run unittest in isolated clean-env subprocess (-I -S -B).
        # Recursion is prevented via in-process _IN_STAGING_UNITTEST_EVAL set ONLY inside the child wrapper
        # (never via UNTW_TIER3_DRY_RUN or any external environment variable).
        if not _IN_STAGING_UNITTEST_EVAL:
            tests_root = stage_root / "core" / "workflow" / "tests"
            if not tests_root.is_dir():
                raise c.UNTWError(
                    c.EXIT_GATE_BLOCKED,
                    "STAGING_TESTS_MISSING",
                    f"Staging workspace missing required test suite directory: {tests_root}",
                )
            wrapper = (
                "import os, sys, unittest\n"
                "root = os.path.realpath(sys.argv[1])\n"
                "if root in sys.path:\n"
                "    sys.path.remove(root)\n"
                "sys.path.insert(0, root)\n"
                "from core.workflow.helpers import integrity as _st_int\n"
                "_st_int._IN_STAGING_UNITTEST_EVAL = True\n"
                "loader = unittest.TestLoader()\n"
                "tests_dir = os.path.join(root, 'core', 'workflow', 'tests')\n"
                "suite = loader.discover(tests_dir, top_level_dir=root)\n"
                "res = unittest.TextTestRunner(verbosity=1).run(suite)\n"
                "bad = []\n"
                "root_nc = os.path.normcase(root)\n"
                "for name, mod in list(sys.modules.items()):\n"
                "    if name in ('core', 'tools') or name.startswith(('core.', 'tools.')):\n"
                "        mf = getattr(mod, '__file__', None)\n"
                "        if mf:\n"
                "            rmf = os.path.realpath(mf)\n"
                "            try:\n"
                "                ok = os.path.commonpath([os.path.normcase(rmf), root_nc]) == root_nc\n"
                "            except ValueError:\n"
                "                ok = False\n"
                "            if not ok:\n"
                "                bad.append((name, rmf))\n"
                "if bad:\n"
                "    sys.stderr.write('STAGING_IMPORT_ESCAPE:' + repr(bad) + '\\n')\n"
                "    sys.exit(11)\n"
                "if res.testsRun == 0:\n"
                "    sys.stderr.write('STAGING_NO_TESTS_RUN\\n')\n"
                "    sys.exit(12)\n"
                "if res.wasSuccessful():\n"
                "    sys.stdout.write(f'UNTW_STAGING_UNITTEST_VERIFIED_OK={res.testsRun}\\n')\n"
                "    sys.stdout.flush()\n"
                "    sys.exit(0)\n"
                "sys.exit(1)\n"
            )
            sub_env = c.build_clean_subprocess_env({"UNTW_ROOT": str(stage_root)})
            try:
                proc = subprocess.run(
                    [sys.executable, "-I", "-S", "-B", "-c", wrapper, str(stage_root)],
                    cwd=str(stage_root),
                    env=sub_env,
                    stdin=subprocess.DEVNULL,
                    capture_output=True,
                    text=True,
                    encoding="utf-8",
                    errors="replace",
                    timeout=300,
                    shell=False,
                )
            except subprocess.TimeoutExpired as exc:
                raise c.UNTWError(
                    c.EXIT_GATE_BLOCKED,
                    "STAGING_UNITTEST_TIMEOUT",
                    f"Staging dry-run unittest timed out after 300s: {exc}",
                ) from exc
            sentinel_ok = any(
                ln.startswith("UNTW_STAGING_UNITTEST_VERIFIED_OK=") and ln.split("=", 1)[1].isdigit() and int(ln.split("=", 1)[1]) > 0
                for ln in (proc.stdout or "").splitlines()
            )
            if proc.returncode != 0 or not sentinel_ok:
                tail = (proc.stderr or proc.stdout or "")[-800:]
                raise c.UNTWError(
                    c.EXIT_GATE_BLOCKED,
                    "STAGING_UNITTEST_FAILED",
                    f"Staging dry-run unittest failed or missed verification sentinel (exit {proc.returncode}).",
                    {"output_tail": tail, "returncode": proc.returncode, "sentinel_ok": sentinel_ok},
                )


def cmd_system_stage(args: Any, workspace: Path) -> dict[str, Any]:
    prop_path = c.check_input_path(args.proposal, workspace, allowed_root=workspace)
    prop = vs.strict_json_loads(c.read_utf8_strict(prop_path))
    patch_id = c.validate_safe_id(str(prop.get("patch_id", "")), "patch_id")
    changes = prop.get("changes", [])
    if not isinstance(changes, list) or not changes:
        raise c.UNTWError(c.EXIT_USAGE, "EMPTY_CHANGES", "Tier-3 proposal must include non-empty changes[].")

    sys_dir = workspace / "core" / "shared" / "system_patches"
    lock_path = sys_dir / c.SYSTEM_LOCK_NAME
    pending_dir = sys_dir / "pending"
    applied_dir = sys_dir / "applied"
    try:
        with _os_lock.acquire_stable_lock(lock_path, op=f"system_stage:{patch_id}"):
            journal_path = pending_dir / c.TIER3_SWAP_JOURNAL_NAME
            if journal_path.exists():
                raise c.UNTWError(
                    c.EXIT_LOCK_BUSY,
                    "TIER3_RECOVERY_PENDING",
                    "Incomplete Tier-3 swap journal detected; run 'integrity.py system-recover' before staging another patch.",
                )
            active_batches = c.any_novel_has_active_batch(workspace)
            if active_batches:
                raise c.UNTWError(
                    c.EXIT_GATE_BLOCKED,
                    "TIER3_NOT_QUIESCENT",
                    f"Tier-3 staging blocked while batches are active: {active_batches}",
                    {"active_batches": active_batches},
                )

            if (pending_dir / f"{patch_id}.json").exists() or (applied_dir / f"{patch_id}.json").exists():
                raise c.UNTWError(c.EXIT_CONFLICT, "PATCH_ID_ALREADY_EXISTS", f"Patch {patch_id!r} already exists in pending/ or applied/.")

            surfaces_doc = _load_harness_surfaces(workspace)
            sv_path = sys_dir / "SYSTEM_VERSIONS.json"
            sv = c.load_json_validated(sv_path, "SYSTEM_VERSIONS", apply_defaults=False)

            requires_human_review = False
            human_reasons: list[str] = []
            normalized_changes: list[dict[str, Any]] = []
            tracked_lower_to_canon = {k.lower(): k for k in sv.get("tracked_files", {})}
            seen_targets_lower: set[str] = set()

            for chg in changes:
                rel = _normalize_tier3_relpath(str(chg.get("target_relpath", "")))
                if rel.lower() in seen_targets_lower:
                    raise c.UNTWError(c.EXIT_CONFLICT, "TIER3_DUPLICATE_TARGET", f"Duplicate target_relpath in proposal: {rel!r}")
                seen_targets_lower.add(rel.lower())

                op = str(chg.get("op") or "replace").strip().lower()
                if op not in {"replace", "create"}:
                    raise c.UNTWError(c.EXIT_USAGE, "INVALID_TIER3_OP", f"Unsupported Tier-3 op {op!r}; allowed: replace, create.")

                _surf_cls, needs_hr = _classify_tier3_target(rel, surfaces_doc)
                if needs_hr:
                    requires_human_review = True
                    human_reasons.append(rel)

                cand_rel, cand_path = _resolve_tier3_candidate(workspace, str(chg.get("candidate_relpath", "")))
                cand_sha = c.sha256_file(cand_path)
                if cand_sha != chg.get("result_sha256"):
                    raise c.UNTWError(c.EXIT_CONFLICT, "CANDIDATE_SHA_MISMATCH", f"Candidate SHA mismatch for {rel!r}.")

                dest = c.assert_no_junction_escape(workspace / rel, workspace)
                if op == "create":
                    if not rel.startswith("presets/"):
                        raise c.UNTWError(c.EXIT_GATE_BLOCKED, "TIER3_CREATE_ONLY_PRESETS", f"op='create' is only permitted under presets/: {rel!r}")
                    _validate_preset_create_path(rel)
                    if chg.get("base_sha256") is not None:
                        raise c.UNTWError(c.EXIT_USAGE, "CREATE_BASE_SHA_MUST_BE_NULL", f"op='create' requires base_sha256=null for {rel!r}.")
                    if dest.exists() or rel.lower() in tracked_lower_to_canon or _has_disk_case_collision(dest):
                        raise c.UNTWError(c.EXIT_CONFLICT, "CREATE_TARGET_EXISTS", f"Create target already exists or case-collides: {rel!r}")
                else:
                    canon = tracked_lower_to_canon.get(rel.lower())
                    if canon is not None and canon != rel:
                        raise c.UNTWError(
                            c.EXIT_CONFLICT,
                            "TIER3_CASE_MISMATCH",
                            f"Target path case mismatch: {rel!r} != canonical {canon!r}.",
                        )
                    if not dest.is_file():
                        raise c.UNTWError(c.EXIT_IO, "TARGET_MISSING", f"Tier-3 target missing: {rel}")
                    live_sha = c.sha256_file(dest)
                    if live_sha != chg.get("base_sha256"):
                        raise c.UNTWError(c.EXIT_CONFLICT, "BASE_SHA_MISMATCH", f"Target {rel} base_sha256 mismatch.")
                    if rel in sv.get("tracked_files", {}) and sv["tracked_files"][rel]["sha256"] != live_sha:
                        raise c.UNTWError(c.EXIT_CONFLICT, "SYSTEM_MANIFEST_DRIFT", f"SYSTEM_VERSIONS.json out of sync for {rel}.")

                normalized_changes.append(
                    {
                        "op": op,
                        "target_relpath": rel,
                        "base_sha256": None if op == "create" else chg.get("base_sha256"),
                        "result_sha256": cand_sha,
                        "candidate_relpath": cand_rel,
                    }
                )

            bundle_sha = _compute_candidate_bundle_sha256(normalized_changes)
            status = "QUEUED_FOR_HUMAN_REVIEW" if requires_human_review else "STAGED_MUTABLE_DOC"
            pending_dir.mkdir(parents=True, exist_ok=True)
            record = {
                "schema_version": 1,
                "patch_id": patch_id,
                "status": status,
                "requires_human_review": requires_human_review,
                "protected_targets": human_reasons,
                "candidate_bundle_sha256": bundle_sha,
                "changes": normalized_changes,
                "staged_at": c.utc_now_iso(),
            }
            out_p = c.assert_no_junction_escape(pending_dir / f"{patch_id}.json", pending_dir)
            c.atomic_write_json(out_p, record, allowed_root=workspace)
    except _os_lock.LockBusyError as exc:
        raise c.UNTWError(c.EXIT_LOCK_BUSY, "SYSTEM_LOCK_BUSY", str(exc)) from exc
    return {
        "status": status,
        "patch_id": patch_id,
        "requires_human_review": requires_human_review,
        "protected_targets": human_reasons,
        "candidate_bundle_sha256": bundle_sha,
    }


def cmd_system_apply(args: Any, workspace: Path) -> dict[str, Any]:
    patch_id = c.validate_safe_id(args.patch_id, "patch_id")
    sys_dir = workspace / "core" / "shared" / "system_patches"
    pending_file = c.assert_no_junction_escape(sys_dir / "pending" / f"{patch_id}.json", sys_dir / "pending")
    if not pending_file.is_file():
        raise c.UNTWError(c.EXIT_IO, "PATCH_NOT_STAGED", f"Staged patch not found: {patch_id}")
    record = vs.strict_json_loads(c.read_utf8_strict(pending_file))
    surfaces_doc = _load_harness_surfaces(workspace)

    # Re-normalize & independently recompute surface policy (never trust record flags blindly)
    recomputed_hr: list[str] = []
    norm_changes: list[dict[str, Any]] = []
    seen_targets_lower: set[str] = set()
    for chg in record.get("changes", []):
        rel = _normalize_tier3_relpath(str(chg.get("target_relpath", "")))
        if rel.lower() in seen_targets_lower:
            raise c.UNTWError(c.EXIT_CONFLICT, "TIER3_DUPLICATE_TARGET", f"Duplicate target_relpath in staged patch: {rel!r}")
        seen_targets_lower.add(rel.lower())
        op = str(chg.get("op") or "replace").strip().lower()
        if op not in {"replace", "create"}:
            raise c.UNTWError(c.EXIT_USAGE, "INVALID_TIER3_OP", f"Unsupported Tier-3 op {op!r}.")
        _surf_cls, needs_hr = _classify_tier3_target(rel, surfaces_doc)
        if needs_hr:
            recomputed_hr.append(rel)
        if op == "create":
            if not rel.startswith("presets/"):
                raise c.UNTWError(c.EXIT_GATE_BLOCKED, "TIER3_CREATE_ONLY_PRESETS", f"op='create' only allowed under presets/: {rel!r}")
            _validate_preset_create_path(rel)
        cand_rel, _cand_path = _resolve_tier3_candidate(workspace, str(chg.get("candidate_relpath", "")))
        norm_changes.append(
            {
                "op": op,
                "target_relpath": rel,
                "base_sha256": None if op == "create" else chg.get("base_sha256"),
                "result_sha256": str(chg.get("result_sha256", "")),
                "candidate_relpath": cand_rel,
            }
        )

    expected_bundle_sha = _compute_candidate_bundle_sha256(norm_changes)
    if record.get("candidate_bundle_sha256") and record["candidate_bundle_sha256"] != expected_bundle_sha:
        raise c.UNTWError(c.EXIT_CONFLICT, "BUNDLE_SHA_DRIFT", "Staged candidate_bundle_sha256 does not match changes[].")

    needs_human = bool(record.get("requires_human_review") or recomputed_hr)
    approve_presets = bool(getattr(args, "approve_presets", False) or getattr(args, "ceo_override", False))
    approve_reason = str(getattr(args, "reason", None) or "").strip()
    if needs_human:
        if not (approve_presets and approve_reason):
            raise c.UNTWError(
                c.EXIT_GATE_BLOCKED,
                "QUEUED_FOR_HUMAN_REVIEW",
                f"Patch {patch_id!r} touches GOVERNANCE/code/presets {recomputed_hr or record.get('protected_targets')} and requires --approve-presets (or --ceo-override) with non-empty --reason.",
            )

    qa_p = c.check_input_path(args.qa_receipt, workspace, allowed_root=workspace)
    qa_rcpt = vs.strict_json_loads(c.read_utf8_strict(qa_p))
    if (
        qa_rcpt.get("verdict") != "PASS"
        or qa_rcpt.get("review_mode") not in {"INDEPENDENT", "SELF_REVIEW"}
        or qa_rcpt.get("patch_id") != patch_id
        or qa_rcpt.get("candidate_bundle_sha256") != expected_bundle_sha
    ):
        raise c.UNTWError(
            c.EXIT_GATE_BLOCKED,
            "QA_RECEIPT_INVALID",
            f"QA receipt must bind patch_id={patch_id!r} + candidate_bundle_sha256 with verdict PASS.",
        )
    if qa_rcpt.get("review_mode") == "SELF_REVIEW":
        raw_ref = qa_rcpt.get("ceo_fallback_signoff_ref")
        signoff_ref = raw_ref.strip() if isinstance(raw_ref, str) else ""
        ref_norm = signoff_ref.replace("\\", "/")
        ref_parts = Path(ref_norm).parts if ref_norm else ()
        if (
            not signoff_ref
            or ref_norm.startswith("/")
            or Path(signoff_ref).is_absolute()
            or ".." in ref_parts
            or any(":" in p for p in ref_parts)
        ):
            raise c.UNTWError(
                c.EXIT_GATE_BLOCKED,
                "SELF_REVIEW_SIGNOFF_REQUIRED",
                "SELF_REVIEW fallback requires a safe workspace-relative ceo_fallback_signoff_ref.",
            )
        signoff_p = c.assert_no_junction_escape(workspace / ref_norm, workspace)
        if not signoff_p.is_file() or signoff_p.stat().st_size == 0:
            raise c.UNTWError(
                c.EXIT_GATE_BLOCKED,
                "SELF_REVIEW_SIGNOFF_MISSING",
                f"ceo_fallback_signoff_ref {signoff_ref!r} must resolve to a non-empty JSON file inside workspace.",
            )
        try:
            signoff_doc = vs.strict_json_loads(c.read_utf8_strict(signoff_p))
        except Exception as exc:
            raise c.UNTWError(
                c.EXIT_GATE_BLOCKED,
                "SELF_REVIEW_SIGNOFF_INVALID",
                f"ceo_fallback_signoff_ref {signoff_ref!r} must be valid strict JSON: {exc}",
            ) from exc
        if (
            not isinstance(signoff_doc, dict)
            or signoff_doc.get("ceo_approved") is not True
            or signoff_doc.get("patch_id") != patch_id
            or signoff_doc.get("candidate_bundle_sha256") != expected_bundle_sha
        ):
            raise c.UNTWError(
                c.EXIT_GATE_BLOCKED,
                "SELF_REVIEW_SIGNOFF_INVALID",
                "SELF_REVIEW signoff JSON must have ceo_approved=true and bind exact patch_id + candidate_bundle_sha256.",
            )

    lock_path = c.get_system_lock_path(workspace)
    try:
        with _os_lock.acquire_stable_lock(lock_path, op=f"system_apply:{patch_id}"):
            journal_path = sys_dir / "pending" / c.TIER3_SWAP_JOURNAL_NAME
            if journal_path.exists():
                raise c.UNTWError(
                    c.EXIT_LOCK_BUSY,
                    "TIER3_RECOVERY_PENDING",
                    "Incomplete Tier-3 swap journal detected; run 'integrity.py system-recover' before applying another patch.",
                )
            # 3-Level Capability-Based Tier-3 Quiescence (Adaptive Harness D1)
            all_rels_low = [chg["target_relpath"].replace("\\", "/").lower() for chg in norm_changes]
            has_code_or_schema = any(
                r.endswith((".py", ".schema.json")) or r.startswith("novels/_template/")
                for r in all_rels_low
            )
            preset_slugs_touched = {
                Path(r).stem for r in all_rels_low if r.startswith("presets/genres/") and r.endswith(".md")
            }
            is_presets_only = bool(preset_slugs_touched) and all(
                r.startswith("presets/genres/") and r.endswith(".md") for r in all_rels_low
            )
            is_behavioral_md = any(
                r in {"agents.md", "claude.md"}
                or r.startswith((".agents/", "core/workflow/stages/", "core/workflow/subagents/"))
                for r in all_rels_low
            )
            is_pure_desc_only = all(
                r.endswith(".md") and not (
                    r in {"agents.md", "claude.md"}
                    or r.startswith((".agents/", "core/workflow/stages/", "core/workflow/subagents/", "presets/"))
                )
                for r in all_rels_low
            )

            active_batches_all = c.any_novel_has_active_batch(workspace)
            affected_batches: list[str] = []
            if has_code_or_schema:
                quiescence_level = "LEVEL_3_CODE_OR_ACTIVE_CONTRACT"
                affected_batches = list(active_batches_all)
            elif is_presets_only:
                for ab_label in active_batches_all:
                    nid = ab_label.split("/", 1)[0]
                    prof_p = workspace / "novels" / nid / "NOVEL_PROFILE.json"
                    used_slugs: set[str] = set()
                    if prof_p.is_file():
                        try:
                            pdoc = vs.strict_json_loads(c.read_utf8_strict(prof_p))
                            if isinstance(pdoc.get("primary_genre"), str):
                                used_slugs.add(pdoc["primary_genre"].strip().lower())
                            for sm in pdoc.get("secondary_mixins") or []:
                                if isinstance(sm, str):
                                    used_slugs.add(sm.strip().lower())
                            eff = pdoc.get("effective_config")
                            if isinstance(eff, dict):
                                sf = eff.get("seeded_from")
                                if isinstance(sf, str) and sf.strip():
                                    used_slugs.add(sf.strip().lower())
                                elif isinstance(sf, dict):
                                    if isinstance(sf.get("primary_genre"), str) and sf["primary_genre"].strip():
                                        used_slugs.add(sf["primary_genre"].strip().lower())
                                    for sm in sf.get("secondary_mixins") or []:
                                        if isinstance(sm, str) and sm.strip():
                                            used_slugs.add(sm.strip().lower())
                                    for sm in sf.get("presets") or []:
                                        if isinstance(sm, str) and sm.strip():
                                            used_slugs.add(sm.strip().lower())
                                elif isinstance(sf, list):
                                    for sm in sf:
                                        if isinstance(sm, str) and sm.strip():
                                            used_slugs.add(sm.strip().lower())
                        except Exception:
                            used_slugs.update(preset_slugs_touched)
                    else:
                        # Missing NOVEL_PROFILE.json in an active novel fails conservatively like unreadable profile
                        used_slugs.update(preset_slugs_touched)
                    if used_slugs & preset_slugs_touched:
                        affected_batches.append(ab_label)
                quiescence_level = "LEVEL_3_CODE_OR_ACTIVE_CONTRACT" if affected_batches else "LEVEL_1_NON_BLOCKING"
            elif is_behavioral_md:
                quiescence_level = "LEVEL_2_BEHAVIORAL_DOC"
                affected_batches = list(active_batches_all)
            elif is_pure_desc_only:
                quiescence_level = "LEVEL_1_NON_BLOCKING"
            else:
                quiescence_level = "LEVEL_3_CODE_OR_ACTIVE_CONTRACT"
                affected_batches = list(active_batches_all)

            if quiescence_level != "LEVEL_1_NON_BLOCKING":
                if affected_batches:
                    raise c.UNTWError(c.EXIT_GATE_BLOCKED, "TIER3_NOT_QUIESCENT", f"Active batches block {quiescence_level} Tier-3 apply: {affected_batches}")
                live_helpers = c.reap_dead_helper_leases(workspace)
                if live_helpers:
                    raise c.UNTWError(c.EXIT_LOCK_BUSY, "ACTIVE_HELPERS_PRESENT", f"Live helper leases block Tier-3 apply: {len(live_helpers)}")

            sv_path = sys_dir / "SYSTEM_VERSIONS.json"
            sv_raw_before = c.read_bytes_strict(sv_path)
            sv = c.load_json_validated(sv_path, "SYSTEM_VERSIONS", apply_defaults=False)
            _verify_live_tracked_manifest(workspace, sv)
            tracked_lower_to_canon = {k.lower(): k for k in sv.get("tracked_files", {})}

            # Close TOCTOU (Astra P1-5): read ALL candidates into memory ONCE under lock & re-verify bundle digest
            in_memory_candidates: dict[str, bytes] = {}
            live_digest_rows: list[dict[str, Any]] = []
            for chg in norm_changes:
                rel = chg["target_relpath"]
                _cn, cand = _resolve_tier3_candidate(workspace, chg["candidate_relpath"])
                cand_bytes = c.read_bytes_strict(cand)
                live_csha = c.sha256_bytes(cand_bytes)
                if live_csha != chg["result_sha256"]:
                    raise c.UNTWError(c.EXIT_CONFLICT, "TOCTOU_CANDIDATE_MISMATCH", f"Candidate bytes drifted under lock for {rel!r}.")
                in_memory_candidates[rel] = cand_bytes
                live_digest_rows.append({**chg, "result_sha256": live_csha})

            live_bundle_sha = _compute_candidate_bundle_sha256(live_digest_rows)
            if live_bundle_sha != qa_rcpt.get("candidate_bundle_sha256"):
                raise c.UNTWError(c.EXIT_CONFLICT, "TOCTOU_BUNDLE_DIGEST_MISMATCH", "In-memory candidate bundle digest failed receipt binding under lock.")

            # Preflight 100% of targets BEFORE dry-run, backups, or live swap
            preflight_targets: list[tuple[dict[str, Any], Path, bytes | None]] = []
            for chg in norm_changes:
                rel = chg["target_relpath"]
                op = chg["op"]
                dest = c.assert_no_junction_escape(workspace / rel, workspace)
                if op == "create":
                    if dest.exists() or rel.lower() in tracked_lower_to_canon or _has_disk_case_collision(dest):
                        raise c.UNTWError(c.EXIT_CONFLICT, "CREATE_TARGET_EXISTS", f"Create target appeared/collided under lock: {rel!r}")
                    preflight_targets.append((chg, dest, None))
                else:
                    canon = tracked_lower_to_canon.get(rel.lower())
                    if canon is not None and canon != rel:
                        raise c.UNTWError(c.EXIT_CONFLICT, "TIER3_CASE_MISMATCH", f"Target path case mismatch: {rel!r} != canonical {canon!r}.")
                    if not dest.is_file():
                        raise c.UNTWError(c.EXIT_IO, "TARGET_MISSING", f"Tier-3 target missing under lock: {rel!r}")
                    cur_bytes = c.read_bytes_strict(dest)
                    cur_sha = c.sha256_bytes(cur_bytes)
                    if cur_sha != chg["base_sha256"]:
                        raise c.UNTWError(c.EXIT_CONFLICT, "TOCTOU_BASE_MISMATCH", f"Live file drifted for {rel!r}")
                    if rel in sv.get("tracked_files", {}) and sv["tracked_files"][rel]["sha256"] != cur_sha:
                        raise c.UNTWError(c.EXIT_CONFLICT, "SYSTEM_MANIFEST_DRIFT", f"SYSTEM_VERSIONS.json drifted for {rel!r}")
                    preflight_targets.append((chg, dest, cur_bytes))

            # Run full isolated staging dry-run INSIDE .system.lock using exact in-memory candidates
            _run_tier3_staging_dry_run(workspace, norm_changes, in_memory_candidates=in_memory_candidates)

            # Backup loop BEFORE journal + BEFORE swap loop
            backup_dir = sys_dir / "backups" / patch_id
            backup_dir.mkdir(parents=True, exist_ok=True)
            c.atomic_write_bytes(backup_dir / "SYSTEM_VERSIONS.json.bak", sv_raw_before, allowed_root=workspace)
            journal_changes: list[dict[str, Any]] = []
            for chg, _dest, cur_bytes in preflight_targets:
                rel = chg["target_relpath"]
                op = chg["op"]
                bname: str | None = None
                if op == "replace":
                    bname = f"{c.sha256_bytes(rel.encode('utf-8'))[:16]}__{Path(rel).name}.bak"
                    assert cur_bytes is not None
                    c.atomic_write_bytes(backup_dir / bname, cur_bytes, allowed_root=workspace)
                journal_changes.append(
                    {
                        **chg,
                        "created_new": op == "create",
                        "backup_name": bname,
                    }
                )

            applied_at = c.utc_now_iso()
            next_rules_ver = int(sv["rules_version"]) + 1
            sv_after = {
                **sv,
                "rules_version": next_rules_ver,
                "updated_at": applied_at,
                "tracked_files": dict(sv.get("tracked_files", {})),
            }
            for chg, _dest, _cur_bytes in preflight_targets:
                rel = chg["target_relpath"]
                sv_after["tracked_files"][rel] = {
                    "sha256": chg["result_sha256"],
                    "bytes": len(in_memory_candidates[rel]),
                }
            sv_after_bytes = (json.dumps(sv_after, ensure_ascii=False, indent=2) + "\n").encode("utf-8")
            sv_result_sha = c.sha256_bytes(sv_after_bytes)

            journal = {
                "patch_id": patch_id,
                "status": "APPLYING",
                "rules_version": next_rules_ver,
                "sv_base_sha256": c.sha256_bytes(sv_raw_before),
                "sv_result_sha256": sv_result_sha,
                "candidate_bundle_sha256": live_bundle_sha,
                "changes": journal_changes,
                "started_at": applied_at,
                "applied_at": applied_at,
            }
            c.atomic_write_json(journal_path, journal, allowed_root=workspace)

            # Atomic swap loop using exact in-memory bytes
            for chg, dest, _cur_bytes in preflight_targets:
                rel = chg["target_relpath"]
                c.atomic_write_bytes(dest, in_memory_candidates[rel], allowed_root=workspace)

            c.atomic_write_bytes(sv_path, sv_after_bytes, allowed_root=workspace)
            sv = sv_after

            journal["status"] = "COMMITTED"
            c.atomic_write_json(journal_path, journal, allowed_root=workspace)

            with (sys_dir / "CHANGELOG.jsonl").open("a", encoding="utf-8", newline="\n") as fh:
                fh.write(json.dumps({"patch_id": patch_id, "rules_version": sv["rules_version"], "applied_at": sv["updated_at"]}) + "\n")
            c.atomic_write_json(
                sys_dir / "applied" / f"{patch_id}.json",
                {**record, "changes": norm_changes, "candidate_bundle_sha256": live_bundle_sha, "status": "APPLIED", "applied_at": sv["updated_at"]},
                allowed_root=workspace,
            )
            if pending_file.exists():
                pending_file.unlink()
            journal_path.unlink()
    except _os_lock.LockBusyError as exc:
        raise c.UNTWError(c.EXIT_LOCK_BUSY, "SYSTEM_LOCK_BUSY", str(exc)) from exc
    hydration_refresh = maybe_refresh_core_hydration_zip(workspace)
    return {"status": "OK", "patch_id": patch_id, "rules_version": sv["rules_version"], "candidate_bundle_sha256": expected_bundle_sha, "core_hydration_zip_refresh": hydration_refresh}


_UPGRADE_MANAGED_ROOT_FILES = frozenset(
    {
        ".gitignore",
        ".gitattributes",
        "AGENTS.md",
        "CLAUDE.md",
        "untw.py",
        "harness_surfaces.json",
        "pyproject.toml",
        "LICENSE",
        "NOTICE",
        "THIRD_PARTY_NOTICES.json",
        "THIRD_PARTY_LICENSES.md",
        "README.md",
        "START_HERE.md",
        "UPGRADE.md",
        "CONTRIBUTING.md",
        "CHANGELOG.md",
        "user_config/.gitkeep",
    }
)
_UPGRADE_MANAGED_DIR_PREFIXES = (
    ".agents/",
    ".claude/",
    ".codex/",
    ".opencode/",
    ".cursor/",
    ".github/",
    "assets/",
    "core/",
    "docs/",
    "presets/",
    "tools/",
    "novels/_template/",
)
_UPGRADE_SKIP_PARTS = frozenset({"__pycache__", ".tmp.driveupload", ".tmp.drivedownload", "_drive_superseded", "_gemini_tasks"})


def _is_upgrade_managed_relpath(raw_rel: str) -> bool:
    if not _is_safe_relpath(raw_rel):
        return False
    norm = raw_rel.replace("\\", "/")
    parts_low = {p.lower() for p in Path(norm).parts}
    if parts_low & _UPGRADE_SKIP_PARTS or norm.lower().endswith(".pyc"):
        return False
    if norm == "core/shared/system_patches/SYSTEM_VERSIONS.json":
        return False
    if norm.startswith("core/shared/system_patches/pending/") or norm.startswith("core/shared/system_patches/backups/") or norm.startswith("core/shared/system_patches/applied/"):
        return False
    if norm in _UPGRADE_MANAGED_ROOT_FILES:
        return True
    return any(norm.startswith(pfx) for pfx in _UPGRADE_MANAGED_DIR_PREFIXES)


def cmd_upgrade_zip(args: Any, workspace: Path) -> dict[str, Any]:
    """Crash-safe in-place zero-novel-copy Core/Managed upgrade from an official UNTW Release ZIP."""
    zip_path = c.check_input_path(args.zip, workspace, allow_external=True)
    if not zip_path.is_file():
        raise c.UNTWError(c.EXIT_IO, "UPGRADE_ZIP_NOT_FOUND", f"Release ZIP not found: {zip_path}")
    check_only = bool(getattr(args, "check_only", False))

    raw_members: dict[str, bytes] = {}
    total_uncompressed = 0
    try:
        with zipfile.ZipFile(zip_path, "r") as zf:
            for info in zf.infolist():
                if info.is_dir():
                    continue
                if ((info.external_attr >> 16) & 0o170000) == 0o120000:
                    raise c.UNTWError(c.EXIT_CONFLICT, "UPGRADE_ZIP_SYMLINK_FORBIDDEN", f"Symlink entry forbidden in Release ZIP: {info.filename!r}")
                total_uncompressed += info.file_size
                if total_uncompressed > 256 * 1024 * 1024:
                    raise c.UNTWError(c.EXIT_CONFLICT, "UPGRADE_ZIP_TOO_LARGE", "Release ZIP exceeds 256 MiB safety cap.")
                raw_members[info.filename.replace("\\", "/")] = zf.read(info)
    except zipfile.BadZipFile as exc:
        raise c.UNTWError(c.EXIT_USAGE, "UPGRADE_ZIP_CORRUPT", f"Corrupt Release ZIP {zip_path}: {exc}") from exc
    if not raw_members:
        raise c.UNTWError(c.EXIT_USAGE, "UPGRADE_ZIP_EMPTY", f"Release ZIP has no files: {zip_path}")

    sv_rel = "core/shared/system_patches/SYSTEM_VERSIONS.json"
    top_dirs = {m.split("/", 1)[0] for m in raw_members if "/" in m}
    has_root = any("/" not in m for m in raw_members)
    strip_prefix = ""
    if not has_root and len(top_dirs) == 1:
        cand = next(iter(top_dirs)) + "/"
        if (cand + sv_rel) in raw_members:
            strip_prefix = cand

    members: dict[str, bytes] = {}
    for raw_name, payload in raw_members.items():
        rel = raw_name[len(strip_prefix) :] if (strip_prefix and raw_name.startswith(strip_prefix)) else raw_name
        rel = rel.replace("\\", "/").lstrip("/")
        if not rel:
            continue
        if not _is_safe_relpath(rel):
            raise c.UNTWError(c.EXIT_CONFLICT, "UPGRADE_ZIP_UNSAFE_PATH", f"Unsafe member path in Release ZIP: {raw_name!r}")
        members[rel] = payload

    if sv_rel not in members:
        raise c.UNTWError(c.EXIT_USAGE, "UPGRADE_ZIP_MISSING_MANIFEST", f"Release ZIP missing {sv_rel}.")
    try:
        inc_sv = vs.strict_json_loads(members[sv_rel].decode("utf-8", errors="strict"))
    except Exception as exc:
        raise c.UNTWError(c.EXIT_USAGE, "UPGRADE_ZIP_INVALID_MANIFEST", f"Invalid {sv_rel} in Release ZIP: {exc}") from exc
    if not isinstance(inc_sv, dict) or not isinstance(inc_sv.get("tracked_files"), dict) or not inc_sv["tracked_files"]:
        raise c.UNTWError(c.EXIT_USAGE, "UPGRADE_ZIP_INVALID_MANIFEST", "Incoming SYSTEM_VERSIONS.json missing tracked_files.")

    inc_tracked: dict[str, dict[str, Any]] = inc_sv["tracked_files"]
    incoming_managed: dict[str, bytes] = {}
    for rel, meta in sorted(inc_tracked.items()):
        norm_rel = str(rel).replace("\\", "/")
        if not _is_upgrade_managed_relpath(norm_rel):
            raise c.UNTWError(c.EXIT_CONFLICT, "UPGRADE_ZIP_ALLOWLIST_VIOLATION", f"Tracked file escapes Upstream Managed Allowlist: {norm_rel!r}")
        if norm_rel not in members:
            raise c.UNTWError(c.EXIT_CONFLICT, "UPGRADE_ZIP_MISSING_TRACKED_FILE", f"Tracked file missing from ZIP: {norm_rel!r}")
        exp_sha = meta.get("sha256") if isinstance(meta, dict) else None
        actual_bytes = members[norm_rel]
        if not isinstance(exp_sha, str) or c.sha256_bytes(actual_bytes) != exp_sha:
            raise c.UNTWError(c.EXIT_CONFLICT, "UPGRADE_ZIP_SHA_MISMATCH", f"Release ZIP SHA mismatch for {norm_rel!r}.")
        incoming_managed[norm_rel] = actual_bytes

    # Also include all other Upstream Managed Allowlist files from ZIP (docs/*, assets/*, tools/*, 5 ADE bridges, etc.)
    for rel, payload in sorted(members.items()):
        if rel not in incoming_managed and _is_upgrade_managed_relpath(rel):
            incoming_managed[rel] = payload

    sys_dir = workspace / "core" / "shared" / "system_patches"
    sv_live_path = sys_dir / "SYSTEM_VERSIONS.json"
    old_tracked: dict[str, Any] = {}
    old_rules_ver: int | None = None
    def _classify_untw_upgrade_live() -> tuple[dict[str, Any], Any, list[str], list[str], list[str], list[str]]:
        o_tracked: dict[str, Any] = {}
        o_rules_ver: Any = None
        if sv_live_path.is_file():
            o_sv = vs.strict_json_loads(c.read_utf8_strict(sv_live_path))
            if isinstance(o_sv, dict):
                o_tracked = o_sv.get("tracked_files") if isinstance(o_sv.get("tracked_files"), dict) else {}
                o_rules_ver = o_sv.get("rules_version")
        a_files: list[str] = []
        u_files: list[str] = []
        uc_files: list[str] = []
        for rel, payload in sorted(incoming_managed.items()):
            live_p = c.assert_no_junction_escape(workspace / rel, workspace)
            if not live_p.exists():
                a_files.append(rel)
            elif c.sha256_file(live_p) != c.sha256_bytes(payload):
                u_files.append(rel)
            else:
                uc_files.append(rel)
        r_files = sorted(
            rel
            for rel in o_tracked
            if rel not in incoming_managed and _is_upgrade_managed_relpath(rel) and (workspace / rel).is_file()
        )
        return o_tracked, o_rules_ver, a_files, u_files, uc_files, r_files

    if check_only:
        _ot, old_rules_ver, added_files, updated_files, unchanged_files, removed_files = _classify_untw_upgrade_live()
        return {
            "status": "OK",
            "check_only": True,
            "operation": "integrity.upgrade-zip",
            "zip_path": str(zip_path),
            "zip_sha256": c.sha256_file(zip_path),
            "from_rules_version": old_rules_ver,
            "to_rules_version": inc_sv.get("rules_version"),
            "added_count": len(added_files),
            "updated_count": len(updated_files),
            "removed_count": len(removed_files),
            "unchanged_count": len(unchanged_files),
            "added_files": added_files[:50],
            "updated_files": updated_files[:50],
            "removed_files": removed_files[:50],
            "novels_copied": 0,
            "user_data_untouched": True,
        }

    lock_path = c.get_system_lock_path(workspace)
    with _os_lock.acquire_stable_lock(lock_path, op="upgrade_zip"):
        old_tracked, old_rules_ver, added_files, updated_files, unchanged_files, removed_files = _classify_untw_upgrade_live()
        journal_path = sys_dir / "pending" / c.TIER3_SWAP_JOURNAL_NAME
        if journal_path.exists():
            raise c.UNTWError(c.EXIT_LOCK_BUSY, "TIER3_RECOVERY_PENDING", "Incomplete Tier-3 swap journal detected; run system-recover first.")
        active_batches = c.any_novel_has_active_batch(workspace)
        live_helpers = c.reap_dead_helper_leases(workspace)
        pending_intents: list[str] = []
        novels_dir = workspace / "novels"
        if novels_dir.is_dir():
            for nd_child in sorted(novels_dir.iterdir()):
                if nd_child.is_dir() and nd_child.name != "_template":
                    hist_dirs = [nd_child / "history"]
                    broot = nd_child / "batches"
                    if broot.is_dir():
                        hist_dirs.extend(sorted(broot.glob("*/history")))
                    for hdir in hist_dirs:
                        if hdir.is_dir():
                            for ip in sorted(hdir.glob("intent_*.json")):
                                pending_intents.append(ip.relative_to(workspace).as_posix())
        if active_batches or live_helpers or pending_intents:
            raise c.UNTWError(
                c.EXIT_GATE_BLOCKED,
                "UPGRADE_QUIESCENCE_BLOCKED",
                "Cannot upgrade while batches are active, helper leases are live, or WAL intents are pending.",
                {"active_batches": active_batches, "live_helper_leases": live_helpers, "pending_wal_intents": pending_intents},
            )

        now = c.utc_now_iso()
        sv_new_sha = c.sha256_bytes(members[sv_rel])
        ts_compact = now.replace("-", "").replace(":", "").replace("T", "_").split(".")[0].rstrip("Z")
        backup_id = f"upgrade_{ts_compact}_{sv_new_sha[:8]}"
        backup_dir = c.assert_no_junction_escape(sys_dir / "backups" / backup_id, sys_dir / "backups")
        backup_dir.mkdir(parents=True, exist_ok=True)

        sv_existed = sv_live_path.is_file()
        sv_base_sha: str | None = None
        if sv_existed:
            sv_orig = c.read_bytes_strict(sv_live_path)
            sv_base_sha = c.sha256_bytes(sv_orig)
            c.atomic_write_bytes(backup_dir / "SYSTEM_VERSIONS.json.bak", sv_orig, allowed_root=workspace)

        journal_changes: list[dict[str, Any]] = []
        for rel in sorted(updated_files):
            live_p = c.assert_no_junction_escape(workspace / rel, workspace)
            orig_b = c.read_bytes_strict(live_p)
            bname = f"{c.sha256_bytes(rel.encode('utf-8'))[:16]}__{Path(rel).name}.bak"
            c.atomic_write_bytes(backup_dir / bname, orig_b, allowed_root=workspace)
            journal_changes.append(
                {
                    "target_relpath": rel,
                    "existed_before": True,
                    "removed": False,
                    "base_sha256": c.sha256_bytes(orig_b),
                    "result_sha256": c.sha256_bytes(incoming_managed[rel]),
                    "backup_name": bname,
                }
            )
        for rel in sorted(added_files):
            journal_changes.append(
                {
                    "target_relpath": rel,
                    "existed_before": False,
                    "removed": False,
                    "base_sha256": None,
                    "result_sha256": c.sha256_bytes(incoming_managed[rel]),
                    "backup_name": None,
                }
            )
        for rel in sorted(removed_files):
            live_p = c.assert_no_junction_escape(workspace / rel, workspace)
            orig_b = c.read_bytes_strict(live_p)
            bname = f"{c.sha256_bytes(rel.encode('utf-8'))[:16]}__{Path(rel).name}.bak"
            c.atomic_write_bytes(backup_dir / bname, orig_b, allowed_root=workspace)
            journal_changes.append(
                {
                    "target_relpath": rel,
                    "existed_before": True,
                    "removed": True,
                    "base_sha256": c.sha256_bytes(orig_b),
                    "result_sha256": None,
                    "backup_name": bname,
                }
            )

        journal_doc = {
            "schema_version": 1,
            "kind": "upgrade_zip",
            "patch_id": backup_id,
            "status": "APPLYING",
            "sv_existed_before": sv_existed,
            "sv_base_sha256": sv_base_sha,
            "sv_result_sha256": sv_new_sha,
            "started_at": now,
            "changes": journal_changes,
        }
        c.atomic_write_json(journal_path, journal_doc, allowed_root=workspace)

        crash_stage = os.environ.get("UNTW_TEST_UPGRADE_CRASH_STAGE", "").strip() if os.environ.get("UNTW_TEST_MODE") == "1" else ""

        for rel in sorted(updated_files):
            dest = c.assert_no_junction_escape(workspace / rel, workspace)
            c.atomic_write_bytes(dest, incoming_managed[rel], allowed_root=workspace)
        if crash_stage == "after_updated":
            os._exit(99)

        for rel in sorted(added_files):
            dest = c.assert_no_junction_escape(workspace / rel, workspace)
            c.atomic_write_bytes(dest, incoming_managed[rel], allowed_root=workspace)
        if crash_stage == "after_added":
            os._exit(99)

        for rel in sorted(removed_files):
            dest = c.assert_no_junction_escape(workspace / rel, workspace)
            if dest.is_file():
                dest.unlink()
        if crash_stage == "before_sv":
            os._exit(99)

        c.atomic_write_bytes(sv_live_path, members[sv_rel], allowed_root=workspace)
        if crash_stage == "before_journal_unlink":
            os._exit(99)

        journal_path.unlink()

    hydration_refresh = maybe_refresh_core_hydration_zip(workspace)
    return {
        "status": "UPGRADED_VERIFIED",
        "operation": "integrity.upgrade-zip",
        "patch_id": backup_id,
        "zip_path": str(zip_path),
        "zip_sha256": c.sha256_file(zip_path),
        "from_rules_version": old_rules_ver,
        "to_rules_version": inc_sv.get("rules_version"),
        "backup_relpath": f"core/shared/system_patches/backups/{backup_id}",
        "added_count": len(added_files),
        "updated_count": len(updated_files),
        "removed_count": len(removed_files),
        "unchanged_count": len(unchanged_files),
        "novels_copied": 0,
        "user_data_untouched": True,
        "core_hydration_zip_refresh": hydration_refresh,
    }


# ---------------------------------------------------------------------------
# WP-E: Gemini Tasks-Only Derived Core Hydration ZIP (stdlib-only, 0 PC impact)
# ---------------------------------------------------------------------------

_CORE_HYDRATION_META_NAME = "_CORE_HYDRATION_META.json"
_CORE_HYDRATION_MAX_FILE_BYTES = 20 * 1024 * 1024
_CORE_HYDRATION_MAX_TOTAL_BYTES = 64 * 1024 * 1024
_CORE_HYDRATION_SKIP_TOP = frozenset({
    ".git",
    "user_config",
    "assets",
    "releases",
    "_drive_superseded",
    "_gemini_tasks",
    "__pycache__",
    ".pytest_cache",
    ".mypy_cache",
})
_CORE_HYDRATION_SKIP_PARTS = frozenset({
    "__pycache__",
    ".git",
    ".tmp.driveupload",
    ".tmp.drivedownload",
    "_drive_superseded",
    "_gemini_tasks",
})
_CORE_HYDRATION_SKIP_NAMES = frozenset({
    "desktop.ini",
    "thumbs.db",
    ".ds_store",
    ".gitignore",
    ".gitattributes",
    ".active_helpers.json",
    ".system.lock",
})


def collect_core_hydration_files(workspace: Path) -> tuple[dict[str, Any], str, dict[str, bytes], int, int]:
    """Collect 100% of SYSTEM_VERSIONS tracked files (incl. 9 .github bridges) + static operational non-manifest files."""
    ws_real = workspace.resolve()
    sv_rel = "core/shared/system_patches/SYSTEM_VERSIONS.json"
    sv_path = c.assert_no_junction_escape(ws_real / sv_rel, ws_real)
    if not sv_path.is_file():
        raise c.UNTWError(c.EXIT_IO, "SYSTEM_VERSIONS_MISSING", f"Missing {sv_rel} in workspace {ws_real}")
    sv_bytes = c.read_bytes_strict(sv_path)
    sv_sha = c.sha256_bytes(sv_bytes)
    sv_doc = vs.strict_json_loads(sv_bytes.decode("utf-8", errors="strict"))
    tracked_meta = sv_doc.get("tracked_files")
    if not isinstance(tracked_meta, dict) or not tracked_meta:
        raise c.UNTWError(c.EXIT_USAGE, "INVALID_SYSTEM_VERSIONS", "SYSTEM_VERSIONS.json missing tracked_files")

    collected: dict[str, bytes] = {}
    for rel, meta in sorted(tracked_meta.items()):
        if not _is_safe_relpath(rel) or not isinstance(meta, dict):
            raise c.UNTWError(c.EXIT_USAGE, "INVALID_SYSTEM_VERSIONS", f"Invalid tracked_files entry: {rel!r}")
        fp = c.assert_no_junction_escape(ws_real / rel, ws_real)
        if not fp.is_file() or fp.is_symlink():
            raise c.UNTWError(c.EXIT_CONFLICT, "SYSTEM_MANIFEST_DRIFT", f"Tracked file missing on disk: {rel}")
        raw = c.read_bytes_strict(fp)
        if c.sha256_bytes(raw) != meta.get("sha256"):
            raise c.UNTWError(c.EXIT_CONFLICT, "SYSTEM_MANIFEST_DRIFT", f"Tracked file SHA drift for {rel}")
        collected[rel] = raw
    tracked_count = len(collected)

    for fp in sorted(ws_real.rglob("*")):
        if not fp.is_file() or fp.is_symlink():
            continue
        rel_p = fp.relative_to(ws_real)
        parts = rel_p.parts
        if not parts:
            continue
        if parts[0] in _CORE_HYDRATION_SKIP_TOP:
            continue
        if any(pt in _CORE_HYDRATION_SKIP_PARTS for pt in parts):
            continue
        if parts[0] == "novels" and (len(parts) < 2 or parts[1] != "_template"):
            continue
        if parts[0] == ".github" and len(parts) >= 2 and parts[1] == "workflows":
            continue
        if fp.name.lower() in _CORE_HYDRATION_SKIP_NAMES or fp.suffix.lower() in {".pdf", ".pyc", ".pyo"}:
            continue
        rel = rel_p.as_posix()
        if rel in collected:
            continue
        if rel.startswith(("core/shared/system_patches/backups/", "core/shared/system_patches/applied/", "core/shared/system_patches/pending/")):
            if fp.name != ".gitkeep":
                continue
        if fp.name.startswith(".") and ".tmp." in fp.name:
            continue
        c.assert_no_junction_escape(fp, ws_real)
        collected[rel] = c.read_bytes_strict(fp)

    extra_count = len(collected) - tracked_count
    return sv_doc, sv_sha, dict(sorted(collected.items())), tracked_count, extra_count


def build_core_hydration_zip(workspace: Path, out_zip: Path | None = None) -> dict[str, Any]:
    """Build deterministic _gemini_tasks/CORE_HYDRATION.zip with full static operational set & CRC readback."""
    ws_real = workspace.resolve()
    sv_doc, sv_sha, files_map, tracked_count, extra_count = collect_core_hydration_files(ws_real)
    target_zip = out_zip if out_zip is not None else (ws_real / "_gemini_tasks" / "CORE_HYDRATION.zip")
    if not target_zip.is_absolute():
        target_zip = ws_real / target_zip
    c.assert_no_junction_escape(target_zip, ws_real)
    target_zip.parent.mkdir(parents=True, exist_ok=True)

    meta_files = {
        rel: {"sha256": c.sha256_bytes(raw), "bytes": len(raw)}
        for rel, raw in files_map.items()
    }
    meta_doc = {
        "schema_version": 1,
        "workspace_kind": "UNTW",
        "rules_version": sv_doc.get("rules_version"),
        "system_versions_sha256": sv_sha,
        "tracked_count": tracked_count,
        "extra_count": extra_count,
        "total_files": len(files_map),
        "raw_total_bytes": sum(len(v) for v in files_map.values()),
        "files": meta_files,
    }
    meta_bytes = (json.dumps(meta_doc, indent=2, ensure_ascii=False, sort_keys=True) + "\n").encode("utf-8")

    buf = io.BytesIO()
    with zipfile.ZipFile(buf, mode="w", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as zf:
        mi = zipfile.ZipInfo(_CORE_HYDRATION_META_NAME, date_time=(2026, 1, 1, 0, 0, 0))
        mi.compress_type = zipfile.ZIP_DEFLATED
        zf.writestr(mi, meta_bytes)
        for rel, raw in files_map.items():
            zi = zipfile.ZipInfo(rel, date_time=(2026, 1, 1, 0, 0, 0))
            zi.compress_type = zipfile.ZIP_DEFLATED
            zf.writestr(zi, raw)
    zip_bytes = buf.getvalue()
    c.atomic_write_bytes(target_zip, zip_bytes, allowed_root=ws_real)
    zip_sha = c.sha256_file(target_zip)
    if zip_sha != c.sha256_bytes(zip_bytes):
        raise c.UNTWError(c.EXIT_IO, "READBACK_SHA_MISMATCH", f"Readback SHA mismatch for {target_zip}")
    with zipfile.ZipFile(target_zip, mode="r") as zf:
        bad = zf.testzip()
        if bad is not None:
            raise c.UNTWError(c.EXIT_IO, "CORE_ZIP_CRC_FAILED", f"CRC failure in built Core hydration ZIP: {bad}")
    return {
        "status": "OK",
        "action": "build",
        "zip_path": str(target_zip),
        "zip_sha256": zip_sha,
        "zip_bytes": len(zip_bytes),
        "raw_total_bytes": meta_doc["raw_total_bytes"],
        "system_versions_sha256": sv_sha,
        "rules_version": sv_doc.get("rules_version"),
        "tracked_count": tracked_count,
        "extra_count": extra_count,
        "total_files": len(files_map),
    }


def extract_core_hydration_zip(zip_path: Path, target_dir: Path, *, live_system_versions_path: Path) -> dict[str, Any]:
    """Point-1 Anti-Mixed-Generation safe extraction into clean sandbox verified against live SYSTEM_VERSIONS.json."""
    if not zip_path.is_file() or zip_path.is_symlink():
        raise c.UNTWError(c.EXIT_IO, "CORE_ZIP_MISSING", f"Core hydration ZIP not found: {zip_path}")
    if not live_system_versions_path.is_file() or live_system_versions_path.is_symlink():
        raise c.UNTWError(c.EXIT_IO, "LIVE_SYSTEM_VERSIONS_MISSING", f"Live SYSTEM_VERSIONS.json not found: {live_system_versions_path}")

    live_sv_bytes = c.read_bytes_strict(live_system_versions_path)
    live_sv_sha = c.sha256_bytes(live_sv_bytes)
    live_sv_doc = vs.strict_json_loads(live_sv_bytes.decode("utf-8", errors="strict"))
    live_tracked = live_sv_doc.get("tracked_files")
    if not isinstance(live_tracked, dict) or not live_tracked:
        raise c.UNTWError(c.EXIT_USAGE, "INVALID_SYSTEM_VERSIONS", "Live SYSTEM_VERSIONS.json missing tracked_files")

    members: dict[str, bytes] = {}
    total_uncompressed = 0
    try:
        with zipfile.ZipFile(zip_path, mode="r") as zf:
            seen_names: set[str] = set()
            seen_norm_names: set[str] = set()
            for info in zf.infolist():
                name = info.filename
                if info.is_dir():
                    continue
                norm_key = Path(name.replace("\\", "/")).as_posix().casefold()
                if name in seen_names or norm_key in seen_norm_names:
                    raise c.UNTWError(c.EXIT_CONFLICT, "CORE_ZIP_DUPLICATE_MEMBER", f"Duplicate or case-colliding ZIP member: {name}")
                seen_names.add(name)
                seen_norm_names.add(norm_key)
                unix_mode = (info.external_attr >> 16) & 0o170000
                if unix_mode == stat.S_IFLNK:
                    raise c.UNTWError(c.EXIT_CONFLICT, "CORE_ZIP_SYMLINK_FORBIDDEN", f"Symlink member forbidden in Core ZIP: {name}")
                if name != _CORE_HYDRATION_META_NAME:
                    if not _is_safe_relpath(name):
                        raise c.UNTWError(c.EXIT_CONFLICT, "CORE_ZIP_UNSAFE_PATH", f"Unsafe path in Core ZIP: {name}")
                    parts = Path(name).parts
                    top_cf = parts[0].casefold()
                    if top_cf in {"user_config", "_gemini_tasks", "_drive_superseded", ".git"}:
                        raise c.UNTWError(c.EXIT_CONFLICT, "CORE_ZIP_FORBIDDEN_MEMBER", f"Forbidden member in Core ZIP: {name}")
                    if top_cf == "novels" and (len(parts) < 2 or parts[1].casefold() != "_template"):
                        raise c.UNTWError(c.EXIT_CONFLICT, "CORE_ZIP_FORBIDDEN_MEMBER", f"Active novel path forbidden in Core ZIP: {name}")
                if info.file_size > _CORE_HYDRATION_MAX_FILE_BYTES:
                    raise c.UNTWError(c.EXIT_CONFLICT, "CORE_ZIP_DECOMPRESSION_LIMIT", f"ZIP member exceeds per-file limit: {name}")
                total_uncompressed += info.file_size
                if total_uncompressed > _CORE_HYDRATION_MAX_TOTAL_BYTES:
                    raise c.UNTWError(c.EXIT_CONFLICT, "CORE_ZIP_DECOMPRESSION_LIMIT", "Core ZIP exceeds total uncompressed budget")
                data = zf.read(info)
                if len(data) > _CORE_HYDRATION_MAX_FILE_BYTES:
                    raise c.UNTWError(c.EXIT_CONFLICT, "CORE_ZIP_DECOMPRESSION_LIMIT", f"Actual member size exceeds limit: {name}")
                members[name] = data
    except zipfile.BadZipFile as exc:
        raise c.UNTWError(c.EXIT_CONFLICT, "CORE_ZIP_CORRUPT", f"Corrupt Core hydration ZIP: {exc}") from exc

    if _CORE_HYDRATION_META_NAME not in members:
        raise c.UNTWError(c.EXIT_CONFLICT, "CORE_ZIP_MISSING_META", "Core hydration ZIP missing _CORE_HYDRATION_META.json")
    meta_doc = vs.strict_json_loads(members.pop(_CORE_HYDRATION_META_NAME).decode("utf-8", errors="strict"))
    if meta_doc.get("system_versions_sha256") != live_sv_sha:
        raise c.UNTWError(
            c.EXIT_CONFLICT,
            "MIXED_GENERATION_CACHE_STALE",
            f"Core hydration ZIP system_versions_sha256 ({meta_doc.get('system_versions_sha256')}) != live SYSTEM_VERSIONS.json ({live_sv_sha}); re-hydrate directly from Drive and refresh cache.",
            {"cache_sv_sha256": meta_doc.get("system_versions_sha256"), "live_sv_sha256": live_sv_sha},
        )

    missing_tracked: list[str] = []
    drifted_tracked: list[str] = []
    for rel, tmeta in sorted(live_tracked.items()):
        if rel not in members:
            missing_tracked.append(rel)
            continue
        raw = members[rel]
        if c.sha256_bytes(raw) != tmeta.get("sha256") or len(raw) != tmeta.get("bytes"):
            drifted_tracked.append(rel)
    if missing_tracked or drifted_tracked:
        raise c.UNTWError(
            c.EXIT_CONFLICT,
            "CORE_ZIP_INCOMPLETE_OR_DRIFT",
            f"Core hydration ZIP failed live manifest verification: missing={len(missing_tracked)}, drifted={len(drifted_tracked)}",
            {"missing_tracked": missing_tracked[:20], "drifted_tracked": drifted_tracked[:20]},
        )

    target_dir.mkdir(parents=True, exist_ok=True)
    target_real = target_dir.resolve()
    for rel, raw in sorted(members.items()):
        dest = c.assert_no_junction_escape(target_real / rel, target_real)
        dest.parent.mkdir(parents=True, exist_ok=True)
        c.atomic_write_bytes(dest, raw, allowed_root=target_real)

    sv_dest = c.assert_no_junction_escape(target_real / "core/shared/system_patches/SYSTEM_VERSIONS.json", target_real)
    sv_dest.parent.mkdir(parents=True, exist_ok=True)
    c.atomic_write_bytes(sv_dest, live_sv_bytes, allowed_root=target_real)

    return {
        "status": "OK",
        "action": "extract",
        "target_dir": str(target_real),
        "live_system_versions_sha256": live_sv_sha,
        "rules_version": live_sv_doc.get("rules_version"),
        "tracked_verified": len(live_tracked),
        "extracted_files": len(members),
        "extra_files": len(members) - len(live_tracked),
    }


def check_live_manifest_parity(workspace: Path, *, live_system_versions_path: Path) -> dict[str, Any]:
    """Point-2 Anti-Mixed-Generation check before Core-dependent writes or cache refreshes."""
    ws_real = workspace.resolve()
    sandbox_sv = c.assert_no_junction_escape(ws_real / "core/shared/system_patches/SYSTEM_VERSIONS.json", ws_real)
    if not sandbox_sv.is_file():
        raise c.UNTWError(c.EXIT_IO, "SANDBOX_SYSTEM_VERSIONS_MISSING", f"Sandbox SYSTEM_VERSIONS.json missing: {sandbox_sv}")
    if not live_system_versions_path.is_file():
        raise c.UNTWError(c.EXIT_IO, "LIVE_SYSTEM_VERSIONS_MISSING", f"Live SYSTEM_VERSIONS.json missing: {live_system_versions_path}")
    sandbox_sha = c.sha256_file(sandbox_sv)
    live_sha = c.sha256_file(live_system_versions_path)
    if sandbox_sha != live_sha:
        raise c.UNTWError(
            c.EXIT_CONFLICT,
            "MIXED_GENERATION_DRIFT",
            f"Sandbox SYSTEM_VERSIONS.json ({sandbox_sha}) drifted from live Drive SYSTEM_VERSIONS.json ({live_sha}); halt write and re-hydrate.",
            {"sandbox_sv_sha256": sandbox_sha, "live_sv_sha256": live_sha},
        )
    return {
        "status": "MATCH",
        "action": "check-live-manifest",
        "system_versions_sha256": sandbox_sha,
    }


def maybe_refresh_core_hydration_zip(workspace: Path) -> dict[str, Any]:
    """Non-fatal post-Core-change refresh ONLY when _gemini_tasks/ exists (zero PC-only impact)."""
    ws_real = workspace.resolve()
    gt_dir = ws_real / "_gemini_tasks"
    if not gt_dir.is_dir() or gt_dir.is_symlink():
        return {"refreshed": False, "reason": "pc_only_no_gemini_tasks_dir"}
    try:
        res = build_core_hydration_zip(ws_real)
        return {
            "refreshed": True,
            "zip_sha256": res["zip_sha256"],
            "total_files": res["total_files"],
            "rules_version": res["rules_version"],
        }
    except Exception as exc:
        return {"refreshed": False, "warning": f"Core hydration cache refresh failed (Core commit preserved): {exc}"}


def cmd_core_hydration_zip(args: Any, workspace: Path | None) -> dict[str, Any]:
    action = str(args.action)
    if action == "build":
        assert workspace is not None
        out_p = Path(args.zip) if getattr(args, "zip", None) else None
        return build_core_hydration_zip(workspace, out_zip=out_p)
    if action == "extract":
        if not getattr(args, "zip", None) or not getattr(args, "target_dir", None) or not getattr(args, "live_system_versions", None):
            raise c.UNTWError(c.EXIT_USAGE, "MISSING_EXTRACT_ARGS", "extract requires --zip, --target-dir, and --live-system-versions")
        return extract_core_hydration_zip(
            Path(args.zip).resolve(),
            Path(args.target_dir).resolve(),
            live_system_versions_path=Path(args.live_system_versions).resolve(),
        )
    if action == "check-live-manifest":
        assert workspace is not None
        if not getattr(args, "live_system_versions", None):
            raise c.UNTWError(c.EXIT_USAGE, "MISSING_LIVE_SV", "check-live-manifest requires --live-system-versions")
        return check_live_manifest_parity(workspace, live_system_versions_path=Path(args.live_system_versions).resolve())
    raise c.UNTWError(c.EXIT_USAGE, "INVALID_ACTION", f"Unsupported core-hydration-zip action: {action}")


def cmd_system_recover(args: Any, workspace: Path) -> dict[str, Any]:
    sys_dir = workspace / "core" / "shared" / "system_patches"
    lock_path = c.get_system_lock_path(workspace)
    journal_path = sys_dir / "pending" / c.TIER3_SWAP_JOURNAL_NAME
    sv_path = sys_dir / "SYSTEM_VERSIONS.json"
    with _os_lock.acquire_stable_lock(lock_path, op="system_recover"):
        if not journal_path.is_file():
            return {"status": "NOOP", "message": "No pending Tier-3 swap journal."}
        journal = vs.strict_json_loads(c.read_utf8_strict(journal_path))
        pid = str(journal.get("patch_id", "unknown"))
        if getattr(args, "patch_id", None) and args.patch_id != pid:
            raise c.UNTWError(
                c.EXIT_CONFLICT,
                "PATCH_ID_MISMATCH",
                f"Active swap journal belongs to patch_id={pid!r}, not requested {args.patch_id!r}.",
            )

        if journal.get("kind") == "upgrade_zip":
            hex64_re = re.compile(r"^[0-9a-f]{64}$")
            changes = journal.get("changes", [])
            sv_res_sha = str(journal.get("sv_result_sha256") or "")
            sv_matches_post = bool(hex64_re.fullmatch(sv_res_sha) and sv_path.is_file() and c.sha256_file(sv_path) == sv_res_sha)
            all_match_post = sv_matches_post
            if all_match_post:
                for chg in changes:
                    rel = str(chg.get("target_relpath", "")).replace("\\", "/")
                    if not _is_upgrade_managed_relpath(rel):
                        all_match_post = False
                        break
                    dest = c.assert_no_junction_escape(workspace / rel, workspace)
                    if chg.get("removed"):
                        if dest.exists():
                            all_match_post = False
                            break
                    else:
                        if not dest.is_file() or c.sha256_file(dest) != chg.get("result_sha256"):
                            all_match_post = False
                            break
            if all_match_post:
                # Verify EVERY tracked_files entry in post-upgrade SYSTEM_VERSIONS.json matches live disk!
                post_sv = vs.strict_json_loads(c.read_utf8_strict(sv_path))
                for trel, tmeta in (post_sv.get("tracked_files") or {}).items():
                    if not isinstance(tmeta, dict) or not _is_upgrade_managed_relpath(trel):
                        continue
                    tp = c.assert_no_junction_escape(workspace / trel, workspace)
                    if not tp.is_file() or c.sha256_file(tp) != tmeta.get("sha256"):
                        all_match_post = False
                        break
            if all_match_post:
                journal_path.unlink()
                return {"status": "RECOVERED_FINALIZED", "action": "finalized", "kind": "upgrade_zip", "patch_id": pid}

            backup_dir = c.assert_no_junction_escape(sys_dir / "backups" / pid, sys_dir / "backups")
            restores: list[tuple[Path, bytes | None]] = []
            for chg in reversed(changes):
                rel = str(chg.get("target_relpath", "")).replace("\\", "/")
                if not _is_upgrade_managed_relpath(rel):
                    raise c.UNTWError(c.EXIT_CONFLICT, "CORE_ALLOWLIST_VIOLATION", f"Upgrade journal target outside allowlist: {rel!r}")
                dest = c.assert_no_junction_escape(workspace / rel, workspace)
                live_exists = dest.is_file()
                live_sha = c.sha256_file(dest) if live_exists else None
                if chg.get("existed_before"):
                    if chg.get("removed"):
                        if live_exists and live_sha != chg.get("base_sha256"):
                            raise c.UNTWError(c.EXIT_CONFLICT, "TARGET_MODIFIED_SINCE_APPLY", f"Unexpected live SHA for removed target {rel!r}.")
                    else:
                        if not live_exists or live_sha not in {chg.get("base_sha256"), chg.get("result_sha256")}:
                            raise c.UNTWError(c.EXIT_CONFLICT, "TARGET_MODIFIED_SINCE_APPLY", f"Unexpected live SHA for updated target {rel!r}.")
                    bak = c.assert_no_junction_escape(backup_dir / str(chg.get("backup_name") or ""), backup_dir)
                    if not bak.is_file():
                        raise c.UNTWError(c.EXIT_IO, "TIER3_BACKUP_MISSING", f"Missing backup for {rel!r}.")
                    bbytes = c.read_bytes_strict(bak)
                    if c.sha256_bytes(bbytes) != chg.get("base_sha256"):
                        raise c.UNTWError(c.EXIT_IO, "TIER3_BACKUP_CORRUPT", f"Backup SHA mismatch for {rel!r}.")
                    restores.append((dest, bbytes))
                else:
                    if live_exists and live_sha != chg.get("result_sha256"):
                        raise c.UNTWError(c.EXIT_CONFLICT, "CREATED_FILE_MODIFIED_SINCE_APPLY", f"Unexpected live SHA for added target {rel!r}.")
                    restores.append((dest, None))

            if journal.get("sv_existed_before"):
                sv_base = str(journal.get("sv_base_sha256") or "")
                sv_live_sha = c.sha256_file(sv_path) if sv_path.is_file() else None
                if sv_live_sha is not None and sv_live_sha not in {sv_base, sv_res_sha}:
                    raise c.UNTWError(
                        c.EXIT_CONFLICT,
                        "TARGET_MODIFIED_SINCE_APPLY",
                        f"Refusing to overwrite SYSTEM_VERSIONS.json: live SHA ({sv_live_sha}) matches neither base nor result.",
                    )
                sv_bak = c.assert_no_junction_escape(backup_dir / "SYSTEM_VERSIONS.json.bak", backup_dir)
                if not sv_bak.is_file():
                    raise c.UNTWError(c.EXIT_IO, "TIER3_BACKUP_MISSING", "Missing SYSTEM_VERSIONS.json.bak.")
                sv_bbytes = c.read_bytes_strict(sv_bak)
                if c.sha256_bytes(sv_bbytes) != sv_base:
                    raise c.UNTWError(c.EXIT_IO, "TIER3_BACKUP_CORRUPT", "SYSTEM_VERSIONS.json.bak SHA mismatch.")
                restores.append((sv_path, sv_bbytes))
            elif sv_path.is_file():
                sv_live_sha = c.sha256_file(sv_path)
                if sv_live_sha != sv_res_sha:
                    raise c.UNTWError(
                        c.EXIT_CONFLICT,
                        "CREATED_FILE_MODIFIED_SINCE_APPLY",
                        "Refusing to remove modified SYSTEM_VERSIONS.json created during upgrade.",
                    )
                restores.append((sv_path, None))

            for dest, bbytes in restores:
                if bbytes is not None:
                    c.atomic_write_bytes(dest, bbytes, allowed_root=workspace)
                elif dest.is_file():
                    dest.unlink()
            if sv_path.is_file():
                restored_sv = vs.strict_json_loads(c.read_utf8_strict(sv_path))
                for trel, tmeta in (restored_sv.get("tracked_files") or {}).items():
                    if not isinstance(tmeta, dict) or not _is_upgrade_managed_relpath(trel):
                        continue
                    tp = c.assert_no_junction_escape(workspace / trel, workspace)
                    if not tp.is_file() or c.sha256_file(tp) != tmeta.get("sha256"):
                        raise c.UNTWError(
                            c.EXIT_CONFLICT,
                            "SYSTEM_MANIFEST_DRIFT",
                            f"Post-rollback tracked file {trel!r} does not match restored SYSTEM_VERSIONS.json.",
                        )
            journal_path.unlink()
            return {"status": "RECOVERED_ROLLED_BACK", "action": "rolled_back", "kind": "upgrade_zip", "patch_id": pid}

        j_status = journal.get("status")
        hex64_re = re.compile(r"^[0-9a-f]{64}$")
        if j_status == "COMMITTED":
            raw_changes = journal.get("changes")
            if not isinstance(raw_changes, list):
                raise c.UNTWError(c.EXIT_CONFLICT, "TIER3_JOURNAL_INVALID", "Committed swap journal changes must be a list.")
            sv_res_sha = str(journal.get("sv_result_sha256") or "")
            if not hex64_re.fullmatch(sv_res_sha):
                raise c.UNTWError(c.EXIT_CONFLICT, "TIER3_JOURNAL_INVALID", "Committed swap journal missing valid sv_result_sha256.")
            for chg in raw_changes:
                if not isinstance(chg, dict):
                    raise c.UNTWError(c.EXIT_CONFLICT, "TIER3_JOURNAL_INVALID", "Committed swap journal change entry must be an object.")
                rel = _normalize_tier3_relpath(str(chg.get("target_relpath", "")))
                dest = c.assert_no_junction_escape(workspace / rel, workspace)
                want_res_sha = str(chg.get("result_sha256") or "")
                if not hex64_re.fullmatch(want_res_sha):
                    raise c.UNTWError(c.EXIT_CONFLICT, "TIER3_JOURNAL_INVALID", f"Committed swap journal entry for {rel!r} missing valid result_sha256.")
                if c.is_reparse_or_symlink(dest) or not dest.is_file() or c.sha256_file(dest) != want_res_sha:
                    raise c.UNTWError(
                        c.EXIT_CONFLICT,
                        "TIER3_COMMITTED_STATE_DRIFT",
                        f"Committed Tier-3 target {rel!r} missing or drifted from result_sha256.",
                    )
            if c.is_reparse_or_symlink(sv_path) or not sv_path.is_file() or c.sha256_file(sv_path) != sv_res_sha:
                raise c.UNTWError(
                    c.EXIT_CONFLICT,
                    "TIER3_COMMITTED_STATE_DRIFT",
                    "Committed SYSTEM_VERSIONS.json missing or drifted from sv_result_sha256.",
                )

            applied_p = sys_dir / "applied" / f"{pid}.json"
            pending_p = sys_dir / "pending" / f"{pid}.json"
            changelog_p = sys_dir / "CHANGELOG.jsonl"
            already_logged = False
            if changelog_p.is_file():
                raw_lines = changelog_p.read_bytes().splitlines(keepends=True)
                valid_lines: list[bytes] = []
                truncated_tail = False
                for idx, rl in enumerate(raw_lines):
                    if not rl.strip():
                        continue
                    try:
                        parsed = vs.strict_json_loads(rl.decode("utf-8", errors="strict"))
                        valid_lines.append(rl if rl.endswith(b"\n") else rl + b"\n")
                        if isinstance(parsed, dict) and parsed.get("patch_id") == pid:
                            already_logged = True
                    except Exception:
                        if idx == len(raw_lines) - 1:
                            truncated_tail = True
                        else:
                            raise c.UNTWError(c.EXIT_IO, "CHANGELOG_CORRUPT", f"Corrupt mid-file line {idx + 1} in CHANGELOG.jsonl")
                if truncated_tail:
                    c.atomic_write_bytes(changelog_p, b"".join(valid_lines), allowed_root=workspace)
            if not already_logged:
                with changelog_p.open("a", encoding="utf-8", newline="\n") as fh:
                    fh.write(
                        json.dumps(
                            {
                                "patch_id": pid,
                                "rules_version": journal.get("rules_version"),
                                "applied_at": journal.get("applied_at") or c.utc_now_iso(),
                            }
                        )
                        + "\n"
                    )
            if not applied_p.is_file():
                base_rec = vs.strict_json_loads(c.read_utf8_strict(pending_p)) if pending_p.is_file() else {"patch_id": pid}
                c.atomic_write_json(
                    applied_p,
                    {**base_rec, "status": "APPLIED", "applied_at": journal.get("applied_at") or c.utc_now_iso()},
                    allowed_root=workspace,
                )
            if pending_p.is_file():
                pending_p.unlink()
            journal_path.unlink()
            return {"status": "OK", "recovered_patch_id": pid, "mode": "forward_committed", "restored_files": []}

        if j_status != "APPLYING":
            raise c.UNTWError(
                c.EXIT_CONFLICT,
                "TIER3_JOURNAL_INVALID",
                f"Unsupported or missing Tier-3 swap journal status: {j_status!r}.",
            )

        backup_dir = c.assert_no_junction_escape(sys_dir / "backups" / pid, sys_dir / "backups")
        planned_unlinks: list[tuple[str, Path]] = []
        planned_restores: list[tuple[str, Path, bytes]] = []

        # Phase 1: Preflight 100% of targets, backups, and SYSTEM_VERSIONS.json before mutating anything
        raw_changes = journal.get("changes", [])
        if not isinstance(raw_changes, list):
            raise c.UNTWError(c.EXIT_CONFLICT, "TIER3_JOURNAL_INVALID", "Swap journal changes must be a list.")
        for chg in raw_changes:
            if not isinstance(chg, dict):
                raise c.UNTWError(c.EXIT_CONFLICT, "TIER3_JOURNAL_INVALID", "Swap journal change entry must be an object.")
            rel = _normalize_tier3_relpath(str(chg["target_relpath"]))
            dest = c.assert_no_junction_escape(workspace / rel, workspace)
            if chg.get("created_new") or chg.get("op") == "create":
                if dest.exists() or os.path.islink(dest):
                    if c.is_reparse_or_symlink(dest) or not dest.is_file():
                        raise c.UNTWError(c.EXIT_CONFLICT, "PATH_CONTAINMENT_VIOLATION", f"Created target is not a regular file: {rel!r}")
                    want_res_sha = str(chg.get("result_sha256") or "")
                    live_sha = c.sha256_file(dest)
                    if not hex64_re.fullmatch(want_res_sha) or live_sha != want_res_sha:
                        raise c.UNTWError(
                            c.EXIT_CONFLICT,
                            "CREATED_FILE_MODIFIED_SINCE_APPLY",
                            f"Refusing to unlink created file {rel!r}: live SHA ({live_sha}) != journal result_sha256 ({want_res_sha}).",
                        )
                    planned_unlinks.append((rel, dest))
                continue

            base_sha = str(chg.get("base_sha256") or "")
            res_sha = str(chg.get("result_sha256") or "")
            if not hex64_re.fullmatch(base_sha) or not hex64_re.fullmatch(res_sha):
                raise c.UNTWError(
                    c.EXIT_CONFLICT,
                    "TIER3_JOURNAL_INVALID",
                    f"Swap journal entry for {rel!r} missing valid base_sha256/result_sha256.",
                )
            if dest.exists() or os.path.islink(dest):
                if c.is_reparse_or_symlink(dest) or not dest.is_file():
                    raise c.UNTWError(c.EXIT_CONFLICT, "PATH_CONTAINMENT_VIOLATION", f"Recovery target is not a regular file: {rel!r}")
                live_sha = c.sha256_file(dest)
                if live_sha == base_sha:
                    continue
                if live_sha != res_sha:
                    raise c.UNTWError(
                        c.EXIT_CONFLICT,
                        "TARGET_MODIFIED_SINCE_APPLY",
                        f"Refusing to overwrite {rel!r}: live SHA ({live_sha}) matches neither base_sha256 nor result_sha256.",
                    )

            bname = chg.get("backup_name") or f"{c.sha256_bytes(rel.encode('utf-8'))[:16]}__{Path(rel).name}.bak"
            bak = c.assert_no_junction_escape(backup_dir / bname, backup_dir)
            if not bak.is_file():
                legacy_bak = c.assert_no_junction_escape(backup_dir / (rel.replace("/", "__") + ".bak"), backup_dir)
                if legacy_bak.is_file():
                    bak = legacy_bak
            if not bak.is_file() or c.is_reparse_or_symlink(bak):
                raise c.UNTWError(
                    c.EXIT_IO,
                    "TIER3_BACKUP_MISSING",
                    f"Cannot recover {rel!r}: backup {bak.name!r} missing and live file does not match base_sha256.",
                )
            bak_bytes = c.read_bytes_strict(bak)
            if c.sha256_bytes(bak_bytes) != base_sha:
                raise c.UNTWError(
                    c.EXIT_IO,
                    "TIER3_BACKUP_CORRUPT",
                    f"Cannot recover {rel!r}: backup {bak.name!r} SHA does not match base_sha256.",
                )
            planned_restores.append((rel, dest, bak_bytes))

        sv_base_sha = str(journal.get("sv_base_sha256") or "")
        sv_result_sha = str(journal.get("sv_result_sha256") or "")
        if not hex64_re.fullmatch(sv_base_sha) or not hex64_re.fullmatch(sv_result_sha):
            raise c.UNTWError(c.EXIT_CONFLICT, "TIER3_JOURNAL_INVALID", "Swap journal missing valid sv_base_sha256/sv_result_sha256.")

        sv_need_restore = True
        if sv_path.exists() or os.path.islink(sv_path):
            if c.is_reparse_or_symlink(sv_path) or not sv_path.is_file():
                raise c.UNTWError(c.EXIT_CONFLICT, "PATH_CONTAINMENT_VIOLATION", "Live SYSTEM_VERSIONS.json is not a regular file.")
            live_sv_sha = c.sha256_file(sv_path)
            if live_sv_sha == sv_base_sha:
                sv_need_restore = False
            elif live_sv_sha != sv_result_sha:
                raise c.UNTWError(
                    c.EXIT_CONFLICT,
                    "TARGET_MODIFIED_SINCE_APPLY",
                    f"Refusing to overwrite SYSTEM_VERSIONS.json: live SHA ({live_sv_sha}) matches neither sv_base_sha256 nor sv_result_sha256.",
                )

        sv_restore_bytes: bytes | None = None
        if sv_need_restore:
            sv_bak = c.assert_no_junction_escape(backup_dir / "SYSTEM_VERSIONS.json.bak", backup_dir)
            if not sv_bak.is_file() or c.is_reparse_or_symlink(sv_bak):
                raise c.UNTWError(
                    c.EXIT_IO,
                    "TIER3_BACKUP_MISSING",
                    "Cannot recover SYSTEM_VERSIONS.json: backup missing and live file does not match sv_base_sha256.",
                )
            sv_bak_bytes = c.read_bytes_strict(sv_bak)
            if c.sha256_bytes(sv_bak_bytes) != sv_base_sha:
                raise c.UNTWError(
                    c.EXIT_IO,
                    "TIER3_BACKUP_CORRUPT",
                    "Cannot recover SYSTEM_VERSIONS.json: backup SHA does not match sv_base_sha256.",
                )
            try:
                sv_parsed = vs.strict_json_loads(sv_bak_bytes.decode("utf-8", errors="strict"))
                sv_errs = vs.validate_document("SYSTEM_VERSIONS", sv_parsed, apply_defaults=False)
                if sv_errs:
                    raise ValueError(sv_errs[0])
            except Exception as exc:
                raise c.UNTWError(
                    c.EXIT_IO,
                    "TIER3_BACKUP_CORRUPT",
                    f"Cannot recover SYSTEM_VERSIONS.json: backup is corrupt JSON/schema ({exc}).",
                ) from exc
            sv_restore_bytes = sv_bak_bytes

        # Phase 2: All preflight checks passed; restore atomically & remove swap journal
        restored: list[str] = []
        for rel, dest in planned_unlinks:
            dest.unlink()
            restored.append(f"unlinked:{rel}")
        for rel, dest, bak_bytes in planned_restores:
            c.atomic_write_bytes(dest, bak_bytes, allowed_root=workspace)
            restored.append(rel)
        if sv_restore_bytes is not None:
            c.atomic_write_bytes(sv_path, sv_restore_bytes, allowed_root=workspace)
            restored.append("core/shared/system_patches/SYSTEM_VERSIONS.json")
        journal_path.unlink()
    return {"status": "OK", "recovered_patch_id": pid, "restored_files": restored}


def _dispatch(argv: list[str] | None) -> tuple[int, dict[str, Any], bool]:
    parser = c.UNTWArgumentParser(prog="integrity.py", description="UNTW Integrity & Gates Helper")
    parser.add_argument("--workspace", default=None)
    parser.add_argument("--json", action="store_true")
    sub = parser.add_subparsers(dest="subcmd", required=True)

    p_sha = sub.add_parser("sha256")
    p_sha.add_argument("--file", required=True)
    p_sha.add_argument("--expect", default=None)

    p_bg = sub.add_parser("bridge-guard")
    p_bg.add_argument("--novel", required=True)
    p_bg.add_argument("--edition", default=None)
    p_bg.add_argument("--allow-unresolved-source", action="store_true")
    p_bg.add_argument("--reason", default=None)

    p_eg = sub.add_parser("check-egress-consent")
    p_eg.add_argument("--novel", required=True)
    p_eg.add_argument("--service", required=True)
    p_eg.add_argument("--files", nargs="+", required=True)
    p_eg.add_argument("--stage-chunks-dir", default=None)
    p_eg.add_argument("--clean-stage", action="store_true")
    p_eg.add_argument("--write-binding", default=None)
    p_eg.add_argument("--notebook-id", default=None)

    p_w2 = sub.add_parser("verify-w2-delivery")
    p_w2.add_argument("--novel", required=True)
    p_w2.add_argument("--batch", required=True)
    p_w2.add_argument("--out-dir", required=True)
    p_w2.add_argument("--delivery-receipt", required=True)
    p_w2.add_argument("--w2-decisions", required=True)
    p_w2.add_argument("--out-zip", default=None)

    p_vc = sub.add_parser("validate-w3-chunk")
    p_vc.add_argument("--novel", required=True)
    p_vc.add_argument("--batch", required=True)
    p_vc.add_argument("--chunk", required=True)
    p_vc.add_argument("--attempt-id", type=int, default=None)
    p_vc.add_argument("--lane-generation", type=int, default=None)
    p_vc.add_argument("--check-only", action="store_true")
    p_vc.add_argument("--verbose", action="store_true")

    p_mw = sub.add_parser("merge-w3-direct")
    p_mw.add_argument("--novel", required=True)
    p_mw.add_argument("--batch", required=True)

    p_in = sub.add_parser("intake-raw0")
    p_in.add_argument("--novel", required=True)
    p_in.add_argument("--batch", required=True)
    p_in.add_argument("--raw0", required=True)
    p_in.add_argument("--delivery-id", required=True)

    p_a51 = sub.add_parser("check-a51")
    p_a51.add_argument("--novel", required=True)
    p_a51.add_argument("--batch", required=True)
    p_a51.add_argument("--chapters", default=None, help="Optional scoped chapter selection for read-only A51 check")

    p_ss = sub.add_parser("system-stage")
    p_ss.add_argument("--proposal", required=True)

    p_sa = sub.add_parser("system-apply")
    p_sa.add_argument("--patch-id", required=True)
    p_sa.add_argument("--qa-receipt", required=True)
    p_sa.add_argument("--approve-presets", action="store_true")
    p_sa.add_argument("--ceo-override", action="store_true")
    p_sa.add_argument("--reason", default=None)

    p_sr = sub.add_parser("system-recover")
    p_sr.add_argument("--patch-id", default=None)

    p_uz = sub.add_parser("upgrade-zip")
    p_uz.add_argument("--zip", required=True)
    p_uz.add_argument("--check-only", action="store_true")

    p_chz = sub.add_parser("core-hydration-zip")
    p_chz.add_argument("--action", required=True, choices=["build", "extract", "check-live-manifest"])
    p_chz.add_argument("--zip", default=None)
    p_chz.add_argument("--target-dir", default=None)
    p_chz.add_argument("--live-system-versions", default=None)

    args = parser.parse_args(argv)
    if args.subcmd == "core-hydration-zip" and args.action == "extract":
        return c.EXIT_OK, cmd_core_hydration_zip(args, None), bool(args.json)
    workspace = c.resolve_workspace(args.workspace)
    role = "promoter" if args.subcmd in {"system-apply", "system-recover", "upgrade-zip"} else "helper"

    with c.helper_lease(workspace, op=f"integrity:{args.subcmd}", role=role):
        if args.subcmd == "sha256":
            got = c.sha256_file(c.check_input_path(args.file, workspace, allow_external=True))
            if args.expect and got.lower() != args.expect.lower():
                raise c.UNTWError(c.EXIT_IO, "SHA_MISMATCH", f"Expected {args.expect}, got {got}")
            res = {"status": "OK", "sha256": got}
        elif args.subcmd == "bridge-guard":
            nd = c.get_novel_dir(workspace, args.novel)
            profile = c.load_json_validated(nd / "NOVEL_PROFILE.json", "NOVEL_PROFILE")
            ed = args.edition or profile["primary_edition_id"]
            if profile["source_authority_state"] == "UNRESOLVED":
                if not (getattr(args, "allow_unresolved_source", False) and str(getattr(args, "reason", None) or "").strip()):
                    raise c.UNTWError(
                        c.EXIT_GATE_BLOCKED,
                        "BRIDGE_GUARD_BLOCKED",
                        "UNRESOLVED source authority requires --allow-unresolved-source --reason \"...\".",
                    )
            res = {"status": "OK", "novel_id": args.novel, "edition_id": ed, "source_authority_state": profile["source_authority_state"]}
        elif args.subcmd == "check-egress-consent":
            res = cmd_check_egress_consent(args, workspace)
        elif args.subcmd == "verify-w2-delivery":
            res = cmd_verify_w2_delivery(args, workspace)
        elif args.subcmd == "validate-w3-chunk":
            res = cmd_validate_w3_chunk(args, workspace)
        elif args.subcmd == "merge-w3-direct":
            res = cmd_merge_w3_direct(args, workspace)
        elif args.subcmd == "intake-raw0":
            res = cmd_intake_raw0(args, workspace)
        elif args.subcmd == "check-a51":
            res = cmd_check_a51(args, workspace)
        elif args.subcmd == "system-stage":
            res = cmd_system_stage(args, workspace)
        elif args.subcmd == "system-apply":
            res = cmd_system_apply(args, workspace)
        elif args.subcmd == "system-recover":
            res = cmd_system_recover(args, workspace)
        elif args.subcmd == "upgrade-zip":
            res = cmd_upgrade_zip(args, workspace)
        elif args.subcmd == "core-hydration-zip":
            res = cmd_core_hydration_zip(args, workspace)
        else:
            raise c.UNTWError(c.EXIT_USAGE, "UNKNOWN_SUBCOMMAND", f"Unknown subcommand {args.subcmd}")
    return c.EXIT_OK, res, bool(args.json)


def main(argv: list[str] | None = None) -> int:
    return c.run_cli_main(_dispatch, argv)


if __name__ == "__main__":
    raise SystemExit(main())
