"""Public contact form endpoint: ``GET`` returns the form, ``POST`` validates it and hands it to the host (1.5.0)."""
import logging

from django.core.cache import cache
from django.http import Http404, JsonResponse
from django.http import HttpResponse
from django.middleware.csrf import get_token
from django.template.loader import render_to_string
from django.utils import timezone
from django.utils.cache import add_never_cache_headers
from django.utils.decorators import method_decorator
from django.utils.http import url_has_allowed_host_and_scheme
from django.views import View
from django.views.decorators.csrf import ensure_csrf_cookie

from cms.contact import RATE_LIMIT_SECONDS, ContactForm, delivery, privacy_parts, text, texts
from cms.models import SiteProfile
from cms.services.request_context import LangFromKwargsMixin
from cms.services.site_context import contact_available, request_binding

logger = logging.getLogger(__name__)


def site_profile(request, lang):
    """The profile of the site that owns the request host; the host alone decides, never a parameter of the request."""
    try:
        site = request_binding(request)
    except Http404:
        return None
    if site.root_id is None or not site.canonical_host or lang not in site.languages or not site.config.site_up:
        return None
    profile = SiteProfile.objects.filter(root_id=site.root_id).first()
    return profile if profile is not None and contact_available(profile) else None


def client_ip(request):
    """The CMS resolver's address (``ProxyHeaderClientIpMiddleware``), REMOTE_ADDR where it is not installed."""
    return str(getattr(request, "client_ip", "") or request.META.get("REMOTE_ADDR", "") or "unknown")


@method_decorator(ensure_csrf_cookie, name="get")
class ContactView(LangFromKwargsMixin, View):
    http_method_names = ["get", "post"]

    def get(self, request, lang, **kwargs):
        profile = site_profile(request, lang)
        if profile is None:
            raise Http404("Contact form is not available")
        # No request context: the fragment needs neither menus nor SEO, only the CSRF token.
        response = HttpResponse(render_to_string("website/contact/form.html", {
            "t": texts(lang, "title", "name", "email", "company", "role", "message", "close", "send", "failed"),
            "action": request.path, "privacy": privacy_parts(profile, lang), "csrf_token": get_token(request)}))
        add_never_cache_headers(response)  # carries a CSRF token
        return response

    def post(self, request, lang, **kwargs):
        profile = site_profile(request, lang)
        if profile is None:
            return self.answer(False, "failed", lang, status=404)
        form = ContactForm(request.POST)
        if form.is_bot:
            return self.answer(True, "sent", lang)  # a bot learns nothing and nothing is sent
        if not form.is_valid():
            return self.answer(False, "invalid", lang, status=400, fields=sorted(form.errors))
        # Atomic: of two simultaneous requests exactly one wins. The site identity keeps sites apart.
        key = f"cms:contact:rl:{profile.root_id}:{client_ip(request)}"
        if not cache.add(key, 1, RATE_LIMIT_SECONDS):
            return self.answer(False, "rate_limited", lang, status=429)
        try:
            deliver = delivery()
            if deliver is None:
                raise RuntimeError("CMS_CONTACT_DELIVERY is not set")
            deliver(self.payload(request, profile, form.cleaned_data, lang))
        except Exception as exc:
            cache.delete(key)  # the visitor may try again at once
            # Class only: neither the message nor personal data belong in technical logs.
            logger.error("contact_delivery_failed site=%s error=%s", profile.root_id, type(exc).__name__)
            return self.answer(False, "failed", lang, status=503)
        logger.info("contact_message_accepted site=%s", profile.root_id)
        return self.answer(True, "sent", lang)

    @staticmethod
    def answer(ok, key, lang, status=200, **extra):
        response = JsonResponse({"ok": ok, "message": text(key, lang), **extra}, status=status)
        add_never_cache_headers(response)
        return response

    @staticmethod
    def payload(request, profile, data, lang):
        page = data.get("page") or ""
        if not url_has_allowed_host_and_scheme(page, allowed_hosts={request.get_host()}, require_https=request.is_secure()):
            page = ""
        return {
            "site": {"id": profile.pk, "root_id": profile.root_id, "name": profile.site_name or "", "host": profile.canonical_host},
            "recipient": profile.contact_recipient, "subject_prefix": profile.contact_subject_prefix, "lang": lang,
            "name": data["name"], "email": data["email"], "company": data["company"], "role": data["role"],
            "message": data["message"], "page_url": page, "ip": client_ip(request),
            "ua": request.META.get("HTTP_USER_AGENT", "")[:300], "ts": timezone.now().isoformat(),
        }
