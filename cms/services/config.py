# -*- coding: utf-8 -*-
"""
Web Site Configuration Services

Version: 1.0.0
Author: Timur Kady
email: kadyevtr@yandex.com
"""

from __future__ import annotations

import json
from collections.abc import Mapping

from cms.conf import default_brand_name
from cms.models import SiteConfiguration
from cms.themes import BootswatchThemeCatalog


BOOTSTRAP_DEFAULT_THEME = "b"


class SiteConfigurationService:
    """Resolve website-wide configuration payloads for templates."""

    def __init__(
        self,
        *,
        default_light_theme: str = BOOTSTRAP_DEFAULT_THEME,
        default_dark_theme: str = "darkly",
        bootswatch_base_path: str = "website/vendors/bootswatch",
    ) -> None:
        """Store fallback theme settings and local static base path."""
        self.default_light_theme = default_light_theme
        self.default_dark_theme = default_dark_theme
        self.bootswatch_base_path = bootswatch_base_path
        self._allowed_themes = set(BootswatchThemeCatalog.get_theme_slugs())

    def get_site_config(self) -> SiteConfiguration:
        """Return the singleton site configuration model instance."""
        return SiteConfiguration.get_solo()

    def get_bootswatch_css_urls(self, config: SiteConfiguration) -> dict[str, str | None]:
        """Return local light/dark Bootswatch CSS paths with safe defaults."""
        light_theme = self._resolve_theme_slug(
            candidate_slug=config.light_theme,
            fallback_slug=self.default_light_theme,
            mode="light",
        )
        dark_theme = self._resolve_theme_slug(
            candidate_slug=config.dark_theme,
            fallback_slug=self.default_dark_theme,
            mode="dark",
        )
        return {
            "light": self._build_theme_css_path(light_theme),
            "dark": self._build_theme_css_path(dark_theme),
        }

    def get_seo_config(self, config: SiteConfiguration) -> dict[str, str]:
        """Return normalized SEO values: the site's own values, or legacy singleton metadata."""
        if hasattr(config, "x_default_language"):
            return {
                "brand_name": config.brand_name or config.site_name or default_brand_name(),
                "default_description": config.default_description or "",
                "x_default_language": self._normalize_language_code(config.x_default_language, default="en"),
            }
        metadata = config.metadata if isinstance(config.metadata, Mapping) else {}
        seo_metadata = metadata.get("seo", {})
        if not isinstance(seo_metadata, Mapping):
            seo_metadata = {}

        brand_name = self._normalize_string(seo_metadata.get("brand_name"), default=default_brand_name())
        default_description = self._normalize_string(seo_metadata.get("default_description"), default="")
        overrides = getattr(config, "overrides", ())
        if "brand_name" in overrides:
            brand_name = seo_metadata["brand_name"]
        if "default_description" in overrides:
            default_description = seo_metadata["default_description"]
        x_default_language = self._normalize_language_code(
            seo_metadata.get("x_default_language"),
            default="en",
        )

        return {
            "brand_name": brand_name,
            "default_description": default_description,
            "x_default_language": x_default_language,
        }

    def dumps_json(self, payload: dict) -> str:
        """Serialize JSON-LD payloads safely for direct template rendering."""
        return (
            json.dumps(payload, ensure_ascii=False)
            .replace("<", "\\u003C")
            .replace(">", "\\u003E")
            .replace("&", "\\u0026")
        )

    def _resolve_theme_slug(self, *, candidate_slug: str | None, fallback_slug: str, mode: str) -> str:
        self._allowed_themes = set(BootswatchThemeCatalog.get_theme_slugs(mode))
        normalized_candidate = (candidate_slug or "").strip().lower()
        if normalized_candidate == BOOTSTRAP_DEFAULT_THEME:
            return BOOTSTRAP_DEFAULT_THEME
        if normalized_candidate in self._allowed_themes:
            return normalized_candidate
        if fallback_slug == BOOTSTRAP_DEFAULT_THEME or fallback_slug in self._allowed_themes:
            return fallback_slug
        return BOOTSTRAP_DEFAULT_THEME

    def _build_theme_css_path(self, theme_slug: str) -> str | None:
        if theme_slug == BOOTSTRAP_DEFAULT_THEME:
            return None
        if theme_slug in BootswatchThemeCatalog._registered_themes():
            return BootswatchThemeCatalog.css_path(theme_slug)
        return f"{self.bootswatch_base_path}/{theme_slug}/bootstrap.min.css"

    def _normalize_string(self, value, *, default: str) -> str:
        if not isinstance(value, str):
            return default
        normalized = value.strip()
        return normalized or default

    def _normalize_language_code(self, value, *, default: str) -> str:
        if not isinstance(value, str):
            return default
        normalized = value.strip().lower()[:2]
        if len(normalized) == 2 and normalized.isalpha():
            return normalized
        return default



#TheEnd

