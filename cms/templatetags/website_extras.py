# -*- coding: utf-8 -*-
"""
Website template extras

Version: 1.0.0
Author: Timur Kady
email: kadyevtr@yandex.com
"""

from __future__ import annotations

import re
from collections.abc import Mapping
from urllib.parse import urlsplit

from django import template
from django.utils.safestring import mark_safe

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



# An explicit <br> already breaks the line: the newline next to it must not add a second break
# (Markdown nl2br) to text that was written before Page text was rendered as Markdown.
_NL_BEFORE_BR = re.compile(r"(?<!\n)[ \t]*\n[ \t]*(?=<br\s*/?>)", re.IGNORECASE)
_NL_AFTER_BR = re.compile(r"(<br\s*/?>)[ \t]*\n(?![ \t]*\n)", re.IGNORECASE)
_IMG_SRC = re.compile(r"""(<img\b[^>]*?\bsrc\s*=\s*)(["'])(.*?)\2""", re.IGNORECASE | re.DOTALL)


def _resolve_img_src(match):
    from cms.services.media_refs import media_url as resolve

    head, quote, value = match.groups()
    resolved = resolve(value.replace("&amp;", "&"))
    if not resolved or resolved == value:
        return match.group(0)
    escaped = resolved.replace("&", "&amp;").replace('"', "%22").replace("'", "%27").replace("<", "%3C").replace(">", "%3E")
    return f"{head}{quote}{escaped}{quote}"


def page_text(value):
    """A block's Page text (Markdown and HTML) as safe HTML, with Media Library images resolved.

    Uses the same renderer as item text; ``<img src>`` (Markdown or raw HTML) goes through ``media_url``.
    """
    from cms.models.blockitem import render_block_item_markdown

    text = str(value or "").replace("\r\n", "\n").replace("\r", "\n")
    if not text.strip():
        return ""
    text = _NL_AFTER_BR.sub(r"\1", _NL_BEFORE_BR.sub("", text))
    return mark_safe(_IMG_SRC.sub(_resolve_img_src, render_block_item_markdown(text)))


register.filter("page_text", page_text)


def icon_markup(value):
    """A decorative icon: inline ``<svg>`` markup (cleaned) or icon font classes.

    The SVG takes the size of the surrounding font, like a font icon. ``<style>``
    elements are dropped because inline they would apply to the whole page.
    Invalid SVG shows nothing.
    """
    from xml.etree import ElementTree

    from django.core.exceptions import ValidationError
    from django.utils.html import format_html

    from cms.services.svg import SVG_NS, clean_svg, serialize

    value = str(value or "").strip()
    if not value:
        return ""
    if not value.startswith("<"):
        return format_html('<i class="{}" aria-hidden="true"></i>', value)
    try:
        data, width, height, _removed = clean_svg(value)
    except ValidationError:
        return ""
    root = ElementTree.fromstring(data)
    for parent in list(root.iter()):
        for child in list(parent):
            if child.tag == f"{{{SVG_NS}}}style":
                parent.remove(child)
    root.attrib.setdefault("viewBox", f"0 0 {width} {height}")
    root.attrib.pop("style", None)
    root.attrib.update({"width": "1em", "height": "1em", "aria-hidden": "true", "focusable": "false"})
    return mark_safe(serialize(root, top=True))


register.filter("icon_markup", icon_markup)
