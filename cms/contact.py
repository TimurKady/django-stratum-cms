"""Contact form of a site (1.5.0): the form, visitor-facing texts and the hand-over to the host's delivery.

The CMS validates, protects and hands a message to ``settings.CMS_CONTACT_DELIVERY`` (a dotted path to a
callable taking one JSON-serialisable ``dict``). SMTP, secrets, Celery and the mail infrastructure belong to
the host project; nothing is stored here. The recipient is read from the site profile on the server only.
"""
import logging
import re

from django import forms
from django.conf import settings

logger = logging.getLogger(__name__)

MESSAGE_MAX_LENGTH = 5000
RATE_LIMIT_SECONDS = 60
CONTROL = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")

# English source texts; the visitor sees them in the page language through the CMS translator
# (unchanged English when the translator is absent or has no translation yet).
TEXTS = {
    "title": "Talk to our team",
    "name": "Name",
    "email": "Email",
    "company": "Company (optional)",
    "role": "Role (optional)",
    "message": "Message",
    "close": "Close",
    "send": "Send",
    "loading": "Loading\u2026",
    "load_error": "Could not load the form. Please try again.",
    "privacy": "See our {link} for information about personal data processing.",
    "privacy_label": "Privacy Notice",
    "sent": "Thanks! We received your message and will get back to you.",
    "invalid": "Please complete all required fields and try again.",
    "rate_limited": "Too many requests. Please try again in a minute.",
    "failed": "Could not send your message right now. Please try again later.",
}


def text(key, lang):
    """One visitor-facing text in the page language; never raises (a translator problem must not break the form)."""
    source = TEXTS[key]
    try:
        from cms.translator.utils import translate
        return translate(source, lang) or source
    except Exception:
        return source


def texts(lang, *keys):
    return {key: text(key, lang) for key in (keys or TEXTS)}


def privacy_parts(profile, lang):
    """The privacy sentence split around its link, or None when the site has no privacy notice."""
    url = (profile.contact_privacy_url or "").replace("{lang}", lang)
    if not url:
        return None
    sentence = text("privacy", lang)
    if "{link}" in sentence:
        before, after = sentence.split("{link}", 1)
    else:  # the translator dropped the placeholder: keep the sentence and add the link after it
        before, after = sentence.rstrip(" .") + ": ", "."
    return {"before": before, "after": after, "label": text("privacy_label", lang), "url": url}


def one_line(value):
    return " ".join(CONTROL.sub(" ", value or "").split())


class ContactForm(forms.Form):
    """The former Talk-to-our-team form: same fields, plus a bounded message and single-line headers."""

    name = forms.CharField(max_length=120)
    email = forms.EmailField(max_length=254)
    company = forms.CharField(max_length=200, required=False)
    role = forms.CharField(max_length=200, required=False)
    message = forms.CharField(max_length=getattr(settings, "CMS_CONTACT_MESSAGE_MAX_LENGTH", MESSAGE_MAX_LENGTH))
    # Honeypot: people never see it; a filled value marks a bot.
    website = forms.CharField(required=False)
    # The page the visitor wrote from (informational; checked by the view).
    page = forms.CharField(required=False, max_length=500)

    def clean_name(self):
        return self._single_line("name")

    def clean_company(self):
        return self._single_line("company")

    def clean_role(self):
        return self._single_line("role")

    def clean_message(self):
        value = CONTROL.sub("", (self.cleaned_data.get("message") or "").replace("\r\n", "\n").replace("\r", "\n")).strip()
        if not value:
            raise forms.ValidationError("Required.")
        return value

    def _single_line(self, name):
        value = one_line(self.cleaned_data.get(name))
        if name == "name" and not value:
            raise forms.ValidationError("Required.")
        return value

    @property
    def is_bot(self):
        return bool(self.data.get("website"))


def delivery():
    """The host's delivery callable, or None when the host has not configured one."""
    from django.utils.module_loading import import_string
    path = getattr(settings, "CMS_CONTACT_DELIVERY", None)
    return import_string(path) if path else None
