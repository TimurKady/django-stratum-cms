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
    site_name: str
    light_theme: str | None
    dark_theme: str | None
    site_up: bool
    languages: str
    metadata: object
    overrides: frozenset[str] = frozenset()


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


def context_for_page(page=None, *, root_id=None, global_config=None, profile=...):
    root = None
    if page is not None:
        root = page_access_chain(page)[-1]
        root_id = root.pk
    if global_config is None:
        global_config = SiteConfiguration.objects.filter(pk=1).first() or SiteConfiguration.get_solo()
    if profile is ...:
        profile = SiteProfile.objects.select_related("root").filter(root_id=root_id).first() if root_id else None
    if root is None and root_id is not None:
        root = profile.root if profile else WebPage.objects.get(pk=root_id)
    metadata = deepcopy(global_config.metadata or {})
    values = {name: getattr(global_config, name) for name in ("site_name", "light_theme", "dark_theme", "site_up", "languages")}
    if profile:
        for name in values:
            value = getattr(profile, name)
            if value is not None and (name in {"site_name", "site_up"} or value != ""):
                values[name] = value
        public = metadata.setdefault("branding", {}).setdefault("public_website", {})
        for name in ("title", "logo", "favicon"):
            value = getattr(profile, name)
            if value is not None:
                public[name] = value
        if profile.site_name is not None:
            public["use_site_name"] = True
        if profile.title is not None:
            public["use_site_name"] = False
        seo = metadata.setdefault("seo", {})
        for name in ("brand_name", "default_description", "x_default_language"):
            value = getattr(profile, name)
            if value is not None and (name != "x_default_language" or value):
                seo[name] = value
    from cms.services.langs import LanguageResolver
    langs = tuple(LanguageResolver().parse_language_csv(values["languages"]))
    if profile and metadata.get("seo", {}).get("x_default_language", "en") not in langs:
        metadata.setdefault("seo", {})["x_default_language"] = langs[0]
    host = profile.canonical_host if profile else None
    serialized = json.dumps([root_id, host, values, metadata, str(profile.revision) if profile else None], sort_keys=True, default=str)
    revision = sha256(serialized.encode()).hexdigest()[:24]
    overrides = frozenset(name for name in ("site_name", "title", "logo", "favicon", "brand_name", "default_description") if profile and getattr(profile, name) is not None)
    return SiteContext(root_id, host, EffectiveConfig(**values, metadata=freeze(metadata), overrides=overrides), revision, langs, root.slug if root else None)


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
