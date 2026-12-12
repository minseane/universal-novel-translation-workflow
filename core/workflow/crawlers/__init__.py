"""Pluggable crawler adapters for UNTW (AGPL-3.0-only, clean-room stdlib)."""

from core.workflow.crawlers.base import CrawlChapter, CrawlPlan, CrawlVolume, CrawlerAdapter

__all__ = ["CrawlChapter", "CrawlPlan", "CrawlVolume", "CrawlerAdapter"]
