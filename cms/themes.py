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

from django.conf import settings
from cms.translator.utils import translate as _


class BootswatchThemeCatalog:
    """Resolve Bootswatch themes from available static directories."""

    BOOTSTRAP_DEFAULT_SLUG = "b"

    @classmethod
    def get_choices(cls) -> list[tuple[str, str]]:
        """Return Bootswatch choices including Bootstrap default fallback."""
        choices: list[tuple[str, str]] = [
            (cls.BOOTSTRAP_DEFAULT_SLUG, _("Bootstrap default")),
        ]
        choices.extend((slug, cls._humanize_theme(slug)) for slug in cls.get_theme_slugs())
        return choices

    @classmethod
    @lru_cache(maxsize=1)
    def get_theme_slugs(cls) -> tuple[str, ...]:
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

