# -*- coding: utf-8 -*-
"""
Website page cache policy service.

Version: 1.0.0
Author: Timur Kady
email: kadyevtr@yandex.com
"""

from __future__ import annotations

from django.conf import settings
from django.http import HttpRequest
from cms.access import is_public_page
from cms.conf import private_roots
from cms.models import WebPage


class WebsitePageCachePolicy:
    """Determine if page-level cache operations are allowed for a specific request context."""

    DYNAMIC_BLOCK_TEMPLATES = frozenset({"plans.html", "deployments.html"})

    def __init__(self) -> None:
        """Initialize policy configuration from project settings."""
        configured_roots = getattr(settings, "WEBSITE_NON_CACHEABLE_ROOTS", private_roots())
        self.non_cacheable_roots = self._normalize_roots(configured_roots)

    def is_cache_allowed(self, page: WebPage, request: HttpRequest, lang: str) -> bool:
        """Share only anonymous, cookie-free HTML from entirely public page trees."""
        if not is_public_page(page):
            return False
        if getattr(getattr(request, "user", None), "is_authenticated", False) or request.COOKIES:
            return False
        root_slug = self.resolve_root_slug(page=page, request=request, lang=lang)
        if root_slug in self.non_cacheable_roots:
            return False
        return not page.blocks.filter(is_active=True, template__in=self.DYNAMIC_BLOCK_TEMPLATES).exists()

    def resolve_root_slug(self, *, page: WebPage, request: HttpRequest, lang: str) -> str:
        """Resolve root slug using page tree first, then request path fallback."""
        site = getattr(request, "website_site_context", None)
        if site is not None and getattr(request, "website_current_page", None) is page:
            root_slug = (site.root_slug or "").strip().lower()
            return root_slug or self._extract_root_slug_from_path(path=getattr(request, "path", ""), lang=lang)
        page_root = getattr(page, "get_root", None)
        if callable(page_root):
            root = page_root()
            root_slug = (getattr(root, "slug", "") or "").strip().lower()
            if root_slug:
                return root_slug

        return self._extract_root_slug_from_path(path=getattr(request, "path", ""), lang=lang)

    def _normalize_roots(self, roots) -> set[str]:
        normalized_roots = {
            str(root).strip().lower()
            for root in roots
            if str(root).strip()
        }
        return normalized_roots

    def _extract_root_slug_from_path(self, *, path: str, lang: str) -> str:
        segments = [segment for segment in (path or "").strip("/").split("/") if segment]
        if not segments:
            return ""

        normalized_lang = (lang or "").strip().lower()[:2]
        if segments[0].lower() == normalized_lang:
            segments = segments[1:]

        if not segments:
            return ""

        return segments[0].lower()


#TheEnd

