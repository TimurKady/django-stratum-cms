"""Frozen CMS 1.2.1 semantics for public site values (#5).

Until 1.3.0 a root profile only overrode a global singleton. This module turns
that inherited state into the concrete values 1.2.1 actually rendered. It is
shared by migration 0009, the transitional fallback for roots without a
profile, the profile prefill and the upgrade report. Do not change the result
for existing data: the upgrade guarantees rely on it.

Everything works on plain values, never on runtime models, so the migration
can call it with historical models.
"""
from __future__ import annotations

from collections.abc import Mapping
import re

PUBLIC_FIELDS = (
    "site_name", "title", "brand_name", "default_description", "languages", "x_default_language",
    "light_theme", "dark_theme", "site_up", "logo", "favicon", "maintenance_message",
)
OVERRIDE_NAMES = ("site_name", "title", "logo", "favicon", "brand_name", "default_description")
DEFAULT_LIGHT_THEME = "b"
DEFAULT_DARK_THEME = "darkly"


def parse_languages(value):
    """1.2.1 LanguageResolver.parse_language_csv with the default ('en',) fallback."""
    codes = sorted({code.strip().lower() for code in (value or "").split(",") if re.fullmatch(r"[a-z]{2}", code.strip().lower())})
    return codes or ["en"]


def resolve_theme(candidate, fallback, allowed):
    """1.2.1 SiteConfigurationService._resolve_theme_slug."""
    value = (candidate or "").strip().lower()
    if not value:
        return fallback
    if value == "b" or value in allowed:
        return value
    if fallback == "b" or fallback in allowed:
        return fallback
    return DEFAULT_LIGHT_THEME


def _mapping(value):
    return value if isinstance(value, Mapping) else {}


def _string(value, default):
    if not isinstance(value, str):
        return default
    return value.strip() or default


def _language(value):
    if not isinstance(value, str):
        return "en"
    value = value.strip().lower()[:2]
    return value if len(value) == 2 and value.isalpha() else "en"


def materialize(global_values, profile=None, *, allowed_themes=(), default_site_title="Site",
                default_brand_name="Site", admin_theme_title=None):
    """Return the concrete public values 1.2.1 rendered for a root.

    ``global_values``: singleton fields ``site_name, languages, light_theme,
    dark_theme, site_up, metadata``. ``profile``: the 1.2.1 profile fields or
    ``None`` for a root without a profile. ``admin_theme_title``: callable for
    the django-admin-interface title fallback, called only when 1.2.1 used it.

    Result encoding (1.3.0 own values): ``logo`` is a path or ``""`` (none);
    ``favicon`` is a path, ``""`` (hidden) or ``None`` (built-in CMS icon).
    Under 1.2.1 the same encoding renders identically while the singleton keeps
    its frozen public values (``None`` inherits a singleton without a favicon).
    """
    metadata = _mapping(global_values.get("metadata"))
    public = dict(_mapping(_mapping(metadata.get("branding")).get("public_website")))
    seo = dict(_mapping(metadata.get("seo")))
    values = {name: global_values.get(name) for name in ("site_name", "light_theme", "dark_theme", "site_up", "languages")}
    overrides = set()
    if profile is not None:
        for name in values:
            value = profile.get(name)
            if value is not None and (name in {"site_name", "site_up"} or value != ""):
                values[name] = value
        for name in ("title", "logo", "favicon"):
            if profile.get(name) is not None:
                public[name] = profile[name]
        if profile.get("site_name") is not None:
            public["use_site_name"] = True
        if profile.get("title") is not None:
            public["use_site_name"] = False
        for name in ("brand_name", "default_description", "x_default_language"):
            value = profile.get(name)
            if value is not None and (name != "x_default_language" or value):
                seo[name] = value
        overrides = {name for name in OVERRIDE_NAMES if profile.get(name) is not None}
    languages = parse_languages(values["languages"])
    x_default = seo.get("x_default_language", "en")
    if profile is not None and x_default not in languages:
        x_default = languages[0]
    site_name = values["site_name"] or ""

    # 1.2.1 SiteGlobalsBuilder._fetch_site_title.
    if "title" in overrides:
        title = public.get("title", "")
    elif "site_name" in overrides:
        title = site_name
    elif public.get("use_site_name"):
        title = site_name or default_site_title
    elif public.get("title"):
        title = public["title"]
    else:
        title = (admin_theme_title() if admin_theme_title else None) or default_site_title

    # 1.2.1 SiteConfigurationService.get_seo_config.
    brand_name = _string(seo.get("brand_name"), default_brand_name)
    description = _string(seo.get("default_description"), "")
    if "brand_name" in overrides:
        brand_name = seo["brand_name"]
    if "default_description" in overrides:
        description = seo["default_description"]

    favicon = public.get("favicon")
    if "favicon" in overrides and not favicon:
        favicon = ""
    elif not favicon:
        favicon = None
    message = metadata.get("maintenance_message")
    return {
        "site_name": site_name,
        "title": title or "",
        "brand_name": brand_name or "",
        "default_description": description or "",
        "languages": ",".join(languages),
        "x_default_language": _language(x_default) if profile is None else x_default,
        "light_theme": resolve_theme(values["light_theme"], DEFAULT_LIGHT_THEME, allowed_themes),
        "dark_theme": resolve_theme(values["dark_theme"], DEFAULT_DARK_THEME, allowed_themes),
        "site_up": bool(values["site_up"]),
        "logo": public.get("logo") or "",
        "favicon": favicon,
        "maintenance_message": message if isinstance(message, str) else "",
    }


def problems(values):
    """Values that the 1.3.0 profile editor will not accept unchanged (K5)."""
    found = []
    if not (values.get("site_name") or "").strip():
        found.append("site_name is empty")
    languages = [code.strip() for code in (values.get("languages") or "").split(",") if code.strip()]
    if not languages or any(not re.fullmatch(r"[a-z]{2}", code) for code in languages):
        found.append("languages are empty or invalid")
    if values.get("x_default_language") not in languages:
        found.append("x-default language is not a site language")
    return found


def global_values(config):
    """Read the singleton fields used by ``materialize``."""
    if config is None:
        return {"site_name": "", "languages": "en", "light_theme": None, "dark_theme": None, "site_up": False, "metadata": {}}
    return {name: getattr(config, name) for name in ("site_name", "languages", "light_theme", "dark_theme", "site_up", "metadata")}


def profile_values(profile):
    """Read the 1.2.1 profile fields used by ``materialize``."""
    names = ("site_name", "title", "logo", "favicon", "brand_name", "default_description",
             "x_default_language", "languages", "site_up", "light_theme", "dark_theme")
    return {name: getattr(profile, name) for name in names}
