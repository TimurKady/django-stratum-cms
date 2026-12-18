# -*- coding: utf-8 -*-
"""
Website template extras

Version: 1.0.0
Author: Timur Kady
email: kadyevtr@yandex.com
"""

from __future__ import annotations

from collections.abc import Mapping
from urllib.parse import urlsplit

from django import template

register = template.Library()


class GetItemFilter:
    """Provide a safe dictionary getter for Django templates."""

    @staticmethod
    def get_item(mapping, key):
        """Return the mapping value for the provided key, or an empty string."""

        if mapping is None:
            return ""
        if isinstance(mapping, Mapping):
            return mapping.get(key, "")
        return ""


register.filter("get_item", GetItemFilter.get_item)


class ResolveLinkFilter:
    """Normalize CMS link values for template href usage."""

    @staticmethod
    def resolve_link(value, lang=""):
        """Resolve internal relative links while preserving absolute/special links."""

        if value is None:
            return ""

        link = str(value).strip()
        if not link:
            return ""

        if any(char.isspace() for char in link):
            return ""

        if link.startswith(("http://", "https://", "mailto:", "tel:", "#", "/", "?")):
            return link

        parts = urlsplit(link)
        if parts.scheme or parts.netloc:
            return link

        normalized = link.lstrip("/")
        prefix = f"/{lang.strip('/')}" if lang else ""
        return f"{prefix}/{normalized}"


register.filter("resolve_link", ResolveLinkFilter.resolve_link)


def media_url(value):
    """Public URL of a stored image reference (storage name, /media/ path or older absolute form)."""
    from cms.services.media_refs import media_url as resolve

    return resolve(value)


register.filter("media_url", media_url)


def visible_items(items):
    """Items that display something (title, subtitle, text, link text or image); keeps their order."""
    return [
        item for item in (items or [])
        if any(str(getattr(item, name, "") or "").strip() for name in ("title", "subtitle", "text_html", "link_text"))
        or media_url(getattr(item, "image", ""))
    ]


register.filter("visible_items", visible_items)


# The End

