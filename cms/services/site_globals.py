# -*- coding: utf-8 -*-
"""
Web Site Context Services

Version: 1.0.0
Author: Timur Kady
email: kadyevtr@yandex.com
"""

from __future__ import annotations
import logging
from collections.abc import Callable, Iterable
import inspect
from urllib.parse import urlsplit

from django.core.cache import cache

from cms.models import Area, WebPage, WebPagePlacement
from cms.services.config import SiteConfigurationService
from cms.services.branding import image_type, image_url
from cms.services.menu_placements import MenuPlacementBuilder
from cms.services.menu_items import MenuItem
from cms.conf import private_roots
from cms.services.switcher import LanguageSwitcherService
from cms.services.request_context import RequestContextResolver
from cms.services.langs import LanguageResolver

logger = logging.getLogger(__name__)


class SiteGlobalsBuilder:
    """Build global site variables for templates."""

    cache_timeout = 120
    cache_key = "website:site_title"

    def __init__(self, request, *, sidebar_mode: str = "placements") -> None:
        """Store the request and dependencies for context building."""
        self.request = request
        self._resolver = RequestContextResolver(request)
        self.lang = self._resolver.resolve_lang()
        self.current_page = self._resolver.resolve_current_page(self.lang)
        from cms.services.site_context import site_for_request
        self.site = site_for_request(request, self.current_page)
        from cms.cache import MenuCacheKeyManager
        self.cache_key = f"website:site_title:{self.site.root_id}:{self.site.revision}:{MenuCacheKeyManager.get_revision()}"
        self.menu_root = self._resolve_menu_root()
        self.menu_root_id = getattr(self.menu_root, "pk", None)
        self.menu_builder = MenuPlacementBuilder(
            request,
            menu_root=self.menu_root,
            current_page=self.current_page,
            lang=self.lang,
            sidebar_mode=sidebar_mode,
        )
        self.config_service = SiteConfigurationService()
        self.menu_providers = self._resolve_menu_providers()
        self.context_overrides = self._resolve_context_overrides()

    def build(self) -> dict[str, object]:
        """Return the global template context."""
        menu_nav = self.menu_builder.get_menu_items(area=Area.NAV)
        context = {
            "site_title": self._get_site_title(),
            "public_branding": self._get_public_branding(),
            "menu_nav": menu_nav,
            "menu_sidebar": self.menu_builder.get_menu_items(area=Area.SIDEBAR),
            "menu_footer": self.menu_builder.get_menu_items(area=Area.FOOTER),
            "home_url": self._get_home_url(),
            "tree_home_url": self._get_tree_home_url(),
            "menu_root": self.menu_root,
            "menu_root_id": self.menu_root_id,
            "site_config": self._get_site_config(),
            "seo": self._get_seo_context(),
            "page_meta": self._get_page_meta(),
            "bootswatch_css_urls": self._get_bootswatch_css_urls(),
            "language_switcher": self._get_language_switcher_payload(),
            "language_switcher_disabled": self._is_language_switcher_disabled(),
            "navbar_auth_state_visible": self._is_private_space_request(),
            "contact_form": self._get_contact_form(),
        }
        return self._apply_overrides(context)

    def _get_contact_form(self) -> dict[str, object]:
        """Whether this site shows its contact form; only the fact and the endpoint, never the recipient."""
        if not self.site.config.contact_enabled or getattr(self.request, "website_maintenance", False):
            return {"enabled": False}
        from django.urls import NoReverseMatch, reverse
        from cms.contact import texts
        try:
            url = reverse("cms:contact", kwargs={"lang": self.lang})
        except NoReverseMatch:
            return {"enabled": False}
        return {"enabled": True, "url": url, **texts(self.lang, "loading", "load_error")}

    def _get_public_branding(self) -> dict[str, object]:
        config = self.site.config
        values = {key: image_url(path) for key, path in (("logo", config.logo), ("favicon", config.favicon)) if path}
        values["favicon_hidden"] = config.favicon == ""
        values["favicon_type"] = image_type(config.favicon)
        return values

    def _get_page_meta(self) -> dict[str, object] | None:
        """Automatic metadata of the current page; the renderer supplies the content description."""
        if self.current_page is None or getattr(self.request, "website_maintenance", False):
            return None
        meta = getattr(self.request, "website_page_meta", None)
        if meta is not None and meta.get("page_id") == self.current_page.pk and meta.get("lang") == self.lang:
            return meta
        from cms.services.page_meta import build_page_meta
        meta = build_page_meta(page=self.current_page, site=self.site, lang=self.lang, request=self.request)
        self.request.website_page_meta = meta
        return meta

    def _path_starts_with(self, segment: str) -> bool:
        """Return True when the request path first non-lang segment matches segment."""
        request_path = getattr(self.request, "path", "")
        if not isinstance(request_path, str):
            return False
        normalized_path = request_path.strip("/")
        if not normalized_path:
            return False
        path_parts = normalized_path.split("/")
        if len(path_parts[0]) == 2:
            path_parts = path_parts[1:]
        return bool(path_parts and path_parts[0] == segment)

    def build_footer_context(self) -> dict[str, object]:
        """Return a footer-only context payload for templates."""
        context = {
            "menu_footer": self.menu_builder.get_menu_items(area=Area.FOOTER),
            "menu_root": self.menu_root,
            "menu_root_id": self.menu_root_id,
            "site_config": self._get_site_config(),
            "seo": self._get_seo_context(),
            "bootswatch_css_urls": self._get_bootswatch_css_urls(),
            "language_switcher": self._get_language_switcher_payload(),
            "language_switcher_disabled": self._is_language_switcher_disabled(),
            "navbar_auth_state_visible": self._is_private_space_request(),
        }
        return self._apply_overrides(context)

    def _is_private_space_request(self) -> bool:
        """Return True when navbar may expose signed-in account state."""
        private_spaces = private_roots()
        current_space = getattr(self.request, "current_space", "")
        if isinstance(current_space, str) and current_space in private_spaces:
            return True
        menu_root_slug = getattr(self.menu_root, "slug", None)
        if isinstance(menu_root_slug, str) and menu_root_slug in private_spaces:
            return True
        return any(self._path_starts_with(space) for space in private_spaces)

    def _is_language_switcher_disabled(self) -> bool:
        """Return True when the current request is inside a locked space namespace."""
        locked_spaces = private_roots()
        current_space = getattr(self.request, "current_space", "")
        if isinstance(current_space, str) and current_space in locked_spaces:
            return True
        return any(self._path_starts_with(s) for s in locked_spaces)

    def _apply_overrides(self, context: dict[str, object]) -> dict[str, object]:
        """Apply menu provider updates then request context overrides."""
        context = self._apply_menu_providers(context)
        return self._apply_context_overrides(context)

    def _apply_menu_providers(self, context: dict[str, object]) -> dict[str, object]:
        """
        Apply menu providers with the following priority:
        1) Base context from SiteGlobalsBuilder.build()
        2) website_menu_providers replacements for menu_nav/menu_sidebar/menu_footer
        3) website_context_overrides update() as the final override
        """
        if not self.menu_providers:
            return context
        updated_context = dict(context)
        for key, provider in self._iter_menu_providers():
            if not callable(provider):
                continue
            payload = self._invoke_menu_provider(provider)
            updated_context[key] = self._normalize_provider_payload(payload)
        return updated_context

    def _apply_context_overrides(self, context: dict[str, object]) -> dict[str, object]:
        if not self.context_overrides:
            return context
        updated_context = dict(context)
        updated_context.update(self.context_overrides)
        return updated_context

    def _resolve_menu_providers(self) -> dict[str, Callable] | None:
        providers = getattr(self.request, "website_menu_providers", None)
        if isinstance(providers, dict):
            return providers
        return None

    def _resolve_context_overrides(self) -> dict[str, object] | None:
        overrides = getattr(self.request, "website_context_overrides", None)
        if isinstance(overrides, dict):
            return overrides
        return None

    def _iter_menu_providers(self) -> Iterable[tuple[str, Callable]]:
        allowed_keys = {"menu_nav", "menu_sidebar", "menu_footer"}
        for key, provider in self.menu_providers.items():
            if key in allowed_keys:
                yield key, provider

    def _invoke_menu_provider(self, provider: Callable) -> object:
        try:
            return provider(request=self.request, builder=self)
        except TypeError:
            return self._invoke_menu_provider_fallback(provider)

    def _invoke_menu_provider_fallback(self, provider: Callable) -> object:
        try:
            signature = inspect.signature(provider)
        except (TypeError, ValueError):
            return provider()
        if "builder" in signature.parameters:
            return provider(builder=self)
        return provider()

    def _normalize_provider_payload(self, payload: object) -> object:
        if callable(payload):
            payload = payload()
        if isinstance(payload, MenuItem):
            return payload.to_template_context()
        if isinstance(payload, list):
            return self._normalize_menu_item_collection(payload)
        return payload

    def _normalize_menu_item_collection(self, payload: list[object]) -> list[object]:
        normalized = []
        for item in payload:
            if isinstance(item, MenuItem):
                normalized.append(item.to_template_context())
            else:
                normalized.append(item)
        return normalized

    def _get_home_url(self) -> str:
        return f"/{self.lang}/"

    def _get_tree_home_url(self) -> str:
        if self.site.canonical_host:
            return f"/{self.lang}/"
        if not self.menu_root:
            return f"/{self.lang}/"
        if self.menu_root.redirect_to:
            return self.menu_builder.build_redirect_url(self.menu_root.redirect_to)
        page_path = self.menu_builder._build_relative_slug_path(self.menu_root)
        if not page_path:
            return f"/{self.lang}/"
        return f"/{self.lang}/{page_path}/"

    def _get_site_title(self) -> str:
        return self.site.config.title

    def _get_site_config(self):
        return self.site.config

    def _get_bootswatch_css_urls(self) -> dict[str, str]:
        config = self._get_site_config()
        return self.config_service.get_bootswatch_css_urls(config)

    def _get_seo_context(self) -> dict[str, object]:
        """Return template-ready SEO context, including normalized absolute URLs."""
        config = self._get_site_config()
        seo_config = self.config_service.get_seo_config(config)
        page_meta = self._get_page_meta()
        current_absolute_url = page_meta["canonical_url"] if page_meta else self._build_absolute_url(getattr(self.request, "path", "/") or "/")
        canonical_url = current_absolute_url
        alternate_links = self._build_alternate_links(seo_config["x_default_language"])
        resolved_description = page_meta["description"] if page_meta else seo_config["default_description"]

        structured_data = {
            "@context": "https://schema.org",
            "@type": "SoftwareApplication",
            "name": seo_config["brand_name"],
            "applicationCategory": "BusinessApplication",
            "operatingSystem": "Web",
            "url": canonical_url,
            "description": resolved_description,
        }

        return {
            **seo_config,
            "current_absolute_url": current_absolute_url,
            "canonical_url": canonical_url,
            "alternate_links": alternate_links,
            "structured_data_json": self.config_service.dumps_json(structured_data),
        }

    def _build_alternate_links(self, x_default_language: str) -> list[dict[str, str]]:
        switcher = self._get_language_switcher_payload()
        items = switcher.get("items", []) if isinstance(switcher, dict) else []
        if not items:
            return []

        links = []
        for item in items:
            url = item.get("url", "") if isinstance(item, dict) else ""
            code = item.get("code", "") if isinstance(item, dict) else ""
            if not isinstance(url, str) or not isinstance(code, str):
                continue
            links.append(
                {
                    "code": code.lower(),
                    "href": self._build_absolute_url(urlsplit(url).path or "/"),
                }
            )

        links.append(
            {
                "code": "x-default",
                "href": self._build_absolute_url(f"/{x_default_language}/"),
            }
        )
        return links

    def _build_absolute_url(self, path: str) -> str:
        normalized_path = path if path.startswith("/") else f"/{path}"
        if self.site.origin:
            return self.site.origin + normalized_path
        return self.request.build_absolute_uri(normalized_path)

    def _get_language_switcher_payload(self) -> dict[str, object]:
        """Return language-switcher context payload for navbar dropdowns."""
        if getattr(self.request, "website_disable_language_switcher", False):
            return {"enabled": False, "items": [], "current": ""}
        resolver = LanguageResolver()
        service = LanguageSwitcherService(self.request, self.site.languages)
        return service.build()

    def _resolve_menu_root(self) -> WebPage | None:
        if self.site.canonical_host:
            return WebPage.objects.filter(pk=self.site.root_id).first()
        forced_slug = getattr(self.request, "website_forced_menu_root_slug", None)
        from cms.access import page_access_chain
        if self.current_page:
            actual_root = page_access_chain(self.current_page)[-1]
            if not forced_slug or forced_slug == actual_root.slug:
                return actual_root
        if forced_slug:
            forced_root = WebPage.objects.filter(parent__isnull=True, slug=forced_slug).exclude(site_profile__canonical_host__isnull=False).first()
            if forced_root:
                return forced_root
        if self.current_page:
            return page_access_chain(self.current_page)[-1]
        placement = (
            WebPagePlacement.objects.select_related("page")
            .filter(area=Area.NAV, page__published=True)
            .order_by("page__pk")
            .first()
        )
        if placement and placement.page:
            root = page_access_chain(placement.page)[-1]
            from cms.models import SiteProfile
            if not SiteProfile.objects.filter(root_id=root.pk, canonical_host__isnull=False).exists():
                return root
        return WebPage.objects.filter(parent=None).exclude(site_profile__canonical_host__isnull=False).order_by("pk").first()


# The End
