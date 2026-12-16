# -*- coding: utf-8 -*-
"""
Website page HTML cache build service.

Version: 1.0.0
Author: Timur Kady
email: kadyevtr@yandex.com
"""

from __future__ import annotations

from collections.abc import Iterable
from copy import deepcopy

from django.conf import settings
from django.contrib.auth.middleware import AuthenticationMiddleware
from django.contrib.sessions.middleware import SessionMiddleware
from django.core.cache import cache
from django.db.models import Prefetch
from django.template import TemplateDoesNotExist
from django.template.loader import get_template, render_to_string
from django.test import RequestFactory
from cms.access import is_public_page
from cms.cache import MenuCacheKeyManager, PageCacheKeyManager
from cms.models import BlockItem, BlockItemI18n, PageBlock, PageBlockI18n, WebPage


class ItemProxy:
    """Template-safe OOP proxy for localized block item data."""

    def __init__(self, source: BlockItem, localized_data: dict[str, str | int | bool | None]) -> None:
        """Initialize proxy with source model and pre-resolved localized fields."""
        self._source = source
        self.pk = source.pk
        self.id = source.pk
        self.item_id = source.pk
        self.block_id = source.block_id
        self.template = getattr(source, "template", "")
        self.type = getattr(source, "type", "")
        self.order = source.position
        self.position = source.position
        self.is_active = source.is_active

        self.title = str(localized_data.get("title") or "")
        self.subtitle = str(localized_data.get("subtitle") or "")
        self.text = str(localized_data.get("text") or "")
        self.text_html = str(localized_data.get("text_html") or "")
        self.link_text = str(localized_data.get("link_text") or "")

    def __getattr__(self, field_name: str):
        """Fallback to original model attributes for template compatibility."""
        return getattr(self._source, field_name)


class ItemCollectionProxy:
    """Proxy collection matching Django related-manager access used in templates."""

    def __init__(self, items: list[ItemProxy]) -> None:
        """Initialize with already ordered item proxies."""
        self._items = items

    def all(self) -> list[ItemProxy]:
        """Return all item proxies preserving source ordering."""
        return self._items


class BlockProxy:
    """Template-safe OOP proxy for localized page block data."""

    def __init__(
        self,
        source: PageBlock,
        localized_data: dict[str, str | int | bool | dict | None],
        item_proxies: list[ItemProxy],
    ) -> None:
        """Initialize proxy with source model, localized fields, and localized items."""
        self._source = source
        self.pk = source.pk
        self.id = source.pk
        self.block_id = source.pk
        self.page_id = source.page_id
        self.template = source.template
        self.type = getattr(source, "type", source.template)
        self.order = source.position
        self.position = source.position
        self.is_active = source.is_active

        self.title = str(localized_data.get("title") or "")
        self.subtitle = str(localized_data.get("subtitle") or "")
        self.text = str(localized_data.get("text") or "")
        self.data = localized_data.get("data") if isinstance(localized_data.get("data"), dict) else {}

        self.items = ItemCollectionProxy(item_proxies)

    def __getattr__(self, field_name: str):
        """Fallback to original model attributes for template compatibility."""
        return getattr(self._source, field_name)


class WebPageTemplateResolver:
    """Resolve configured page templates into existing Django template paths."""

    def __init__(self) -> None:
        """Initialize template alias candidates for backwards-compatible page records."""
        self._alias_prefixes = ["website/pages/"]

    def resolve_template_name(self, template_name: str) -> str:
        """Return the first existing template path for the given configured page template name."""
        for candidate in self._build_candidates(template_name=template_name):
            if self._template_exists(template_name=candidate):
                return candidate
        raise TemplateDoesNotExist(template_name)

    def _build_candidates(self, *, template_name: str) -> list[str]:
        normalized_template_name = (template_name or "").strip()
        if not normalized_template_name:
            return []

        candidates = [normalized_template_name]
        if "/" not in normalized_template_name:
            for alias_prefix in self._alias_prefixes:
                candidates.append(f"{alias_prefix}{normalized_template_name}")
        return candidates

    def _template_exists(self, *, template_name: str) -> bool:
        try:
            get_template(template_name)
        except TemplateDoesNotExist:
            return False
        return True


class WebPageCacheBuilder:
    """Build and refresh rendered page HTML cache for localized website pages."""

    CACHE_TTL_SECONDS = 60 * 60 * 24

    def __init__(self) -> None:
        """Initialize immutable runtime dependencies for cache rebuild operations."""
        self.request_factory = RequestFactory()
        self.session_middleware = SessionMiddleware(self._noop_response)
        self.authentication_middleware = AuthenticationMiddleware(self._noop_response)
        self.default_language = getattr(settings, "LANGUAGE_CODE", "en")[:2].lower()
        self.request_host = self._resolve_request_host()
        self.template_resolver = WebPageTemplateResolver()

    def build_cache_key(self, page: WebPage, lang: str, user=None, *, site=None) -> str:
        """Return cache key including page, language, render revision, and access variant."""
        normalized_lang = (lang or self.default_language)[:2].lower()
        variant = PageCacheKeyManager.build_variant(user, page)
        from cms.services.site_context import context_for_page
        site = site or context_for_page(page)
        page_rev = WebPage.objects.values_list("render_rev", flat=True).get(pk=page.pk)
        menu_rev = MenuCacheKeyManager.get_revision()
        return f"website:page:public-v4:{site.root_id}:{site.revision}:{menu_rev}:{page.pk}:{normalized_lang}:{page_rev}:{variant}"

    def build_page_html(self, page: WebPage, lang: str, request=None) -> str:
        """Build localized HTML for one page-language pair and return rendered template content."""
        normalized_lang = (lang or self.default_language)[:2].lower()
        localized_blocks = self.load_localized_blocks(page, normalized_lang)
        resolved_template_name = self.template_resolver.resolve_template_name(page.template)
        template_request = request or self.fake_request(normalized_lang, page=page)
        from cms.services.site_context import context_for_page
        from cms.services.page_meta import build_page_meta, extract_description, template_page
        template_request.website_site_context = getattr(template_request, "website_site_context", None) or context_for_page(page)
        template_request.website_current_page = page
        meta = build_page_meta(page=page, site=template_request.website_site_context, lang=normalized_lang,
                               request=template_request, description=extract_description(localized_blocks))
        template_request.website_page_meta = meta
        context = {
            "page": template_page(page, meta),
            "page_meta": meta,
            "lang": normalized_lang,
            "title": page.title or getattr(page, "name", None) or page.slug or "",
            "blocks": localized_blocks,
        }
        context["preview_icon_font"] = getattr(template_request, "cms_preview_icon_font", None)
        return render_to_string(resolved_template_name, context, request=template_request)

    def load_localized_blocks(self, page: WebPage, lang: str) -> list:
        """Active blocks and items of a page, localized with the default-language fallback."""
        normalized_lang = lang
        blocks = self._load_page_blocks_with_items(page)
        block_ids = [block.pk for block in blocks]
        item_ids = [item.pk for block in blocks for item in block.items.all()]

        block_i18n_by_key = self._load_block_i18n_map(block_ids=block_ids, lang=normalized_lang)
        item_i18n_by_key = self._load_item_i18n_map(item_ids=item_ids, lang=normalized_lang)

        fallback_block_i18n_by_key = self._load_block_i18n_map(block_ids=block_ids, lang=self.default_language)
        fallback_item_i18n_by_key = self._load_item_i18n_map(item_ids=item_ids, lang=self.default_language)

        localized_blocks = self._apply_localizations(
            blocks=blocks,
            lang=normalized_lang,
            block_i18n_by_key=block_i18n_by_key,
            item_i18n_by_key=item_i18n_by_key,
            fallback_block_i18n_by_key=fallback_block_i18n_by_key,
            fallback_item_i18n_by_key=fallback_item_i18n_by_key,
        )
        return localized_blocks

    def rebuild_cache(self, page: WebPage, languages: Iterable[str], user=None) -> None:
        """Rebuild and store localized HTML cache entries for each language with a 24h TTL."""
        if not is_public_page(page) or getattr(user, "is_authenticated", False):
            return
        normalized_languages = self._normalize_languages(languages)
        from cms.services.site_context import context_for_page
        site = context_for_page(page)
        if site.canonical_host:
            normalized_languages = [lang for lang in normalized_languages if lang in site.languages]
        for lang in normalized_languages:
            cache_key = self.build_cache_key(page=page, lang=lang, user=user, site=site)
            request_path = self._build_page_request_path(page=page, lang=lang)
            request = self.fake_request(lang, user=user, path=request_path, page=page, site=site)
            from cms.services.cache_policy import WebsitePageCachePolicy
            from cms.services.page_response_mode import WebsitePageResponseModeResolver
            policy = WebsitePageCachePolicy()
            root_slug = policy.resolve_root_slug(page=page, request=request, lang=lang)
            if not policy.is_cache_allowed(page, request, lang) or WebsitePageResponseModeResolver().resolve_mode(page=page, request=request, root_slug=root_slug) == WebsitePageResponseModeResolver.VIEW_DRIVEN_PAGE:
                continue
            html = self.build_page_html(page=page, lang=lang, request=request)
            cache.set(cache_key, html, timeout=self.CACHE_TTL_SECONDS)

    def fake_request(self, lang: str, user=None, path: str | None = None, *, page=None, site=None):
        """Build a middleware-ready request object for safe template rendering context processing."""
        from cms.services.site_context import context_for_page, public_url
        site = site or context_for_page(page)
        host = site.canonical_host or getattr(settings, "CMS_LEGACY_HOST", None) or self.request_host
        path = path or (public_url(page, lang, site=site) if page else f"/{lang}/")
        request = self.request_factory.get(path, HTTP_HOST=host, secure=bool(site.canonical_host))
        request.website_site_context = site
        if page:
            request.website_current_page = page
        request.LANGUAGE_CODE = lang
        request.lang = lang
        self.session_middleware.process_request(request)
        self.authentication_middleware.process_request(request)
        if user is not None:
            request.user = user
        return request

    def _build_page_request_path(self, *, page: WebPage, lang: str) -> str:
        """Return a language-aware page path used while pre-rendering static cache HTML."""
        from cms.services.site_context import context_for_page, public_url
        site = context_for_page(page)
        if site.canonical_host:
            return public_url(page, lang, site=site)
        page_absolute_url = getattr(page, "get_absolute_url", lambda: "")()
        normalized_page_path = str(page_absolute_url or "").strip()
        if normalized_page_path in {"", "/"}:
            return f"/{lang}/"

        absolute_page_path = normalized_page_path if normalized_page_path.startswith("/") else f"/{normalized_page_path}"
        language_prefix = f"/{lang}/"
        if absolute_page_path == f"/{lang}" or absolute_page_path.startswith(language_prefix):
            return f"/{lang}/" if absolute_page_path == f"/{lang}" else absolute_page_path.rstrip("/") + "/"

        route_tail = absolute_page_path.strip("/")
        return f"/{lang}/{route_tail}/" if route_tail else f"/{lang}/"

    def _noop_response(self, request):
        """Return ``None`` to satisfy middleware call signatures for synthetic request hydration."""
        return None

    def _resolve_request_host(self) -> str:
        configured_hosts = getattr(settings, "ALLOWED_HOSTS", [])
        for host in configured_hosts:
            normalized_host = str(host or "").strip()
            if not normalized_host:
                continue
            if normalized_host == "*":
                continue
            return normalized_host
        return "localhost"

    def _load_page_blocks_with_items(self, page: WebPage) -> list[PageBlock]:
        items_queryset = BlockItem.objects.filter(is_active=True).order_by("position")
        return list(
            PageBlock.objects.filter(page=page, is_active=True)
            .order_by("position")
            .prefetch_related(Prefetch("items", queryset=items_queryset))
        )

    def _load_block_i18n_map(self, *, block_ids: list[int], lang: str) -> dict[tuple[int, str], PageBlockI18n]:
        if not block_ids:
            return {}
        localized_blocks = PageBlockI18n.objects.filter(block_id__in=block_ids, lang=lang)
        return {(entry.block_id, entry.lang): entry for entry in localized_blocks}

    def _load_item_i18n_map(self, *, item_ids: list[int], lang: str) -> dict[tuple[int, str], BlockItemI18n]:
        if not item_ids:
            return {}
        localized_items = BlockItemI18n.objects.filter(item_id__in=item_ids, lang=lang)
        return {(entry.item_id, entry.lang): entry for entry in localized_items}

    def _apply_localizations(
        self,
        *,
        blocks: list[PageBlock],
        lang: str,
        block_i18n_by_key: dict[tuple[int, str], PageBlockI18n],
        item_i18n_by_key: dict[tuple[int, str], BlockItemI18n],
        fallback_block_i18n_by_key: dict[tuple[int, str], PageBlockI18n],
        fallback_item_i18n_by_key: dict[tuple[int, str], BlockItemI18n],
    ) -> list[BlockProxy]:
        localized_blocks: list[BlockProxy] = []
        for block in blocks:
            target_block_i18n = block_i18n_by_key.get((block.pk, lang))
            default_block_i18n = fallback_block_i18n_by_key.get((block.pk, self.default_language))

            block_title = self._resolve_fallback_value(target_block_i18n, default_block_i18n, "title", block.title)
            block_subtitle = self._resolve_fallback_value(target_block_i18n, default_block_i18n, "subtitle", block.subtitle)
            block_text = self._resolve_fallback_value(target_block_i18n, default_block_i18n, "text", block.text)

            resolved_data = block.data if isinstance(block.data, dict) else {}
            if default_block_i18n and isinstance(default_block_i18n.data_json, dict):
                resolved_data = deepcopy(default_block_i18n.data_json)
            if target_block_i18n and isinstance(target_block_i18n.data_json, dict):
                resolved_data = deepcopy(target_block_i18n.data_json)

            localized_items: list[ItemProxy] = []
            for item in block.items.all():
                target_item_i18n = item_i18n_by_key.get((item.pk, lang))
                default_item_i18n = fallback_item_i18n_by_key.get((item.pk, self.default_language))

                localized_items.append(
                    ItemProxy(
                        source=item,
                        localized_data={
                            "title": self._resolve_fallback_value(target_item_i18n, default_item_i18n, "title", item.title),
                            "subtitle": self._resolve_fallback_value(
                                target_item_i18n,
                                default_item_i18n,
                                "subtitle",
                                item.subtitle,
                            ),
                            "text": self._resolve_fallback_value(target_item_i18n, default_item_i18n, "text", item.text),
                            "text_html": self._resolve_fallback_value(
                                target_item_i18n,
                                default_item_i18n,
                                "text_html",
                                item.text_html,
                            ),
                            "link_text": self._resolve_fallback_value(
                                target_item_i18n,
                                default_item_i18n,
                                "link_text",
                                item.link_text,
                            ),
                        },
                    )
                )

            localized_blocks.append(
                BlockProxy(
                    source=block,
                    localized_data={
                        "title": block_title,
                        "subtitle": block_subtitle,
                        "text": block_text,
                        "data": resolved_data,
                    },
                    item_proxies=localized_items,
                )
            )
        return localized_blocks

    def _resolve_fallback_value(self, target, fallback, field_name: str, source_value: str | None):
        localized_value = self._extract_filled_value(target, field_name)
        if localized_value is not None:
            return localized_value

        fallback_value = self._extract_filled_value(fallback, field_name)
        if fallback_value is not None:
            return fallback_value

        return source_value or ""

    def _extract_filled_value(self, source, field_name: str) -> str | None:
        if source is None:
            return None
        value = getattr(source, field_name, None)
        if isinstance(value, str) and value.strip():
            return value
        return None

    def _normalize_languages(self, languages: Iterable[str]) -> list[str]:
        normalized_languages: list[str] = []
        for language in languages:
            normalized_language = (language or "").strip().lower()[:2]
            if len(normalized_language) != 2 or not normalized_language.isalpha():
                continue
            if normalized_language in normalized_languages:
                continue
            normalized_languages.append(normalized_language)
        return normalized_languages or [self.default_language]

#TheEnd
