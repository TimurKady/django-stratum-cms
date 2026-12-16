"""Automatic page metadata (#5): title, description, canonical and Open Graph.

Values come from the page title, its published content, its URL and the site
profile. Per-page SEO/OG columns are no longer read. Everything is computed
while HTML is rendered, from data the renderer already loaded, so a hot HTML
cache hit runs no extra query.
"""
from __future__ import annotations

import copy
import html
import re

from django.utils.html import strip_tags

DESCRIPTION_LIMIT = 160
_HIDDEN = re.compile(r"<(script|style|template|noscript|svg|iframe)\b.*?</\1\s*>", re.IGNORECASE | re.DOTALL)
_COMMENT = re.compile(r"<!--.*?-->", re.DOTALL)
_SPACE = re.compile(r"\s+")
LEGACY_PAGE_FIELDS = ("seo_title", "meta_description", "meta_keywords", "og_title", "og_description", "og_image")


def plain_text(value):
    """Visible text of an HTML/Markdown fragment, without markup or hidden elements."""
    value = _COMMENT.sub(" ", _HIDDEN.sub(" ", str(value or "")))
    return _SPACE.sub(" ", html.unescape(strip_tags(value))).strip()


def shorten(value, limit=DESCRIPTION_LIMIT):
    if len(value) <= limit:
        return value
    cut = value[: limit - 1]
    if " " in cut[limit // 2:]:
        cut = cut[: cut.rindex(" ")]
    return cut.rstrip(" ,.;:-") + "…"


def extract_description(blocks):
    """Text of the first active block that has some; blocks are the localized render proxies.

    The renderer loads only active blocks and items, so drafts never leak here.
    """
    for block in blocks or ():
        candidates = [getattr(block, "text", ""), getattr(block, "subtitle", "")]
        items = getattr(block, "items", None)
        for item in (items.all() if items is not None else ()):
            candidates.extend([getattr(item, "text_html", "") or getattr(item, "text", ""), getattr(item, "subtitle", "")])
        for candidate in candidates:
            text = plain_text(candidate)
            if text:
                return shorten(text)
    return ""


def absolute(url, site, request):
    if not url or "://" in url:
        return url
    if site.origin:
        return site.origin + (url if url.startswith("/") else f"/{url}")
    return request.build_absolute_uri(url) if request is not None else url


def canonical_url(page, lang, site, request):
    """The page's own public URL on its site; never the URL of another page."""
    path = getattr(request, "path", "") or ""
    if not path.startswith(f"/{lang}/") or getattr(request, "website_current_page", None) is not page:
        from cms.services.site_context import public_url
        path = public_url(page, lang, site=site)
    return absolute(path, site, request)


def build_page_meta(*, page, site, lang, request=None, description=None):
    config = site.config
    site_title = config.title or ""
    page_title = page.title or ""
    if page.parent_id is None:
        html_title = site_title or page_title
        og_title = site_title or page_title
    else:
        html_title = f"{page_title} | {site_title}" if site_title and page_title else page_title or site_title
        og_title = page_title or site_title
    description = description or config.default_description or ""
    url = canonical_url(page, lang, site, request)
    image = ""
    if config.og_image:
        from django.core.files.storage import default_storage
        image = absolute(default_storage.url(config.og_image), site, request)
    return {
        "title": html_title, "description": description, "canonical_url": url,
        "og_title": og_title, "og_description": description, "og_url": url, "og_type": "website",
        "og_image": image, "og_site_name": config.site_name or "", "og_locale": lang,
        "page_id": page.pk, "lang": lang,
    }


def template_page(page, meta):
    """A render-only copy whose legacy SEO attributes carry the generated values.

    Host templates (Website) still read ``page.seo_title`` and similar; they get the
    automatic metadata, never the stored legacy columns. The copy is never saved.
    """
    shadow = copy.copy(page)
    shadow.seo_title = meta["title"]
    shadow.meta_description = meta["description"]
    shadow.og_title = meta["og_title"]
    shadow.og_description = meta["og_description"]
    shadow.meta_keywords = ""
    shadow.og_image = ""
    shadow.save = _refuse
    return shadow


def _refuse(*args, **kwargs):
    raise RuntimeError("Render-only page copy cannot be saved.")
