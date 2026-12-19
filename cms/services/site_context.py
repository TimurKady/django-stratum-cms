"""Authoritative, immutable public site identity for HTTP, preview and workers."""
from copy import deepcopy
from dataclasses import dataclass
from hashlib import sha256
import json
from types import MappingProxyType

from django.conf import settings
from django.http import Http404
from django.http.request import split_domain_port

from cms.access import page_access_chain
from cms.models import SiteConfiguration, SiteProfile, WebPage
from cms.models.siteprofile import normalize_hostname


def freeze(value):
    if isinstance(value, dict):
        return MappingProxyType({key: freeze(item) for key, item in value.items()})
    if isinstance(value, list):
        return tuple(freeze(item) for item in value)
    return value


@dataclass(frozen=True)
class EffectiveConfig:
    """Public values of one site. ``legacy``: a root without a profile (transitional)."""

    site_name: str
    light_theme: str | None
    dark_theme: str | None
    site_up: bool
    languages: str
    metadata: object
    base_font_size: int = 16
    overrides: frozenset[str] = frozenset()
    title: str = ""
    brand_name: str = ""
    default_description: str = ""
    x_default_language: str = "en"
    logo: str = ""
    favicon: str | None = None
    maintenance_message: str = ""
    og_image: str = ""
    legacy: bool = False
    contact_enabled: bool = False


@dataclass(frozen=True)
class SiteContext:
    root_id: int | None
    canonical_host: str | None
    config: EffectiveConfig
    revision: str
    languages: tuple[str, ...]
    root_slug: str | None = None

    @property
    def origin(self):
        return f"https://{self.canonical_host}" if self.canonical_host else None


def admin_theme_title():
    """1.2.1 fallback title of django-admin-interface, cached like the former site title."""
    from django.apps import apps
    from django.core.cache import cache
    if not apps.is_installed("admin_interface"):
        return None
    value = cache.get(ADMIN_THEME_TITLE_KEY)
    if value is None:
        try:
            from admin_interface.models import Theme
            theme = Theme.objects.filter(active=True).first()
        except Exception:
            theme = None
        value = ((theme.title or "").strip() or (theme.name or "").strip()) if theme else ""
        cache.set(ADMIN_THEME_TITLE_KEY, value, 120)
    return value or None


ADMIN_THEME_TITLE_KEY = "cms:legacy-admin-theme-title"


def legacy_values(global_config, profile=None):
    from cms.conf import default_brand_name, default_site_title
    from cms.services import legacy_site
    from cms.themes import BootswatchThemeCatalog
    return legacy_site.materialize(
        legacy_site.global_values(global_config),
        legacy_site.profile_values(profile) if profile is not None else None,
        allowed_themes=BootswatchThemeCatalog.get_theme_slugs(), default_site_title=default_site_title(),
        default_brand_name=default_brand_name(), admin_theme_title=admin_theme_title)


def contact_available(profile):
    """The contact form of a site works only with a host, a recipient and a delivery callable of the host project."""
    return bool(profile.contact_form_enabled and profile.canonical_host and profile.contact_recipient
                and getattr(settings, "CMS_CONTACT_DELIVERY", None))


def profile_config(profile):
    """A profile's own values; empty columns mean CMS defaults, never the singleton."""
    from cms.services.legacy_site import parse_languages
    languages = parse_languages(profile.languages)
    x_default = (profile.x_default_language or "").lower()
    values = {
        "site_name": profile.site_name or "", "title": profile.title or "",
        "brand_name": profile.brand_name or "", "default_description": profile.default_description or "",
        "languages": ",".join(languages), "x_default_language": x_default if x_default in languages else languages[0],
        "light_theme": profile.light_theme or "b", "dark_theme": profile.dark_theme or "darkly",
        "base_font_size": profile.base_font_size,
        "site_up": bool(profile.site_up), "logo": profile.logo or "", "favicon": profile.favicon,
        "maintenance_message": profile.maintenance_message or "", "og_image": profile.og_image or "",
        # Only the fact: the recipient never leaves the database row (contact form, 1.5.0).
        "contact_enabled": contact_available(profile),
    }
    return values


def compatibility_metadata(values, base=None):
    """The 1.2.1 metadata shape for host code that still reads ``config.metadata``."""
    metadata = deepcopy(base or {})
    public = metadata.setdefault("branding", {}).setdefault("public_website", {})
    public.update(title=values["title"], logo=values["logo"], use_site_name=False)
    if values["favicon"] is None:
        public.pop("favicon", None)
    else:
        public["favicon"] = values["favicon"]
    metadata["seo"] = {name: values[name] for name in ("brand_name", "default_description", "x_default_language")}
    metadata["maintenance_message"] = values["maintenance_message"]
    return metadata


def context_for_page(page=None, *, root_id=None, global_config=None, profile=...):
    root = None
    if page is not None:
        root = page_access_chain(page)[-1]
        root_id = root.pk
    if profile is ...:
        profile = SiteProfile.objects.select_related("root").filter(root_id=root_id).first() if root_id else None
    if root is None and root_id is not None:
        root = profile.root if profile else WebPage.objects.get(pk=root_id)
    if profile is not None:
        values = profile_config(profile)
        metadata = compatibility_metadata(values)
    else:
        # Transitional: a root without its own profile renders exactly as in 1.2.1.
        if global_config is None:
            global_config = SiteConfiguration.objects.filter(pk=1).first() or SiteConfiguration.get_solo()
        values = legacy_values(global_config)
        values["og_image"] = ""
        metadata = compatibility_metadata(values, global_config.metadata if isinstance(global_config.metadata, dict) else None)
    langs = tuple(values["languages"].split(","))
    host = profile.canonical_host if profile else None
    serialized = json.dumps([root_id, host, values, str(profile.revision) if profile else None], sort_keys=True, default=str)
    revision = sha256(serialized.encode()).hexdigest()[:24]
    config = EffectiveConfig(metadata=freeze(metadata), legacy=profile is None, **values)
    return SiteContext(root_id, host, config, revision, langs, root.slug if root else None)


def request_binding(request):
    """Validate Host first, then return strict root or explicit legacy host scope."""
    host, _port = split_domain_port(request.get_host())
    host = host.lower().rstrip(".")
    previous = getattr(request, "_cms_host_binding", None)
    if previous and previous[0] == host:
        return previous[1]
    profiles = SiteProfile.objects.select_related("root").exclude(canonical_host=None)
    profile = profiles.filter(canonical_host=host).first()
    if not profile and profiles.exists() and host != normalize_hostname(getattr(settings, "CMS_LEGACY_HOST", None)):
        raise Http404("Unknown public CMS host")
    config = None
    if profile is None:
        config = SiteConfiguration.objects.filter(pk=1).first() or SiteConfiguration.get_solo()
    request._cms_global_config = config
    site = context_for_page(root_id=profile.root_id if profile else None, global_config=config, profile=profile)
    request._cms_host_binding = (host, site)
    return site


def resolve_public_page(request, url, lang):
    site = request_binding(request)
    key = (request.get_host(), str(url).strip("/"), lang)
    previous = getattr(request, "_cms_public_resolution", None)
    if previous and previous[0] == key:
        return previous[1]
    if site.canonical_host:
        if lang not in site.languages:
            request._cms_public_resolution = (key, None)
            return None
        page = WebPage.get_by_url(url, root_id=site.root_id)
    else:
        page = WebPage.get_by_url(url, root_slug=lang, unbound_only=True)
    if page:
        request.website_site_context = site if site.canonical_host else context_for_page(page, global_config=request._cms_global_config)
        request.website_current_page = page
    request._cms_public_resolution = (key, page)
    return page


def site_for_request(request, page=None):
    existing = getattr(request, "website_site_context", None)
    if page is not None:
        if existing and existing.root_id is not None and getattr(request, "website_current_page", None) is page:
            return existing
        if existing and existing.root_id == page_access_chain(page)[-1].pk:
            return existing
        return context_for_page(page)
    if existing:
        return existing
    preview = getattr(request, "website_preview_page", None)
    if preview:
        return context_for_page(preview)
    from django.urls import resolve, Resolver404
    try:
        match = resolve(request.path_info, urlconf=getattr(request, "urlconf", None))
    except Resolver404:
        return context_for_page()
    if match.view_name in {"cms:page-view", "cms:root_redirect", "robots_txt", "sitemap"}:
        return request_binding(request)
    return context_for_page()


def public_url(page, lang, *, absolute=False, site=None):
    site = site or context_for_page(page)
    if site.canonical_host:
        chain = page_access_chain(page)
        tail = "/".join(node.slug for node in reversed(chain[:-1]) if node.slug)
        path = f"/{lang}/{tail}/" if tail else f"/{lang}/"
    else:
        path = page.get_absolute_url()
        if not path.startswith(f"/{lang}/"):
            path = f"/{lang}/{path.lstrip('/')}"
    return (site.origin or "") + path if absolute else path
