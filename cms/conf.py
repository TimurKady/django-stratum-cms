"""Project hooks of the CMS read from Django settings.

``CMS_PRIVATE_ROOTS``: slugs of root pages that belong to an application shell of the host
project (for example an authenticated console). Their pages are never HTML-cached, render as
view-driven pages, keep the root slug in menu URLs, show the signed-in navbar state and lock
the language switcher. Default: none.

``CMS_MEDIA_ADOPT_PREFIXES``: public media-storage directories whose images the Media Library
"Add earlier CMS uploads" action may register in place. Default: ``cms/content/``, ``cms/media/``.
"""

from __future__ import annotations

from django.conf import settings


def private_roots() -> frozenset[str]:
    """Return the normalized ``CMS_PRIVATE_ROOTS`` slugs."""

    return frozenset(
        str(root).strip().lower() for root in getattr(settings, "CMS_PRIVATE_ROOTS", ()) if str(root).strip()
    )


def default_site_title() -> str:
    """Return ``CMS_DEFAULT_SITE_TITLE``: the site title when no admin theme title is set."""

    return str(getattr(settings, "CMS_DEFAULT_SITE_TITLE", "Site"))


def default_brand_name() -> str:
    """Return ``CMS_DEFAULT_BRAND_NAME``: the SEO brand name when site metadata has none."""

    return str(getattr(settings, "CMS_DEFAULT_BRAND_NAME", "Site"))


DEFAULT_MEDIA_ADOPT_PREFIXES = ("cms/content/", "cms/media/")


def media_adopt_prefixes() -> tuple[str, ...]:
    """Return ``CMS_MEDIA_ADOPT_PREFIXES`` as relative ``dir/`` prefixes; anything unsafe is rejected."""

    prefixes = []
    for raw in getattr(settings, "CMS_MEDIA_ADOPT_PREFIXES", DEFAULT_MEDIA_ADOPT_PREFIXES):
        prefix = str(raw).strip().strip("/") + "/"
        parts = prefix[:-1].split("/")
        if prefix == "/" or "\\" in prefix or any(part in {"", ".", ".."} for part in parts):
            raise ValueError(f"Invalid CMS_MEDIA_ADOPT_PREFIXES entry: {raw!r}")
        prefixes.append(prefix)
    return tuple(dict.fromkeys(prefixes))
