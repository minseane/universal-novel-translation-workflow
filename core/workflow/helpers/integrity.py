#!/usr/bin/env python3
"""UNTW Integrity, Data-Egress Gate (P0-1), 8-Script 2-Stage Verifier, Lane B F5/F6 & Hardened Tier-3 (P0-3)."""

from __future__ import annotations

import hashlib
import io
import json
import os
import re
import stat
import sys
import tempfile
import unicodedata
import zipfile
from pathlib import Path
from typing import Any

_REPO_ROOT = Path(__file__).resolve().parents[3]
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))


_WORKSPACE_REL = "core/WORKSPACE.json"
_WORKSPACE_BACKUP = "WORKSPACE.json.bak"


def _workspace_recovery(root, backup_dir, journal):
    """Validate the fixed local marker before finalize or any rollback writes (stdlib only)."""
    fields = ("workspace_base_sha256", "workspace_result_sha256", "workspace_backup_relpath")
    if not any(key in journal for key in fields):
        return True, None  # Older transactions never wrote the marker.
    base, result, backup = (journal.get(key) for key in fields)
    if backup != _WORKSPACE_BACKUP or not all(isinstance(x, str) and re.fullmatch("[0-9a-f]{64}", x)
                                               for x in (base, result)):
        raise ValueError("Invalid workspace journal fields")
    dest = root / _WORKSPACE_REL
    saved = backup_dir / _WORKSPACE_BACKUP
    for path in (dest, saved):
        if not path.is_relative_to(root) or path.resolve() != path or path.is_symlink() or not path.is_file():
            raise ValueError("Unsafe or missing workspace marker or backup")
    original = saved.read_bytes()
    live = hashlib.sha256(dest.read_bytes()).hexdigest()
    if hashlib.sha256(original).hexdigest() != base or live not in (base, result):
        raise ValueError("Workspace changed or backup damaged. Keep journal and inspect both copies.")
    return live == result, (dest, original)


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
        if journal.get("kind") != "upgrade_zip":
            sys.stderr.write("Wrong journal type, cannot perform upgrade recovery.\n")
            return 5
        pid = str(journal.get("patch_id") or "")
        if req_pid and req_pid != pid:
            sys.stderr.write(f"ERROR [TIER3_PATCH_ID_MISMATCH]: Requested {req_pid!r} != journal {pid!r}.\n")
            return 5
        bdir = sys_dir / "backups" / pid
        changes = list(journal.get("changes", []))

        # Phase 1: Validate 100% of paths, live SHAs, and backup SHAs BEFORE mutating ANY file!
        prepared_ops: list[tuple[str, Path, bytes | None, str | None]] = []
        ws_rp = Path(ws_real)
        try:
            _, marker_restore = _workspace_recovery(ws_rp, bdir, journal)
        except (ValueError, OSError) as exc:
            sys.stderr.write(f"ERROR [WORKSPACE_RECOVERY_CONFLICT]: {exc}\n")
            return 5
        if marker_restore:
            prepared_ops.append((_WORKSPACE_REL, *marker_restore, journal["workspace_base_sha256"]))
        for chg in reversed(changes):
            rel = str(chg.get("target_relpath", "")).replace("\\", "/")
            if (not rel or rel.startswith("/") or ".." in Path(rel).parts
                    or rel.casefold() == _WORKSPACE_REL.casefold()
                    or rel.split("/")[0].casefold() == "user_config"):
                sys.stderr.write(f"ERROR [PATH_CONTAINMENT_VIOLATION]: Unsafe journal path {rel!r}\n")
                return 5
            dest = (ws_rp / rel).resolve()
            try:
                dest.relative_to(ws_rp)
            except ValueError:
                sys.stderr.write(f"ERROR [PATH_CONTAINMENT_VIOLATION]: Journal path escapes workspace {rel!r}\n")
                return 5
            if dest.exists() and not dest.is_file():
                sys.stderr.write(f"ERROR [TARGET_MODIFIED_SINCE_APPLY]: Unexpected directory at {rel}\n")
                return 5
            base_sha = chg.get("base_sha256")
            res_sha = chg.get("result_sha256")
            if chg.get("existed_before") and not chg.get("removed") and not dest.is_file():
                sys.stderr.write(f"ERROR [TARGET_MODIFIED_SINCE_APPLY]: Missing {rel}\n")
                return 5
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
        if sv_existed and not sv_p.is_file():
            sys.stderr.write("ERROR [TARGET_MODIFIED_SINCE_APPLY]: Missing SYSTEM_VERSIONS.json.\n")
            return 5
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

        for rel, dest, _, expected_sha in prepared_ops:
            if (expected_sha is None and dest.exists()) or (expected_sha is not None and (
                    not dest.is_file() or _hl.sha256(dest.read_bytes()).hexdigest() != expected_sha)):
                sys.stderr.write(f"ERROR [POST_ROLLBACK_DRIFT]: {rel}\n")
                return 5
        # Phase 3: Verify post-rollback tracked manifest BEFORE unlinking swap journal
        if sv_p.is_file():
            sv_doc = json.loads(sv_p.read_text(encoding="utf-8"))
            for trel, meta in (sv_doc.get("tracked_files") or {}).items():
                if trel == "core/WORKSPACE.json":
                    continue
                tp = (ws_rp / trel).resolve()
                expected = journal.get("unchanged_before", {}).get(trel, meta.get("sha256"))
                if not tp.is_file() or _hl.sha256(tp.read_bytes()).hexdigest() != expected:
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
    from core.workflow.helpers.terms import normalize_watch, project, scoped_notes, mismatches
    from core.workflow.helpers._common import work_members
    from core.workflow.helpers import _common as c  # noqa: E402
    from core.workflow.helpers import _os_lock  # noqa: E402
    from core.workflow.tests import validate_schemas as vs  # noqa: E402
except Exception:
    if __name__ == "__main__" and "upgrade-recover" in sys.argv[1:]:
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

def _strip_exemptions(text: str, master_terms: list[dict[str, Any]]) -> str:
    cleaned = BRACKET_TAG_RE.sub(" ", unicodedata.normalize("NFC", text))
    exempt_tokens: list[str] = []
    for t in master_terms:
        if t.get("decision_status") == "deprecated":
            continue
        for tok in [t.get("target") or "", *(u.get("target") or "" for u in t.get("uses", []))]:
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
                if fp.is_file() and not c.os_metadata(fp) and "__pycache__" not in fp.parts and fp.suffix != ".pyc":
                    c.assert_no_junction_escape(fp, workspace)
                    rel = fp.relative_to(workspace).as_posix()
                    if rel == "core/WORKSPACE.json" or rel.startswith("core/shared/system_patches/"):
                        continue
                    data = c.read_bytes_strict(fp)
                    tracked[rel] = {"sha256": c.sha256_bytes(data), "bytes": len(data)}
    return tracked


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


def _is_safe_relpath(raw: str) -> bool:
    if not isinstance(raw, str) or not raw.strip():
        return False
    s = raw
    if s!=s.strip() or any(piece in ("",".","..") or piece.rstrip(". ")!=piece for piece in s.split("/")):
        return False
    if "\x00" in s or ":" in s or s.startswith(("/", "\\")):
        return False
    norm = s.replace("\\", "/")
    p = Path(norm)
    if p.is_absolute() or not p.parts or any(part in {"..", ""} for part in p.parts):
        return False
    return True



def _is_upgrade_managed_relpath(raw_rel: str) -> bool:
    if not _is_safe_relpath(raw_rel):
        return False
    norm = raw_rel.replace("\\", "/")
    parts_low = {p.lower() for p in Path(norm).parts}
    if parts_low & _UPGRADE_SKIP_PARTS or norm.lower().endswith(".pyc"):
        return False
    if norm.casefold() == "core/workspace.json" or norm.casefold().startswith("core/shared/system_patches/"):
        return False
    if norm in _UPGRADE_MANAGED_ROOT_FILES:
        return True
    return any(norm.startswith(pfx) for pfx in _UPGRADE_MANAGED_DIR_PREFIXES)


def _workspace_upgrade(root, version):
    """Merge only product version values and retire obsolete lane metadata. Never install a marker from the ZIP."""
    path = c.assert_no_junction_escape(root / _WORKSPACE_REL, root)
    if path != root / _WORKSPACE_REL or path.is_symlink():
        raise c.UNTWError(c.EXIT_CONFLICT, "INVALID_WORKSPACE", "Invalid workspace path")
    original = c.read_bytes_strict(path)
    doc = vs.strict_json_loads(original.decode("utf-8"))
    if not isinstance(doc, dict):
        raise c.UNTWError(c.EXIT_CONFLICT, "INVALID_WORKSPACE", "Invalid workspace object")
    preview = {}
    if "version" not in doc:
        raise c.UNTWError(c.EXIT_CONFLICT, "INVALID_WORKSPACE", "Missing workspace version")
    old, new = doc["version"], version
    doc["version"] = new
    retired_meta = []
    w3_lanes = doc.get("w3_lanes")
    if isinstance(w3_lanes, dict) and "external_adapter" in w3_lanes:
        w3_lanes.pop("external_adapter", None)
        retired_meta.append("w3_lanes.external_adapter")
        if "agent_direct" not in w3_lanes:
            w3_lanes["agent_direct"] = {"worker_role": "w3-chunk-translator", "single_integrator": True}
    if retired_meta:
        preview["retired_metadata"] = retired_meta
    preview.update(previous=old, target=new)
    updated = (json.dumps(doc, ensure_ascii=False, indent=2) + "\n").encode() if (new != old or retired_meta) else original
    return path, original, updated, preview



_PRODUCT = "universal-novel-translation-workflow"
_RELEASE = "https://github.com/minseane/"+_PRODUCT+"/releases/download/"


def _version_tuple(version):
    import re
    if not re.fullmatch(r"[0-9]+\.[0-9]+\.[0-9]+", version):
        raise ValueError("Invalid release version")
    return tuple(map(int,version.split(".")))


def _fetch_release(url, limit, *, reminder=False):
    import http.client, time, urllib.request, urllib.error
    attempts = 1 if reminder else 3
    for attempt in range(attempts):
        try:
            with urllib.request.urlopen(url, timeout=3 if reminder else 25) as response:
                data = response.read(limit+1)
                if len(data)>limit:
                    raise ValueError("Release asset too large")
                if int(response.headers.get("Content-Length",len(data)))!=len(data):
                    raise OSError("Incomplete download")
                return data
        except (OSError,http.client.HTTPException) as exc:
            if attempt+1==attempts:
                raise
            delay=attempt+1
            if isinstance(exc,urllib.error.HTTPError):
                if exc.code not in (408,429,500,502,503,504):
                    raise
                wait=exc.headers.get("Retry-After")
                if wait:
                    if not wait.isdecimal() or int(wait)>15:
                        raise
                    delay=int(wait)
            time.sleep(delay)


def _latest_release(workspace, *, reminder=False):
    import json, tomllib
    project=tomllib.loads((workspace/"pyproject.toml").read_text("utf-8-sig"))["project"]
    if project["name"].replace("_","-")!=_PRODUCT:
        raise ValueError("Wrong workspace product")
    info=json.loads(_fetch_release("https://api.github.com/repos/minseane/"+_PRODUCT+"/releases/latest",2**20,reminder=reminder))
    tag=info["tag_name"]
    if info.get("draft") or info.get("prerelease") or not tag.startswith("v"):
        raise ValueError("Stable releases only")
    latest,current=_version_tuple(tag[1:]),_version_tuple(project["version"])
    if latest<current and not reminder:
        raise ValueError("Refusing downgrade")
    return info,latest>current


def _check_reminder(workspace, *, preview=False):
    import json,datetime
    from core.workflow.helpers import _common as common
    today=datetime.date.today()
    def read():
        path=common.assert_no_junction_escape(workspace/"user_config"/"USER_PREFERENCES.json",workspace)
        if path.is_symlink() or (path.exists() and (not path.is_file() or path.stat().st_nlink!=1)):
            raise ValueError("Unsafe preferences")
        data=common.read_json_file(path) if path.exists() else dict(schema_version=1,language="und",language_proficiency={},session_habit="recommended")
        if not isinstance(data,dict):
            raise ValueError("Invalid preferences")
        last=data.get("last_update_reminder_at")
        days=data.get("update_reminder_interval_days",7)
        due=data.get("update_reminder_enabled",True) is True and type(days) is int and 1<=days<=365 and (
            not last or (today-datetime.date.fromisoformat(last)).days>=days)
        return path,data,due
    try:
        path,prior,due=read()
        if preview or not due:
            return {"due":due}
        info,available=_latest_release(workspace,reminder=True)
        with _os_lock.acquire_stable_lock(c.get_system_lock_path(workspace),op="update_reminder"):
            path,now,due=read()
            if not due or now!=prior:
                return {"due":False}
            now["last_update_reminder_at"]=today.isoformat()
            common.atomic_write_json(path,now)
        return dict(due=True,available=available,tag=info["tag_name"])
    except Exception:
        # An optional reminder must never prevent normal work or advance the date on failure.
        return dict(due=False,checked=False)


def _download_release(workspace,folder):
    import hashlib
    info,_=_latest_release(workspace)
    tag=info["tag_name"]
    def asset(name,limit):
        entry,=[a for a in info["assets"] if a["name"]==name]
        url=_RELEASE+tag+"/"+name
        if entry["browser_download_url"]!=url or not 0<entry["size"]<=limit:
            raise ValueError("Wrong release asset")
        data=_fetch_release(url,entry["size"])
        digest=hashlib.sha256(data).hexdigest()
        if len(data)!=entry["size"] or (entry.get("digest") and entry["digest"]!="sha256:"+digest):
            raise ValueError("Asset digest or length mismatch")
        return data,digest
    filename=f"{_PRODUCT}-{tag[1:]}-source.zip"
    sums,_=asset("SHA256SUMS.txt",65536)
    expected,=[line.split()[0] for line in sums.decode("utf-8-sig").splitlines()
               if len(line.split())==2 and line.split()[1].lstrip("*")==filename]
    data,digest=asset(filename,256*1024*1024)
    if digest!=expected.lower():
        raise ValueError("Release SHA-256 mismatch")
    target=folder/filename
    with target.open("xb") as dest:
        dest.write(data)
    return target,tag,digest


def _is_reparse_or_symlink(path: Path) -> bool:
    try:
        if path.is_symlink():
            return True
        st = os.lstat(path)
        return bool(getattr(st, "st_file_attributes", 0) & 0x400)
    except OSError:
        return True


def _is_ignorable_os_file(path: Path) -> bool:
    if path.name.casefold() not in {".gitkeep", "desktop.ini"}:
        return False
    try:
        if path.is_symlink():
            return False
        st = os.lstat(path)
        return (
            stat.S_ISREG(st.st_mode)
            and st.st_nlink == 1
            and not (getattr(st, "st_file_attributes", 0) & 0x400)
        )
    except OSError:
        return False


_VALID_BATCH_STAGES = frozenset({"W1", "W2", "W3", "W4", "W5", "W6", "CLOSED"})


def _scan_open_batches(nd: Path) -> tuple[list[str], bool]:
    """Scan open batches only for foundation-review candidates (hardened against links/corrupt state)."""
    batches_dir = nd / "batches"
    if not batches_dir.exists() and not batches_dir.is_symlink():
        return [], False
    if _is_reparse_or_symlink(batches_dir) or not batches_dir.is_dir():
        return ["batches:UNKNOWN"], True
    try:
        c.assert_no_junction_escape(batches_dir, nd)
        entries = sorted(batches_dir.iterdir())
    except Exception:
        return ["batches:UNKNOWN"], True
    open_batches: list[str] = []
    unreadable = False
    for bdir in entries:
        if _is_ignorable_os_file(bdir):
            continue
        if _is_reparse_or_symlink(bdir) or not bdir.is_dir():
            open_batches.append(f"{bdir.name}:UNKNOWN")
            unreadable = True
            continue
        bp = bdir / "BATCH_STATE.json"
        try:
            if _is_reparse_or_symlink(bp):
                raise ValueError("unsafe_batch_state_link")
            st = os.lstat(bp)
            if not stat.S_ISREG(st.st_mode) or st.st_nlink != 1:
                raise ValueError("unsafe_batch_state_file")
            c.assert_no_junction_escape(bp, nd)
            state = c.read_json_file(bp)
            if not isinstance(state, dict):
                raise ValueError("non_dict_batch_state")
            if state.get("novel_id") != nd.name:
                raise ValueError("batch_novel_id_mismatch")
            if state.get("batch_id") != bdir.name:
                raise ValueError("batch_id_mismatch")
            stage = state.get("stage")
            if not isinstance(stage, str) or stage not in _VALID_BATCH_STAGES:
                raise ValueError("invalid_batch_stage")
            if stage != "CLOSED":
                open_batches.append(f"{bdir.name}:{stage}")
        except Exception:
            open_batches.append(f"{bdir.name}:UNKNOWN")
            unreadable = True
    return open_batches, unreadable


def _scan_pending_upgrades(
    workspace: Path,
    novel_filter: str | None = None,
    preloaded: dict[str, dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Read-only summary of active novels needing Master v2, foundation review, or retired config cleanup."""
    root = workspace.resolve()
    target_gen = c.PROJECT_FOUNDATION_GEN
    nf_fold = novel_filter.casefold() if isinstance(novel_filter, str) and novel_filter else None
    legacy_master: list[str] = []
    legacy_config: list[dict[str, Any]] = []
    foundation_review: list[dict[str, Any]] = []
    archived_ids: set[str] = set()
    existing_ids: set[str] = set()
    novels_dir = root / "novels"
    if novels_dir.is_dir() and not _is_reparse_or_symlink(novels_dir):
        for nd in sorted(novels_dir.iterdir()):
            if _is_reparse_or_symlink(nd) or not nd.is_dir() or nd.name == "_template":
                continue
            existing_ids.add(nd.name.casefold())
            if nf_fold and nd.name.casefold() != nf_fold:
                continue
            cached = preloaded.get(nd.name) if isinstance(preloaded, dict) else None
            if isinstance(cached, dict) and "profile_ok" in cached and "master_ok" in cached:
                prof_ok = bool(cached["profile_ok"])
                prof = cached.get("profile") if prof_ok and isinstance(cached.get("profile"), dict) else None
                master_ok = bool(cached["master_ok"])
                master = cached.get("master") if master_ok and isinstance(cached.get("master"), dict) else None
            else:
                prof_ok = False
                prof = None
                try:
                    pp = c.assert_no_junction_escape(nd / "NOVEL_PROFILE.json", nd)
                    if pp.is_file() and not _is_reparse_or_symlink(pp):
                        pdoc = c.read_json_file(pp)
                        if isinstance(pdoc, dict):
                            prof_ok = True
                            prof = pdoc
                except Exception:
                    pass
                master_ok = False
                master = None
                try:
                    mp = c.assert_no_junction_escape(nd / "MASTER_GLOSSARY.json", nd)
                    if mp.is_file() and not _is_reparse_or_symlink(mp):
                        mdoc = c.read_json_file(mp)
                        if isinstance(mdoc, dict):
                            master_ok = True
                            master = mdoc
                except Exception:
                    pass
            display_title = (
                prof.get("display_title")
                if (prof_ok and isinstance(prof.get("display_title"), str) and prof.get("display_title").strip())
                else nd.name
            )
            has_fgen = prof_ok and ("foundation_gen" in prof)
            raw_fgen = prof.get("foundation_gen") if has_fgen else None
            valid_fgen = has_fgen and (type(raw_fgen) is int and raw_fgen >= 1)
            invalid_fgen = has_fgen and not valid_fgen
            reported_fgen = raw_fgen if valid_fgen else None

            base_reasons: list[str] = []
            if not prof_ok:
                base_reasons.append("unreadable_profile")
            else:
                if prof.get("novel_id") != nd.name:
                    base_reasons.append("novel_id_mismatch")
                psv = prof.get("schema_version")
                if not (type(psv) is int and psv in (1, 2)):
                    base_reasons.append("unreadable_profile")
            if not master_ok:
                base_reasons.append("unreadable_master")
            elif master.get("novel_id") != nd.name:
                if "novel_id_mismatch" not in base_reasons:
                    base_reasons.append("novel_id_mismatch")
            if base_reasons:
                if invalid_fgen:
                    base_reasons.append("invalid_foundation_gen")
                open_batches, bad_batch = _scan_open_batches(nd)
                if bad_batch:
                    base_reasons.append("unreadable_batch_state")
                foundation_review.append({
                    "novel_id": nd.name,
                    "display_title": display_title,
                    "status": "unverified",
                    "foundation_gen": reported_fgen,
                    "open_batches": open_batches,
                    "reasons": base_reasons,
                })
                continue

            if prof.get("lifecycle_status") in ("completed", "archived"):
                archived_ids.add(nd.name.casefold())
                continue
            pkeys = sorted(k for k in c.RETIRED_CONFIG_KEYS if k in prof)
            if pkeys:
                legacy_config.append({"scope": "novel_profile", "novel_id": nd.name, "keys": pkeys})

            mver = master.get("schema_version")
            if type(mver) is int and mver == 1:
                legacy_master.append(nd.name)
                if has_fgen:
                    reasons = ["v1_with_foundation_gen"]
                    if invalid_fgen:
                        reasons.append("invalid_foundation_gen")
                    open_batches, bad_batch = _scan_open_batches(nd)
                    if bad_batch:
                        reasons.append("unreadable_batch_state")
                    foundation_review.append({
                        "novel_id": nd.name,
                        "display_title": display_title,
                        "status": "unverified",
                        "foundation_gen": reported_fgen,
                        "open_batches": open_batches,
                        "reasons": reasons,
                    })
                continue

            if type(mver) is int and mver == 2:
                problems = cached.get("tier2_problems") if isinstance(cached, dict) else None
                if problems is None:
                    problems = c.tier2_problems(nd, master, prof)
                reasons = list(problems)
                if invalid_fgen:
                    reasons.append("invalid_foundation_gen")
                if not (isinstance(prof.get("primary_genre"), str) and prof.get("primary_genre").strip()):
                    reasons.append("missing_primary_genre")
                if problems or invalid_fgen:
                    fstatus = "unverified"
                elif not has_fgen:
                    fstatus = "untracked"
                elif raw_fgen < target_gen:
                    fstatus = "outdated"
                elif raw_fgen > target_gen:
                    fstatus = "ahead_of_core"
                else:
                    continue
                open_batches, bad_batch = _scan_open_batches(nd)
                if bad_batch:
                    reasons.append("unreadable_batch_state")
                foundation_review.append({
                    "novel_id": nd.name,
                    "display_title": display_title,
                    "status": fstatus,
                    "foundation_gen": reported_fgen,
                    "open_batches": open_batches,
                    "reasons": reasons,
                })
                continue

            reasons = ["unreadable_master"]
            if invalid_fgen:
                reasons.append("invalid_foundation_gen")
            open_batches, bad_batch = _scan_open_batches(nd)
            if bad_batch:
                reasons.append("unreadable_batch_state")
            foundation_review.append({
                "novel_id": nd.name,
                "display_title": display_title,
                "status": "unverified",
                "foundation_gen": reported_fgen,
                "open_batches": open_batches,
                "reasons": reasons,
            })
    try:
        prefs_path = c.assert_no_junction_escape(root / "user_config" / "USER_PREFERENCES.json", root)
        if prefs_path.is_file() and not prefs_path.is_symlink():
            prefs = c.read_json_file(prefs_path)
            if isinstance(prefs, dict):
                if not nf_fold:
                    gkeys = sorted(k for k in c.RETIRED_CONFIG_KEYS if k in prefs)
                    if gkeys:
                        legacy_config.append({"scope": "user_prefs", "keys": gkeys})
                nprefs = prefs.get("novel_prefs")
                if isinstance(nprefs, dict):
                    for nid, entry in sorted(nprefs.items()):
                        if nf_fold and nid.casefold() != nf_fold:
                            continue
                        if nid.casefold() in archived_ids or not isinstance(entry, dict):
                            continue
                        nkeys = sorted(k for k in c.RETIRED_CONFIG_KEYS if k in entry)
                        if nkeys:
                            row: dict[str, Any] = {"scope": "novel_prefs", "novel_id": nid, "keys": nkeys}
                            if nid.casefold() not in existing_ids:
                                row["orphan"] = True
                            legacy_config.append(row)
    except Exception:
        pass
    suggested = None
    if legacy_config:
        first_existing_novel = next(
            (row["novel_id"] for row in legacy_config if row.get("novel_id") and not row.get("orphan")),
            None,
        )
        needs_prefs = any(row["scope"] in ("user_prefs", "novel_prefs") for row in legacy_config)
        if needs_prefs and first_existing_novel:
            suggested = f"batch migrate-novel --novel {first_existing_novel} --clean-config --include-user-prefs --dry-run"
        elif needs_prefs:
            suggested = "batch migrate-novel --clean-config --include-user-prefs --dry-run"
        elif first_existing_novel:
            suggested = f"batch migrate-novel --novel {first_existing_novel} --clean-config --dry-run"
    return {
        "legacy_master_novels": legacy_master,
        "legacy_config": legacy_config,
        "suggested_action": suggested,
        "current_foundation_gen": target_gen,
        "foundation_review_novels": foundation_review,
    }


def _post_check(workspace, expected):
    """Read the installed code after the upgrade lock is released, including on NOOP."""
    import json, subprocess
    root = workspace.resolve()
    launcher = root / "untw.py"
    env = dict(os.environ, UNTW_ROOT=str(root))
    fallback_cache: list[tuple[dict[str, Any], bool]] = []

    def _fallback_pending() -> tuple[dict[str, Any], bool]:
        if not fallback_cache:
            try:
                fallback_cache.append((_scan_pending_upgrades(root), True))
            except Exception:
                fallback_cache.append((
                    {
                        "legacy_master_novels": [],
                        "legacy_config": [],
                        "suggested_action": None,
                        "current_foundation_gen": None,
                        "foundation_review_novels": [],
                    },
                    False,
                ))
        return fallback_cache[0]

    def invoke(*argv):
        return subprocess.run([sys.executable, "-X", "utf8", "-B", str(launcher), *argv],
                              cwd=root, env=env, capture_output=True, encoding="utf8", timeout=90)
    try:
        version = invoke("--version")
        health = invoke("diagnose", "--json")
        info = json.loads(health.stdout)
        if (version.returncode or version.stdout.strip() != "untw "+expected
                or info["untw_version"] != expected or Path(info["workspace_root"]).resolve() != root
                or not info["workspace_valid"] or info["operation"] != "untw.diagnose"):
            raise ValueError("Target workspace or version mismatch")
        pending = [row["pending_wal_intents"] for row in info["novels"]]
        issues = list(info["issues"])
        retained = sum(s.startswith("WAL_STAGE_RETAINED:") for s in issues)
        total = sum(pending) if all(type(n) is int for n in pending) else None
        status = info["status"]
        if health.returncode or status not in ("OK", "WARN"):
            status = "ERROR"
        elif total != 0 or issues:
            status = "WARN"
        pu = info.get("pending_upgrades")
        if isinstance(pu, dict):
            pending_upgrades = pu
        else:
            pending_upgrades, scan_ok = _fallback_pending()
            if not scan_ok:
                if "PENDING_UPGRADES_SCAN_UNAVAILABLE" not in issues:
                    issues.append("PENDING_UPGRADES_SCAN_UNAVAILABLE")
                if status == "OK":
                    status = "WARN"
        return dict(status=status, version=expected, pending_wal_intents=total,
                    retained_wal_count=retained, issues=issues, legacy_novels=info.get("legacy_novels",[]),
                    pending_upgrades=pending_upgrades)
    except (OSError, ValueError, KeyError, TypeError, AttributeError, subprocess.SubprocessError) as exc:
        pending_upgrades, scan_ok = _fallback_pending()
        err_issues = [f"Installed Core check incomplete: {exc}"]
        if not scan_ok:
            err_issues.append("PENDING_UPGRADES_SCAN_UNAVAILABLE")
        return dict(status="ERROR", pending_wal_intents=None, retained_wal_count=None,
                    issues=err_issues, pending_upgrades=pending_upgrades)


def _upgrade_entry(workspace,args):
    import tempfile, argparse, http.client
    if getattr(args,"check_reminder",False):
        return _check_reminder(workspace,preview=args.check_only)
    def run(options):
        result=cmd_upgrade_zip(options,workspace)
        result.update(saved_skill_sha256=options.saved_skill_sha256,
                      prior_saved_skill_sha256=options.prior_saved_skill_sha256,
                      saved_skill_changed=options.saved_skill_sha256!=options.prior_saved_skill_sha256)
        return result
    def finalize(result, expected_version):
        if args.check_only:
            return result
        check = _post_check(workspace, expected_version)
        refresh = result.get("core_hydration_zip_refresh", {})
        result.update(post_check=check, hydration_refreshed=refresh.get("refreshed", False),
                      pending_upgrades=check.get("pending_upgrades", {}))
        if check["status"] != "OK" or refresh.get("warning"):
            result["message"] = f'Core {result["status"]}. Diagnose {check["status"]}. '+refresh.get("warning", "")
        return result
    if not getattr(args,"latest",False):
        result=run(args)
        expected=getattr(args,"target_version",None) or str((result.get("workspace_version") or {}).get("target","")).lstrip("v")
        return finalize(result, expected)
    with tempfile.TemporaryDirectory(prefix="upgrade-") as tmp:
        try:
            path,tag,digest=_download_release(workspace,Path(tmp))
        except (OSError,ValueError,TypeError,KeyError,IndexError,AttributeError,http.client.HTTPException) as exc:
            raise c.UNTWError(c.EXIT_IO,"RELEASE_DOWNLOAD_FAILED",str(exc)) from exc
        result=run(argparse.Namespace(**{**vars(args),"zip":str(path),"release_tag":tag,"release_digest":digest,"allow_retire":True}))
        result.update(tag=tag,asset=path.name)
        finalize(result, tag[1:])
        result.pop("zip_path",None)
        return result


def cmd_upgrade_zip(args: Any, workspace: Path) -> dict[str, Any]:
    """Crash-safe in-place zero-novel-copy Core/Managed upgrade from an official UNTW Release ZIP."""
    workspace = workspace.resolve()
    zip_path = c.check_input_path(args.zip, workspace, allow_external=True)
    if not zip_path.is_file():
        raise c.UNTWError(c.EXIT_IO, "UPGRADE_ZIP_NOT_FOUND", f"Release ZIP not found: {zip_path}")
    check_only = bool(getattr(args, "check_only", False))

    raw_members: dict[str, bytes] = {}
    seen: set[str] = set()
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
                norm_raw = info.filename.replace("\\", "/")
                if (norm_raw.casefold() in seen or ":" in norm_raw or
                        any(not part or part in (".", "..") or part.rstrip(" .") != part for part in norm_raw.split("/"))):
                    raise c.UNTWError(c.EXIT_CONFLICT, "UPGRADE_ZIP_PATH_CONFLICT", f"Duplicate or ambiguous archive path: {info.filename!r}")
                seen.add(norm_raw.casefold())
                raw_members[norm_raw] = zf.read(info)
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

    errors = vs.validate_document("SYSTEM_VERSIONS", inc_sv, apply_defaults=False)
    if errors or "untw.py" not in inc_sv["tracked_files"]:
        raise c.UNTWError(c.EXIT_CONFLICT, "UPGRADE_ZIP_INVALID_MANIFEST", errors[0] if errors else "Product launcher missing from manifest.")
    if "pyproject.toml" not in inc_sv["tracked_files"] or "pyproject.toml" not in members:
        raise c.UNTWError(c.EXIT_CONFLICT, "UPGRADE_WRONG_PRODUCT", "Use the verified release with tracked pyproject.toml.")
    import tomllib
    project = tomllib.loads(members["pyproject.toml"].decode("utf-8-sig")).get("project", {})
    if project.get("name") != "universal-novel-translation-workflow" or not isinstance(project.get("version"), str) or not project["version"].strip():
        raise c.UNTWError(c.EXIT_CONFLICT, "UPGRADE_WRONG_PRODUCT", "Check the release product and version.")
    args.target_version = project["version"].strip()
    inc_tracked: dict[str, dict[str, Any]] = inc_sv["tracked_files"]
    skill_name = "docs/GEMINI_TASK_USER_SKILL.md"
    args.saved_skill_sha256 = inc_tracked.get(skill_name,{}).get("sha256")
    if getattr(args,"release_tag",None):
        if args.release_tag!="v"+project["version"] or hashlib.sha256(zip_path.read_bytes()).hexdigest()!=args.release_digest:
            raise c.UNTWError(c.EXIT_CONFLICT,"RELEASE_MISMATCH","Product version or digest mismatch")
    incoming_managed: dict[str, bytes] = {}
    for rel, meta in sorted(inc_tracked.items()):
        norm_rel = str(rel).replace("\\", "/")
        if not _is_upgrade_managed_relpath(norm_rel):
            raise c.UNTWError(c.EXIT_CONFLICT, "UPGRADE_ZIP_ALLOWLIST_VIOLATION", f"Tracked file escapes Upstream Managed Allowlist: {norm_rel!r}")
        if norm_rel not in members:
            raise c.UNTWError(c.EXIT_CONFLICT, "UPGRADE_ZIP_MISSING_TRACKED_FILE", f"Tracked file missing from ZIP: {norm_rel!r}")
        exp_sha = meta.get("sha256") if isinstance(meta, dict) else None
        actual_bytes = members[norm_rel]
        if norm_rel != rel or not _cache_path_allowed(rel) or meta.get("bytes") != len(actual_bytes):
            raise c.UNTWError(c.EXIT_CONFLICT, "UPGRADE_MANIFEST_ENTRY", f"Unexpected path or size for {rel!r}")
        if not isinstance(exp_sha, str) or c.sha256_bytes(actual_bytes) != exp_sha:
            raise c.UNTWError(c.EXIT_CONFLICT, "UPGRADE_ZIP_SHA_MISMATCH", f"Release ZIP SHA mismatch for {norm_rel!r}.")
        incoming_managed[norm_rel] = actual_bytes

    # Also include all other Upstream Managed Allowlist files from ZIP (docs/*, assets/*, tools/*, 5 ADE bridges, etc.)
    for rel, payload in sorted(members.items()):
        if rel not in incoming_managed and _is_upgrade_managed_relpath(rel) and _cache_path_allowed(rel):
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
        incoming = incoming_managed
        args.prior_saved_skill_sha256 = o_tracked.get(skill_name,{}).get("sha256")
        if not o_tracked or "untw.py" not in o_tracked:
            raise c.UNTWError(c.EXIT_CONFLICT, "UPGRADE_BASE_MISSING", "Use a clean installation beside this workspace. Its installed base is unknown.")
        base_dir = Path(args.base_dir).resolve(strict=True) if getattr(args, "base_dir", None) else None
        if base_dir and (base_dir == workspace.resolve() or not (base_dir / sv_rel).is_file()
                         or c.sha256_file(base_dir / sv_rel) != c.sha256_file(sv_live_path)):
            raise c.UNTWError(c.EXIT_CONFLICT, "UPGRADE_BASE_MISMATCH", "Supply the matching original distribution, separate from this installation.")
        a_files, u_files, uc_files, r_files, conflicts = [], [], [], [], []
        paths = set(incoming) | {k for k in o_tracked if _is_upgrade_managed_relpath(k) and _cache_path_allowed(k)}
        if len(paths) != len({k.casefold() for k in paths}):
            raise c.UNTWError(c.EXIT_CONFLICT, "UPGRADE_PATH_ALIAS", "Incoming and installed names differ only by case.")
        for rel in sorted(paths):
            live = c.assert_no_junction_escape(workspace / rel, workspace)
            actual = c.sha256_file(live) if live.is_file() else None
            wanted = c.sha256_bytes(incoming[rel]) if rel in incoming else None
            prior = o_tracked.get(rel, {}).get("sha256")
            if prior is None and base_dir:
                old = c.assert_no_junction_escape(base_dir / rel, base_dir)
                if old.is_file():
                    prior = c.sha256_file(old)
            if live.exists() and not live.is_file():
                conflicts.append(rel)
            elif actual is not None and actual == wanted:
                uc_files.append(rel)
            elif actual != prior or (rel in o_tracked and not prior):
                conflicts.append(rel)
            elif wanted is None:
                r_files.append(rel)
            elif actual is None:
                a_files.append(rel)
            else:
                u_files.append(rel)
        if conflicts:
            raise c.UNTWError(c.EXIT_CONFLICT, "UPGRADE_LOCAL_CONFLICT",
                "Keep local changes. Compare with --base-dir pointing to the previous clean distribution or install separately.",
                {"conflicts": conflicts, "added": a_files, "updated": u_files, "removed": r_files})
        if r_files and not check_only and not getattr(args, "allow_retire", False):
            raise c.UNTWError(c.EXIT_CONFLICT, "UPGRADE_RETIRE_CONFIRMATION", "Review --check-only before authorizing --allow-retire.",
                {"removed_files": r_files})
        return o_tracked, o_rules_ver, a_files, u_files, uc_files, r_files

    def _summary():
        return {
            "workspace_version": version_preview,
            "status": "OK" if check_only else "NOOP",
            "check_only": check_only,
            "operation": "integrity.upgrade-zip",
            "zip_path": str(zip_path),
            "zip_sha256": c.sha256_file(zip_path),
            "from_rules_version": old_rules_ver,
            "to_rules_version": inc_sv.get("rules_version"),
            "added_count": len(added_files),
            "updated_count": len(updated_files),
            "removed_count": len(removed_files),
            "unchanged_count": len(unchanged_files),
            "added_files": added_files,
            "updated_files": updated_files,
            "removed_files": removed_files,
            "novels_copied": 0,
            "user_data_untouched": True,
        }

    if check_only:
        _ot, old_rules_ver, added_files, updated_files, unchanged_files, removed_files = _classify_untw_upgrade_live()
        *_, version_preview = _workspace_upgrade(workspace, project["version"])
        return _summary()

    lock_path = c.get_system_lock_path(workspace)
    with _os_lock.acquire_stable_lock(lock_path, op="upgrade_zip"):
        journal_path = sys_dir / "pending" / c.TIER3_SWAP_JOURNAL_NAME
        if journal_path.exists():
            raise c.UNTWError(c.EXIT_LOCK_BUSY, "TIER3_RECOVERY_PENDING", "Incomplete Tier-3 swap journal detected; run upgrade-recover first.")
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
        if live_helpers or pending_intents:
            raise c.UNTWError(
                c.EXIT_GATE_BLOCKED,
                "UPGRADE_QUIESCENCE_BLOCKED",
                "Cannot upgrade while helper leases are live, or WAL intents are pending.",
                {"live_helper_leases": live_helpers, "pending_wal_intents": pending_intents},
            )

        old_tracked, old_rules_ver, added_files, updated_files, unchanged_files, removed_files = _classify_untw_upgrade_live()
        marker, original, updated, version_preview = _workspace_upgrade(workspace, project["version"])
        if (not (added_files or updated_files or removed_files) and updated == original
                and sv_live_path.read_bytes() == members[sv_rel]):
            return _summary()
        now = c.utc_now_iso()
        sv_new_sha = c.sha256_bytes(members[sv_rel])
        ts_compact = now.replace("-", "").replace(":", "").replace("T", "_").split(".")[0].rstrip("Z")
        backup_id = f"upgrade_{ts_compact}_{sv_new_sha[:8]}_{os.urandom(4).hex()}"
        backup_dir = c.assert_no_junction_escape(sys_dir / "backups" / backup_id, sys_dir / "backups")
        backup_dir.mkdir(parents=True, exist_ok=False)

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
            # A local file can already match the incoming release. Preserve that exact pre-upgrade state.
            "unchanged_before": {
                rel: c.sha256_bytes(incoming_managed[rel]) for rel in unchanged_files
                if rel in old_tracked and c.sha256_bytes(incoming_managed[rel]) != old_tracked[rel].get("sha256")
            },
            "started_at": now,
            "changes": journal_changes,
        }
        if updated != original:
            c.atomic_write_bytes(backup_dir / _WORKSPACE_BACKUP, original, allowed_root=workspace)
            journal_doc.update(workspace_base_sha256=hashlib.sha256(original).hexdigest(),
                               workspace_result_sha256=hashlib.sha256(updated).hexdigest(),
                               workspace_backup_relpath=_WORKSPACE_BACKUP)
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

        ws_real = workspace.resolve()
        for rel in sorted(removed_files):
            dest = c.assert_no_junction_escape(workspace / rel, workspace)
            if dest.is_file():
                dest.unlink()
                parent = dest.parent
                while parent != ws_real and parent.is_relative_to(ws_real):
                    try:
                        if parent.is_symlink() or any(parent.iterdir()):
                            break
                        parent.rmdir()
                    except OSError:
                        break
                    parent = parent.parent
        if crash_stage == "before_workspace":
            os._exit(99)
        if marker.read_bytes() != original:
            raise c.UNTWError(c.EXIT_CONFLICT, "TARGET_MODIFIED_SINCE_APPLY", _WORKSPACE_REL)
        if updated != original:
            c.atomic_write_bytes(marker, updated, allowed_root=workspace,
                                 expected_before=journal_doc["workspace_base_sha256"])
        if crash_stage == "before_sv":
            os._exit(99)

        c.atomic_write_bytes(sv_live_path, members[sv_rel], allowed_root=workspace)
        for rel, payload in (incoming_managed).items():
            live = c.assert_no_junction_escape(workspace / rel, workspace)
            if not live.is_file() or c.sha256_file(live) != c.sha256_bytes(payload):
                raise c.UNTWError(c.EXIT_CONFLICT, "UPGRADE_READBACK_FAILED", f"Check {rel}. Retain the journal for recovery.")
        if sv_live_path.read_bytes() != members[sv_rel] or any((workspace / rel).exists() for rel in removed_files):
            raise c.UNTWError(c.EXIT_CONFLICT, "UPGRADE_READBACK_FAILED", "Verify the manifest and retired files before recovery.")
        if marker.read_bytes() != updated:
            raise c.UNTWError(c.EXIT_CONFLICT, "UPGRADE_READBACK_FAILED", _WORKSPACE_REL)
        if crash_stage == "before_journal_unlink":
            os._exit(99)

        journal_path.unlink()

    hydration_refresh = maybe_refresh_core_hydration_zip(workspace)
    return {
        "status": "UPGRADED_VERIFIED",
        "workspace_version": version_preview,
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
def _cache_path_allowed(name):
    parts = name.split("/")
    return (name.casefold() not in {_CORE_HYDRATION_META_NAME.casefold(), "core/workspace.json",
                                    "core/shared/system_patches/system_versions.json"}
            and not any(x in {"", ".", ".."} or x.rstrip(" .") != x for x in parts)
            and not any(ch in name for ch in ("\\", ":", "\x00"))
            and parts[0].casefold() not in {"user_config", "_gemini_tasks", "_drive_superseded", ".git", "releases"}
            and (parts[0].casefold() != "novels" or parts[1:2] == ["_template"]))



def collect_core_hydration_files(workspace: Path) -> tuple[dict[str, Any], str, dict[str, bytes], int, int]:
    """Use the installed distribution manifest only. Workspace state is supplied separately."""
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
        if not _is_safe_relpath(rel) or not _cache_path_allowed(rel) or not isinstance(meta, dict):
            raise c.UNTWError(c.EXIT_USAGE, "INVALID_SYSTEM_VERSIONS", f"Invalid tracked_files entry: {rel!r}")
        fp = c.assert_no_junction_escape(ws_real / rel, ws_real)
        if not fp.is_file() or fp.is_symlink():
            raise c.UNTWError(c.EXIT_CONFLICT, "SYSTEM_MANIFEST_DRIFT", f"Tracked file missing on disk: {rel}")
        raw = c.read_bytes_strict(fp)
        if c.sha256_bytes(raw) != meta.get("sha256") or len(raw) != meta.get("bytes"):
            raise c.UNTWError(c.EXIT_CONFLICT, "SYSTEM_MANIFEST_DRIFT", f"Tracked file SHA drift for {rel}")
        collected[rel] = raw
    tracked_count = len(collected)

    collected[sv_rel] = sv_bytes
    extra_count = 1
    return sv_doc, sv_sha, dict(sorted(collected.items())), tracked_count, extra_count


def build_core_hydration_zip(workspace: Path, out_zip: Path | None = None) -> dict[str, Any]:
    """Build deterministic _gemini_tasks/CORE_HYDRATION.zip with full static operational set & CRC readback."""
    ws_real = workspace.resolve()
    sv_doc, sv_sha, files_map, tracked_count, extra_count = collect_core_hydration_files(ws_real)
    target_zip = out_zip if out_zip is not None else (ws_real / "_gemini_tasks" / "CORE_HYDRATION.zip")
    if not target_zip.is_absolute():
        target_zip = ws_real / target_zip
    target_zip = c.assert_no_junction_escape(target_zip, ws_real)
    if target_zip.suffix.lower() != ".zip" or target_zip in {ws_real / name for name in files_map}:
        raise c.UNTWError(c.EXIT_CONFLICT, "CORE_ZIP_UNSAFE_PATH", "Choose a separate .zip output.")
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
        mi.create_system = 0
        mi.compress_type = zipfile.ZIP_DEFLATED
        zf.writestr(mi, meta_bytes)
        for rel, raw in files_map.items():
            zi = zipfile.ZipInfo(rel, date_time=(2026, 1, 1, 0, 0, 0))
            zi.create_system = 0
            zi.compress_type = zipfile.ZIP_DEFLATED
            zf.writestr(zi, raw)
    zip_bytes = buf.getvalue()
    with zipfile.ZipFile(io.BytesIO(zip_bytes)) as check:
        if check.testzip() is not None:
            raise c.UNTWError(c.EXIT_IO, "CORE_ZIP_CRC_FAILED", "Invalid cache. Previous copy preserved.")
    if target_zip == ws_real / "_gemini_tasks" / "CORE_HYDRATION.zip":
        c.atomic_write_bytes(target_zip, zip_bytes, allowed_root=ws_real)
    else:
        try:
            with target_zip.open("xb") as stream:
                stream.write(zip_bytes)
        except FileExistsError as exc:
            raise c.UNTWError(c.EXIT_CONFLICT, "OUTPUT_ALREADY_EXISTS", f"Choose a new cache filename. Preserved {target_zip}.") from exc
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

    import zlib
    members: dict[str, bytes] = {}
    total_uncompressed = 0
    try:
        with zipfile.ZipFile(zip_path, mode="r") as zf:
            seen_names: set[str] = set()
            seen_norm_names: set[str] = set()
            infos = zf.infolist()
            for info in infos:
                name = info.filename
                if info.is_dir() or name != info.orig_filename or info.flag_bits & 1:
                    raise c.UNTWError(c.EXIT_CONFLICT, "CORE_ZIP_UNSAFE_PATH", f"Unsupported member: {name}")
                norm_key = unicodedata.normalize("NFC", name).casefold()
                if name in seen_names or norm_key in seen_norm_names:
                    raise c.UNTWError(c.EXIT_CONFLICT, "CORE_ZIP_DUPLICATE_MEMBER", f"Duplicate or case-colliding ZIP member: {name}")
                seen_names.add(name)
                seen_norm_names.add(norm_key)
                unix_mode = (info.external_attr >> 16) & 0o170000
                if unix_mode not in (0, stat.S_IFREG) or info.external_attr & 0x400:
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
            sv_rel = "core/shared/system_patches/SYSTEM_VERSIONS.json"
            if sv_rel in seen_names and zf.read(sv_rel) != live_sv_bytes:
                raise c.UNTWError(c.EXIT_CONFLICT, "MIXED_GENERATION_CACHE_STALE", "Use a clean copy of the selected distribution.")
            if seen_names != set(live_tracked) | {sv_rel, _CORE_HYDRATION_META_NAME} or any(
                    not _cache_path_allowed(path) for path in live_tracked):
                raise c.UNTWError(c.EXIT_CONFLICT, "CORE_ZIP_INCOMPLETE_OR_DRIFT", "Cache members differ from the selected distribution.")
            for info in infos:
                name = info.filename
                data = zf.read(info)
                if len(data) > _CORE_HYDRATION_MAX_FILE_BYTES:
                    raise c.UNTWError(c.EXIT_CONFLICT, "CORE_ZIP_DECOMPRESSION_LIMIT", f"Actual member size exceeds limit: {name}")
                members[name] = data
    except (zipfile.BadZipFile, EOFError, RuntimeError, ValueError, zlib.error) as exc:
        raise c.UNTWError(c.EXIT_CONFLICT, "CORE_ZIP_CORRUPT", f"Corrupt Core hydration ZIP: {exc}") from exc

    if _CORE_HYDRATION_META_NAME not in members:
        raise c.UNTWError(c.EXIT_CONFLICT, "CORE_ZIP_MISSING_META", "Core hydration ZIP missing _CORE_HYDRATION_META.json")
    try:
        meta_doc = vs.strict_json_loads(members.pop(_CORE_HYDRATION_META_NAME).decode("utf-8", errors="strict"))
        if not isinstance(meta_doc, dict):
            raise ValueError("Invalid metadata object")
    except (ValueError, c.UNTWError) as exc:
        raise c.UNTWError(c.EXIT_CONFLICT, "CORE_ZIP_CORRUPT", "Invalid cache metadata. Get a fresh copy.") from exc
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

    if any(x.is_symlink() or getattr(x, "is_junction", lambda: False)() for x in (target_dir, *target_dir.parents)):
        raise c.UNTWError(c.EXIT_CONFLICT, "CORE_ZIP_UNSAFE_PATH", "Choose a local directory without links.")
    if target_dir.exists() and (not target_dir.is_dir() or any(target_dir.iterdir())):
        raise c.UNTWError(c.EXIT_CONFLICT, "CORE_ZIP_TARGET_NOT_EMPTY", "Extract into a fresh directory. Existing files are untouched.")
    target_dir.mkdir(parents=True, exist_ok=True)
    target_real = target_dir.resolve()
    # Publish the exact verified manifest last. A partial copy is not usable.
    for rel in [*sorted(live_tracked), sv_rel]:
        dest = c.assert_no_junction_escape(target_real / rel, target_real)
        dest.parent.mkdir(parents=True, exist_ok=True)
        with dest.open("xb") as stream:
            stream.write(members[rel])
        if c.read_bytes_strict(dest) != members[rel]:
            raise c.UNTWError(c.EXIT_CONFLICT, "CORE_ZIP_CORRUPT", f"Readback mismatch at {rel}")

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
    # A matching manifest alone cannot vouch for a changed file.
    collect_core_hydration_files(ws_real)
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
            Path(args.zip).absolute(),
            Path(args.target_dir).absolute(),
            live_system_versions_path=Path(args.live_system_versions).absolute(),
        )
    if action == "check-live-manifest":
        assert workspace is not None
        if not getattr(args, "live_system_versions", None):
            raise c.UNTWError(c.EXIT_USAGE, "MISSING_LIVE_SV", "check-live-manifest requires --live-system-versions")
        return check_live_manifest_parity(workspace, live_system_versions_path=Path(args.live_system_versions).absolute())
    raise c.UNTWError(c.EXIT_USAGE, "INVALID_ACTION", f"Unsupported core-hydration-zip action: {action}")

def cmd_upgrade_recover(args: Any, workspace: Path) -> dict[str, Any]:
    workspace = workspace.resolve()
    sys_dir = workspace / "core" / "shared" / "system_patches"
    lock_path = c.get_system_lock_path(workspace)
    journal_path = sys_dir / "pending" / c.TIER3_SWAP_JOURNAL_NAME
    sv_path = sys_dir / "SYSTEM_VERSIONS.json"
    with _os_lock.acquire_stable_lock(lock_path, op="upgrade_recover"):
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
            try:
                marker_done, marker_restore = _workspace_recovery(workspace, sys_dir / "backups" / pid, journal)
            except (ValueError, OSError) as exc:
                raise c.UNTWError(c.EXIT_CONFLICT, "WORKSPACE_RECOVERY_CONFLICT", str(exc)) from exc
            all_match_post = sv_matches_post and marker_done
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
                if dest.exists() and not dest.is_file():
                    raise c.UNTWError(c.EXIT_CONFLICT, "TARGET_MODIFIED_SINCE_APPLY", str(dest))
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
                if sv_live_sha not in {sv_base, sv_res_sha}:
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

            if marker_restore:
                restores.append(marker_restore)
            for dest, bbytes in restores:
                if bbytes is not None:
                    c.atomic_write_bytes(dest, bbytes, allowed_root=workspace)
                elif dest.is_file():
                    dest.unlink()
            for dest, expected in restores:
                if (dest.exists() if expected is None else not dest.is_file() or dest.read_bytes() != expected):
                    raise c.UNTWError(c.EXIT_CONFLICT, "POST_ROLLBACK_DRIFT", str(dest))
            if sv_path.is_file():
                restored_sv = vs.strict_json_loads(c.read_utf8_strict(sv_path))
                for trel, tmeta in (restored_sv.get("tracked_files") or {}).items():
                    if not isinstance(tmeta, dict) or not _is_upgrade_managed_relpath(trel) or not _cache_path_allowed(trel):
                        continue
                    tp = c.assert_no_junction_escape(workspace / trel, workspace)
                    expected = journal.get("unchanged_before", {}).get(trel, tmeta.get("sha256"))
                    if not tp.is_file() or c.sha256_file(tp) != expected:
                        raise c.UNTWError(
                            c.EXIT_CONFLICT,
                            "SYSTEM_MANIFEST_DRIFT",
                            f"Post-rollback tracked file {trel!r} does not match restored SYSTEM_VERSIONS.json.",
                        )
            journal_path.unlink()
            return {"status": "RECOVERED_ROLLED_BACK", "action": "rolled_back", "kind": "upgrade_zip", "patch_id": pid}

        raise c.UNTWError(c.EXIT_CONFLICT,"INVALID_UPGRADE_JOURNAL","Not an upgrade transaction")


import contextlib
from collections import Counter
from core.workflow.helpers._common import (
    UNTWError,EXIT_CONFLICT,EXIT_USAGE,get_novel_dir,get_batch_dir,load_batch_state,load_novel_profile,
    novel_commit_lock,read_json_file,read_bytes_strict,read_utf8_strict,check_input_path,
    sha256_bytes,sha256_file,assert_no_junction_escape,atomic_write_bytes,atomic_write_json,dump_json_bytes,
)


def _expired_scope_hits(terms, cast, edition, texts):
    """Find reappearances before projection removes the term or its CAST edge."""
    from core.workflow.helpers.terms import forms, term_matches_in_text
    hits = []
    for t in terms:
        if t.get("scope") not in ("arc","chapter") or t.get("decision_status")=="deprecated":
            continue
        uses = [u for u in t.get("uses",[]) if not u.get("edition_id") or u["edition_id"]==edition]
        ends = [u["through_chapter"] for u in uses if u.get("through_chapter")]
        if not ends:
            continue
        expired = [n for n in texts if n>min(ends) and not any(
            u.get("from_chapter",1)<=n and (not u.get("through_chapter") or n<=u["through_chapter"]) for u in uses)]
        if not expired:
            continue
        cid = t["canonical_id"]
        chapters = [n for n in expired if any(term_matches_in_text(word,texts[n]) for word in forms(t) if word)]
        edges = [e["id"] for e in cast["relations"] if (not e.get("edition_id") or e["edition_id"]==edition)
                 and any(cid in e[side].get("ids",[]) for side in ("from","to"))
                 and any(e["from_ch"]<=n and (not e.get("through_ch") or n<=e["through_ch"]) for n in expired)]
        if chapters or edges:
            hits.append(dict(canonical_id=cid, chapter_count=len(chapters), chapters=chapters[:5],
                             through_chapter=max(end for end in ends if end<=(chapters or expired)[0]-1),
                             relation_ids=edges))
    return hits


def _english_note(note):
    plain = re.sub(r'https?://\S+|`[^`]*`|"[^"]*"|“[^”]*”', " ", note)
    words = re.findall(r"[A-Za-z]+", plain)
    return plain.isascii() and len(words)>=12 and len(set(words) & {
        "the","of","and","for","with","is","when","should"})>=3


def _w2_warnings(raw, active, edges, texts, edition, vi):
    from unicodedata import normalize
    from core.workflow.helpers.guarded_patch import _CHARACTER_REL_CAT_PREFIXES
    from core.workflow.helpers.terms import term_matches_in_text as present, forms, project
    by_id = {t["canonical_id"]: t for t in raw}
    issues = set()
    groups = {}
    for view in active:
        cid = view["canonical_id"]
        t = by_id[cid]
        remark, usage = (str(t.get(k) or "").strip() for k in ("remark","usage_note"))
        if remark and remark == usage:
            issues.add(("duplicate_note",cid))
        if vi and any(_english_note(note) for note in (remark,usage)):
            issues.add(("english_note",cid))
        target = normalize("NFC",view["target"])
        meaning = tuple(normalize("NFC",s.get("meaning") or "").casefold() for s in t.get("senses") or [])
        key = (t["source"],meaning,target.casefold())
        groups.setdefault(key,[]).append((cid,target))
    for group in groups.values():
        if len({target for _,target in group})<2:
            continue
        for n, text in texts.items():
            matches = project([by_id[cid] for cid,_ in group],edition,[n],texts={n:text})
            hits = [(t["canonical_id"],normalize("NFC",t["target"])) for t in matches
                    if any(present(form,text) for form in forms(t))]
            if len({v for _,v in hits})>1 and len({v.casefold() for _,v in hits})==1:
                issues.update(("target_case",cid) for cid,_ in hits)
    for edge in edges:
        for side in ("from","to"):
            for cid in edge[side].get("ids",[]):
                category = str(by_id.get(cid,{}).get("category") or "")
                prefix = category.strip().lower().removeprefix("entity.").split(".",1)[0]
                if prefix and prefix not in _CHARACTER_REL_CAT_PREFIXES:
                    issues.add(("check_cast_endpoint",cid))
    return issues


def _w2_master(workspace, nd, state, profile, source, args):
    """Validate before projection. Scope terms by actual chapter before source matching."""
    from core.workflow.helpers import _common as cm
    from core.workflow.helpers.terms import validate_master, relations_for, w2_open_note, display_note
    from core.workflow.helpers.terms import active_projected_terms
    path = assert_no_junction_escape(nd/"MASTER_GLOSSARY.json", nd)
    doc = read_json_file(path)
    from core.workflow.helpers.terms import load_cast
    cast = load_cast(nd) if doc.get("schema_version")==2 else None
    errors = validate_master(workspace, nd, doc, cast=cast)
    if errors:
        raise UNTWError(EXIT_CONFLICT, "W2_MASTER_GLOSSARY_INVALID", errors[0], {"errors": errors})
    chapters, edition = state["active_chapters"], state["edition_id"]
    if doc.get("schema_version") != 2:
        raise UNTWError(EXIT_CONFLICT, "W2_MASTER_ONLY", "Migrate the selected novel to Master v2 before Direct")
    if state.get("stage") == "CLOSED" or state.get("w3_chunks"):
        raise UNTWError(EXIT_CONFLICT, "W2_ALREADY_DELIVERED", "Keep the closed batch or assigned Direct input")
    parts = cm.indexed_chapters(source, profile, "source")
    if list(parts) != chapters or not chapters:
        raise UNTWError(EXIT_CONFLICT, "W2_SOURCE_RANGE", "Check actual chapter order against the W1 scope")
    texts = {n: part.raw_bytes.decode("utf-8-sig") for n, part in parts.items()}
    current = project(doc["terms"], edition, chapters, texts=texts)
    terms = active_projected_terms(current, source_text=source.decode("utf-8-sig"), include_branch_c=True)
    pending = [t["canonical_id"] for t in terms if t.get("needs_research") or w2_open_note(display_note(t))]
    cast_path = assert_no_junction_escape(nd/"CAST_RELATIONS.json", nd)
    edges = {}
    for n, text in texts.items():
        for edge in relations_for(nd, doc["terms"], edition, [n], text, texts.get(n-1, "")[-1600:],cast=cast):
            edges[edge["id"]] = edge
    participants = {cid for edge in edges.values() for side in ("from", "to") for cid in edge[side].get("ids", [])}
    names = {t["canonical_id"]: t["target"] for t in project(
        [t for t in doc["terms"] if t["canonical_id"] in participants], edition, chapters)}
    evidence = dict(master_sha256=sha256_file(path), cast_sha256=sha256_file(cast_path),
                    source_clean_sha=sha256_bytes(source), legacy_verify_ids=pending)
    issues = _w2_warnings(doc["terms"], terms, edges.values(), texts, edition, str(profile.get("target_language","")).lower().split("-")[0]=="vi")
    return dict(doc, terms=terms, relations=list(edges.values()), relation_names=names, delivery_issues=issues,
                expired_scope_hits=_expired_scope_hits(doc["terms"],cast,edition,texts)), evidence


def cmd_verify_w2_delivery(workspace, args):
    nd = get_novel_dir(workspace,args.novel)
    bd = get_batch_dir(nd,args.batch)
    with novel_commit_lock(nd):
        return _verify_locked(workspace, args, nd, bd)


def _check_input_scope(nd, bd, state, profile, source):
    if state.get("novel_id") != nd.name or state.get("batch_id") != bd.name:
        raise UNTWError(EXIT_CONFLICT, "BATCH_ID_MISMATCH", str(bd))
    if state.get("edition_id") not in {e["edition_id"] for e in profile["editions"]}:
        raise UNTWError(EXIT_CONFLICT, "EDITION_MISMATCH", bd.name)
    if sha256_bytes(source) != state.get("source_clean_sha"):
        raise UNTWError(EXIT_CONFLICT, "SOURCE_CHANGED", bd.name)


def _verify_locked(workspace, args, nd, bd):
    from core.workflow.helpers import _common as cm
    state = load_batch_state(workspace, bd)
    profile = load_novel_profile(workspace, nd)
    source = read_bytes_strict(bd/"SOURCE_CLEAN.txt")
    _check_input_scope(nd, bd, state, profile, source)
    if (bd/"RAW0.txt").exists():
        raise UNTWError(EXIT_CONFLICT, "RAW0_ALREADY_BOUND", "Keep the received input")
    if cm.pinned_delivery(state) or state.get("w3_merged_sha"):
        raise UNTWError(EXIT_CONFLICT, "DELIVERY_PINNED", "Check existing work before changing inputs")
    master, evidence = _w2_master(workspace, nd, state, profile, source, args)
    canon = assert_no_junction_escape(nd/"CANON_STYLE.md", nd)
    if not read_utf8_strict(canon).strip():
        raise UNTWError(EXIT_CONFLICT, "EMPTY_CANON_STYLE", str(canon))
    now = cm.utc_now_iso()
    names = mismatches(master["terms"])
    issues = master["delivery_issues"]
    issues.update(("legacy_verify",cid) for cid in evidence["legacy_verify_ids"])
    issues.update(("expired_scope",hit["canonical_id"]) for hit in master["expired_scope_hits"])
    issues.update(("check_name_meanings",cid) for cid in names)
    warnings = [dict(code=code,canonical_id=cid) for code,cid in sorted(issues)]
    state.update(stage="W3", w2_verified=dict(evidence, verified_at=now), updated_at=now)
    atomic_write_json(bd/"BATCH_STATE.json", state)
    projected = {t["canonical_id"]: t.get("decision_status", "approved") for t in master["terms"]
                 if t.get("decision_status") != "deprecated"}
    counts = {k: sum(status == v for status in projected.values()) for k, v in (
        ("A", "approved"), ("B", "branch_b_watchlist"), ("C", "branch_c_watchlist"))}
    return dict(status="OK_WITH_WARNINGS" if warnings else "OK", stage="W3", w2_verified=state["w2_verified"], status_counts=counts,
                warning_count=len(warnings), warnings=warnings,
                expired_scope_hits=master["expired_scope_hits"], check_name_meanings=names)


def _check_intake(state, origin, digest):
    from core.workflow.helpers import _common as cm
    if state.get("stage") == "CLOSED" or cm.pinned_delivery(state):
        raise UNTWError(EXIT_CONFLICT, "DELIVERY_PINNED", "Resolve the existing delivery or closed batch")
    if origin == "manual":
        if state.get("w3_chunks") or state.get("w3_merged_sha"):
            raise UNTWError(EXIT_CONFLICT, "DIRECT_IN_PROGRESS", "Preserve existing assignments and merge")
    elif state.get("w3_merged_sha") != digest:
        raise UNTWError(EXIT_CONFLICT, "CHECK_MERGED_TRANSLATION", "Use the verified merge output")


def check_language(text,profile,nd,master_terms=None):
    eff=profile["effective_config"]
    ok,info=verify_target_language_2stage(text,source_lang=profile["source_language"],target_lang=profile["target_language"],
        source_markers=eff.get("source_detection_markers",{}),target_markers=eff.get("target_detection_markers",{}),
        master_terms=master_terms if master_terms is not None else read_json_file(nd/"MASTER_GLOSSARY.json")["terms"])
    if not ok:
        raise UNTWError(EXIT_CONFLICT,"TARGET_LANGUAGE_MISMATCH","Inspect this translation",info)
    return info


def _quote_mix(text):
    from core.workflow.helpers.inline_notes import without_note_markup
    body = without_note_markup(text, body=True)
    straight = body.count('"')
    curved = body.count("“") + body.count("”")
    return [dict(check="mixed double quotes", straight=straight, curved=curved)] if straight and curved else []


def _raw0_input(args, bd, state):
    if getattr(args, "raw0", None) is not None:
        return args.raw0
    digest = state.get("w3_merged_sha")
    if args.origin=="manual" or not digest:
        raise UNTWError(EXIT_USAGE,"RAW0_REQUIRED","Supply --raw0 for manual intake or merge W3 first.")
    return assert_no_junction_escape(bd/"staging"/f"merged_{digest[:16]}.txt",bd)


def cmd_intake_raw0(workspace,args):
    nd=get_novel_dir(workspace,args.novel)
    bd=get_batch_dir(nd,args.batch)
    with novel_commit_lock(nd):
        state_sha = c.sha256_file(bd/"BATCH_STATE.json")
        state=load_batch_state(workspace,bd)
        profile=load_novel_profile(workspace,nd)
        raw=assert_no_junction_escape(bd/"RAW0.txt",nd)
        source=read_bytes_strict(bd/"SOURCE_CLEAN.txt")
        _check_input_scope(nd,bd,state,profile,source)
        raw0_src = _raw0_input(args,bd,state)
        data=read_bytes_strict(check_input_path(raw0_src,workspace,novel_id=nd.name,allow_external=True))
        digest=sha256_bytes(data)
        origin = args.origin or "w3_direct"
        editorial = c.check_editorial(data.decode("utf8", "replace"), manual=origin=="manual")
        if raw.exists():
            if read_bytes_strict(raw)!=data:
                raise UNTWError(EXIT_CONFLICT,"RAW0_IMMUTABLE",str(raw))
            existing_origin = state.get("raw0_origin")
            if existing_origin and existing_origin != origin:
                raise UNTWError(
                    EXIT_CONFLICT,
                    "RAW0_ORIGIN_MISMATCH",
                    f"Existing RAW0 origin is {existing_origin!r}; cannot relabel as {origin!r}",
                )
            return dict(status="NOOP", raw0=str(raw), raw0_sha=digest, raw0_origin=existing_origin, reader_unchanged=True, warnings=editorial)
        _check_intake(state, origin, digest)
        try:
            decoded=data.decode("utf-8")
        except UnicodeDecodeError as exc:
            raise UNTWError(c.EXIT_IO,"UTF8_DECODE_ERROR",str(raw0_src)) from exc
        if "\ufffd" in decoded:
            raise UNTWError(c.EXIT_IO,"REPLACEMENT_CHAR_ERROR",str(raw0_src))
        parts=c.indexed_chapters(data,profile)
        spans = c.indexed_chapters(source,profile,"source")
        if list(parts)!=state["active_chapters"] or list(spans)!=list(parts):
            raise UNTWError(EXIT_CONFLICT,"RAW0_RANGE_MISMATCH",str(list(parts)))
        evidence={}
        title_only_chs = {
            int(r["canonical_chapter"])
            for r in c.load_chapter_map(nd)
            if r["edition_id"].casefold() == state["edition_id"].casefold() and r["status"] == "TITLE_ONLY"
        } if (nd / "CHAPTER_MAP.csv").is_file() else set()
        master_terms=read_json_file(nd/"MASTER_GLOSSARY.json")["terms"]
        for num,part in parts.items():
            if (num in state.get("title_only",[]) or num in title_only_chs) and not part.body_text.strip():
                continue
            if not part.body_text.strip() or "\ufffd" in part.body_text:
                raise UNTWError(EXIT_CONFLICT,"CHECK_BODY",str(num))
            evidence[num]=check_language(part.body_text,profile,nd,master_terms)
        spacing = c.paragraph_spacing(profile, (
            (num, spans[num].raw_bytes.decode(), part.raw_bytes.decode()) for num, part in parts.items()))
        state.update(stage="W4",raw0_origin=origin,updated_at=c.utc_now_iso())
        meta = bd/"BATCH_STATE.json"
        c.commit_files(nd,bd/"history",operation="intake",batch_id=bd.name,
            targets=[(raw,data),(meta,c.dump_json_bytes(state))],expected_before={raw:None,meta:state_sha})
        return dict(**spacing,**(c.merged_hint(bd,digest) if origin=="w3_direct" else {}),raw0_origin=origin,raw0=str(raw),raw0_sha=digest,chapters=list(parts),language=evidence,reader_unchanged=True,warnings=editorial+_quote_mix(decoded)+_intake_quote_warnings(
            ((num, spans[num].raw_bytes.decode(), part.raw_bytes.decode()) for num, part in parts.items())))


def _proposal_notes(chunks, parts, master, edition):
    """Locate proposals without treating a whole chunk as evidence for each entry."""
    from core.workflow.helpers.terms import project
    notes, issues, seen = {}, [], {}
    unknown = {}
    for chunk in chunks:
        for item in chunk.get("newterms",[]):
            name, target = item["source"], item["target"]
            identity = (name,target,item["category"])
            located = False
            for number in chunk["chapters"]:
                lines = parts[number].raw_bytes.decode().splitlines()
                if chunk.get("lines"):
                    i,j = chunk["lines"]
                    lines = lines[i-1:j]
                from core.workflow.helpers.terms import term_text
                example = next((term_text(name, line) for line in lines if name in term_text(name, line)),None)
                if example is None:
                    continue
                located = True
                note = notes.setdefault(identity,dict(item,chapters=[]))
                if number in note["chapters"]:
                    continue
                note["chapters"].append(number)
                matches = [t for t in master if name in [t["source"],*t.get("source_variants",[])]]
                active = project(matches,edition,[number])
                key = (number,tuple(sorted(t["canonical_id"] for t in active)) or name)
                prior = seen.setdefault(key,set())
                options = prior | {t["target"] for t in active}
                if options - {target}:
                    pos = example.index(name)
                    issues.append(dict(check="Compare meanings",chapter=number,source=name,
                                       excerpt=example[max(0,pos-50):pos+len(name)+50],
                                       proposal=target,alternatives=sorted(options)))
                if not matches:
                    unknown.setdefault(name,{}).setdefault(target,number)
                prior.add(target)
            if not located:
                issues.append(dict(check="Occurrence unresolved", source=name, target=target, category=item["category"],
                                   chunk=chunk["chunk_id"], chapters=chunk["chapters"], lines=chunk.get("lines")))
    for name, proposals in unknown.items():
        if len(set(proposals.values())) > 1:
            issues.append(dict(check="Compare meanings across chapters",source=name,
                               alternatives=sorted(proposals),chapters=sorted(set(proposals.values())),
                               examples=proposals))
    return list(notes.values()),issues


def _validate_newterms_tsv_bytes(data,master):
    rows=[]; errors=[]
    try:
        text = data.decode("utf-8")
    except UnicodeDecodeError as exc:
        return [], [f"NEWTERMS_INVALID_UTF8:{exc}"]
    for src,dst,cat in _parse_newterms_tsv(text,"newterms"):
        rows.append(dict(source=src,target=dst,category=cat))
    return rows,errors


def _target_bracket_alerts(src, right):
    left = [s for s in src.splitlines() if s.strip()]
    alerts, pending = set(), []
    for i, line in enumerate(right, 1):
        if "《" in line or "》" in line:
            alerts.add(i)
        marks = re.findall("[【】]", line)
        if not marks:
            continue
        aligned = len(left) == len(right) and marks == re.findall("[【】]", left[i-1])
        if not aligned or "【】" in line:
            alerts.add(i)
        # A quoted stanza may span paragraphs. Require both endpoints in place.
        for mark in marks:
            if mark == "【":
                pending.append((i, aligned))
            elif pending:
                start, matched = pending.pop()
                if not (aligned and matched):
                    alerts.update((start, i))
            else:
                alerts.add(i)
    alerts.update(start for start, _ in pending)
    return sorted(alerts)


def _open_dialogue(marks):
    if marks in ("“", "「", "『", "‘"):
        return True
    if not marks or marks[0] not in "“「『":
        return False
    closing = {"“": "”", "‘": "’", "「": "」", "『": "』"}
    stack = []
    for mark in marks[1:]:
        if mark in closing:
            stack.append(closing[mark])
        elif not stack or stack.pop() != mark:
            return False
    return not stack


def _bad_quote_balance(marks):
    closing = {"“": "”", "‘": "’", "「": "」", "『": "』"}
    stack = []
    straight = False
    for mark in marks:
        if mark == '"':
            straight = not straight
        elif mark in closing:
            stack.append(closing[mark])
        elif mark in closing.values():
            if not stack or stack.pop() != mark:
                return True
    return bool(stack) or straight


def _line_quotes(line):
    import unicodedata as ud
    from core.workflow.helpers.inline_notes import without_note_markup
    text = without_note_markup(line, body=True)
    def apostrophe(i):
        if not (0 < i < len(text) - 1):
            return False
        pair = (text[i - 1], text[i + 1])
        return all((c.isalnum() or c == "_" or ud.category(c).startswith("M")) and not
                   ud.name(c, "").startswith(("CJK ", "HIRAGANA ", "KATAKANA ", "HANGUL ")) for c in pair)
    marks = []
    open_sq = 0
    for i, char in enumerate(text):
        if char == "‘":
            open_sq += 1
        elif char == "’":
            if apostrophe(i):
                continue
            if open_sq:
                open_sq -= 1
            elif (i >= 2 and text[i-1] in "sS" and text[i-2].isascii() and text[i-2].isalpha()
                  and (i+1 == len(text) or not text[i+1].isalnum())):
                continue
        elif char not in '“”「」『』"':
            continue
        marks.append(char)
    return "".join(marks)


def _intake_quote_warnings(pairs):
    alerts = []
    for ch, src, dst in pairs:
        left = [_line_quotes(x) for x in src.splitlines() if x.strip()]
        right = [_line_quotes(x) for x in dst.splitlines() if x.strip()]
        wrong = set()
        if len(left) == len(right):
            w = [i for i, (x, y) in enumerate(zip(left, right), 1) if x != y and sorted(x) == sorted(y)]
            if w:
                wrong = set(w)
                alerts.append(dict(check="quote order", chapter=ch, paragraphs=w))
        uneven = [i for i, q in enumerate(right, 1) if i not in wrong and _bad_quote_balance(q) and
                  (len(right) != len(left) or not (_open_dialogue(q) and (q == left[i - 1] or _open_dialogue(left[i - 1]))))]
        if uneven:
            alerts.append(dict(check="unbalanced quotes", chapter=ch, side="target", paragraphs=uneven))
    return alerts


def validate_chunk(workspace,args,*,record=False):
    from core.workflow.helpers import batch, _common as cm
    nd = get_novel_dir(workspace,args.novel)
    bd = get_batch_dir(nd,args.batch)
    with novel_commit_lock(nd) if record else contextlib.nullcontext():
        state = load_batch_state(workspace,bd)
        profile = load_novel_profile(workspace,nd)
        chunk = next((c for c in state.get("w3_chunks",[]) if c["chunk_id"]==args.chunk_id),None)
        if not chunk or cm.pinned_delivery(state) or (bd/"RAW0.txt").exists():
            raise UNTWError(EXIT_CONFLICT,"NO_ACTIVE_CHUNK",str(args.chunk_id) + next(
                (f" — use --chunk-id {row['chunk_id']}" for row in state.get("w3_chunks",[])
                 if Path(row.get("output_relpath","")).parent.name==args.chunk_id and row.get("output_relpath")),""))
        path = batch._chunk_path(bd,chunk.get("output_relpath"))
        candidate = None if record else getattr(args, "candidate_file", None)
        def staged(name):
            source = cm.assert_no_junction_escape(Path(name).absolute(), bd/"staging")
            if not source.is_file() or check_input_path(name,workspace,novel_id=nd.name) != source:
                raise UNTWError(EXIT_CONFLICT,"INVALID_CANDIDATE",str(name))
            return source

        if candidate is None and getattr(args,"output",None) is not None and path != check_input_path(args.output,workspace,novel_id=nd.name):
            raise UNTWError(EXIT_CONFLICT,"WRONG_ASSIGNMENT",str(path))
        source = read_bytes_strict(bd/"SOURCE_CLEAN.txt")
        if sha256_bytes(source)!=state.get("source_clean_sha"):
            raise UNTWError(EXIT_CONFLICT,"SOURCE_CHANGED",str(bd))
        if not chunk.get("input_sha"):
            raise UNTWError(EXIT_CONFLICT,"LEGACY_CHUNK","Compare the existing translation and reissue just this assignment with w3-next --reissue")
        parts = cm.indexed_chapters(source,profile,"source")
        authority = batch._authority(nd)
        inputs = batch._direct_pack(nd,bd,profile,state,parts,chunk,master=authority)
        if batch._compact_mode(chunk):
            cm.read_parts(path.parent,read_bytes_strict(path.parent/"input.md"),direct=True,verify=True)
        if (sha256_bytes(dump_json_bytes(inputs))!=chunk["input_sha"]
            or sha256_file(path.parent/"input.md")!=chunk["pack_sha"]
            or read_utf8_strict(batch._chunk_path(bd,chunk["prefix"]))!=inputs["style"]):
            raise UNTWError(EXIT_CONFLICT,"CHUNK_INPUT_CHANGED","Reopen affected text and reissue this chunk")
        if candidate == "-":
            data = sys.stdin.buffer.read()
        else:
            data = read_bytes_strict(staged(candidate) if candidate is not None else path)
        text = data.decode("utf-8")
        cm.check_editorial(text)
        src = inputs["source"]
        if not text.strip() or "\ufffd" in text:
            raise UNTWError(EXIT_CONFLICT,"CHECK_TRANSLATION",str(path))
        language=check_language(text,profile,nd,authority["terms"])
        sections = cm.parse_chapters_from_bytes(data,cm.get_target_heading_regex(profile),target_number_regex=cm.get_target_number_regex(profile))
        expected = [] if chunk.get("lines",[1])[0]>1 else chunk["chapters"]
        if [s.chapter_num for s in sections]!=expected or (sections and data[:sections[0].start_byte].strip()):
            raise UNTWError(EXIT_CONFLICT,"WRONG_CHAPTERS",str(expected))
        for section in sections:
            if chunk.get("lines") and not b"".join(src.encode().splitlines(True)[1:]).strip():
                continue
            if section.chapter_num in state.get("title_only",[]) and not section.body_text.strip():
                continue
            if not section.body_text.strip():
                raise UNTWError(EXIT_CONFLICT,"MISSING_BODY",str(section.chapter_num))
            if not chunk.get("lines"):
                check_language(section.body_text, profile, nd, authority["terms"])
        warnings = _quote_mix(text)
        pairs = ([(chunk["chapters"][0], src, text)] if chunk.get("lines") else
                 ((s.chapter_num, parts[s.chapter_num].raw_bytes.decode(), s.raw_bytes.decode())
                  for s in sections))
        from core.workflow.helpers.inline_notes import without_note_markup
        pairs = list(pairs)
        if profile["effective_config"].get("punctuation_policy", {}).get("soft_em_dash_warning", True):
            records = cm.read_negative_keep(workspace, nd)
            for number, original, target in pairs:
                lines = target.splitlines()
                section = next((s for s in sections if s.chapter_num == number), None)
                if section and not chunk.get("lines"):
                    for line, protected in cm.protected_spans(records, section):
                        idx = line - section.start_line
                        lines[idx] = lines[idx].replace(protected, " " * len(protected))
                offset = 1 if section else 0
                signal = cm.dash_review("\n".join(original.splitlines()[offset:]),
                                        without_note_markup("\n".join(lines[offset:])), profile.get("target_language", ""))
                if signal:
                    warnings.append(dict(check="em_dash_overuse", chapter=number, **signal))
        spacing = cm.paragraph_spacing(profile, pairs)
        if spacing:
            warnings.append(dict(check="paragraph spacing", **spacing))
        left,right=([_line_quotes(x) for x in t.splitlines() if x.strip()] for t in (src,text))
        wrong_set = set()
        if len(left)==len(right):
            offsets=[i for i,(x,y) in enumerate(zip(left,right),1) if len(x)!=len(y)]
            if offsets:
                warnings.append(dict(check="dialogue by paragraph",paragraphs=offsets))
            wrong=[i for i,(x,y) in enumerate(zip(left,right),1) if x!=y and sorted(x)==sorted(y)]
            if wrong:
                wrong_set = set(wrong)
                warnings.append(dict(check="quote order",paragraphs=wrong))
        for side,lines,other in (("source",left,right),("target",right,left)):
            uneven=[i for i,q in enumerate(lines,1) if (side != "target" or i not in wrong_set) and _bad_quote_balance(q) and
                    (len(lines)!=len(other) or not (_open_dialogue(q) and (q==other[i-1] or _open_dialogue(other[i-1]))))]
            if uneven:
                warnings.append(dict(check="unbalanced quotes",side=side,paragraphs=uneven))
        target_lines = [x for x in text.splitlines() if x.strip()]
        dots=[i for i,x in enumerate(target_lines,1) if re.search(r"\.{4,}",without_note_markup(x,body=True))]
        if dots:
            warnings.append(dict(check="repeated dots",paragraphs=dots))
        if str(profile.get("target_language","")).lower().startswith(("vi","en")):
            marks = _target_bracket_alerts(src, [without_note_markup(line, body=True) for line in target_lines])
            if marks:
                warnings.append(dict(check="check target bracket convention",paragraphs=marks))
        if re.search(r"(?:\r?\n){3}",text):
            warnings.append(dict(check="extra blank lines"))
        for label, lhs, rhs in (("dialogue", "".join(left), "".join(right)),
                                ("paragraphs", left, right)):
            if len(lhs) != len(rhs):
                alert = dict(check=label, source=len(lhs), target=len(rhs))
                if label == "dialogue":
                    alert.update(source_marks=dict(Counter(lhs)), target_marks=dict(Counter(rhs)))
                warnings.append(alert)

        # Reuse the language check's exempted script profile. Shared scripts are legitimate.
        src_script, dst_script = language.get("source_script"), language.get("target_script")
        scripts = {"japanese": {"kana","han"}, "cjk_han": {"han"}, "hangul": {"hangul","han"}}
        unexpected = scripts.get(src_script,set()) - scripts.get(dst_script,set())
        stats = language.get("script_profile",{})
        suspect = sorted(key for key in unexpected if stats.get(key))
        if suspect:
            clean = _strip_exemptions(without_note_markup(text, body=True), authority["terms"])
            marks = {"han": HAN_RE, "kana": KANA_RE, "hangul": HANGUL_RE}
            hits = [(n, m.group()) for n,line in enumerate(clean.splitlines(),1)
                    for k in suspect for m in marks[k].finditer(line) if m.group().isalpha()]
            if hits:
                warnings.insert(0,dict(check="source script",count=len(hits),line_samples=hits[:5]))
        if language.get("verdict")!="PASS":
            warnings.append(language)
        source_counts=Counter(line.strip() for line in src.splitlines() if len(line.strip())>=24)
        target_counts=Counter(line.strip() for line in text.splitlines() if len(line.strip())>=24)
        if max(target_counts.values(),default=0)>max(1,*source_counts.values(),0):
            warnings.append(dict(check="repeated paragraphs"))
        if len(src) and not 0.5<len(text)/len(src)<6:
            warnings.append(dict(check="length",source=len(src),target=len(text)))
        terms = []
        tsv = None
        if args.newterms:
            tsv = staged(args.newterms) if candidate is not None else check_input_path(args.newterms,workspace,novel_id=nd.name)
        elif candidate is None:
            sibling = path.with_name("newterms.tsv")
            if os.path.lexists(sibling):  # Includes dangling symlinks and Windows junctions.
                tsv = staged(sibling)
        if tsv is not None:
            terms,errors = _validate_newterms_tsv_bytes(read_bytes_strict(tsv), authority)
            if errors:
                raise UNTWError(EXIT_CONFLICT,"NEWTERMS_ERROR",str(errors))
            _, alerts = _proposal_notes([dict(chunk,newterms=terms)],parts,
                                        authority["terms"],state.get("edition_id"))
            warnings.extend(alerts)
        if record:
            fields = dict(status="validated", output_sha256=sha256_bytes(data),newterms=terms,warnings=warnings)
            if chunk | fields != chunk:
                chunk.update(fields)
                state.pop("w3_merged_sha",None)
                state["updated_at"] = cm.utc_now_iso()
                atomic_write_json(bd/"BATCH_STATE.json",state)
        return dict(recorded=record,chapters=chunk["chapters"],warnings=warnings,newterms=terms)


def _merge_checks(issues, seam):
    """Project only stdout. Keep the full handoff for W4."""
    quiet = {"dialogue", "dialogue by paragraph", "paragraph spacing", "paragraphs"}
    counts = {}
    highlights, joins = [], []
    for row in issues:
        keep = []
        for signal in row["signals"]:
            key = signal.get("check","unknown")
            if key == "unbalanced quotes":
                key += ":" + str(signal.get("side") or "unknown")
            counts[key] = counts.get(key,0) + 1
            if key == "paragraph spacing" and (signal.get("form_review") or signal.get("scene_breaks")):
                keep.append({k: signal[k] for k in ("check", "form_review", "scene_breaks") if k in signal})
            elif key not in quiet and key != "unbalanced quotes:source":
                keep.append(signal)
        if keep:
            group = joins if all(s.get("check")==seam for s in keep) else highlights
            group.append(dict(row,signals=keep))
    visible = highlights + joins
    return visible, dict(total=sum(counts.values()), shown=sum(len(r["signals"]) for r in visible), by_check=counts)


def cmd_merge_w3_direct(workspace,args):
    seam = "Check join with the preceding translation"
    from core.workflow.helpers import batch, _common as cm
    nd = get_novel_dir(workspace,args.novel)
    bd = get_batch_dir(nd,args.batch)
    with novel_commit_lock(nd):
        state = load_batch_state(workspace,bd)
        profile = load_novel_profile(workspace,nd)
        raw = read_bytes_strict(bd/"SOURCE_CLEAN.txt")
        if (bd/"RAW0.txt").exists() or cm.pinned_delivery(state) or sha256_bytes(raw)!=state.get("source_clean_sha"):
            raise UNTWError(EXIT_CONFLICT,"CHECK_MERGE_INPUT",str(bd))
        parts = cm.indexed_chapters(raw,profile,"source")
        active = state["active_chapters"]
        chunks = sorted(state.get("w3_chunks",[]),key=lambda c:(c["chapters"][0],c.get("lines",[1])[0]))
        covered, notes, outputs, issues = [],[],[],[]
        start = 1
        for c in chunks:
            if c["status"]!="validated":
                raise UNTWError(EXIT_CONFLICT,"CHUNK_PENDING",c["chunk_id"])
            first = c["chapters"][0]
            if c.get("lines"):
                i,j = c["lines"]
                if i!=start or (start>1 and first!=covered[-1]):
                    raise UNTWError(EXIT_CONFLICT,"MISSING_OR_OVERLAPPING_LINES",c["chunk_id"])
                if i==1:
                    covered.append(first)
                start = 1 if j==len(parts[first].raw_bytes.splitlines()) else j+1
            elif start>1:
                raise UNTWError(EXIT_CONFLICT,"MISSING_LINES",str(covered[-1]))
            else:
                covered.extend(c["chapters"])
            outputs.append(batch._read_output(bd,c))

            if c.get("check_seam"):
                issues.append(dict(chapters=c["chapters"][:1], **({"lines":c["lines"]} if c.get("lines") else {}), signals=[{"check":seam}]))
            if c.get("warnings"):
                issues.append(dict(chapters=c["chapters"],signals=c["warnings"]))
        notes, alerts = _proposal_notes(chunks,parts,read_json_file(nd/"MASTER_GLOSSARY.json")["terms"],state.get("edition_id"))
        for alert in alerts:
            if not any(alert in issue["signals"] for issue in issues):
                issues.append(dict(chapters=[alert["chapter"]] if "chapter" in alert else alert.get("chapters",[]),signals=[alert]))
        if covered!=active or start!=1:
            raise UNTWError(EXIT_CONFLICT,"CHUNK_COVERAGE",f"Found {covered}, need {active} in order")
        gap = 1 if profile.get("blank_line_policy") in ("zero_blank_lines","compact") else 2
        pieces = [s.replace("\r\n","\n").replace("\r","\n") for s in outputs]
        merged = pieces[0]
        for piece in pieces[1:]:
            spacing = len(merged)-len(merged.rstrip("\n"))+len(piece)-len(piece.lstrip("\n"))
            if spacing>gap and profile.get("blank_line_policy")!="preserve":
                merged = merged.rstrip("\n")+"\n"*gap+piece.lstrip("\n")
            else:
                merged += "\n"*max(0,gap-spacing)+piece
        if profile.get("trailing_eol",True) and not merged.endswith("\n"):
            merged += "\n"
        elif not profile.get("trailing_eol",True):
            merged = merged.rstrip("\n")
        mix = _quote_mix(merged)
        if mix and not any(s.get("check") == "mixed double quotes" for issue in issues for s in issue["signals"] if isinstance(s, dict)):
            issues.append(dict(chapters=active, signals=mix))
        data = merged.encode()
        if list(cm.indexed_chapters(data,profile))!=active:
            raise UNTWError(EXIT_CONFLICT,"MERGE_ORDER",str(active))
        sha = sha256_bytes(data)
        file = assert_no_junction_escape(bd/"staging"/f"merged_{sha[:16]}.txt",bd)
        if not file.exists():
            atomic_write_bytes(file,data,expected_before=None)
        if read_bytes_strict(file)!=data:
            raise UNTWError(EXIT_CONFLICT,"MERGE_OUTPUT_CHANGED",str(file))
        notes_path = assert_no_junction_escape(bd/"staging"/"w3_newterms_merged.json",bd)
        if notes or issues or notes_path.exists():
            atomic_write_json(notes_path,dict(terms=notes,check=issues))
        if state.get("w3_merged_sha") != sha:
            state.update(w3_merged_sha=sha, updated_at=cm.utc_now_iso())
            atomic_write_json(bd/"BATCH_STATE.json",state)
        check, summary = _merge_checks(issues, seam)
        result = dict(output=str(file))
        if notes_path.is_file():
            result["notes_path"] = str(notes_path)
        return dict(result, check_summary=summary, check=check, chapters=active, newterms=notes)


def _dispatch(argv: list[str] | None) -> tuple[int, dict[str, Any], bool]:
    parser = c.UNTWArgumentParser(prog="integrity.py", description="UNTW Integrity & Gates Helper")
    parser.add_argument("--workspace", default=None)
    parser.add_argument("--json", action="store_true")
    sub = parser.add_subparsers(dest="subcmd", required=True)

    p_sha = sub.add_parser("sha256")
    p_sha.add_argument("--file", required=True)
    p_sha.add_argument("--expect", default=None)

    p_w2d = sub.add_parser("verify-w2-delivery", help="Verify local Direct inputs against W1 source, edition, Master, CAST and CANON")
    p_w2d.add_argument("--novel", required=True, help="Novel ID")
    p_w2d.add_argument("--batch", required=True, help="Batch ID")

    p_raw0 = sub.add_parser("intake-raw0", help="Bind verified Direct output or an explicitly supplied translation")
    p_raw0.add_argument("--novel", required=True)
    p_raw0.add_argument("--batch", required=True)
    p_raw0.add_argument("--raw0")
    p_raw0.add_argument("--origin", default="w3_direct", choices=["w3_direct", "manual"])

    for name in ("validate-w3-chunk","merge-w3-direct"):
        sp = sub.add_parser(name)
        sp.add_argument("--novel",required=True)
        sp.add_argument("--batch",required=True)
        if name=="validate-w3-chunk":
            sp.add_argument("--chunk-id",required=True)
            source = sp.add_mutually_exclusive_group()
            source.add_argument("--output",help="Assigned translation path")
            source.add_argument("--candidate-file",help="Read-only draft in this batch staging directory, or - for UTF-8 stdin")
            sp.add_argument("--newterms")

    p_sr = sub.add_parser("upgrade-recover")
    p_sr.add_argument("--patch-id", default=None)

    p_uz = sub.add_parser("upgrade-zip")
    origin = p_uz.add_mutually_exclusive_group(required=True)
    origin.add_argument("--zip",help="Verified local release ZIP")
    origin.add_argument("--latest",action="store_true",help="Use the latest official stable release")
    origin.add_argument("--check-reminder",action="store_true",help="Check only when the reminder is due")
    p_uz.add_argument("--base-dir", help="Matching clean previous distribution for files outside the old manifest")
    p_uz.add_argument("--allow-retire", action="store_true", help="Allow removal of unchanged obsolete managed files after preview")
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
    if args.subcmd=="upgrade-zip" and args.check_reminder:
        return c.EXIT_OK,_check_reminder(workspace,preview=args.check_only),bool(args.json)
    role = "promoter" if args.subcmd in {"upgrade-recover", "upgrade-zip"} else "helper"

    with c.helper_lease(workspace, op=f"integrity:{args.subcmd}", role=role):
        if args.subcmd == "sha256":
            got = c.sha256_file(c.check_input_path(args.file, workspace, allow_external=True))
            if args.expect and got.lower() != args.expect.lower():
                raise c.UNTWError(c.EXIT_IO, "SHA_MISMATCH", f"Expected {args.expect}, got {got}")
            res = {"status": "OK", "sha256": got}

        elif args.subcmd=="upgrade-recover":
            res=cmd_upgrade_recover(args,workspace)
        elif args.subcmd=="upgrade-zip":
            res=_upgrade_entry(workspace,args)
        elif args.subcmd=="core-hydration-zip":
            res=cmd_core_hydration_zip(args,workspace)
        elif args.subcmd=="validate-w3-chunk":
            res=validate_chunk(workspace,args)
        else:
            res=globals()["cmd_"+args.subcmd.replace("-","_")](workspace,args)
    return c.EXIT_OK,res,bool(args.json)


def main(argv: list[str] | None = None) -> int:
    return c.run_cli_main(_dispatch, argv)


if __name__ == "__main__":
    raise SystemExit(main())
