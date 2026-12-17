# -*- coding: utf-8 -*-
"""
Website Maintenance Middleware

Version: 1.0.0
Author: Timur Kady
email: kadyevtr@yandex.com
"""

from __future__ import annotations

import ipaddress

from django.conf import settings
from django.template.response import TemplateResponse
from django.urls import Resolver404, resolve
from django.http import Http404, HttpResponse

from cms.models import SiteConfiguration


class ProxyAwareClientIpResolver:
    """Resolve client IP using trusted proxy settings and proxy headers."""

    FORWARDED_FOR_HEADER = "HTTP_X_FORWARDED_FOR"

    def __init__(self, trusted_proxy_ips: list[str] | tuple[str, ...]) -> None:
        """Store normalized trusted proxy IPs."""

        self._trusted_proxy_ips = {
            normalized
            for normalized in (self._normalize_ip(ip) for ip in trusted_proxy_ips)
            if normalized
        }

    def resolve(self, request) -> str:
        """Return request client IP derived from trusted proxy chain or REMOTE_ADDR."""

        remote_addr = self._normalize_ip(request.META.get("REMOTE_ADDR"))
        if not remote_addr:
            return ""

        if remote_addr not in self._trusted_proxy_ips:
            return remote_addr

        forwarded_chain = self._parse_forwarded_chain(request.META.get(self.FORWARDED_FOR_HEADER))
        if not forwarded_chain:
            return remote_addr

        chain_with_proxy = [*forwarded_chain, remote_addr]
        for candidate in reversed(chain_with_proxy):
            if candidate not in self._trusted_proxy_ips:
                return candidate
        return forwarded_chain[0]

    def _parse_forwarded_chain(self, header_value: str | None) -> list[str]:
        """Return validated X-Forwarded-For chain values."""

        if not header_value:
            return []
        parsed: list[str] = []
        for part in str(header_value).split(","):
            normalized = self._normalize_ip(part)
            if normalized:
                parsed.append(normalized)
        return parsed

    def _normalize_ip(self, value: str | None) -> str:
        """Return canonical IP string or empty string for invalid input."""

        raw_value = str(value or "").strip()
        if not raw_value:
            return ""
        try:
            return str(ipaddress.ip_address(raw_value))
        except ValueError:
            return ""


class ProxyHeaderClientIpMiddleware:
    """Populate request.client_ip using trusted proxy header resolution."""

    def __init__(self, get_response):
        """Store downstream callable for request processing."""

        self.get_response = get_response

    def __call__(self, request):
        """Attach resolved client IP to the request before downstream processing."""

        resolver = ProxyAwareClientIpResolver(getattr(settings, "TRUSTED_PROXY_IPS", []))
        request.client_ip = resolver.resolve(request)  # pyright: ignore[reportAttributeAccessIssue]
        return self.get_response(request)


class SiteMaintenanceMiddleware:
    """Serve the maintenance page for public Website routes while ``site_up`` is off.

    The site's own ``SiteProfile.site_up`` is the public Website maintenance flag
    (roots without a profile still use the legacy singleton value). Only the
    routes classified as the public Website are gated: the view names in
    ``CMS_MAINTENANCE_VIEW_NAMES`` and the URL namespaces in
    ``CMS_MAINTENANCE_NAMESPACES``. Every other route (admin, health, i18n, static,
    media, APIs) always reaches its own view. URLs that do not resolve go to the
    normal Django 404/redirect pipeline. This is not a security boundary: no staff,
    header or query bypass exists.
    """

    # robots.txt is not gated: during maintenance its view answers 200 with block-all.
    DEFAULT_VIEW_NAMES = ("cms:root_redirect", "cms:page-view", "sitemap", "llms_txt")

    @property
    def PUBLIC_WEBSITE_VIEW_NAMES(self) -> frozenset[str]:
        return frozenset(getattr(settings, "CMS_MAINTENANCE_VIEW_NAMES", self.DEFAULT_VIEW_NAMES))

    @property
    def PUBLIC_WEBSITE_NAMESPACES(self) -> frozenset[str]:
        return frozenset(getattr(settings, "CMS_MAINTENANCE_NAMESPACES", ()))

    def __init__(self, get_response):
        """Store downstream callable."""
        self.get_response = get_response

    def __call__(self, request):
        """Return the maintenance response for a public Website route while the site is down."""
        if not self._is_public_website_route(request):
            return self.get_response(request)

        from cms.services.site_context import request_binding, resolve_public_page
        try:
            site = request_binding(request)
            # Unbound legacy trees may still have an appearance/availability profile.
            match = resolve(request.path_info, urlconf=getattr(request, "urlconf", None))
            lang = match.kwargs.get("lang")
            if lang:
                resolve_public_page(request, match.kwargs.get("url", ""), lang)
                site = getattr(request, "website_site_context", site)
            request.website_site_context = site
        except Http404:
            return HttpResponse(status=404)
        site_configuration = site.config
        if site_configuration.site_up:
            return self.get_response(request)

        # The maintenance page is not the page at this URL: no page metadata (#5).
        request.website_maintenance = True
        response = TemplateResponse(
            request=request,
            template="website/pages/maintenance.html",
            context={
                "site_name": site_configuration.site_name,
                "maintenance_message": site_configuration.maintenance_message,
            },
            status=503,
        )
        response["Retry-After"] = "300"
        return response.render()

    def _is_public_website_route(self, request) -> bool:
        """Return True when the request resolves to a public Website view."""
        try:
            match = resolve(request.path_info, urlconf=getattr(request, "urlconf", None))
        except Resolver404:
            return False
        from cms.views.seo import RobotsView
        if getattr(match.func, "view_class", None) is RobotsView:
            return False  # must stay reachable (block-all) whatever the host lists
        return (
            match.view_name in self.PUBLIC_WEBSITE_VIEW_NAMES
            or match.namespace in self.PUBLIC_WEBSITE_NAMESPACES
        )


# The End
