# -*- coding: utf-8 -*-
"""
Pages View

Version: 1.0.0
Author: Timur Kady
email: kadyevtr@yandex.com
"""

from __future__ import annotations

import logging

from django.conf import settings
from django.core.cache import cache
from django.core.exceptions import PermissionDenied
from django.http import Http404, HttpRequest, HttpResponse
from django.shortcuts import redirect
from django.utils.cache import add_never_cache_headers
from cms.access import can_view_page
from cms.models import WebPage
from cms.services.cache_builder import WebPageCacheBuilder
from cms.services.cache_policy import WebsitePageCachePolicy
from cms.services.page_response_mode import WebsitePageResponseModeResolver

logger = logging.getLogger(__name__)


class PageViewCacheOrchestrator:
    """Coordinate page HTML cache retrieval, rebuilds, and controlled runtime fallbacks."""

    def __init__(self) -> None:
        """Initialize cache and language dependencies for page-view request handling."""
        self.cache_builder = WebPageCacheBuilder()
        self.cache_policy = WebsitePageCachePolicy()
        self.mode_resolver = WebsitePageResponseModeResolver()
        self.default_language = getattr(settings, "LANGUAGE_CODE", "en")[:2].lower()

    def resolve_response(self, *, request: HttpRequest, page: WebPage, lang: str) -> HttpResponse:
        """Return response for explicit page mode using either cached CMS or runtime view rendering."""
        normalized_lang = self._normalize_language(lang)
        request_user = getattr(request, "user", None)
        root_slug = self.cache_policy.resolve_root_slug(page=page, request=request, lang=normalized_lang)
        page_mode = self.mode_resolver.resolve_mode(page=page, request=request, root_slug=root_slug)

        if page_mode == self.mode_resolver.VIEW_DRIVEN_PAGE:
            self._log_event(
                "view_driven_runtime_render",
                page=page,
                lang=normalized_lang,
                root_slug=root_slug,
                path=request.path,
            )
            response = self._render_view_driven_response(request=request, page=page, lang=normalized_lang)
            add_never_cache_headers(response)
            return response

        if not self.cache_policy.is_cache_allowed(page=page, request=request, lang=normalized_lang):
            self._log_event(
                "no_cache_namespace_bypass",
                page=page,
                lang=normalized_lang,
                root_slug=root_slug,
                path=request.path,
            )
            response = HttpResponse(self._render_runtime_html(request=request, page=page, lang=normalized_lang))
            add_never_cache_headers(response)
            return response

        from cms.services.site_context import site_for_request
        primary_cache_key = self.cache_builder.build_cache_key(page=page, lang=normalized_lang, user=request_user, site=site_for_request(request, page))
        cached_html = cache.get(primary_cache_key)
        if isinstance(cached_html, str):
            self._log_event("cache_hit", page=page, lang=normalized_lang, cache_key=primary_cache_key)
            return HttpResponse(cached_html)

        self._log_event("cache_miss", page=page, lang=normalized_lang, cache_key=primary_cache_key)
        self._rebuild_page_cache(page=page, lang=normalized_lang, user=request_user)

        cached_html = cache.get(primary_cache_key)
        if isinstance(cached_html, str):
            self._log_event("cache_hit_after_rebuild", page=page, lang=normalized_lang, cache_key=primary_cache_key)
            return HttpResponse(cached_html)

        fallback_html = self._load_fallback_html(page=page, requested_lang=normalized_lang, user=request_user)
        if fallback_html is not None:
            return HttpResponse(fallback_html)

        self._log_event("runtime_render_fallback", page=page, lang=normalized_lang, cache_key=primary_cache_key)
        return HttpResponse(self._render_runtime_html(request=request, page=page, lang=normalized_lang))

    def _normalize_language(self, lang: str | None) -> str:
        normalized_lang = (lang or "").strip().lower()[:2]
        if len(normalized_lang) == 2 and normalized_lang.isalpha():
            return normalized_lang
        return self.default_language

    def _rebuild_page_cache(self, *, page: WebPage, lang: str, user) -> None:
        """Rebuild cache for a specific language and access variant."""
        self._log_event("rebuild_start", page=page, lang=lang)
        self.cache_builder.rebuild_cache(page=page, languages=[lang], user=user)
        self._log_event("rebuild_end", page=page, lang=lang)

    def _load_fallback_html(self, *, page: WebPage, requested_lang: str, user) -> str | None:
        from cms.services.site_context import context_for_page
        if context_for_page(page).canonical_host:
            return None
        fallback_languages = [self.default_language]
        for fallback_lang in fallback_languages:
            if fallback_lang == requested_lang:
                continue

            fallback_cache_key = self.cache_builder.build_cache_key(page=page, lang=fallback_lang, user=user)
            cached_html = cache.get(fallback_cache_key)
            if isinstance(cached_html, str):
                self._log_event(
                    "fallback_cache_hit",
                    page=page,
                    lang=requested_lang,
                    cache_key=fallback_cache_key,
                    fallback_lang=fallback_lang,
                )
                return cached_html

            self._log_event(
                "fallback_cache_miss",
                page=page,
                lang=requested_lang,
                cache_key=fallback_cache_key,
                fallback_lang=fallback_lang,
            )
            self._rebuild_page_cache(page=page, lang=fallback_lang, user=user)
            cached_html = cache.get(fallback_cache_key)
            if isinstance(cached_html, str):
                self._log_event(
                    "fallback_cache_hit_after_rebuild",
                    page=page,
                    lang=requested_lang,
                    cache_key=fallback_cache_key,
                    fallback_lang=fallback_lang,
                )
                return cached_html

        return None

    def _render_runtime_html(self, *, request: HttpRequest, page: WebPage, lang: str) -> str:
        """Render HTML using the real request to preserve auth/session dependent template state."""
        return self.cache_builder.build_page_html(page=page, lang=lang, request=request)

    def _render_view_driven_response(self, *, request: HttpRequest, page: WebPage, lang: str) -> HttpResponse:
        """Render response through runtime view branch without using page HTML cache builder."""
        runtime_renderer = getattr(request, "website_runtime_renderer", None)
        if callable(runtime_renderer):
            response = runtime_renderer(request=request, page=page, lang=lang)
            if isinstance(response, HttpResponse):
                return response

        return HttpResponse(self._render_runtime_html(request=request, page=page, lang=lang))

    def _log_event(self, event: str, *, page: WebPage, lang: str, **payload: str) -> None:
        event_payload = {
            "event": event,
            "page_id": page.pk,
            "page_slug": page.slug,
            "lang": lang,
            **payload,
        }
        logger.info("page_view_cache_event", extra={"page_view_cache": event_payload})


class PageViewResolver:
    """Resolve request-level page state before delegating response generation."""

    LEGACY_BLOCKED_ROOTS = frozenset()

    def __init__(self) -> None:
        """Initialize view resolver dependencies."""
        self.cache_orchestrator = PageViewCacheOrchestrator()

    def handle_request(self, request: HttpRequest, lang: str, url: str = "") -> HttpResponse:
        """Resolve page from URL and return cached or fallback HTML response."""
        normalized_lang = self.cache_orchestrator._normalize_language(lang)
        request.lang = normalized_lang # pyright: ignore[reportAttributeAccessIssue]
        request.LANGUAGE_CODE = normalized_lang # pyright: ignore[reportAttributeAccessIssue]

        normalized_url = str(url or "").strip("/")
        if normalized_url:
            root_slug = normalized_url.split("/", 1)[0].strip().lower()
            if root_slug in self.LEGACY_BLOCKED_ROOTS:
                return self._not_found()

        from cms.services.site_context import resolve_public_page
        try:
            page = resolve_public_page(request, url, normalized_lang)
        except Http404:
            return self._not_found()
        if not page:
            return self._not_found()

        if not can_view_page(request, page):
            return self._not_found()

        request.website_forced_menu_root_slug = request.website_site_context.root_slug # pyright: ignore[reportAttributeAccessIssue]
        try:
            return self.cache_orchestrator.resolve_response(request=request, page=page, lang=normalized_lang)
        except (Http404, PermissionDenied):
            return self._not_found()

    @staticmethod
    def _not_found() -> HttpResponse:
        response = HttpResponse(status=404)
        add_never_cache_headers(response)
        return response


page_view_resolver = PageViewResolver()


def page_view(request: HttpRequest, lang: str, url: str = "") -> HttpResponse:
    """Render a page resolved by language and tree URL."""
    return page_view_resolver.handle_request(request=request, lang=lang, url=url)


def root_redirect_view(request: HttpRequest) -> HttpResponse:
    """Redirect root requests to the language-aware root."""
    from cms.services.site_context import request_binding
    site = request_binding(request)
    lang = getattr(request, "LANGUAGE_CODE", "en")[:2]
    if site.canonical_host and lang not in site.languages:
        lang = site.languages[0]
    return redirect(f"/{lang}/")


#TheEnd
