"""Abstract base contract for pluggable UNTW publisher adapters (clean-room AGPL-3.0-only)."""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any


@dataclass(frozen=True)
class NoteDiffPlan:
    chapter_num: int
    preserved: list[dict[str, Any]] = field(default_factory=list)
    moved: list[dict[str, Any]] = field(default_factory=list)
    edited: list[dict[str, Any]] = field(default_factory=list)
    added: list[dict[str, Any]] = field(default_factory=list)
    deleted: list[dict[str, Any]] = field(default_factory=list)
    orphan_created_count: int = 0

    def to_dict(self) -> dict[str, Any]:
        return {
            "chapter_num": self.chapter_num,
            "preserved": self.preserved,
            "moved": self.moved,
            "edited": self.edited,
            "added": self.added,
            "deleted": self.deleted,
            "orphan_created_count": self.orphan_created_count,
            "create_count": len(self.added),
            "reuse_count": len(self.preserved) + len(self.moved) + len(self.edited),
        }


@dataclass(frozen=True)
class SyncPlan:
    adapter_name: str
    novel_id: str
    base_url: str
    dry_run: bool
    operations: list[dict[str, Any]] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "adapter": self.adapter_name,
            "novel_id": self.novel_id,
            "base_url": self.base_url,
            "dry_run": self.dry_run,
            "operation_count": len(self.operations),
            "operations": self.operations,
            "warnings": self.warnings,
        }


@dataclass(frozen=True)
class DeletePlan:
    adapter_name: str
    action: str
    comment_count: int
    deletes_whole_volume: bool
    target_chapters: list[int]
    comments: list[dict[str, Any]] = field(default_factory=list)
    direct_delete_targets: list[dict[str, Any]] = field(default_factory=list)
    result_state_on_apply: str = "deleted"

    def to_dict(self) -> dict[str, Any]:
        return {
            "adapter": self.adapter_name,
            "action": self.action,
            "comment_count": self.comment_count,
            "deletes_whole_volume": self.deletes_whole_volume,
            "target_chapters": self.target_chapters,
            "comments": self.comments,
            "direct_delete_targets": self.direct_delete_targets,
            "result_state_on_apply": self.result_state_on_apply,
        }


@dataclass(frozen=True)
class RemoteEditHunk:
    """Single before/after hunk anchored strictly to remote editor content."""

    before: str
    after: str
    before_context: str = ""
    after_context: str = ""
    local_left_len: int = 0
    local_right_len: int = 0
    local_context_unique: bool = False

    def to_dict(self) -> dict[str, Any]:
        return {
            "before": self.before,
            "after": self.after,
            "before_context": self.before_context,
            "after_context": self.after_context,
            "local_left_len": self.local_left_len,
            "local_right_len": self.local_right_len,
            "local_context_unique": self.local_context_unique,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> RemoteEditHunk:
        return cls(
            before=str(data.get("before", "")),
            after=str(data.get("after", "")),
            before_context=str(data.get("before_context", "")),
            after_context=str(data.get("after_context", "")),
            local_left_len=int(data.get("local_left_len", 0)),
            local_right_len=int(data.get("local_right_len", 0)),
            local_context_unique=bool(data.get("local_context_unique", False)),
        )


@dataclass(frozen=True)
class RemoteEditDelta:
    """Latest verified remote edit delta for a single remote chapter (zero full-text storage)."""

    adapter_name: str
    site: str
    series_id: str
    book_id: str
    chapter_id: str
    chapter_num: int | None = None
    category: str = ""
    source_op: str = "sync"
    run_id: str = ""
    reason: str = ""
    before_sha256: str = ""
    after_sha256: str = ""
    title_before: str | None = None
    title_after: str | None = None
    complete_before: str | None = None
    complete_after: str | None = None
    hunks: list[dict[str, Any]] = field(default_factory=list)
    recorded_at: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "schema_version": 1,
            "adapter": self.adapter_name,
            "site": self.site,
            "series_id": self.series_id,
            "book_id": self.book_id,
            "chapter_id": self.chapter_id,
            "chapter_num": self.chapter_num,
            "category": self.category,
            "source_op": self.source_op,
            "run_id": self.run_id,
            "reason": self.reason,
            "before_sha256": self.before_sha256,
            "after_sha256": self.after_sha256,
            "title_before": self.title_before,
            "title_after": self.title_after,
            "complete_before": self.complete_before,
            "complete_after": self.complete_after,
            "hunks": [dict(h) for h in self.hunks],
            "recorded_at": self.recorded_at,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> RemoteEditDelta:
        return cls(
            adapter_name=str(data.get("adapter") or data.get("adapter_name") or "base"),
            site=str(data.get("site", "")),
            series_id=str(data.get("series_id", "")),
            book_id=str(data.get("book_id", "")),
            chapter_id=str(data.get("chapter_id", "")),
            chapter_num=data.get("chapter_num"),
            category=str(data.get("category", "")),
            source_op=str(data.get("source_op", "sync")),
            run_id=str(data.get("run_id", "")),
            reason=str(data.get("reason", "")),
            before_sha256=str(data.get("before_sha256", "")),
            after_sha256=str(data.get("after_sha256", "")),
            title_before=data.get("title_before"),
            title_after=data.get("title_after"),
            complete_before=data.get("complete_before"),
            complete_after=data.get("complete_after"),
            hunks=[RemoteEditHunk.from_dict(h).to_dict() for h in (data.get("hunks") or [])],
            recorded_at=str(data.get("recorded_at", "")),
        )


@dataclass(frozen=True)
class RemoteUndoPlan:
    """Surgical undo plan evaluated against the live remote chapter content."""

    adapter_name: str
    chapter_id: str
    status: str
    live_sha256: str
    delta_after_sha256: str
    preserved_intervening_edits: bool
    reversible_hunks: list[dict[str, Any]] = field(default_factory=list)
    already_reverted_hunks: list[dict[str, Any]] = field(default_factory=list)
    ambiguous_hunks: list[dict[str, Any]] = field(default_factory=list)
    modified_hunks: list[dict[str, Any]] = field(default_factory=list)
    title_action: dict[str, Any] | None = None
    complete_action: dict[str, Any] | None = None
    candidate_row: dict[str, str] | None = None
    candidate_sha256: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "adapter": self.adapter_name,
            "chapter_id": self.chapter_id,
            "status": self.status,
            "live_sha256": self.live_sha256,
            "delta_after_sha256": self.delta_after_sha256,
            "preserved_intervening_edits": self.preserved_intervening_edits,
            "reversible_count": len(self.reversible_hunks),
            "already_reverted_count": len(self.already_reverted_hunks),
            "ambiguous_count": len(self.ambiguous_hunks),
            "modified_count": len(self.modified_hunks),
            "reversible_hunks": self.reversible_hunks,
            "already_reverted_hunks": self.already_reverted_hunks,
            "ambiguous_hunks": self.ambiguous_hunks,
            "modified_hunks": self.modified_hunks,
            "title_action": self.title_action,
            "complete_action": self.complete_action,
            "candidate_sha256": self.candidate_sha256,
        }


class PublisherAdapter(ABC):
    """Base interface implemented by site-specific publishing adapters."""

    adapter_name: str = "base"

    @abstractmethod
    def doctor(self, workspace: Path) -> dict[str, Any]:
        """Inspect optional runtime dependencies and config health without network writes."""

    @abstractmethod
    def plan_sync(
        self,
        workspace: Path,
        *,
        novel_id: str,
        chapters: list[dict[str, Any]],
        allow_title_change: bool = False,
        max_note_chars: int | None = None,
    ) -> SyncPlan:
        """Compute deterministic dry-run publish/update plan against local ledger."""

    @abstractmethod
    def plan_delete(
        self,
        targets: list[dict[str, Any]],
        *,
        volume_total_chapters: int | None = None,
        volume_url: str | None = None,
        reason: str = "",
    ) -> DeletePlan:
        """Compute policy-compliant delete plan (direct vs consolidated mod request)."""
