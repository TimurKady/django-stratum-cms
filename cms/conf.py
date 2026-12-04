"""Project hooks of the CMS read from Django settings.

``CMS_PRIVATE_ROOTS``: slugs of root pages that belong to an application shell of the host
project (for example an authenticated console). Their pages are never HTML-cached, render as
view-driven pages, keep the root slug in menu URLs, show the signed-in navbar state and lock
the language switcher. Default: none.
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
