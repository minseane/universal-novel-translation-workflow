#!/usr/bin/env python3
"""UNTW Integrity, Data-Egress Gate (P0-1), 2-Stage Verifier, Lane B Merge, Gate A51 & Tier-3 Quiescence (P0-3)."""

from __future__ import annotations

import importlib
import json
import math
import os
import re
import shutil
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path
from typing import Any

_REPO_ROOT = Path(__file__).resolve().parents[3]
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))

from core.workflow.helpers import _common as c  # noqa: E402
from core.workflow.helpers import _os_lock  # noqa: E402
from core.workflow.tests import validate_schemas as vs  # noqa: E402

HAN_RE = re.compile(r"[\u4e00-\u9fff]")
KANA_RE = re.compile(r"[\u3040-\u30ff]")
HANGUL_RE = re.compile(r"[\uac00-\ud7af]")
LATIN_RE = re.compile(r"[A-Za-z]")
BRACKET_TAG_RE = re.compile(r"\[[^\]\n]{1,120}\]")


# ---------------------------------------------------------------------------
# P0-1: Data-Egress Gate (Offline Code-Enforced Consent Check)
# ---------------------------------------------------------------------------

def verify_egress_consent_for_files(
    novel_dir: Path,
    novel_id: str,
    service: str,
    target_files: list[Path],
) -> tuple[dict[str, Any], str, list[tuple[str, bytes, str]]]:
    consent_path = c.assert_no_junction_escape(novel_dir / "staging" / "egress_consent.json", novel_dir / "staging")
    if not consent_path.is_file():
        raise c.UNTWError(
            c.EXIT_GATE_BLOCKED,
            "EGRESS_CONSENT_REQUIRED",
            f"Missing explicit Data-Egress consent receipt at {consent_path}. Cloud upload/staging blocked.",
        )
    # Single atomic read of consent receipt so parsing and SHA-256 operate on identical bytes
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
        # Single atomic read of each source file: verify SHA and reuse exact bytes for staging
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
    targets = [Path(f).resolve() for f in args.files]
    res, consent_sha, snapshots = verify_egress_consent_for_files(nd, args.novel, args.service, targets)
    if args.stage_chunks_dir:
        chunks_dir = c.assert_no_junction_escape(Path(args.stage_chunks_dir).resolve(), nd / "staging")
        chunks_dir.mkdir(parents=True, exist_ok=True)
        basenames = [Path(rel).name for rel, _raw, _sha in snapshots]
        has_dup_basename = len({b.lower() for b in basenames}) != len(basenames)
        staged_targets: list[str] = []
        for idx, (rel, raw_bytes, _sha) in enumerate(snapshots):
            # Preserve relative path when multiple inputs share the same basename (prevents silent overwrite)
            rel_dest = Path(rel) if has_dup_basename else Path(Path(rel).name)
            dest = c.assert_no_junction_escape(chunks_dir / rel_dest, nd / "staging")
            c.atomic_write_bytes(dest, raw_bytes, allowed_root=nd)
            staged_rel = rel_dest.as_posix()
            res["verified_files"][idx]["staged_relpath"] = staged_rel
            staged_targets.append(staged_rel)
        res["staged_chunks_dir"] = str(chunks_dir)
        res["staged_files"] = staged_targets
    if args.write_binding:
        bind_path = c.assert_no_junction_escape(Path(args.write_binding).resolve(), nd / "staging")
        binding_doc = {
            "schema_version": 1,
            "novel_id": args.novel,
            "service": args.service,
            "notebook_id": args.notebook_id or "",
            "consent_sha256": consent_sha,
            "verified_files": res["verified_files"],
            "bound_at": c.utc_now_iso(),
        }
        c.atomic_write_json(bind_path, binding_doc, allowed_root=nd)
        res["binding_path"] = str(bind_path)
    return res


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


def cmd_verify_w2_delivery(args: Any, workspace: Path) -> dict[str, Any]:
    nd = c.get_novel_dir(workspace, args.novel)
    bd = c.get_batch_dir(nd, args.batch)
    out_dir = c.assert_no_junction_escape(Path(args.out_dir).resolve(), bd / "deliveries")
    rcpt_path = Path(args.delivery_receipt).resolve()
    dec_path = Path(args.w2_decisions).resolve()

    with c.novel_commit_lock(nd, op="verify_w2_delivery"):
        profile = c.load_json_validated(nd / "NOVEL_PROFILE.json", "NOVEL_PROFILE")
        bstate = c.load_json_validated(bd / "BATCH_STATE.json", "BATCH_STATE")
        mg = c.load_json_validated(nd / "MASTER_GLOSSARY.json", "MASTER_GLOSSARY")
        live_master_sha = c.sha256_file(nd / "MASTER_GLOSSARY.json")

        rcpt = vs.strict_json_loads(c.read_utf8_strict(rcpt_path))
        decisions = vs.strict_json_loads(c.read_utf8_strict(dec_path))
        if rcpt.get("lineage_proven") is not True or rcpt.get("master_sha256") != live_master_sha:
            raise c.UNTWError(c.EXIT_GATE_BLOCKED, "LINEAGE_UNPROVEN", "delivery_receipt must prove lineage against live master_sha256.")

        adapter = load_adapter(bstate["w3_adapter"])
        errs = adapter.verify_delivery(
            delivery_dir=out_dir,
            master_glossary=mg,
            novel_profile=profile,
            w2_decisions=decisions,
        )
        if errs:
            raise c.UNTWError(c.EXIT_GATE_BLOCKED, "W2_DELIVERY_INVALID", errs[0], {"errors": errs})

        # Verify ONLY declared adapter files, reject symlinks/junctions, and pin SOURCE_CLEAN.txt to batch source_clean_sha
        declared_names = adapter.expected_delivery_files(out_dir)
        declared_paths: list[Path] = []
        file_shas: dict[str, str] = {}
        for fname in declared_names:
            fp = c.assert_no_junction_escape(out_dir / fname, out_dir)
            if c.is_reparse_or_symlink(fp) or not fp.is_file():
                raise c.UNTWError(c.EXIT_CONFLICT, "PATH_CONTAINMENT_VIOLATION", f"Invalid delivery file: {fname!r}")
            declared_paths.append(fp)
            file_shas[fname] = c.sha256_file(fp)

        expected_src_sha = bstate.get("source_clean_sha")
        if expected_src_sha and "SOURCE_CLEAN.txt" in file_shas and file_shas["SOURCE_CLEAN.txt"] != expected_src_sha:
            raise c.UNTWError(
                c.EXIT_GATE_BLOCKED,
                "SOURCE_CLEAN_SHA_MISMATCH",
                f"Delivery SOURCE_CLEAN.txt SHA ({file_shas['SOURCE_CLEAN.txt']}) does not match locked batch source_clean_sha ({expected_src_sha}).",
            )

        zip_sha: str | None = None
        if args.out_zip:
            zpath = c.assert_no_junction_escape(Path(args.out_zip).resolve(), bd / "deliveries")
            if zpath.resolve() in {p.resolve() for p in declared_paths}:
                raise c.UNTWError(c.EXIT_CONFLICT, "ZIP_ALIAS_COLLISION", "--out-zip cannot alias a delivery file.")
            tmp_zip = zpath.parent / f".{zpath.name}.{os.getpid()}.tmp"
            with zipfile.ZipFile(tmp_zip, "w", compression=zipfile.ZIP_DEFLATED) as zf:
                for p in declared_paths:
                    zf.write(p, arcname=p.name)
            with zipfile.ZipFile(tmp_zip, "r") as zf:
                if zf.testzip() is not None:
                    raise c.UNTWError(c.EXIT_IO, "ZIP_CRC_FAIL", "W2 delivery ZIP CRC failed.")
            c.atomic_replace(tmp_zip, zpath)
            zip_sha = c.sha256_file(zpath)

        rcpt["verified_pass"] = True
        rcpt["file_shas"] = file_shas
        rcpt["zip_sha256"] = zip_sha
        rcpt["novel_id"] = args.novel
        rcpt["edition_id"] = bstate["edition_id"]
        rcpt["batch_id"] = args.batch
        rcpt["verified_at"] = c.utc_now_iso()

        bstate["master_sha256"] = live_master_sha
        bstate["lineage_proven"] = True
        bstate["delivery_id"] = rcpt.get("delivery_id", out_dir.name)
        bstate["w4_watchlist"] = list(decisions.get("w4_watchlist", []))
        if "BATCH_GLOSSARY.json" in file_shas:
            bstate["batch_glossary_sha"] = file_shas["BATCH_GLOSSARY.json"]
        for style_key in ("STYLE.yaml", "W3_DIRECT_BRIEF.md", "TRANSLATOR_BRIEF.md", "style_brief.md"):
            if style_key in file_shas:
                bstate["style_projection_sha"] = file_shas[style_key]
                break
        bstate["stage"] = "W3_DIRECT" if bstate["w3_lane"] == "agent_direct" else "W3_EXTERNAL"
        bstate["current_gate"] = "W2_DELIVERED"
        bstate["lifecycle_flags"]["batch_effective"] = True
        bstate["updated_at"] = c.utc_now_iso()

        c.run_wal_transaction(
            nd,
            bd / "history",
            [
                (rcpt_path, (json.dumps(rcpt, ensure_ascii=False, indent=2) + "\n").encode("utf-8")),
                (bd / "BATCH_STATE.json", (json.dumps(bstate, ensure_ascii=False, indent=2) + "\n").encode("utf-8")),
            ],
            op_name="verify_w2_delivery",
        )
    return {"status": "OK", "delivery_id": bstate["delivery_id"], "file_shas": file_shas, "zip_sha256": zip_sha}


# ---------------------------------------------------------------------------
# 2-Stage Zero-Dependency Language Verifier (Q4: Glossary + [...] Exemption + Kanji-in-JA)
# ---------------------------------------------------------------------------

def _strip_exemptions(text: str, master_terms: list[dict[str, Any]]) -> str:
    cleaned = BRACKET_TAG_RE.sub(" ", text)
    exempt_tokens: list[str] = []
    for t in master_terms:
        if t.get("decision_status") == "deprecated":
            continue
        for tok in [t.get("source", ""), t.get("target", "")] + list(t.get("source_variants", [])):
            s = str(tok)
            if not s:
                continue
            # Allow 2+ char tokens AND 1-char non-ASCII/CJK/Kana/Hangul glossary tokens (e.g. preserved Han surnames)
            if len(s) >= 2 or (len(s) == 1 and ord(s) > 127):
                exempt_tokens.append(s)
    for tok in sorted(set(exempt_tokens), key=len, reverse=True):
        cleaned = cleaned.replace(tok, " ")
    return cleaned


def _script_profile(text: str) -> dict[str, float]:
    chars = [ch for ch in text if not ch.isspace() and ch.isalnum()]
    total = len(chars)
    if total == 0:
        return {"han": 0.0, "kana": 0.0, "hangul": 0.0, "latin": 0.0, "total": 0}
    han = len(HAN_RE.findall(text))
    kana = len(KANA_RE.findall(text))
    hangul = len(HANGUL_RE.findall(text))
    latin = len(LATIN_RE.findall(text))
    return {
        "han": han / total,
        "kana": kana / total,
        "hangul": hangul / total,
        "latin": latin / total,
        "total": total,
    }


def _stopword_hits(text: str, markers: dict[str, Any]) -> int:
    sws = [str(w).lower() for w in markers.get("stopwords", []) if w]
    if not sws:
        return 0
    script = str(markers.get("script", "latin")).lower()
    if script == "latin":
        words = re.findall(r"[^\W\d_]+", text.lower(), re.UNICODE)
        return sum(1 for w in words if w in set(sws))
    return sum(text.count(w) for w in sws)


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
    src_script = str(source_markers.get("script", "latin")).lower()
    dst_script = str(target_markers.get("script", "latin")).lower()

    diag: dict[str, Any] = {"script_profile": sp, "source_lang": source_lang, "target_lang": target_lang}
    if sp["total"] == 0:
        return False, {**diag, "reason": "empty_after_stripping"}

    # Stage 1: Script Signature (with explicit Kanji-in-JA and Hangul-in-KO handling!)
    if target_lang == "ja" or dst_script == "japanese":
        # Kanji is valid in Japanese when Hiragana/Katakana is present
        if sp["kana"] >= 0.08:
            return True, {**diag, "stage": 1, "verdict": "japanese_kana_confirmed"}
        return False, {**diag, "stage": 1, "reason": "missing_kana_for_japanese_target"}

    if target_lang == "ko" or dst_script == "hangul":
        if sp["hangul"] >= 0.15:
            return True, {**diag, "stage": 1, "verdict": "korean_hangul_confirmed"}
        return False, {**diag, "stage": 1, "reason": "missing_hangul_for_korean_target"}

    if dst_script == "latin" and src_script in {"cjk_han", "japanese", "hangul"}:
        if src_script == "cjk_han" and sp["han"] > 0.25 and sp["latin"] < 0.45:
            return False, {**diag, "stage": 1, "reason": "source_cjk_dominant"}
        if src_script == "hangul" and sp["hangul"] > 0.25 and sp["latin"] < 0.45:
            return False, {**diag, "stage": 1, "reason": "source_hangul_dominant"}
        if src_script == "japanese" and (sp["kana"] + sp["han"]) > 0.25 and sp["latin"] < 0.45:
            return False, {**diag, "stage": 1, "reason": "source_japanese_dominant"}

    if dst_script == "cjk_han" and src_script != "cjk_han":
        if sp["han"] < 0.20:
            return False, {**diag, "stage": 1, "reason": "missing_han_for_cjk_target"}

    # Stage 2: Same-script / Diacritic + Stopword Scorer (e.g., en <-> vi, en <-> es)
    if src_script == dst_script:
        src_hits = _stopword_hits(stripped, source_markers)
        dst_hits = _stopword_hits(stripped, target_markers)
        diacritics = str(target_markers.get("diacritic_chars", ""))
        diacritic_hits = sum(1 for ch in stripped if ch in diacritics) if diacritics else 0
        total_hits = src_hits + dst_hits + diacritic_hits
        diag.update({"src_stopword_hits": src_hits, "dst_stopword_hits": dst_hits, "dst_diacritic_hits": diacritic_hits})
        if total_hits >= 3:
            src_share = src_hits / total_hits
            dst_share = (dst_hits + diacritic_hits) / total_hits
            diag.update({"src_share": round(src_share, 4), "dst_share": round(dst_share, 4)})
            if src_share > 0.70 and dst_share < 0.10:
                return False, {**diag, "stage": 2, "reason": "same_script_source_language_detected"}
    return True, {**diag, "stage": 2, "verdict": "PASS"}


# ---------------------------------------------------------------------------
# Lane B W3_DIRECT: validate-w3-chunk & merge-w3-direct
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


def _chunk_sort_key(chunk_obj: dict[str, Any]) -> tuple[int, str]:
    cid = str(chunk_obj.get("chunk_id", ""))
    m = re.search(r"(\d+)$", cid)
    return (int(m.group(1)) if m else 0, cid)


def cmd_validate_w3_chunk(args: Any, workspace: Path) -> dict[str, Any]:
    nd = c.get_novel_dir(workspace, args.novel)
    bd = c.get_batch_dir(nd, args.batch)
    with c.novel_commit_lock(nd, op="validate_w3_chunk"):
        profile = c.load_json_validated(nd / "NOVEL_PROFILE.json", "NOVEL_PROFILE")
        bstate = c.load_json_validated(bd / "BATCH_STATE.json", "BATCH_STATE")
        mg = c.load_json_validated(nd / "MASTER_GLOSSARY.json", "MASTER_GLOSSARY")
        chunk_obj = next((x for x in bstate.get("w3_chunks", []) if x["chunk_id"] == args.chunk), None)
        if not chunk_obj:
            raise c.UNTWError(c.EXIT_USAGE, "CHUNK_NOT_FOUND", f"Unknown chunk: {args.chunk!r}")

        active_attempt = int(chunk_obj["attempt_id"])
        if chunk_obj.get("status") not in {"claimed", "validated"} or active_attempt < 1:
            raise c.UNTWError(
                c.EXIT_GATE_BLOCKED,
                "CHUNK_NOT_CLAIMED",
                f"Chunk {args.chunk!r} must be claimed via w3-next before validation (status={chunk_obj.get('status')!r}, attempt={active_attempt}).",
            )
        submitted_attempt = int(args.attempt_id) if args.attempt_id is not None else active_attempt
        if submitted_attempt != active_attempt:
            raise c.UNTWError(
                c.EXIT_CONFLICT,
                "STALE_ATTEMPT_REJECTED",
                f"Chunk {args.chunk!r} active attempt is {active_attempt}; late/stale attempt {submitted_attempt} rejected.",
            )

        w3_dir = bd / "staging" / "w3_chunks"
        out_file = c.assert_no_junction_escape(w3_dir / f"{args.chunk}_{active_attempt}.txt", bd / "staging")
        if not out_file.is_file():
            raise c.UNTWError(c.EXIT_IO, "CHUNK_OUTPUT_MISSING", f"Missing worker output: {out_file}")

        out_bytes = c.read_bytes_strict(out_file)
        out_text = out_bytes.decode("utf-8", errors="strict")
        if not out_text.strip():
            raise c.UNTWError(c.EXIT_GATE_BLOCKED, "CHUNK_EMPTY", "Translated chunk output is empty.")

        # Verify language + chapter count + non-empty paragraph parity
        eff = profile["effective_config"]
        ok_lang, lang_diag = verify_target_language_2stage(
            out_text,
            source_lang=profile["source_language"],
            target_lang=profile["target_language"],
            source_markers=eff["source_detection_markers"],
            target_markers=eff["target_detection_markers"],
            master_terms=mg.get("terms", []),
        )
        if not ok_lang:
            raise c.UNTWError(c.EXIT_GATE_BLOCKED, "CHUNK_LANG_MISMATCH", f"Chunk failed 2-stage language check: {lang_diag}", lang_diag)

        dst_spans = c.parse_chapters_from_bytes(out_bytes, c.get_target_heading_regex(profile))
        got_chs = [s.chapter_num for s in dst_spans]
        want_chs = list(chunk_obj["chapters"])
        if got_chs != want_chs:
            raise c.UNTWError(
                c.EXIT_GATE_BLOCKED,
                "CHUNK_CHAPTER_MISMATCH",
                f"Chunk {args.chunk!r} expected chapters {want_chs}, got {got_chs}.",
            )
        for sp in dst_spans:
            if sp.body_nonempty_lines == 0:
                raise c.UNTWError(c.EXIT_GATE_BLOCKED, "CHUNK_EMPTY_CHAPTER", f"Chapter {sp.chapter_num} has empty body.")

        # Optional newterms TSV check (strict 3-column schema + SHA lock)
        nt_file = c.assert_no_junction_escape(w3_dir / f"newterms_{args.chunk}_{active_attempt}.tsv", bd / "staging")
        nt_sha: str | None = None
        if nt_file.is_file():
            nt_raw = c.read_bytes_strict(nt_file)
            _parse_newterms_tsv(nt_raw.decode("utf-8", errors="strict"), nt_file.name)
            nt_sha = c.sha256_bytes(nt_raw)

        chunk_obj["status"] = "validated"
        chunk_obj["output_sha256"] = c.sha256_bytes(out_bytes)
        chunk_obj["newterms_sha256"] = nt_sha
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
    return {"status": "OK", "chunk_id": args.chunk, "attempt_id": active_attempt, "output_sha256": chunk_obj["output_sha256"]}


def cmd_merge_w3_direct(args: Any, workspace: Path) -> dict[str, Any]:
    nd = c.get_novel_dir(workspace, args.novel)
    bd = c.get_batch_dir(nd, args.batch)
    with c.novel_commit_lock(nd, op="merge_w3_direct"):
        bstate = c.load_json_validated(bd / "BATCH_STATE.json", "BATCH_STATE")
        chunks = sorted(bstate.get("w3_chunks", []), key=_chunk_sort_key)
        if not chunks:
            raise c.UNTWError(c.EXIT_GATE_BLOCKED, "W3_NOT_PLANNED", "No w3_chunks planned.")

        w3_dir = bd / "staging" / "w3_chunks"
        seen_chapters: list[int] = []
        merged_parts: list[str] = []
        newterm_map: dict[str, set[str]] = {}

        for ch in chunks:
            if ch["status"] != "validated" or not ch["output_sha256"]:
                raise c.UNTWError(c.EXIT_GATE_BLOCKED, "CHUNK_NOT_VALIDATED", f"Chunk {ch['chunk_id']!r} is not validated (status={ch['status']!r}).")
            for num in ch["chapters"]:
                if num in seen_chapters:
                    raise c.UNTWError(c.EXIT_CONFLICT, "DUPLICATE_CHUNK_CHAPTER", f"Duplicate chapter {num} across chunks.")
                seen_chapters.append(num)
            ofile = c.assert_no_junction_escape(w3_dir / f"{ch['chunk_id']}_{ch['attempt_id']}.txt", bd / "staging")
            raw = c.read_bytes_strict(ofile)
            if c.sha256_bytes(raw) != ch["output_sha256"]:
                raise c.UNTWError(c.EXIT_CONFLICT, "CHUNK_SHA_DRIFT", f"Chunk {ch['chunk_id']!r} modified after validation.")
            merged_parts.append(raw.decode("utf-8", errors="strict").strip())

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
                for src_t, dst_t, _cat_t in _parse_newterms_tsv(nt_raw.decode("utf-8", errors="strict"), nt_file.name):
                    newterm_map.setdefault(src_t, set()).add(dst_t)

        if sorted(seen_chapters) != sorted(bstate["active_chapters"]):
            raise c.UNTWError(
                c.EXIT_GATE_BLOCKED,
                "MISSING_CHUNK_CHAPTERS",
                f"Merged chapters {sorted(seen_chapters)} != active_chapters {sorted(bstate['active_chapters'])}.",
            )

        conflicts = {k: sorted(v) for k, v in newterm_map.items() if len(v) > 1}
        if conflicts:
            raise c.UNTWError(
                c.EXIT_CONFLICT,
                "NEWTERMS_CONFLICT",
                f"Conflicting new-term translations across W3 chunks: {conflicts}",
                {"conflicts": conflicts},
            )

        merged_bytes = ("\n\n".join(merged_parts) + "\n").encode("utf-8")
        out_raw = c.assert_no_junction_escape(bd / "staging" / "W3_DIRECT_MERGED_RAW0.txt", bd / "staging")
        sha = c.atomic_write_bytes(out_raw, merged_bytes, allowed_root=nd)
    return {
        "status": "OK",
        "merged_raw0_path": str(out_raw),
        "sha256": sha,
        "chapters_merged": len(seen_chapters),
        "new_terms_collected": len(newterm_map),
        "next_step": "Run integrity.py intake-raw0 -> radar.py scan -> independent W4 review.",
    }


# ---------------------------------------------------------------------------
# Gate W4 Intake: intake-raw0
# ---------------------------------------------------------------------------

def cmd_intake_raw0(args: Any, workspace: Path) -> dict[str, Any]:
    nd = c.get_novel_dir(workspace, args.novel)
    bd = c.get_batch_dir(nd, args.batch)
    raw0_src = Path(args.raw0).resolve()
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

        # Verify delivery receipt for external lane (or delivery_id matching)
        if bstate["w3_lane"] == "external_adapter":
            if not bstate.get("delivery_id") or bstate["delivery_id"] != args.delivery_id:
                raise c.UNTWError(c.EXIT_GATE_BLOCKED, "DELIVERY_UNVERIFIED", f"Delivery {args.delivery_id!r} not verified for batch {args.batch!r}.")

        # Idempotency check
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

        spans = c.parse_chapters_from_bytes(raw_bytes, c.get_target_heading_regex(profile))
        got_chs = [s.chapter_num for s in spans]
        if sorted(got_chs) != sorted(bstate["active_chapters"]):
            raise c.UNTWError(
                c.EXIT_GATE_BLOCKED,
                "RAW0_CHAPTER_PARITY",
                f"RAW0 chapters {sorted(got_chs)} != active_chapters {sorted(bstate['active_chapters'])}.",
            )

        bstate["raw0_sha"] = raw_sha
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
    return {"status": "OK", "raw0_sha": raw_sha, "language_check": lang_diag}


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


def cmd_check_a51(args: Any, workspace: Path) -> dict[str, Any]:
    nd = c.get_novel_dir(workspace, args.novel)
    bd = c.get_batch_dir(nd, args.batch)
    with c.novel_commit_lock(nd, op="check_a51"):
        bstate = c.load_json_validated(bd / "BATCH_STATE.json", "BATCH_STATE")
        live_ver = c.get_live_authority_version(nd)

        if bstate["contamination_flag"] == "CONTAMINATED":
            raise c.UNTWError(c.EXIT_GATE_BLOCKED, "BLIND_CONTEXT_CONTAMINATED", "Batch is permanently marked CONTAMINATED.")

        if bstate["last_diffed_authority_version"] != live_ver:
            raise c.UNTWError(c.EXIT_GATE_BLOCKED, "AUTHORITY_DIFF_STALE", "Run batch.py diff-master before check-a51.")

        # Parse QA_LEDGER.jsonl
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

        # Sticky contamination detection in ledger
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

        # Check open warnings & Blocking Independent PASS (fail closed if Reader_CURRENT.txt is missing!)
        reader_path = bd / "Reader_CURRENT.txt"
        if not reader_path.is_file():
            raise c.UNTWError(c.EXIT_GATE_BLOCKED, "READER_MISSING", f"Missing Reader_CURRENT.txt in batch {args.batch!r}.")
        live_reader_sha = c.sha256_file(reader_path)

        releasable = list(bstate["releasable_chapters"])
        radar_done_chs = {
            e["chapter_id"]
            for e in ledger_entries
            if e["state"] == "radar_done"
            and e["chapter_id"] is not None
            and (e.get("input_sha256") == live_reader_sha or e.get("reader_readback_sha") == live_reader_sha)
        }
        sem_done_chs = {
            e["chapter_id"]
            for e in ledger_entries
            if e["state"] == "semantic_reviewed"
            and e["chapter_id"] is not None
            and e.get("review_mode") not in {"BLIND_READER", "RADAR", "BLIND_CONTEXT_CONTAMINATED"}
            and e.get("verdict") == "PASS"
            and (e.get("input_sha256") == live_reader_sha or e.get("reader_readback_sha") == live_reader_sha)
        }
        has_summary = any(e["state"] == "summary" and e["action_status"] == "SUMMARY" for e in ledger_entries)
        if not has_summary:
            raise c.UNTWError(c.EXIT_GATE_BLOCKED, "MISSING_W1_W4_SUMMARY", "QA_LEDGER.jsonl missing W1-W4 summary record.")

        indep_pass_findings = {
            e["finding_id"]
            for e in ledger_entries
            if e["review_mode"] == "INDEPENDENT"
            and e["verdict"] == "PASS"
            and e["finding_id"]
            and e["reader_readback_sha"] == live_reader_sha
        }
        for e in ledger_entries:
            ch = e["chapter_id"]
            if ch is None or ch not in releasable:
                continue
            if e["action_status"] == "OPEN":
                raise c.UNTWError(c.EXIT_GATE_BLOCKED, "OPEN_WARNING_REMAINS", f"Open finding {e['finding_id']} on chapter {ch}.")
            if e["blocking_level"] in {"A", "B"} and e["action_status"] != "KEEP":
                if e["finding_id"] not in indep_pass_findings:
                    raise c.UNTWError(
                        c.EXIT_GATE_BLOCKED,
                        "INDEPENDENT_PASS_REQUIRED",
                        f"Blocking finding {e['finding_id']!r} on chapter {ch} lacks current INDEPENDENT PASS.",
                    )
            if e["fix_loop_count"] >= 2 and e["verdict"] != "PASS":
                raise c.UNTWError(c.EXIT_GATE_BLOCKED, "FIX_LOOP_CAP_REACHED", f"Unresolved fix_loop_count>=2 on chapter {ch}.")

        # Check chapter states & SPOT_CHECKED vs SEMANTIC_VERIFIED contract (Q7)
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

        if any_spot_ch or bstate["spot_checked"]:
            if not spot_mode:
                raise c.UNTWError(c.EXIT_GATE_BLOCKED, "SPOT_CHECKED_DISALLOWED", "spot_checked requires light_mode + flagged_only.")
            audited = set(bstate.get("audited_chapters", []))
            min_sample = max(1, math.ceil(len(releasable) * 0.10)) if releasable else 0
            if len(audited.intersection(releasable)) < min_sample:
                raise c.UNTWError(
                    c.EXIT_GATE_BLOCKED,
                    "SPOT_CHECK_SAMPLE_TOO_SMALL",
                    f"SPOT_CHECKED requires >= 10% audited chapters ({min_sample}), got {len(audited.intersection(releasable))}.",
                )
            # Every chapter containing a w4_watchlist term MUST be in audited_chapters (fail-closed if SOURCE_CLEAN missing!)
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
                    for s in c.parse_chapters_from_bytes(c.read_bytes_strict(src_clean_p), profile["chapter_heading_regex"])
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
                                f"Chapter {ch} hits W4_WATCHLIST term {w['term_source']!r} and MUST be audited.",
                            )
            bstate["spot_checked"] = True
            bstate["lifecycle_flags"]["semantic_verified"] = False
            verification_level = "SPOT_CHECKED"
        else:
            bstate["spot_checked"] = False
            bstate["lifecycle_flags"]["semantic_verified"] = True
            verification_level = "SEMANTIC_VERIFIED"

        # 0 PENDING W4 feedback queue check across BOTH batch & novel queues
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
    return {
        "status": "OK",
        "gate": "A51_PASS",
        "verification_level": verification_level,
        "semantic_verified": bstate["lifecycle_flags"]["semantic_verified"],
        "audited_chapters": bstate["audited_chapters"],
    }


# ---------------------------------------------------------------------------
# P0-3: Tier-3 Quiescence, Protected Evaluators & System Patching
# ---------------------------------------------------------------------------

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


def _compute_core_manifest(workspace: Path) -> dict[str, dict[str, Any]]:
    tracked: dict[str, dict[str, Any]] = {}
    for root_rel in c.CORE_TRACKED_ROOTS:
        p = workspace / root_rel
        if p.is_file():
            data = p.read_bytes()
            tracked[root_rel] = {"sha256": c.sha256_bytes(data), "bytes": len(data)}
        elif p.is_dir():
            for fp in sorted(p.rglob("*")):
                if fp.is_file() and "__pycache__" not in fp.parts and fp.suffix != ".pyc":
                    rel = fp.relative_to(workspace).as_posix()
                    if rel.startswith("core/shared/system_patches/"):
                        continue
                    data = fp.read_bytes()
                    tracked[rel] = {"sha256": c.sha256_bytes(data), "bytes": len(data)}
    return tracked


def cmd_system_stage(args: Any, workspace: Path) -> dict[str, Any]:
    prop_path = Path(args.proposal).resolve()
    prop = vs.strict_json_loads(c.read_utf8_strict(prop_path))
    patch_id = c.validate_safe_id(str(prop.get("patch_id", "")), "patch_id")
    changes = prop.get("changes", [])
    if not isinstance(changes, list) or not changes:
        raise c.UNTWError(c.EXIT_USAGE, "EMPTY_CHANGES", "Tier-3 proposal must include non-empty changes[].")

    # Enforce P0-3 quiescence check on active batches across ALL novels
    active_batches = c.any_novel_has_active_batch(workspace)
    if active_batches:
        raise c.UNTWError(
            c.EXIT_GATE_BLOCKED,
            "TIER3_NOT_QUIESCENT",
            f"Tier-3 staging blocked while batches are active: {active_batches}",
            {"active_batches": active_batches},
        )

    sys_dir = workspace / "core" / "shared" / "system_patches"
    sv_path = sys_dir / "SYSTEM_VERSIONS.json"
    sv = c.load_json_validated(sv_path, "SYSTEM_VERSIONS", apply_defaults=False)

    requires_human_review = False
    human_reasons: list[str] = []
    normalized_changes: list[dict[str, Any]] = []
    tracked_lower_to_canon = {k.lower(): k for k in sv.get("tracked_files", {})}
    for chg in changes:
        rel = _normalize_tier3_relpath(str(chg.get("target_relpath", "")))
        canon = tracked_lower_to_canon.get(rel.lower())
        if canon is not None and canon != rel:
            raise c.UNTWError(
                c.EXIT_CONFLICT,
                "TIER3_CASE_MISMATCH",
                f"Target path case mismatch: {rel!r} != canonical {canon!r}.",
            )
        dest = c.assert_no_junction_escape(workspace / rel, workspace)
        if not dest.is_file():
            raise c.UNTWError(c.EXIT_IO, "TARGET_MISSING", f"Tier-3 target missing: {rel}")
        live_sha = c.sha256_file(dest)
        if live_sha != chg.get("base_sha256"):
            raise c.UNTWError(c.EXIT_CONFLICT, "BASE_SHA_MISMATCH", f"Target {rel} base_sha256 mismatch.")
        if rel in sv.get("tracked_files", {}) and sv["tracked_files"][rel]["sha256"] != live_sha:
            raise c.UNTWError(c.EXIT_CONFLICT, "SYSTEM_MANIFEST_DRIFT", f"SYSTEM_VERSIONS.json out of sync for {rel}.")
        if _is_protected_or_code(rel):
            requires_human_review = True
            human_reasons.append(rel)
        normalized_changes.append({**chg, "target_relpath": rel})

    status = "QUEUED_FOR_HUMAN_REVIEW" if requires_human_review else "STAGED_MUTABLE_DOC"
    pending_dir = sys_dir / "pending"
    pending_dir.mkdir(parents=True, exist_ok=True)
    record = {
        "schema_version": 1,
        "patch_id": patch_id,
        "status": status,
        "requires_human_review": requires_human_review,
        "protected_targets": human_reasons,
        "changes": normalized_changes,
        "staged_at": c.utc_now_iso(),
    }
    out_p = c.assert_no_junction_escape(pending_dir / f"{patch_id}.json", pending_dir)
    c.atomic_write_json(out_p, record, allowed_root=workspace)
    return {"status": status, "patch_id": patch_id, "requires_human_review": requires_human_review, "protected_targets": human_reasons}


def cmd_system_apply(args: Any, workspace: Path) -> dict[str, Any]:
    patch_id = c.validate_safe_id(args.patch_id, "patch_id")
    sys_dir = workspace / "core" / "shared" / "system_patches"
    pending_file = c.assert_no_junction_escape(sys_dir / "pending" / f"{patch_id}.json", sys_dir / "pending")
    if not pending_file.is_file():
        raise c.UNTWError(c.EXIT_IO, "PATCH_NOT_STAGED", f"Staged patch not found: {patch_id}")
    record = vs.strict_json_loads(c.read_utf8_strict(pending_file))

    # Re-normalize & independently recompute Protected Evaluator gate (never blindly trust record flags)
    recomputed_protected: list[str] = []
    norm_changes: list[dict[str, Any]] = []
    for chg in record.get("changes", []):
        rel = _normalize_tier3_relpath(str(chg.get("target_relpath", "")))
        if _is_protected_or_code(rel):
            recomputed_protected.append(rel)
        norm_changes.append({**chg, "target_relpath": rel})

    needs_human = bool(record.get("requires_human_review") or recomputed_protected)
    if needs_human:
        if not args.human_review_receipt:
            raise c.UNTWError(
                c.EXIT_GATE_BLOCKED,
                "QUEUED_FOR_HUMAN_REVIEW",
                f"Patch {patch_id!r} touches .py/schema/Protected Evaluators {recomputed_protected or record.get('protected_targets')} and requires --human-review-receipt.",
            )
        hrcpt = vs.strict_json_loads(c.read_utf8_strict(Path(args.human_review_receipt).resolve()))
        if hrcpt.get("approved") is not True or hrcpt.get("patch_id") != patch_id:
            raise c.UNTWError(c.EXIT_GATE_BLOCKED, "INVALID_HUMAN_REVIEW_RECEIPT", "Human review receipt invalid.")

    qa_rcpt = vs.strict_json_loads(c.read_utf8_strict(Path(args.qa_receipt).resolve()))
    if qa_rcpt.get("verdict") != "PASS" or qa_rcpt.get("review_mode") not in {"INDEPENDENT", "SELF_REVIEW"} or qa_rcpt.get("patch_id") != patch_id:
        raise c.UNTWError(c.EXIT_GATE_BLOCKED, "QA_RECEIPT_INVALID", f"QA receipt must bind patch_id={patch_id!r} with verdict PASS.")
    if qa_rcpt.get("review_mode") == "SELF_REVIEW" and not qa_rcpt.get("ceo_fallback_signoff_ref"):
        raise c.UNTWError(c.EXIT_GATE_BLOCKED, "SELF_REVIEW_SIGNOFF_REQUIRED", "SELF_REVIEW fallback requires ceo_fallback_signoff_ref.")

    # Isolated staging dry-run verification strictly inside temp stage_root BEFORE acquiring .system.lock
    with tempfile.TemporaryDirectory(prefix="untw_tier3_stage_") as tmp_stage:
        stage_root = Path(tmp_stage)
        for chg in norm_changes:
            rel = chg["target_relpath"]
            cand = c.assert_no_junction_escape(Path(chg["candidate_relpath"]).resolve(), workspace)
            new_bytes = c.read_bytes_strict(cand)
            if c.sha256_bytes(new_bytes) != chg["result_sha256"]:
                raise c.UNTWError(c.EXIT_CONFLICT, "CANDIDATE_SHA_MISMATCH", f"Candidate SHA mismatch for {rel}")
            st_dest = c.assert_no_junction_escape(stage_root / rel, stage_root)
            st_dest.parent.mkdir(parents=True, exist_ok=True)
            st_dest.write_bytes(new_bytes)
            if rel.lower().endswith(".json"):
                try:
                    vs.strict_json_loads(new_bytes.decode("utf-8", errors="strict"))
                except Exception as exc:
                    raise c.UNTWError(c.EXIT_GATE_BLOCKED, "STAGING_JSON_INVALID", f"Staged JSON invalid for {rel}: {exc}") from exc
            elif rel.lower().endswith(".py"):
                try:
                    compile(new_bytes.decode("utf-8", errors="strict"), rel, "exec")
                except SyntaxError as exc:
                    raise c.UNTWError(c.EXIT_GATE_BLOCKED, "STAGING_SYNTAX_ERROR", f"Staged Python syntax error in {rel}: {exc}") from exc

    lock_path = sys_dir / c.SYSTEM_LOCK_NAME
    try:
        with _os_lock.acquire_stable_lock(lock_path, op=f"system_apply:{patch_id}"):
            journal_path = sys_dir / "pending" / c.TIER3_SWAP_JOURNAL_NAME
            if journal_path.exists():
                raise c.UNTWError(
                    c.EXIT_LOCK_BUSY,
                    "TIER3_RECOVERY_PENDING",
                    "Incomplete Tier-3 swap journal detected; run 'integrity.py system-recover' before applying another patch.",
                )
            active_batches = c.any_novel_has_active_batch(workspace)
            if active_batches:
                raise c.UNTWError(c.EXIT_GATE_BLOCKED, "TIER3_NOT_QUIESCENT", f"Active batches block Tier-3 apply: {active_batches}")
            live_helpers = c.reap_dead_helper_leases(workspace)
            if live_helpers:
                raise c.UNTWError(c.EXIT_LOCK_BUSY, "ACTIVE_HELPERS_PRESENT", f"Live helper leases block Tier-3 apply: {len(live_helpers)}")

            sv_path = sys_dir / "SYSTEM_VERSIONS.json"
            sv_raw_before = c.read_bytes_strict(sv_path)
            sv = c.load_json_validated(sv_path, "SYSTEM_VERSIONS", apply_defaults=False)
            tracked_lower_to_canon = {k.lower(): k for k in sv.get("tracked_files", {})}
            for chg in norm_changes:
                rel = chg["target_relpath"]
                canon = tracked_lower_to_canon.get(rel.lower())
                if canon is not None and canon != rel:
                    raise c.UNTWError(
                        c.EXIT_CONFLICT,
                        "TIER3_CASE_MISMATCH",
                        f"Target path case mismatch: {rel!r} != canonical {canon!r}.",
                    )

            backup_dir = sys_dir / "backups" / patch_id
            backup_dir.mkdir(parents=True, exist_ok=True)
            c.atomic_write_bytes(backup_dir / "SYSTEM_VERSIONS.json.bak", sv_raw_before, allowed_root=workspace)
            journal_changes: list[dict[str, Any]] = []
            for chg in norm_changes:
                rel = chg["target_relpath"]
                bname = f"{c.sha256_bytes(rel.encode('utf-8'))[:16]}__{Path(rel).name}.bak"
                journal_changes.append({**chg, "backup_name": bname})
            journal = {
                "patch_id": patch_id,
                "status": "APPLYING",
                "sv_base_sha256": c.sha256_bytes(sv_raw_before),
                "changes": journal_changes,
                "started_at": c.utc_now_iso(),
            }
            c.atomic_write_json(journal_path, journal, allowed_root=workspace)

            for chg in journal_changes:
                rel = chg["target_relpath"]
                dest = c.assert_no_junction_escape(workspace / rel, workspace)
                cand = c.assert_no_junction_escape(Path(chg["candidate_relpath"]).resolve(), workspace)
                if c.sha256_file(dest) != chg["base_sha256"]:
                    raise c.UNTWError(c.EXIT_CONFLICT, "TOCTOU_BASE_MISMATCH", f"Live file drifted for {rel}")
                new_bytes = c.read_bytes_strict(cand)
                if c.sha256_bytes(new_bytes) != chg["result_sha256"]:
                    raise c.UNTWError(c.EXIT_CONFLICT, "CANDIDATE_SHA_MISMATCH", f"Candidate SHA mismatch for {rel}")
                c.atomic_write_bytes(backup_dir / chg["backup_name"], c.read_bytes_strict(dest), allowed_root=workspace)
                c.atomic_write_bytes(dest, new_bytes, allowed_root=workspace)
                sv["tracked_files"][rel] = {"sha256": chg["result_sha256"], "bytes": len(new_bytes)}

            sv["rules_version"] = int(sv["rules_version"]) + 1
            sv["updated_at"] = c.utc_now_iso()
            c.atomic_write_json(sv_path, sv, allowed_root=workspace)
            # Mark 2-phase journal COMMITTED so recovery finishes post-commit cleanup without rolling back committed Core
            journal["status"] = "COMMITTED"
            journal["rules_version"] = sv["rules_version"]
            journal["applied_at"] = sv["updated_at"]
            c.atomic_write_json(journal_path, journal, allowed_root=workspace)
            with (sys_dir / "CHANGELOG.jsonl").open("a", encoding="utf-8", newline="\n") as fh:
                fh.write(json.dumps({"patch_id": patch_id, "rules_version": sv["rules_version"], "applied_at": sv["updated_at"]}) + "\n")
            c.atomic_write_json(sys_dir / "applied" / f"{patch_id}.json", {**record, "changes": norm_changes, "status": "APPLIED", "applied_at": sv["updated_at"]}, allowed_root=workspace)
            if pending_file.exists():
                pending_file.unlink()
            journal_path.unlink()
    except _os_lock.LockBusyError as exc:
        raise c.UNTWError(c.EXIT_LOCK_BUSY, "SYSTEM_LOCK_BUSY", str(exc)) from exc
    return {"status": "OK", "patch_id": patch_id, "rules_version": sv["rules_version"]}


def cmd_system_recover(args: Any, workspace: Path) -> dict[str, Any]:
    sys_dir = workspace / "core" / "shared" / "system_patches"
    lock_path = sys_dir / c.SYSTEM_LOCK_NAME
    journal_path = sys_dir / "pending" / c.TIER3_SWAP_JOURNAL_NAME
    sv_path = sys_dir / "SYSTEM_VERSIONS.json"
    with _os_lock.acquire_stable_lock(lock_path, op="system_recover"):
        if not journal_path.is_file():
            return {"status": "NOOP", "message": "No pending Tier-3 swap journal."}
        journal = vs.strict_json_loads(c.read_utf8_strict(journal_path))
        pid = journal.get("patch_id", "unknown")
        if journal.get("status") == "COMMITTED":
            # Forward-complete post-commit audit/cleanup without reverting committed SYSTEM_VERSIONS.json
            applied_p = sys_dir / "applied" / f"{pid}.json"
            pending_p = sys_dir / "pending" / f"{pid}.json"
            changelog_p = sys_dir / "CHANGELOG.jsonl"
            already_logged = False
            if changelog_p.is_file():
                for ln in c.read_utf8_strict(changelog_p).splitlines():
                    if ln.strip():
                        try:
                            if vs.strict_json_loads(ln).get("patch_id") == pid:
                                already_logged = True
                                break
                        except Exception:
                            pass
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

        backup_dir = sys_dir / "backups" / pid
        restored: list[str] = []
        for chg in journal.get("changes", []):
            rel = _normalize_tier3_relpath(str(chg["target_relpath"]))
            bname = chg.get("backup_name") or f"{c.sha256_bytes(rel.encode('utf-8'))[:16]}__{Path(rel).name}.bak"
            bak = backup_dir / bname
            if not bak.is_file():
                legacy_bak = backup_dir / (rel.replace("/", "__") + ".bak")
                if legacy_bak.is_file():
                    bak = legacy_bak
            dest = c.assert_no_junction_escape(workspace / rel, workspace)
            base_sha = chg.get("base_sha256")
            if bak.is_file():
                bak_bytes = c.read_bytes_strict(bak)
                if base_sha and c.sha256_bytes(bak_bytes) != base_sha:
                    raise c.UNTWError(
                        c.EXIT_IO,
                        "TIER3_BACKUP_CORRUPT",
                        f"Cannot recover {rel!r}: backup {bak.name!r} SHA does not match base_sha256.",
                    )
                c.atomic_write_bytes(dest, bak_bytes, allowed_root=workspace)
                restored.append(rel)
            else:
                if not dest.is_file() or not base_sha or c.sha256_file(dest) != base_sha:
                    raise c.UNTWError(
                        c.EXIT_IO,
                        "TIER3_BACKUP_MISSING",
                        f"Cannot recover {rel!r}: backup {bak.name!r} missing and live file does not match base_sha256.",
                    )
        # Keep SYSTEM_VERSIONS.json 100% in sync with restored Core files (verify backup integrity first!)
        sv_bak = backup_dir / "SYSTEM_VERSIONS.json.bak"
        if sv_bak.is_file():
            sv_bak_bytes = c.read_bytes_strict(sv_bak)
            sv_base_sha = journal.get("sv_base_sha256")
            if sv_base_sha and c.sha256_bytes(sv_bak_bytes) != sv_base_sha:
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
            c.atomic_write_bytes(sv_path, sv_bak_bytes, allowed_root=workspace)
            restored.append("core/shared/system_patches/SYSTEM_VERSIONS.json")
        elif sv_path.is_file():
            sv = c.load_json_validated(sv_path, "SYSTEM_VERSIONS", apply_defaults=False)
            sv["tracked_files"] = _compute_core_manifest(workspace)
            sv["updated_at"] = c.utc_now_iso()
            c.atomic_write_json(sv_path, sv, allowed_root=workspace)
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
    p_bg.add_argument("--bridge-receipt", default=None)

    p_eg = sub.add_parser("check-egress-consent")
    p_eg.add_argument("--novel", required=True)
    p_eg.add_argument("--service", required=True)
    p_eg.add_argument("--files", nargs="+", required=True)
    p_eg.add_argument("--stage-chunks-dir", default=None)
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

    p_ss = sub.add_parser("system-stage")
    p_ss.add_argument("--proposal", required=True)

    p_sa = sub.add_parser("system-apply")
    p_sa.add_argument("--patch-id", required=True)
    p_sa.add_argument("--qa-receipt", required=True)
    p_sa.add_argument("--human-review-receipt", default=None)

    p_sr = sub.add_parser("system-recover")
    p_sr.add_argument("--patch-id", default=None)

    args = parser.parse_args(argv)
    workspace = c.resolve_workspace(args.workspace)
    role = "promoter" if args.subcmd in {"system-apply", "system-recover"} else "helper"

    with c.helper_lease(workspace, op=f"integrity:{args.subcmd}", role=role):
        if args.subcmd == "sha256":
            got = c.sha256_file(Path(args.file).resolve())
            if args.expect and got.lower() != args.expect.lower():
                raise c.UNTWError(c.EXIT_IO, "SHA_MISMATCH", f"Expected {args.expect}, got {got}")
            res = {"status": "OK", "sha256": got}
        elif args.subcmd == "bridge-guard":
            nd = c.get_novel_dir(workspace, args.novel)
            profile = c.load_json_validated(nd / "NOVEL_PROFILE.json", "NOVEL_PROFILE")
            ed = args.edition or profile["primary_edition_id"]
            if profile["source_authority_state"] == "UNRESOLVED":
                if not args.bridge_receipt:
                    raise c.UNTWError(c.EXIT_GATE_BLOCKED, "BRIDGE_GUARD_BLOCKED", "UNRESOLVED source authority requires --bridge-receipt.")
                rcpt = vs.strict_json_loads(c.read_utf8_strict(Path(args.bridge_receipt).resolve()))
                if rcpt.get("approved") is not True or rcpt.get("novel_id") != args.novel or rcpt.get("edition_id") != ed:
                    raise c.UNTWError(c.EXIT_GATE_BLOCKED, "BRIDGE_RECEIPT_MISMATCH", "Bridge receipt mismatch.")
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
        else:
            raise c.UNTWError(c.EXIT_USAGE, "UNKNOWN_SUBCOMMAND", f"Unknown subcommand {args.subcmd}")
    return c.EXIT_OK, res, bool(args.json)


def main(argv: list[str] | None = None) -> int:
    return c.run_cli_main(_dispatch, argv)


if __name__ == "__main__":
    raise SystemExit(main())
