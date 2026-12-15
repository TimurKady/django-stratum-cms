# -*- coding: utf-8 -*-
"""
Web Site Request Context Service

Version: 1.0.0
Author: Timur Kady
email: kadyevtr@yandex.com
"""

from __future__ import annotations

from django.conf import settings

from cms.models import WebPage


class RequestContextResolver:
    """Resolve request-bound context values for the website."""

    def __init__(self, request) -> None:
        """Store the request for context resolution."""
        self.request = request

    def resolve_lang(self) -> str:
        """Resolve the language code for the current request."""
        lang = getattr(self.request, "LANGUAGE_CODE", None) or getattr(self.request, "lang", None)
        if lang:
            return lang[:2]
        return getattr(settings, "LANGUAGE_CODE", "en")[:2]

    def resolve_current_page(self, lang: str) -> WebPage | None:
        """Resolve the current page for the request path and language."""
        preview_page = getattr(self.request, "website_preview_page", None)
        if preview_page is not None:
            return preview_page
        resolved_page = getattr(self.request, "website_current_page", None)
        if resolved_page is not None:
            return resolved_page
        request_path = self.request.path or ""
        lang_prefix = f"/{lang[:2]}/"
        if not request_path.startswith(lang_prefix):
            return None
        tree_path = request_path[len(lang_prefix):].strip("/")
        from cms.services.site_context import request_binding, resolve_public_page
        from django.urls import resolve, Resolver404
        try:
            match = resolve(self.request.path_info, urlconf=getattr(self.request, "urlconf", None))
        except Resolver404:
            match = None
        if match and match.view_name == "cms:page-view":
            binding = request_binding(self.request)
            if binding.canonical_host:
                return resolve_public_page(self.request, tree_path, lang)
        root_slug = getattr(self.request, "website_forced_menu_root_slug", None) or lang[:2]
        normalized_root_slug = str(root_slug or "").strip("/")
        if normalized_root_slug and tree_path == normalized_root_slug:
            tree_path = ""
        elif normalized_root_slug and tree_path.startswith(f"{normalized_root_slug}/"):
            tree_path = tree_path[len(normalized_root_slug) + 1 :]
        return WebPage.get_by_url(tree_path, root_slug=root_slug, unbound_only=True)


class LangFromKwargsMixin:
    """Populate request language fields from view kwargs."""

    def dispatch(self, request, *args, **kwargs):
        """Attach language fields to the incoming request."""
        lang = kwargs.get("lang")
        if lang:
            request.lang = lang
            request.LANGUAGE_CODE = lang
        self._lang = lang or getattr(request, "lang", None) or getattr(request, "LANGUAGE_CODE", None)
        return super().dispatch(request, *args, **kwargs)

    def get_lang(self) -> str:
        """Return the resolved two-letter language code."""
        lang = getattr(self, "_lang", None) or getattr(self.request, "lang", None) # pyright: ignore[reportAttributeAccessIssue]
        lang = lang or getattr(self.request, "LANGUAGE_CODE", None) # pyright: ignore[reportAttributeAccessIssue]
        if lang:
            return lang[:2]
        return getattr(settings, "LANGUAGE_CODE", "en")[:2]

    def get_lang_kwargs(self) -> dict:
        """Return language kwargs for URL reversing."""
        return {"lang": self.get_lang()}


class SiteGlobalsOverrideMixin:
    """Attach website context overrides and menu providers to a request."""

    website_context_overrides = None
    website_menu_providers = None

    def dispatch(self, request, *args, **kwargs):
        """Attach override dictionaries to the incoming request."""
        if self.website_context_overrides:
            request.website_context_overrides = dict(self.website_context_overrides)
        if self.website_menu_providers:
            request.website_menu_providers = dict(self.website_menu_providers)
        return super().dispatch(request, *args, **kwargs)

# The End

