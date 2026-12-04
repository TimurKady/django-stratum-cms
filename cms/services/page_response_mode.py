# -*- coding: utf-8 -*-
"""
Website page response mode resolver.

Version: 1.0.0
Author: Timur Kady
email: kadyevtr@yandex.com
"""

from __future__ import annotations

from django.conf import settings
from django.http import HttpRequest

from cms.conf import private_roots
from cms.models import WebPage


class WebsitePageResponseModeResolver:
    """Resolve explicit response mode for page requests."""

    CMS_BLOCK_PAGE = "cms_block_page"
    VIEW_DRIVEN_PAGE = "view_driven_page"
    SUPPORTED_MODES = {CMS_BLOCK_PAGE, VIEW_DRIVEN_PAGE}

    def __init__(self) -> None:
        """Initialize resolver configuration from project settings."""
        configured_roots = getattr(settings, "WEBSITE_VIEW_DRIVEN_ROOTS", private_roots())
        self.view_driven_roots = self._normalize_roots(configured_roots)

    def resolve_mode(self, *, page: WebPage, request: HttpRequest, root_slug: str) -> str:
        """Resolve response mode using explicit metadata first, then root namespace policy."""
        metadata_mode = self._read_mode_from_page_metadata(page=page)
        if metadata_mode:
            return metadata_mode

        if self._is_view_driven_root(root_slug=root_slug, request=request):
            return self.VIEW_DRIVEN_PAGE

        return self.CMS_BLOCK_PAGE

    def _read_mode_from_page_metadata(self, *, page: WebPage) -> str | None:
        assets = getattr(page, "assets", None)
        if not isinstance(assets, dict):
            return None

        raw_mode = str(assets.get("page_mode", "")).strip().lower()
        if raw_mode in self.SUPPORTED_MODES:
            return raw_mode

        return None

    def _is_view_driven_root(self, *, root_slug: str, request: HttpRequest) -> bool:
        normalized_root = str(root_slug).strip().lower()
        if normalized_root in self.view_driven_roots:
            return True

        return self._extract_root_slug_from_path(path=getattr(request, "path", "")) in self.view_driven_roots

    def _normalize_roots(self, roots) -> set[str]:
        normalized_roots = {
            str(root).strip().lower()
            for root in roots
            if str(root).strip()
        }
        return normalized_roots

    def _extract_root_slug_from_path(self, *, path: str) -> str:
        segments = [segment for segment in (path or "").strip("/").split("/") if segment]
        if len(segments) < 2:
            return ""
        return segments[1].lower()


#TheEnd

