# -*- coding: utf-8 -*-
"""
Public website discovery files: robots.txt and sitemap.xml.

Both are served by Django at the site root (the web server owns
no copy of them). Absolute URLs are always built from ``WEBSITE_CANONICAL_HOST`` over
HTTPS, never from the request Host, so a staging/dev hostname is never advertised.
"""

from __future__ import annotations

from xml.sax.saxutils import escape

from django.conf import settings
from django.core.exceptions import DisallowedHost
from django.http import HttpResponse
from django.http.request import split_domain_port
from django.urls import Resolver404, resolve
from django.views import View

from cms.conf import private_roots
from cms.models import WebPage
from cms.models.webpage import Visibility
from cms.services.langs import LanguageResolver
from cms.services.page_response_mode import WebsitePageResponseModeResolver
from cms.views.page import PageViewResolver

TEXT_CONTENT_TYPE = "text/plain; charset=utf-8"

def private_root_prefixes() -> tuple[str, ...]:
    """Root-level route families that are never public website content (``CMS_ROBOTS_DISALLOW_PREFIXES``)."""
    return tuple(getattr(settings, "CMS_ROBOTS_DISALLOW_PREFIXES", ("/admin/", "/i18n/", "/treenode/")))


def private_locale_segments() -> tuple[str, ...]:
    """Locale-prefixed route families (``/<lang>/<segment>/``) that are not CMS content
    (``CMS_ROBOTS_DISALLOW_LOCALE_SEGMENTS``)."""
    return tuple(getattr(settings, "CMS_ROBOTS_DISALLOW_LOCALE_SEGMENTS", ()))


PRELAUNCH_ROBOTS = "User-agent: *\nDisallow: /\n"


def canonical_origin(site=None) -> str:
    """Return the one public HTTPS origin, e.g. ``https://cortexsuite.app``."""
    return site.origin if site and site.origin else f"https://{settings.WEBSITE_CANONICAL_HOST}"


def _request_host(request) -> str:
    """Return the validated request hostname without port, or an empty string."""
    try:
        host = request.get_host()
    except DisallowedHost:  # Never open crawling for an unvalidated host.
        return ""
    domain, _port = split_domain_port(host)
    return domain


class RobotsPolicy:
    """Build robots.txt for the configured crawl policy and the requesting host."""

    def build(self, *, request) -> str:
        """Return block-all unless policy is ``launch`` and the host is canonical."""
        from cms.services.site_context import request_binding
        site = request_binding(request)
        if settings.WEBSITE_CRAWL_POLICY != "launch":
            return PRELAUNCH_ROBOTS
        if _request_host(request).rstrip(".").lower() != (site.canonical_host or settings.WEBSITE_CANONICAL_HOST):
            return PRELAUNCH_ROBOTS
        return self.build_launch(languages=list(site.languages), site=site)

    def build_launch(self, *, languages: list[str], site=None) -> str:
        """Return launch rules: public content allowed, private route families excluded."""
        lines = ["User-agent: *"]
        lines += [f"Disallow: {prefix}" for prefix in private_root_prefixes()]
        for lang in languages:
            lines += [f"Disallow: /{lang}/{segment}/" for segment in private_locale_segments()]
        lines += ["Allow: /", "", f"Sitemap: {canonical_origin(site)}/sitemap.xml"]
        return "\n".join(lines) + "\n"


class RobotsView(View):
    """Serve robots.txt; prelaunch (block-all) unless the OWNER-approved launch policy is set."""

    def get(self, request):
        """Return robots.txt content."""
        return HttpResponse(RobotsPolicy().build(request=request), content_type=TEXT_CONTENT_TYPE)


class SitemapView(View):
    """Serve sitemap.xml for public, published, indexable CMS pages only."""

    def get(self, request):
        """Return XML sitemap with canonical HTTPS URLs for every active language."""
        from cms.services.site_context import request_binding
        site = request_binding(request)
        origin = canonical_origin(site)
        entries: dict[str, str] = {}
        for path, lastmod in self.iter_entries(languages=list(site.languages), site=site, urlconf=getattr(request, "urlconf", None)):
            entries.setdefault(path, lastmod)

        urls = [
            "  <url>\n"
            f"    <loc>{escape(origin + path)}</loc>\n"
            f"    <lastmod>{lastmod}</lastmod>\n"
            "  </url>"
            for path, lastmod in sorted(entries.items())
        ]
        xml = (
            '<?xml version="1.0" encoding="UTF-8"?>\n'
            '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n'
            + "".join(f"{url}\n" for url in urls)
            + "</urlset>\n"
        )
        return HttpResponse(xml, content_type="application/xml; charset=utf-8")

    def iter_entries(self, *, languages: list[str], site=None, urlconf=None):
        """Yield ``(path, lastmod)`` for each page URL that really serves that page."""
        pages = (
            WebPage.objects.filter(published=True, visibility=Visibility.PUBLIC, redirect_to="")
            .select_related("parent")
            .order_by("pk")
        )
        for page in pages:
            chain = self._chain(page)
            if site and site.canonical_host and chain[0].pk != site.root_id:
                continue
            if site and not site.canonical_host:
                from cms.models import SiteProfile
                if SiteProfile.objects.filter(root_id=chain[0].pk, canonical_host__isnull=False).exists():
                    continue
            if not self._is_indexable(chain):
                continue
            tail = "/".join(node.slug for node in chain[1:])
            lastmod = page.updated_at.date().isoformat()
            for lang in languages:
                path = f"/{lang}/{tail}/" if tail else f"/{lang}/"
                if self._serves(path=path, lang=lang, tail=tail, page=page, site=site, urlconf=urlconf):
                    yield path, lastmod

    def _chain(self, page: WebPage) -> list[WebPage]:
        """Return root-to-page nodes; the root slug is never part of the public URL."""
        chain = []
        node = page
        while node is not None:
            chain.append(node)
            node = node.parent
        return chain[::-1]

    def _is_indexable(self, chain: list[WebPage]) -> bool:
        """Every node must be published, public and not a redirect; app-shell roots excluded."""
        root_slug = (chain[0].slug or "").strip().lower()
        if root_slug in private_roots():
            return False
        for node in chain:
            if not node.published or node.visibility != Visibility.PUBLIC or node.redirect_to:
                return False
        assets = chain[-1].assets if isinstance(chain[-1].assets, dict) else {}
        if str(assets.get("page_mode", "")).strip().lower() == WebsitePageResponseModeResolver.VIEW_DRIVEN_PAGE:
            return False
        return True

    def _serves(self, *, path: str, lang: str, tail: str, page: WebPage, site=None, urlconf=None) -> bool:
        """Return True only if requesting ``path`` resolves to the CMS page view for ``page``."""
        first_segment = tail.split("/", 1)[0].lower() if tail else ""
        if first_segment in private_locale_segments() or first_segment in PageViewResolver.LEGACY_BLOCKED_ROOTS:
            return False
        try:
            match = resolve(path, urlconf=urlconf)
        except Resolver404:
            return False
        if match.url_name != "page-view" or match.namespace != "cms":
            return False  # A dedicated Django route shadows this CMS path.
        if site and site.canonical_host:
            resolved = WebPage.get_by_url(tail, root_id=site.root_id)
        else:
            resolved = WebPage.get_by_url(tail, root_slug=lang, unbound_only=True)
        return resolved is not None and resolved.pk == page.pk


#TheEnd
