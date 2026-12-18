# -*- coding: utf-8 -*-
"""
Bootswatch Themes Resolver

Version: 1.0.0
Author: Timur Kady
email: kadyevtr@yandex.com
"""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path
import re

from django.conf import settings
from django.contrib.staticfiles import finders
from django.core.exceptions import ImproperlyConfigured
from cms.translator.utils import translate as _


class BootswatchThemeCatalog:
    """Resolve Bootswatch themes from available static directories."""

    BOOTSTRAP_DEFAULT_SLUG = "b"

    @classmethod
    def get_choices(cls, mode=None) -> list[tuple[str, str]]:
        """Return the single theme catalogue (built-in + registered) with the Bootstrap default.

        A theme is a resource; light/dark only says when it is used, so both selectors share this
        catalogue. ``mode`` is accepted for compatibility and ignored.
        """
        choices: list[tuple[str, str]] = [
            (cls.BOOTSTRAP_DEFAULT_SLUG, _("Bootstrap default")),
        ]
        custom = cls._registered_themes()
        choices.extend((slug, custom[slug]["label"] if slug in custom else cls._humanize_theme(slug))
                       for slug in cls.get_theme_slugs())
        return choices

    @classmethod
    def get_theme_slugs(cls, mode=None) -> tuple[str, ...]:
        """Return every usable theme slug; ``mode`` is accepted for compatibility and ignored."""
        builtins = set(cls._builtin_slugs())
        custom = cls._registered_themes()
        return tuple(sorted(builtins | {slug for slug, theme in custom.items() if finders.find(theme["css"])}))

    @classmethod
    @lru_cache(maxsize=1)
    def _builtin_slugs(cls) -> tuple[str, ...]:
        """Return sorted theme slugs discovered from static filesystem."""
        root = cls._resolve_existing_root()
        if root is None:
            return tuple()

        themes: set[str] = set()

        for entry in root.iterdir():
            if entry.is_dir() and cls._is_theme_directory(entry):
                themes.add(entry.name)
                continue
            if entry.is_file() and entry.suffix == ".css":
                themes.add(entry.stem)

        themes.discard(cls.BOOTSTRAP_DEFAULT_SLUG)
        return tuple(sorted(themes))

    @classmethod
    def _registered_themes(cls):
        registered = getattr(settings, "CMS_PUBLIC_THEMES", {})
        if not isinstance(registered, dict):
            raise ImproperlyConfigured("CMS_PUBLIC_THEMES must be a mapping")
        for slug, theme in registered.items():
            if (not isinstance(slug, str) or not re.fullmatch(r"[a-z0-9]+(?:-[a-z0-9]+)*", slug)
                    or len(slug) > 30 or slug == cls.BOOTSTRAP_DEFAULT_SLUG or slug in cls._builtin_slugs()):
                raise ImproperlyConfigured(f"Invalid or conflicting public theme identifier: {slug!r}")
            if (not isinstance(theme, dict) or not isinstance(theme.get("label"), str)
                    or not theme["label"].strip()
                    or not isinstance(theme.get("css"), str) or not theme["css"].endswith(".css")
                    or theme["css"].startswith("/") or ".." in theme["css"].split("/")
                    or "\\" in theme["css"]):
                raise ImproperlyConfigured(f"Invalid public theme definition: {slug!r}")
        # A legacy "mode" key is still accepted and ignored: it no longer limits where a theme is offered.
        return registered

    @classmethod
    def css_path(cls, slug):
        custom = cls._registered_themes()
        if slug in custom:
            return custom[slug]["css"]
        return f"website/vendors/bootswatch/{slug}/bootstrap.min.css"

    @classmethod
    def _resolve_existing_root(cls) -> Path | None:
        for root in cls._candidate_roots():
            if root.exists():
                return root
        return None

    @classmethod
    def _candidate_roots(cls) -> tuple[Path, ...]:
        module_root = Path(__file__).resolve().parent
        roots = [module_root / "static" / "website" / "vendors" / "bootswatch"]

        static_root = getattr(settings, "STATIC_ROOT", None)
        if static_root:
            roots.append(Path(static_root) / "website" / "vendors" / "bootswatch")

        return tuple(roots)

    @classmethod
    def _is_theme_directory(cls, path: Path) -> bool:
        return (path / "bootstrap.min.css").exists() or (path / "bootstrap.css").exists()

    @classmethod
    def _humanize_theme(cls, slug: str) -> str:
        return slug.replace("-", " ").replace("_", " ").title()


#TheEnd

