# -*- coding: utf-8 -*-
"""
Cache helpers for rendered web pages.

Version: 1.0.0
Author: Timur Kady
email: kadyevtr@yandex.com
"""

from __future__ import annotations

import hashlib
from typing import Iterable

from django.core.cache import cache
from django.db.models import F

from .models import WebPage


class PageCacheKeyManager:
    """Manage cache keys and render revisions for web pages."""

    CACHE_KEY_PREFIX = "page_html"
    PUBLIC_VARIANT = "public"

    @classmethod
    def build_variant(cls, user, page: WebPage) -> str:
        """Build a cache variant string based on user visibility constraints."""
        is_authenticated = bool(getattr(user, "is_authenticated", False))
        is_staff = bool(getattr(user, "is_staff", False))

        if not is_authenticated:
            return cls._format_variant(is_authenticated, is_staff, "0")

        group_ids = cls._sorted_group_ids(user)
        group_hash = cls._hash_groups(group_ids)
        return cls._format_variant(is_authenticated, is_staff, group_hash)

    @classmethod
    def build_cache_key(cls, user, page: WebPage) -> str:
        """Build a cache key including page identity, render revision, and variant."""
        variant = cls.build_variant(user, page)
        return f"{cls.CACHE_KEY_PREFIX}:{page.pk}:{page.render_rev}:{variant}"

    @classmethod
    def cache_timeout(cls, page: WebPage) -> int:
        """Return a suitable cache timeout based on page visibility."""
        return 600 if page.visibility == cls.PUBLIC_VARIANT else 300

    @classmethod
    def get_cached_html(cls, cache_key: str) -> str | None:
        """Retrieve cached HTML by key."""
        cached_html = cache.get(cache_key)
        return cached_html if isinstance(cached_html, str) else None

    @classmethod
    def store_cached_html(cls, cache_key: str, html: str, timeout: int) -> None:
        """Store rendered HTML in cache."""
        cache.set(cache_key, html, timeout=timeout)

    @classmethod
    def bump_render_revision(cls, page: WebPage) -> None:
        """Increment render revision and clear public cache if needed."""
        if page is None or page.pk is None:
            return

        cls._bump_revision(page.pk, getattr(page, "visibility", None), getattr(page, "render_rev", 0))
        if hasattr(page, "render_rev"):
            page.render_rev = (page.render_rev or 0) + 1

    @classmethod
    def bump_render_revision_by_id(cls, page_id: int) -> None:
        """Increment render revision when only the page identifier is available."""
        if not page_id:
            return

        page_state = WebPage.objects.filter(pk=page_id).values("render_rev", "visibility").first()
        if page_state is None:
            return

        cls._bump_revision(page_id, page_state.get("visibility"), page_state.get("render_rev"))

    @classmethod
    def _format_variant(cls, is_authenticated: bool, is_staff: bool, group_hash: str) -> str:
        return f"p:auth{int(is_authenticated)}:staff{int(is_staff)}:g{group_hash}"

    @classmethod
    def _sorted_group_ids(cls, user) -> Iterable[int]:
        if getattr(user, "pk", None) is None or not hasattr(user, "groups"):
            return []
        try:
            return sorted(user.groups.values_list("id", flat=True))
        except ValueError:
            return []

    @classmethod
    def _hash_groups(cls, group_ids: Iterable[int]) -> str:
        encoded = ",".join(str(group_id) for group_id in group_ids).encode()
        return hashlib.sha1(encoded).hexdigest()

    @classmethod
    def _format_cache_key(cls, page_id: int, render_rev: int, variant: str) -> str:
        return f"{cls.CACHE_KEY_PREFIX}:{page_id}:{render_rev}:{variant}"

    @classmethod
    def _bump_revision(cls, page_id: int, visibility: str | None, current_rev: int | None) -> None:
        if not page_id:
            return

        WebPage.objects.filter(pk=page_id).update(render_rev=F("render_rev") + 1)


class MenuCacheKeyManager:
    """Manage cache revision for navigation and sidebar menu payloads."""

    CACHE_REVISION_KEY = "website:menu:revision"
    DEFAULT_REVISION = 1

    @classmethod
    def get_revision(cls) -> int:
        """Return the current menu cache revision."""
        revision = cache.get(cls.CACHE_REVISION_KEY)
        if isinstance(revision, int):
            return revision
        cache.set(cls.CACHE_REVISION_KEY, cls.DEFAULT_REVISION, timeout=None)
        return cls.DEFAULT_REVISION

    @classmethod
    def bump_revision(cls) -> int:
        """Increment the menu cache revision and return the new value."""
        cls.get_revision()
        try:
            return cache.incr(cls.CACHE_REVISION_KEY)
        except (AttributeError, NotImplementedError, ValueError):
            current_revision = cls.get_revision()
            next_revision = current_revision + 1
            cache.set(cls.CACHE_REVISION_KEY, next_revision, timeout=None)
            return next_revision


# The End
