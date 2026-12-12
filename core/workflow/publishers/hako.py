"""Clean-Room Hako Publisher Adapter (UNTW).

100% clean-room Python 3.11-3.15 stdlib core (AGPL-3.0-only, dependencies = []).
Playwright is strictly optional and lazy-imported ONLY during live browser execution.
- Verified P2a authenticated DOM selectors (PILOT_P2A_AUTHENTICATED_DOM_RECEIPT_2026-12-12.json).
- Fail-closed on unverified live write-only operations unless explicit --canary-confirmed.
- Zero passwords/cookies in repo or Google Drive; browser profile strictly OS-local.
- Group D Data-Egress consent required before any live write.
- Zero orphan inline notes (reuses existing [note<id>] on unchanged/moved/edited notes).
- Smart Delete Router (< 24h direct; >= 24h whole-volume = 1 comment; >= 24h <= 3 ch = 1..3;
  >= 24h >= 4 partial-volume sub-range = 1 consolidated Topic 1610 comment, NEVER whole-volume).
- Cloud -> PC publish_bundle.json fallback for Mobile-Only / Gemini Tasks users.
"""

from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
import os
import re
import sys
import urllib.parse
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from core.workflow.crawlers.hako import ALLOWED_HAKO_HOSTS, DEFAULT_HAKO_MIRRORS, get_os_hako_profile_dir
from core.workflow.helpers import _common as c
from core.workflow.helpers import inline_notes
from core.workflow.publishers.base import DeletePlan, NoteDiffPlan, PublisherAdapter, SyncPlan

_FORBIDDEN_SECRET_KEYS = frozenset(
    {"password", "passwd", "cookie", "cookies", "session_token", "csrf_token", "auth_token", "secret"}
)

HAKO_SELECTORS: dict[str, str] = {
    "edit_url_tpl": "{base_url}/action/chapter/{chapter_id}/edit",
    "update_action": "/action/chapter/update",
    "create_url_tpl": "{base_url}/action/chapter/create/book={book_id}",
    "store_action": "/action/chapter/store",
    "title_input": 'input[name="title"]',
    "complete_cb1": 'input#complete_cb1[name="complete"]',
    "complete_cb2": 'input#complete_cb2[name="complete"]',
    "editor_prosemirror": "div.tiptap.ProseMirror",
    "reason_input": 'input[name="reason"]',
    "submit_update_text": "Cập nhật chương",
    "submit_create_text": "Thêm chương",
    "note_btn": 'button[data-cmd="note"]',
    "note_modal_prosemirror": ".tiptap-editor .tiptap-content div.tiptap.ProseMirror",
    "note_modal_save": ".note-modal-save",
    "note_modal_cancel": ".note-modal-cancel",
    "chapter_delete_link_tpl": 'a[href$="/action/chapter/{chapter_id}/delete"]',
    "book_delete_link_tpl": 'a[href$="/action/book/{book_id}/delete"]',
    "topic_1610_path": "/thao-luan/1610-trang-yeu-cau-xoa-truyentapchuong",
    "topic_1610_form": "form.comment_form",
    "topic_1610_iframe": "iframe#mce_0_ifr",
    "topic_1610_body": "#tinymce.mce-content-body",
    "topic_1610_spoiler": "input#comment-spoiler-new",
    "topic_1610_submit": 'input.button[value="Đăng bình luận"]',
}

UNVERIFIED_WRITE_UNKNOWNS: tuple[str, ...] = (
    "server_500_char_count_mode_plain_vs_html",
    "existing_note_edit_delete_v_x_controls",
    "chapter_store_redirect_and_delete_confirm_form",
)

DEFAULT_DELETE_DIRECT_HOURS = 24.0


class HakoPublishError(c.UNTWError):
    """Structured fail-closed error for Hako publisher operations."""


def check_playwright_available() -> bool:
    return importlib.util.find_spec("playwright") is not None


def require_playwright_or_fail() -> None:
    if not check_playwright_available():
        raise HakoPublishError(
            c.EXIT_USAGE,
            "OPTIONAL_DEPENDENCY_MISSING",
            'Playwright is not installed. Run: pip install ".[hako]" && playwright install chromium',
        )


def validate_hako_base_url(base_url: str) -> str:
    parsed = urllib.parse.urlparse(str(base_url or "").strip())
    host = (parsed.hostname or "").lower()
    if parsed.scheme not in {"http", "https"} or host not in ALLOWED_HAKO_HOSTS:
        raise HakoPublishError(
            c.EXIT_CONFLICT,
            "HAKO_HOST_NOT_ALLOWED",
            f"Configured Hako base_url {base_url!r} rejected; allowed hosts: {sorted(ALLOWED_HAKO_HOSTS)}.",
        )
    return f"{parsed.scheme}://{host}"


def load_hako_config(workspace: Path) -> dict[str, Any]:
    cfg_path = workspace / "user_config" / "hako_config.json"
    default_cfg: dict[str, Any] = {
        "schema_version": 1,
        "base_url": DEFAULT_HAKO_MIRRORS[0],
        "mirrors": list(DEFAULT_HAKO_MIRRORS),
        "browser_profile_dir": str(get_os_hako_profile_dir("untw")),
        "max_note_chars": None,
        "delay_min_sec": 2.0,
        "delay_max_sec": 4.0,
    }
    if not cfg_path.is_file():
        return default_cfg
    raw = json.loads(c.read_utf8_strict(cfg_path))
    if not isinstance(raw, dict):
        raise HakoPublishError(c.EXIT_USAGE, "INVALID_HAKO_CONFIG", "user_config/hako_config.json must be a JSON object.")
    bad_keys = sorted(k for k in raw if str(k).strip().lower() in _FORBIDDEN_SECRET_KEYS)
    if bad_keys:
        raise HakoPublishError(
            c.EXIT_CONFLICT,
            "HAKO_SECRET_IN_CONFIG_FORBIDDEN",
            f"Credentials/cookies are forbidden in user_config/hako_config.json: {bad_keys}",
        )
    merged = {**default_cfg, **raw}
    merged["base_url"] = validate_hako_base_url(str(merged["base_url"]))
    prof_dir = Path(str(merged["browser_profile_dir"])).resolve()
    ws_real = Path(os.path.realpath(str(workspace)))
    try:
        prof_dir.relative_to(ws_real)
        raise HakoPublishError(
            c.EXIT_CONFLICT,
            "HAKO_PROFILE_INSIDE_WORKSPACE_FORBIDDEN",
            "browser_profile_dir must live outside the synced workspace (e.g. %LOCALAPPDATA%/untw_hako_browser_profile).",
        )
    except ValueError:
        pass
    return merged


def check_hako_egress_consent(
    workspace: Path,
    *,
    novel_id: str,
    target_files: list[Path],
) -> dict[str, Any]:
    """Enforce real per-novel Group D Data-Egress consent via integrity.verify_egress_consent_for_files."""
    from core.workflow.helpers import integrity as integ_mod  # noqa: PLC0415

    novel_dir = c.get_novel_dir(workspace, novel_id)
    receipt, consent_sha, verified = integ_mod.verify_egress_consent_for_files(
        novel_dir,
        novel_id,
        "hako",
        target_files,
    )
    return {
        "consented": True,
        "novel_id": novel_id,
        "service": "hako",
        "consent_sha256": consent_sha,
        "verified_files": [rel for rel, _, _ in verified],
        "verified_bytes_by_path": {Path(os.path.realpath(str(fp))): raw_b for _rel, fp, raw_b in verified},
        "purpose": receipt.get("purpose"),
    }


def get_hako_ledger_path(novel_dir: Path) -> Path:
    return novel_dir / "publish" / "hako_ledger.json"


def load_hako_ledger(novel_dir: Path, *, novel_id: str, base_url: str = DEFAULT_HAKO_MIRRORS[0]) -> dict[str, Any]:
    lp = get_hako_ledger_path(novel_dir)
    if lp.is_file():
        doc = json.loads(c.read_utf8_strict(lp))
        if not isinstance(doc, dict):
            raise HakoPublishError(c.EXIT_CONFLICT, "INVALID_HAKO_LEDGER", f"Corrupt Hako ledger: {lp}")
        doc.setdefault("chapters", {})
        return doc
    return {
        "schema_version": 1,
        "novel_id": novel_id,
        "base_url": validate_hako_base_url(base_url),
        "series_id": None,
        "section": "truyen",
        "book_id": None,
        "chapters": {},
        "updated_at": c.utc_now_iso(),
    }


def save_hako_ledger(novel_dir: Path, ledger: dict[str, Any]) -> str:
    lp = get_hako_ledger_path(novel_dir)
    lp.parent.mkdir(parents=True, exist_ok=True)
    ledger["updated_at"] = c.utc_now_iso()
    return (c.atomic_write_json(lp, ledger, allowed_root=novel_dir), c.sha256_file(lp))[1]


def check_title_guard(local_title: str, remote_title: str | None, *, allow_title_change: bool = False) -> None:
    if not remote_title:
        return
    if local_title.strip() != remote_title.strip() and not allow_title_change:
        raise HakoPublishError(
            c.EXIT_CONFLICT,
            "HAKO_TITLE_MISMATCH",
            f"Title Guard blocked update: local={local_title!r} != remote={remote_title!r} (pass --allow-title-change to confirm).",
        )


def reconcile_unknown_submit(
    ledger: dict[str, Any],
    remote_toc_chapters: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    """Reconcile any prior 'unknown_submit' chapters against remote TOC (fail-closed on ambiguous titles)."""
    reconciled: list[dict[str, Any]] = []
    by_title: dict[str, list[dict[str, Any]]] = {}
    for item in remote_toc_chapters:
        k = str(item.get("title") or "").strip().casefold()
        if k:
            by_title.setdefault(k, []).append(item)
    chapters_map = ledger.setdefault("chapters", {})
    for ch_key, entry in sorted(chapters_map.items()):
        if not isinstance(entry, dict) or entry.get("sync_status") != "unknown_submit":
            continue
        norm_t = str(entry.get("title") or "").strip().casefold()
        hits = by_title.get(norm_t, [])
        if len(hits) == 1:
            hit = hits[0]
            cid = str(hit.get("chapter_id") or "").strip()
            if not cid:
                reconciled.append({"chapter": ch_key, "action": "KEEP_UNKNOWN_MISSING_ID"})
                continue
            entry["chapter_id"] = cid
            entry["url"] = str(hit.get("url") or "")
            entry["sync_status"] = "reconciled_remote_exists"
            reconciled.append({"chapter": ch_key, "action": "ADOPTED_REMOTE_ID", "chapter_id": cid})
        elif len(hits) > 1:
            reconciled.append({"chapter": ch_key, "action": "KEEP_UNKNOWN_AMBIGUOUS_TITLE", "matches": len(hits)})
        else:
            entry["sync_status"] = "retry_create_safe"
            reconciled.append({"chapter": ch_key, "action": "SAFE_TO_RETRY_CREATE"})
    return reconciled


def _normalize_remote_notes(existing_remote_notes: list[dict[str, Any]] | None) -> list[dict[str, Any]]:
    """Validate and normalize remote note records (accepting Pull seed keys, rejecting empty/duplicate IDs)."""
    norm: list[dict[str, Any]] = []
    seen_ids: set[str] = set()
    for idx, r_item in enumerate(existing_remote_notes or []):
        raw_id = r_item.get("note_id") if r_item.get("note_id") is not None else r_item.get("remote_note_id")
        rid = str(raw_id or "").strip()
        if not rid:
            raise HakoPublishError(
                c.EXIT_CONFLICT,
                "INVALID_REMOTE_NOTE_ID",
                f"Remote note record #{idx} has empty note_id/remote_note_id.",
            )
        if not rid.startswith("note"):
            rid = f"note{rid}"
        if rid in seen_ids:
            raise HakoPublishError(
                c.EXIT_CONFLICT,
                "DUPLICATE_REMOTE_NOTE_ID",
                f"Duplicate remote note_id {rid!r} detected in ledger.",
            )
        seen_ids.add(rid)
        r_text = str(r_item.get("plain_text") if r_item.get("plain_text") is not None else (r_item.get("text") or "")).strip()
        r_sha = str(r_item.get("note_sha256") or hashlib.sha256(r_text.encode("utf-8")).hexdigest())
        norm.append({"note_id": rid, "plain_text": r_text, "note_sha256": r_sha})
    return norm


def plan_note_diff(
    chapter_num: int,
    chapter_text: str,
    existing_remote_notes: list[dict[str, Any]] | None = None,
    *,
    max_note_chars: int | None = None,
) -> NoteDiffPlan:
    """Diff canonical [[note: ...]] against remote Hako notes while reusing unchanged [note<id>] (0 orphan notes)."""
    try:
        local_spans = inline_notes.validate_inline_notes(
            chapter_text,
            max_note_chars=max_note_chars,
            chapter_id=chapter_num,
        )
    except inline_notes.InlineNoteError as exc:
        raise HakoPublishError(c.EXIT_GATE_BLOCKED, exc.code, exc.message) from exc

    remote_list = _normalize_remote_notes(existing_remote_notes)
    used_remote_ids: set[str] = set()
    matched_local_indices: dict[int, dict[str, Any]] = {}

    preserved: list[dict[str, Any]] = []
    moved: list[dict[str, Any]] = []
    edited: list[dict[str, Any]] = []
    added: list[dict[str, Any]] = []
    deleted: list[dict[str, Any]] = []

    # Pass 1: exact text/sha match (preserve at same position, or move to new position reusing same note_id)
    for pos, sp in enumerate(local_spans):
        for r_pos, r_item in enumerate(remote_list):
            rid = str(r_item.get("note_id") or "")
            if not rid or rid in used_remote_ids:
                continue
            r_text = str(r_item.get("plain_text") or "").strip()
            r_sha = str(r_item.get("note_sha256") or hashlib.sha256(r_text.encode("utf-8")).hexdigest())
            if r_sha == sp.note_sha256:
                used_remote_ids.add(rid)
                matched_local_indices[pos] = r_item
                rec = {
                    "note_id": rid,
                    "local_index": sp.index,
                    "old_position": r_pos,
                    "new_position": pos,
                    "note_sha256": sp.note_sha256,
                    "plain_text": sp.plain_text,
                }
                if r_pos == pos:
                    preserved.append(rec)
                else:
                    moved.append(rec)
                break

    # Pass 2: positional edit reuse for remaining unmatched local notes paired with unused remote notes
    unmatched_remotes = [r for r in remote_list if str(r.get("note_id") or "") not in used_remote_ids]
    rem_cursor = 0
    for pos, sp in enumerate(local_spans):
        if pos in matched_local_indices:
            continue
        if rem_cursor < len(unmatched_remotes):
            r_item = unmatched_remotes[rem_cursor]
            rem_cursor += 1
            rid = str(r_item.get("note_id") or "")
            used_remote_ids.add(rid)
            edited.append(
                {
                    "note_id": rid,
                    "local_index": sp.index,
                    "old_text": str(r_item.get("plain_text") or ""),
                    "new_text": sp.plain_text,
                    "note_sha256": sp.note_sha256,
                }
            )
        else:
            added.append(
                {
                    "local_index": sp.index,
                    "plain_text": sp.plain_text,
                    "note_sha256": sp.note_sha256,
                }
            )

    for r_item in remote_list:
        rid = str(r_item.get("note_id") or "")
        if rid and rid not in used_remote_ids:
            deleted.append({"note_id": rid, "plain_text": str(r_item.get("plain_text") or "")})

    return NoteDiffPlan(
        chapter_num=chapter_num,
        preserved=preserved,
        moved=moved,
        edited=edited,
        added=added,
        deleted=deleted,
        orphan_created_count=0,
    )


def _parse_iso_utc(ts: str | None) -> datetime | None:
    if not ts:
        return None
    raw = ts.strip()
    if raw.endswith("Z"):
        raw = raw[:-1] + "+00:00"
    try:
        dt = datetime.fromisoformat(raw)
        return dt if dt.tzinfo is not None else dt.replace(tzinfo=timezone.utc)
    except ValueError:
        return None


def plan_smart_delete(
    targets: list[dict[str, Any]],
    *,
    now_utc: datetime | None = None,
    volume_total_chapters: int | None = None,
    volume_chapter_ids: set[str] | None = None,
    volume_url: str | None = None,
    base_url: str = DEFAULT_HAKO_MIRRORS[0],
    reason: str = "",
) -> DeletePlan:
    """Enforce Hako Smart Delete Router (< 24h direct; >= 24h Topic 1610 consolidated without whole-volume accident)."""
    if not targets:
        raise HakoPublishError(c.EXIT_USAGE, "EMPTY_DELETE_TARGETS", "Specify at least one chapter target to delete.")
    now = now_utc or datetime.now(timezone.utc)
    norm_base = validate_hako_base_url(base_url)
    topic_url = f"{norm_base}{HAKO_SELECTORS['topic_1610_path']}"

    # Deduplicate targets by (chapter_num, chapter_id) so duplicate rows can NEVER inflate count to whole volume!
    dedup_by_num: dict[int, dict[str, Any]] = {}
    for item in targets:
        ch_num = int(item["chapter_num"])
        if ch_num in dedup_by_num:
            continue
        age_h = item.get("age_hours")
        if age_h is None:
            pub_dt = _parse_iso_utc(item.get("published_at"))
            age_h = ((now - pub_dt).total_seconds() / 3600.0) if pub_dt is not None else 9999.0
        dedup_by_num[ch_num] = {
            "chapter_num": ch_num,
            "chapter_id": str(item.get("chapter_id") or "").strip(),
            "title": str(item.get("title") or f"Chương {ch_num}"),
            "url": str(item.get("url") or f"{norm_base}/truyen/0/c{item.get('chapter_id') or 0}"),
            "age_hours": round(float(age_h), 2),
        }

    direct_targets: list[dict[str, Any]] = []
    mod_targets: list[dict[str, Any]] = []
    for ch_num in sorted(dedup_by_num):
        rec = dedup_by_num[ch_num]
        if float(rec["age_hours"]) < DEFAULT_DELETE_DIRECT_HOURS:
            direct_targets.append(rec)
        else:
            mod_targets.append(rec)

    target_nums = sorted(dedup_by_num.keys())
    reason_line = f"Lý do: {reason.strip()}" if reason.strip() else "Lý do: Dọn chương/đăng lại bản sửa."

    if not mod_targets:
        return DeletePlan(
            adapter_name="hako",
            action="DIRECT_DELETE",
            comment_count=0,
            deletes_whole_volume=False,
            target_chapters=target_nums,
            comments=[],
            direct_delete_targets=direct_targets,
            result_state_on_apply="deleted",
        )

    mod_ids = {t["chapter_id"] for t in mod_targets if t["chapter_id"]}
    # Whole-volume delete requires EXPLICIT volume_chapter_ids membership match (never infer from count alone!)
    if volume_chapter_ids is not None:
        norm_vol_ids = {str(x).strip() for x in volume_chapter_ids if str(x).strip()}
        exact_vol_match = bool(norm_vol_ids) and len(mod_ids) == len(mod_targets) and mod_ids == norm_vol_ids
    else:
        exact_vol_match = False
    is_whole_volume = exact_vol_match and not direct_targets and bool(volume_url)
    if is_whole_volume:
        body = (
            f"Nhờ Mod xóa giúp toàn bộ tập ({len(mod_targets)} chương):\n"
            f"- Link tập: {volume_url}\n"
            f"{reason_line}"
        )
        return DeletePlan(
            adapter_name="hako",
            action="MOD_TOPIC_1610_VOLUME",
            comment_count=1,
            deletes_whole_volume=True,
            target_chapters=target_nums,
            comments=[{"topic_url": topic_url, "body": body, "chapters": [t["chapter_num"] for t in mod_targets]}],
            direct_delete_targets=[],
            result_state_on_apply="delete_requested_mod",
        )

    if len(mod_targets) <= 3:
        comments = [
            {
                "topic_url": topic_url,
                "chapters": [t["chapter_num"]],
                "body": f"Nhờ Mod xóa giúp chương {t['chapter_num']} ({t['title']}):\n- {t['url']}\n{reason_line}",
            }
            for t in mod_targets
        ]
        return DeletePlan(
            adapter_name="hako",
            action="MOD_TOPIC_1610_CHAPTERS",
            comment_count=len(comments),
            deletes_whole_volume=False,
            target_chapters=target_nums,
            comments=comments,
            direct_delete_targets=direct_targets,
            result_state_on_apply="delete_requested_mod",
        )

    # >= 4 chapters that are a sub-range of a volume -> EXACTLY ONE consolidated Topic 1610 comment, NEVER whole volume!
    lines = [
        f"Nhờ Mod xóa giúp {len(mod_targets)} chương (chỉ xóa đúng các chương sau, KHÔNG xóa cả tập):"
    ]
    for t in sorted(mod_targets, key=lambda x: x["chapter_num"]):
        lines.append(f"- Chương {t['chapter_num']}: {t['url']}")
    lines.append(reason_line)
    return DeletePlan(
        adapter_name="hako",
        action="MOD_TOPIC_1610_CONSOLIDATED_RANGE",
        comment_count=1,
        deletes_whole_volume=False,
        target_chapters=target_nums,
        comments=[
            {
                "topic_url": topic_url,
                "chapters": [t["chapter_num"] for t in mod_targets],
                "body": "\n".join(lines),
            }
        ],
        direct_delete_targets=direct_targets,
        result_state_on_apply="delete_requested_mod",
    )


def export_publish_bundle(
    workspace: Path,
    *,
    novel_id: str,
    batch_id: str,
    chapters: list[dict[str, Any]],
    out_dir: Path,
    note_mode: str = "keep",
) -> dict[str, Any]:
    """Create a deterministic Cloud -> PC publish_bundle.json + chapter files (validate 100% before writing any file)."""
    prepared: list[tuple[str, bytes, str, dict[str, Any], dict[str, Any]]] = []
    for item in sorted(chapters, key=lambda x: int(x["chapter_num"])):
        ch_num = int(item["chapter_num"])
        title = str(item["title"])
        text = str(item["text"])
        try:
            note_info = inline_notes.extract_chapter_note_manifest(ch_num, title, text, max_note_chars=None)
            rendered_text, _ = inline_notes.render_notes_for_text(text, mode=note_mode)
        except inline_notes.InlineNoteError as exc:
            raise HakoPublishError(c.EXIT_GATE_BLOCKED, exc.code, exc.message) from exc
        fname = f"ch_{ch_num:04d}.txt"
        ch_bytes = rendered_text.encode("utf-8")
        ch_sha = hashlib.sha256(ch_bytes).hexdigest()
        prepared.append(
            (
                fname,
                ch_bytes,
                ch_sha,
                note_info,
                {
                    "chapter_num": ch_num,
                    "title": title,
                    "file": fname,
                    "sha256": ch_sha,
                    "note_count": note_info["note_count"],
                    "chapter_id": item.get("chapter_id"),
                },
            )
        )

    out_dir.mkdir(parents=True, exist_ok=True)
    bundle_chapters: list[dict[str, Any]] = []
    manifest_chapters: list[dict[str, Any]] = []
    for fname, ch_bytes, _exp_sha, note_info, b_entry in prepared:
        written_sha = (c.atomic_write_bytes(out_dir / fname, ch_bytes, allowed_root=out_dir), c.sha256_bytes(ch_bytes))[1]
        b_entry["sha256"] = written_sha
        manifest_chapters.append(note_info)
        bundle_chapters.append(b_entry)

    manifest_doc = {
        "schema_version": 1,
        "novel_id": novel_id,
        "batch_id": batch_id,
        "note_mode": note_mode,
        "total_notes": sum(c["note_count"] for c in manifest_chapters),
        "chapters": manifest_chapters,
    }
    manifest_sha = (c.atomic_write_json(out_dir / "export_manifest.json", manifest_doc, allowed_root=out_dir), c.sha256_file(out_dir / "export_manifest.json"))[1]

    bundle_doc = {
        "schema_version": 1,
        "adapter": "hako",
        "novel_id": novel_id,
        "batch_id": batch_id,
        "note_mode": note_mode,
        "created_at": c.utc_now_iso(),
        "export_manifest_sha256": manifest_sha,
        "chapters": bundle_chapters,
    }
    bundle_sha = (c.atomic_write_json(out_dir / "publish_bundle.json", bundle_doc, allowed_root=out_dir), c.sha256_file(out_dir / "publish_bundle.json"))[1]
    return {
        "status": "OK",
        "operation": "publish.hako.export-bundle",
        "out_dir": str(out_dir),
        "bundle_path": str(out_dir / "publish_bundle.json"),
        "bundle_sha256": bundle_sha,
        "export_manifest_sha256": manifest_sha,
        "chapter_count": len(bundle_chapters),
        "total_notes": manifest_doc["total_notes"],
    }


class HakoPublisherAdapter(PublisherAdapter):
    adapter_name = "hako"

    def doctor(self, workspace: Path) -> dict[str, Any]:
        cfg = load_hako_config(workspace)
        pw_ok = check_playwright_available()
        return {
            "status": "OK",
            "adapter": "hako",
            "playwright_installed": pw_ok,
            "egress_consent_contract": "novels/<novel_id>/staging/egress_consent.json (service=hako)",
            "base_url": cfg["base_url"],
            "browser_profile_dir": cfg["browser_profile_dir"],
            "selectors_verified_p2a": len(HAKO_SELECTORS),
            "unverified_write_unknowns": list(UNVERIFIED_WRITE_UNKNOWNS),
            "install_hint": None if pw_ok else 'pip install ".[hako]" && playwright install chromium',
        }

    def plan_sync(
        self,
        workspace: Path,
        *,
        novel_id: str,
        chapters: list[dict[str, Any]],
        allow_title_change: bool = False,
        max_note_chars: int | None = None,
    ) -> SyncPlan:
        cfg = load_hako_config(workspace)
        eff_max_notes = max_note_chars if max_note_chars is not None else cfg.get("max_note_chars")
        novel_dir = c.get_novel_dir(workspace, novel_id)
        ledger = load_hako_ledger(novel_dir, novel_id=novel_id, base_url=cfg["base_url"])
        ops: list[dict[str, Any]] = []
        warnings: list[str] = []
        ledger_chapters = ledger.get("chapters", {})
        for item in sorted(chapters, key=lambda x: int(x["chapter_num"])):
            ch_num = int(item["chapter_num"])
            title = str(item["title"])
            text = str(item["text"])
            ch_sha = hashlib.sha256(text.encode("utf-8")).hexdigest()
            existing = ledger_chapters.get(str(ch_num)) or {}
            if existing.get("sync_status") == "unknown_submit":
                raise HakoPublishError(
                    c.EXIT_CONFLICT,
                    "HAKO_UNKNOWN_SUBMIT_RECONCILE_REQUIRED",
                    f"Chapter {ch_num} is in 'unknown_submit'; reconcile against remote TOC before creating or updating.",
                )
            check_title_guard(title, existing.get("title"), allow_title_change=allow_title_change)
            note_plan = plan_note_diff(
                ch_num,
                text,
                existing.get("remote_notes") or [],
                max_note_chars=eff_max_notes,
            )
            if existing.get("chapter_id"):
                action = "NOOP" if (existing.get("content_sha256") == ch_sha and not note_plan.added and not note_plan.edited and not note_plan.deleted and not note_plan.moved) else "UPDATE"
            else:
                action = "CREATE"
            ops.append(
                {
                    "chapter_num": ch_num,
                    "action": action,
                    "chapter_id": existing.get("chapter_id"),
                    "title": title,
                    "content_sha256": ch_sha,
                    "note_diff": note_plan.to_dict(),
                }
            )
        return SyncPlan(
            adapter_name="hako",
            novel_id=novel_id,
            base_url=cfg["base_url"],
            dry_run=True,
            operations=ops,
            warnings=warnings,
        )

    def plan_delete(
        self,
        targets: list[dict[str, Any]],
        *,
        volume_total_chapters: int | None = None,
        volume_url: str | None = None,
        reason: str = "",
        base_url: str = DEFAULT_HAKO_MIRRORS[0],
        now_utc: datetime | None = None,
    ) -> DeletePlan:
        return plan_smart_delete(
            targets,
            now_utc=now_utc,
            volume_total_chapters=volume_total_chapters,
            volume_url=volume_url,
            base_url=base_url,
            reason=reason,
        )


def _load_chapters_from_reader(
    workspace: Path,
    novel_id: str,
    batch_id: str,
    chapters_spec: str | None,
    *,
    reader_bytes_override: bytes | None = None,
) -> list[dict[str, Any]]:
    novel_dir = c.get_novel_dir(workspace, novel_id)
    batch_dir = c.get_batch_dir(c.get_novel_dir(workspace, novel_id), batch_id)
    profile = cm.load_novel_profile(workspace, novel_dir)
    reader_bytes = (
        reader_bytes_override
        if reader_bytes_override is not None
        else cm.read_bytes_strict(batch_dir / "Reader_CURRENT.txt")
    )
    slices = cm.parse_chapters_from_bytes(reader_bytes, profile, mode="reader")
    wanted = set(c.parse_chapter_selection(chapters_spec)) if chapters_spec else None
    out: list[dict[str, Any]] = []
    found_nums: set[int] = set()
    for sl in slices:
        if wanted is not None and sl.chapter_num not in wanted:
            continue
        txt = sl.raw_bytes.decode("utf-8", errors="strict")
        lines = txt.splitlines()
        title = lines[0].strip() if lines else f"Chương {sl.chapter_num}"
        out.append({"chapter_num": sl.chapter_num, "title": title, "text": txt})
        found_nums.add(sl.chapter_num)
    if wanted is not None:
        missing = sorted(wanted - found_nums)
        if missing:
            raise HakoPublishError(
                c.EXIT_IO,
                "HAKO_MISSING_REQUESTED_CHAPTERS",
                f"Requested chapter(s) {missing} missing from Reader_CURRENT.txt.",
            )
    if not out:
        raise HakoPublishError(c.EXIT_IO, "NO_MATCHING_CHAPTERS", "No matching chapters found in Reader_CURRENT.txt.")
    return out


def _execute_hako_playwright_sync(
    workspace: Path,
    *,
    novel_id: str,
    plan: SyncPlan,
    chapters_by_num: dict[int, dict[str, Any]],
    allow_title_change: bool = False,
    reason: str = "",
) -> dict[str, Any]:
    """Execute live Playwright sync using verified P2a Hako selectors + persistent OS-local profile + readback."""
    require_playwright_or_fail()
    sync_playwright = importlib.import_module("playwright.sync_api").sync_playwright

    cfg = load_hako_config(workspace)
    novel_dir = c.get_novel_dir(workspace, novel_id)
    ledger = load_hako_ledger(novel_dir, novel_id=novel_id, base_url=cfg["base_url"])
    base_url = cfg["base_url"].rstrip("/")
    profile_dir = Path(cfg["browser_profile_dir"])
    profile_dir.mkdir(parents=True, exist_ok=True)
    results: list[dict[str, Any]] = []

    with sync_playwright() as p:
        ctx = p.chromium.launch_persistent_context(user_data_dir=str(profile_dir), headless=False)
        page = ctx.pages[0] if ctx.pages else ctx.new_page()
        try:
            for op in plan.operations:
                ch_num = int(op["chapter_num"])
                action = op["action"]
                if action == "NOOP":
                    results.append({"chapter_num": ch_num, "status": "NOOP"})
                    continue
                ch_obj = chapters_by_num[ch_num]
                title = str(ch_obj["title"])
                raw_lines = str(ch_obj["text"]).splitlines()
                body_only = "\n".join(raw_lines[1:]).strip() if len(raw_lines) > 1 else str(ch_obj["text"]).strip()
                entry = ledger.setdefault("chapters", {}).setdefault(str(ch_num), {})
                entry["title"] = title
                entry["sync_status"] = "unknown_submit"
                save_hako_ledger(novel_dir, ledger)

                if action == "UPDATE":
                    ndiff = op.get("note_diff") or {}
                    has_note_mutations = any(
                        bool(ndiff.get(k)) for k in ("added", "edited", "deleted", "moved")
                    )
                    if has_note_mutations:
                        raise HakoPublishError(
                            c.EXIT_GATE_BLOCKED,
                            "HAKO_NOTE_CRUD_CANARY_REQUIRED",
                            f"Chapter {ch_num} has pending inline-note mutations; refusing to drop notes silently until live note-modal CRUD is canary-verified.",
                        )
                    cid = str(op.get("chapter_id") or "")
                    edit_url = HAKO_SELECTORS["edit_url_tpl"].format(base_url=base_url, chapter_id=cid)
                    page.goto(edit_url, wait_until="domcontentloaded", timeout=30000)
                    remote_title = page.locator(HAKO_SELECTORS["title_input"]).input_value(timeout=15000)
                    check_title_guard(title, remote_title, allow_title_change=allow_title_change)
                    if allow_title_change and remote_title.strip() != title.strip():
                        page.locator(HAKO_SELECTORS["title_input"]).fill(title)
                    editor = page.locator(HAKO_SELECTORS["editor_prosemirror"]).first
                    editor.click()
                    page.keyboard.press("Control+A")
                    page.keyboard.insert_text(body_only)
                    if reason:
                        page.locator(HAKO_SELECTORS["reason_input"]).fill(reason)
                    page.get_by_role("button", name=HAKO_SELECTORS["submit_update_text"]).click()
                    page.wait_for_load_state("networkidle", timeout=30000)
                    # Mandatory post-submit readback BEFORE marking synced
                    page.goto(edit_url, wait_until="domcontentloaded", timeout=30000)
                    rb_title = page.locator(HAKO_SELECTORS["title_input"]).input_value(timeout=15000).strip()
                    rb_body = page.locator(HAKO_SELECTORS["editor_prosemirror"]).first.inner_text(timeout=15000).strip()
                    norm_want_body = re.sub(r"\s+", " ", body_only).strip()
                    norm_got_body = re.sub(r"\s+", " ", rb_body).strip()
                    if rb_title == title.strip() and norm_got_body == norm_want_body:
                        entry["content_sha256"] = op["content_sha256"]
                        entry["sync_status"] = "synced"
                        entry["last_synced_at"] = c.utc_now_iso()
                        save_hako_ledger(novel_dir, ledger)
                        results.append({"chapter_num": ch_num, "status": "UPDATED_READBACK_VERIFIED", "chapter_id": cid})
                    else:
                        results.append(
                            {
                                "chapter_num": ch_num,
                                "status": "UPDATE_READBACK_UNVERIFIED",
                                "chapter_id": cid,
                                "readback_title_matched": rb_title == title.strip(),
                                "readback_body_matched": norm_got_body == norm_want_body,
                            }
                        )
                elif action == "CREATE":
                    ndiff = op.get("note_diff") or {}
                    if any(bool(ndiff.get(k)) for k in ("added", "edited", "deleted", "moved")):
                        raise HakoPublishError(
                            c.EXIT_GATE_BLOCKED,
                            "HAKO_NOTE_CRUD_CANARY_REQUIRED",
                            f"Chapter {ch_num} has inline notes; refusing CREATE without verified note-modal CRUD.",
                        )
                    book_id = str(ledger.get("book_id") or "").strip()
                    if not book_id:
                        raise HakoPublishError(c.EXIT_USAGE, "HAKO_BOOK_ID_REQUIRED", "CREATE requires ledger.book_id.")
                    create_url = HAKO_SELECTORS["create_url_tpl"].format(base_url=base_url, book_id=book_id)
                    page.goto(create_url, wait_until="domcontentloaded", timeout=30000)
                    page.locator(HAKO_SELECTORS["title_input"]).fill(title)
                    editor = page.locator(HAKO_SELECTORS["editor_prosemirror"]).first
                    editor.click()
                    page.keyboard.insert_text(body_only)
                    page.get_by_role("button", name=HAKO_SELECTORS["submit_create_text"]).click()
                    page.wait_for_load_state("networkidle", timeout=30000)
                    m_cid = re.search(r"/c(\d+)", page.url)
                    if m_cid:
                        new_cid = m_cid.group(1)
                        edit_url = HAKO_SELECTORS["edit_url_tpl"].format(base_url=base_url, chapter_id=new_cid)
                        page.goto(edit_url, wait_until="domcontentloaded", timeout=30000)
                        rb_title = page.locator(HAKO_SELECTORS["title_input"]).input_value(timeout=15000).strip()
                        rb_body = page.locator(HAKO_SELECTORS["editor_prosemirror"]).first.inner_text(timeout=15000).strip()
                        if rb_title == title.strip() and re.sub(r"\s+", " ", rb_body).strip() == re.sub(r"\s+", " ", body_only).strip():
                            entry["chapter_id"] = new_cid
                            entry["url"] = page.url
                            entry["content_sha256"] = op["content_sha256"]
                            entry["sync_status"] = "synced"
                            entry["last_synced_at"] = c.utc_now_iso()
                            save_hako_ledger(novel_dir, ledger)
                            results.append({"chapter_num": ch_num, "status": "CREATED_READBACK_VERIFIED", "chapter_id": new_cid})
                        else:
                            entry["chapter_id"] = new_cid
                            save_hako_ledger(novel_dir, ledger)
                            results.append({"chapter_num": ch_num, "status": "CREATE_READBACK_UNVERIFIED", "chapter_id": new_cid})
                    else:
                        results.append({"chapter_num": ch_num, "status": "UNKNOWN_SUBMIT_PENDING_RECONCILE"})
        finally:
            ctx.close()
    any_unverified = any(
        r.get("status") in {"UNKNOWN_SUBMIT_PENDING_RECONCILE", "UPDATE_READBACK_UNVERIFIED", "CREATE_READBACK_UNVERIFIED"}
        for r in results
    )
    return {
        "status": "PARTIAL_UNKNOWN_SUBMIT" if any_unverified else "OK",
        "operation": "publish.hako.sync",
        "applied": results,
    }


def build_parser() -> c.UNTWArgumentParser:
    p = c.UNTWArgumentParser(prog="publish", description="UNTW Pluggable Hako Publisher Adapter (clean-room stdlib + optional Playwright)")
    p.add_argument("--workspace", default=None)
    p.add_argument("--json", action="store_true")
    sub = p.add_subparsers(dest="subcommand", required=True)

    sp_doc = sub.add_parser("doctor")
    sp_doc.add_argument("--workspace", default=argparse.SUPPRESS)
    sp_doc.add_argument("--json", action="store_true", default=argparse.SUPPRESS)

    sp_sync = sub.add_parser("sync")
    sp_sync.add_argument("--workspace", default=argparse.SUPPRESS)
    sp_sync.add_argument("--json", action="store_true", default=argparse.SUPPRESS)
    sp_sync.add_argument("--novel", required=True)
    sp_sync.add_argument("--batch", required=True)
    sp_sync.add_argument("--chapters", default=None)
    sp_sync.add_argument("--allow-title-change", action="store_true")
    sp_sync.add_argument("--max-note-chars", type=int, default=None)
    sp_sync.add_argument("--apply", action="store_true", help="Execute live browser writes (requires Group D consent, Playwright, and --canary-confirmed)")
    sp_sync.add_argument("--canary-confirmed", action="store_true", help="Confirm live write canary passed for the 3 P2a write-only unknowns")

    sp_bun = sub.add_parser("export-bundle")
    sp_bun.add_argument("--workspace", default=argparse.SUPPRESS)
    sp_bun.add_argument("--json", action="store_true", default=argparse.SUPPRESS)
    sp_bun.add_argument("--novel", required=True)
    sp_bun.add_argument("--batch", required=True)
    sp_bun.add_argument("--chapters", default=None)
    sp_bun.add_argument("--out-dir", required=True)
    sp_bun.add_argument("--note-mode", choices=["keep", "endnotes", "strip"], default="keep")

    sp_del = sub.add_parser("plan-delete")
    sp_del.add_argument("--workspace", default=argparse.SUPPRESS)
    sp_del.add_argument("--json", action="store_true", default=argparse.SUPPRESS)
    sp_del.add_argument("--novel", required=True)
    sp_del.add_argument("--chapters", required=True)
    sp_del.add_argument("--volume-total-chapters", type=int, default=None)
    sp_del.add_argument("--volume-url", default=None)
    sp_del.add_argument("--reason", default="")

    return p


def _dispatch(argv: list[str] | None) -> tuple[int, dict[str, Any], bool]:
    # Support optional leading 'hako' adapter token: `untw.py publish hako doctor` or `untw.py publish doctor`
    clean_argv = list(argv or [])
    if "--target" in clean_argv:
        ti = clean_argv.index("--target")
        if ti + 1 < len(clean_argv):
            tgt_name = clean_argv[ti + 1]
            if tgt_name != "hako":
                raise HakoPublishError(c.EXIT_USAGE, "UNSUPPORTED_PUBLISHER_TARGET", f"Unsupported publisher target: {tgt_name!r}")
            del clean_argv[ti : ti + 2]
    if clean_argv and clean_argv[0] == "hako":
        clean_argv = clean_argv[1:]
    parser = build_parser()
    args = parser.parse_args(clean_argv)
    workspace = c.resolve_workspace(args.workspace)
    as_json = bool(getattr(args, "json", False))
    adapter = HakoPublisherAdapter()

    if args.subcommand == "doctor":
        return c.EXIT_OK, adapter.doctor(workspace), as_json

    if args.subcommand == "export-bundle":
        novel_id = args.novel
        batch_id = args.batch
        chapters = _load_chapters_from_reader(workspace, novel_id, batch_id, args.chapters)
        out_dir = Path(args.out_dir).resolve()
        _res = export_publish_bundle(
            workspace,
            novel_id=novel_id,
            batch_id=batch_id,
            chapters=chapters,
            out_dir=out_dir,
            note_mode=args.note_mode,
        )
        return c.EXIT_OK, _res, as_json

    if args.subcommand == "plan-delete":
        novel_id = args.novel
        novel_dir = c.get_novel_dir(workspace, novel_id)
        cfg = load_hako_config(workspace)
        ledger = load_hako_ledger(novel_dir, novel_id=novel_id, base_url=cfg["base_url"])
        chs = c.parse_chapter_selection(args.chapters)
        targets = []
        for ch_num in chs:
            entry = (ledger.get("chapters") or {}).get(str(ch_num)) or {}
            targets.append(
                {
                    "chapter_num": ch_num,
                    "chapter_id": entry.get("chapter_id") or "",
                    "title": entry.get("title") or f"Chương {ch_num}",
                    "url": entry.get("url") or f"{cfg['base_url']}/truyen/0/c{entry.get('chapter_id') or 0}",
                    "published_at": entry.get("published_at"),
                }
            )
        plan = adapter.plan_delete(
            targets,
            volume_total_chapters=args.volume_total_chapters,
            volume_url=args.volume_url,
            reason=args.reason,
            base_url=cfg["base_url"],
        )
        return c.EXIT_OK, {"status": "OK", "operation": "publish.hako.plan-delete", **plan.to_dict()}, as_json

    if args.subcommand == "sync":
        novel_id = args.novel
        batch_id = args.batch
        if not args.apply:
            chapters = _load_chapters_from_reader(workspace, novel_id, batch_id, args.chapters)
            plan = adapter.plan_sync(
                workspace,
                novel_id=novel_id,
                chapters=chapters,
                allow_title_change=bool(args.allow_title_change),
                max_note_chars=args.max_note_chars,
            )
            return c.EXIT_OK, {"status": "DRY_RUN", "operation": "publish.hako.sync", **plan.to_dict()}, as_json
        # Verify egress consent FIRST and parse/plan/submit strictly from those EXACT verified bytes (zero TOCTOU!)
        batch_dir = c.get_batch_dir(c.get_novel_dir(workspace, novel_id), batch_id)
        reader_path = batch_dir / "Reader_CURRENT.txt"
        consent_info = check_hako_egress_consent(workspace, novel_id=novel_id, target_files=[reader_path])
        verified_reader_bytes = consent_info["verified_bytes_by_path"][Path(os.path.realpath(str(reader_path)))]
        chapters = _load_chapters_from_reader(
            workspace,
            novel_id,
            batch_id,
            args.chapters,
            reader_bytes_override=verified_reader_bytes,
        )
        plan = adapter.plan_sync(
            workspace,
            novel_id=novel_id,
            chapters=chapters,
            allow_title_change=bool(args.allow_title_change),
            max_note_chars=args.max_note_chars,
        )
        require_playwright_or_fail()
        if not args.canary_confirmed:
            raise HakoPublishError(
                c.EXIT_GATE_BLOCKED,
                "HAKO_WRITE_CANARY_REQUIRED",
                (
                    "Live Hako write blocked (fail-closed) until 1-chapter live canary verifies "
                    f"{list(UNVERIFIED_WRITE_UNKNOWNS)}. Re-run with --canary-confirmed once verified."
                ),
            )
        _sync_res = _execute_hako_playwright_sync(
            workspace,
            novel_id=novel_id,
            plan=plan,
            chapters_by_num={int(c_item["chapter_num"]): c_item for c_item in chapters},
            allow_title_change=bool(args.allow_title_change),
        )
        return c.EXIT_OK, _sync_res, as_json

    raise HakoPublishError(c.EXIT_USAGE, "UNKNOWN_SUBCOMMAND", f"Unknown publish subcommand: {args.subcommand}")


def main(argv: list[str] | None = None) -> int:
    return c.run_cli_main(_dispatch, argv)


if __name__ == "__main__":
    sys.exit(main())
