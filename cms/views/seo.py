# -*- coding: utf-8 -*-
"""
Public website discovery files: robots.txt, sitemap.xml and llms.txt.

All three are served by Django at the site root, per domain, from the database (the web
server owns no copy of them; profile changes apply without a reload). Absolute URLs are
built from the site's canonical host over HTTPS, never from the request Host.

Both settings are optional: an unset ``WEBSITE_CRAWL_POLICY`` means ``prelaunch`` and an
unset ``WEBSITE_CANONICAL_HOST`` means no fallback host (the views stay closed, never 500).

Gate (``discovery_open``): ``WEBSITE_CRAWL_POLICY=launch``, the site available and the
request on its canonical host. Otherwise robots.txt is block-all (always 200), and
sitemap.xml and llms.txt disclose nothing: 503 + Retry-After while the site is in
maintenance, 404 in prelaunch or on another host.
"""

from __future__ import annotations

from xml.sax.saxutils import escape

from django.conf import settings
from django.core.exceptions import DisallowedHost
from django.http import Http404, HttpResponse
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


def crawl_policy() -> str:
    """``WEBSITE_CRAWL_POLICY``; an unset setting means ``prelaunch`` (closed)."""
    return str(getattr(settings, "WEBSITE_CRAWL_POLICY", "") or "prelaunch")


def fallback_host() -> str:
    """``WEBSITE_CANONICAL_HOST`` for trees without a domain; empty when unset."""
    return str(getattr(settings, "WEBSITE_CANONICAL_HOST", "") or "").strip().rstrip(".").lower()


def canonical_origin(site=None) -> str:
    """Return the one public HTTPS origin, e.g. ``https://www.example.com``.

    Empty when neither the site nor ``WEBSITE_CANONICAL_HOST`` names a host.
    """
    if site and site.origin:
        return site.origin
    host = fallback_host()
    return f"https://{host}" if host else ""


def _request_host(request) -> str:
    """Return the validated request hostname without port, or an empty string."""
    try:
        host = request.get_host()
    except DisallowedHost:  # Never open crawling for an unvalidated host.
        return ""
    domain, _port = split_domain_port(host)
    return domain


def site_profile(site):
    """The profile whose texts a domain serves; unbound (legacy-host) trees have none."""
    if not site or not site.canonical_host or site.root_id is None:
        return None
    from cms.models import SiteProfile
    return SiteProfile.objects.filter(root_id=site.root_id).first()


def discovery_open(request, site) -> bool:
    """Launch policy, site available, request on the site's canonical host."""
    expected = site.canonical_host or fallback_host()
    return (
        crawl_policy() == "launch"
        and bool(site.config.site_up)
        and bool(expected)
        and _request_host(request).rstrip(".").lower() == expected
    )


def unavailable():
    """Maintenance contract for discovery files that would disclose the site."""
    response = HttpResponse("Temporarily unavailable.\n", status=503, content_type=TEXT_CONTENT_TYPE)
    response["Retry-After"] = "300"
    return response


def effective_robots(site, profile=None):
    """The launch robots.txt of ``site`` (``cms.services.robots.Effective``)."""
    from cms.services import robots
    profile = site_profile(site) if profile is None else profile
    return robots.effective(profile.robots_txt if profile else "", languages=list(site.languages),
                            sitemap_url=f"{canonical_origin(site)}/sitemap.xml")


class RobotsPolicy:
    """Build robots.txt for the configured crawl policy and the requesting host."""

    def build(self, *, request) -> str:
        """Block-all unless launch, site available and canonical host; then the site's rules."""
        from cms.services.site_context import request_binding
        try:
            site = request_binding(request)
        except Http404:  # unknown host: still a valid, closed robots.txt
            return PRELAUNCH_ROBOTS
        if not discovery_open(request, site):
            return PRELAUNCH_ROBOTS
        return self.build_launch(languages=list(site.languages), site=site)

    def build_launch(self, *, languages: list[str], site=None) -> str:
        """The profile's robots.txt (or the automatic one) with the required restrictions."""
        if site is None:
            from cms.services import robots
            return robots.default_robots(languages, f"{canonical_origin(site)}/sitemap.xml")
        return effective_robots(site).text


class RobotsView(View):
    """Serve robots.txt; always 200, block-all unless the site is open for crawling."""

    def get(self, request):
        """Return robots.txt content."""
        return HttpResponse(RobotsPolicy().build(request=request), content_type=TEXT_CONTENT_TYPE)


class LlmsView(View):
    """Serve the site's own llms.txt (profile text); 404 when empty or not open."""

    def get(self, request):
        from cms.services.robots import normalize_text
        from cms.services.site_context import request_binding
        site = request_binding(request)
        if not site.config.site_up:
            return unavailable()
        if not discovery_open(request, site):
            raise Http404("llms.txt is not published")
        profile = site_profile(site)
        text = normalize_text(profile.llms_txt if profile else "")
        if not text:
            raise Http404("This site has no llms.txt")
        return HttpResponse(text, content_type=TEXT_CONTENT_TYPE)


class SitemapView(View):
    """Serve sitemap.xml for public, published, indexable CMS pages only."""

    def get(self, request):
        """Return XML sitemap with canonical HTTPS URLs for every active language."""
        from cms.services.site_context import request_binding
        site = request_binding(request)
        if not site.config.site_up:
            return unavailable()
        if not discovery_open(request, site):
            raise Http404("The sitemap is not published")
        origin = canonical_origin(site)
        entries = self.entries(site=site, urlconf=getattr(request, "urlconf", None))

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

    def entries(self, *, site, urlconf=None) -> dict[str, str]:
        """``{path: lastmod}`` of the site, without paths its effective robots.txt disallows."""
        from cms.services.robots import allowed, rules_for
        rules = rules_for(effective_robots(site).text)
        entries: dict[str, str] = {}
        for path, lastmod in self.iter_entries(languages=list(site.languages), site=site, urlconf=urlconf):
            if allowed(rules, path):
                entries.setdefault(path, lastmod)
        return entries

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
