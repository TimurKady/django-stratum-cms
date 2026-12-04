# -*- coding: utf-8 -*-
"""
Website site configuration cache orchestration service.

Version: 1.0.0
Author: Timur Kady
email: kadyevtr@yandex.com
"""

from __future__ import annotations

from django.conf import settings
from django.core.cache import cache

from cms.cache import MenuCacheKeyManager, PageCacheKeyManager
from cms.models import SiteConfiguration, WebPage
from cms.services.cache_builder import WebPageCacheBuilder
from cms.services.cache_policy import WebsitePageCachePolicy
from cms.services.langs import LanguageResolver
from cms.services.site_globals import SiteGlobalsBuilder


class SiteConfigurationCacheOrchestrator:
    """Invalidate website cache layers and optionally rebuild page cache after config changes."""

    PAGE_CACHE_GLOB_PATTERN = "website:page:*"
    DEFAULT_REWARM_LIMIT = 100

    def __init__(self) -> None:
        """Initialize cache orchestration dependencies and feature flags."""
        self.cache_builder = WebPageCacheBuilder()
        self.cache_policy = WebsitePageCachePolicy()
        self.language_resolver = LanguageResolver()
        self.rewarm_enabled = bool(getattr(settings, "WEBSITE_REWARM_ON_SITE_CONFIGURATION_SAVE", False))
        self.rewarm_page_limit = int(getattr(settings, "WEBSITE_REWARM_PAGE_LIMIT", self.DEFAULT_REWARM_LIMIT))

    def invalidate_and_optionally_rewarm(self, config: SiteConfiguration) -> None:
        """Invalidate configuration-related caches and optionally rebuild cacheable page entries."""
        self.invalidate_page_cache_entries()
        self._invalidate_related_cache_revisions()
        if not self.rewarm_enabled:
            return
        self._rewarm_cache_for_published_pages(config)

    def invalidate_page_cache_entries(self) -> None:
        """Delete page cache keys by pattern with safe backend fallback."""
        scan_keys = getattr(cache, "keys", None)
        if callable(scan_keys):
            page_keys = scan_keys(self.PAGE_CACHE_GLOB_PATTERN)
            if page_keys:
                cache.delete_many(page_keys)
            return

        # Fallback for backends without key scanning support; this clears global cache namespace.
        cache.clear()

    def _invalidate_related_cache_revisions(self) -> None:
        """Refresh menu and global cache state affected by site configuration updates."""
        cache.delete("site_configuration")
        cache.delete(SiteGlobalsBuilder.cache_key)
        MenuCacheKeyManager.bump_revision()
        for page_id in WebPage.objects.values_list("pk", flat=True):
            PageCacheKeyManager.bump_render_revision_by_id(page_id)

    def _rewarm_cache_for_published_pages(self, config: SiteConfiguration) -> None:
        """Rebuild public cache for published pages and active languages within configured limits."""
        active_languages = self.language_resolver.parse_language_csv(getattr(config, "languages", ""))
        if not active_languages:
            return

        published_root_pages = WebPage.objects.filter(parent__isnull=True, published=True).order_by("pk")
        if self.rewarm_page_limit > 0:
            published_root_pages = published_root_pages[: self.rewarm_page_limit]

        for root_page in published_root_pages:
            if not self._is_page_cacheable_for_any_language(root_page, active_languages):
                continue
            self.cache_builder.rebuild_cache(page=root_page, languages=active_languages)

    def _is_page_cacheable_for_any_language(self, page: WebPage, languages: list[str]) -> bool:
        """Return True when page cache policy allows caching for at least one active language."""
        for language in languages:
            request = self.cache_builder.fake_request(language)
            if self.cache_policy.is_cache_allowed(page=page, request=request, lang=language):
                return True
        return False


#TheEnd

