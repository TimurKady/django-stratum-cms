"""Optional public configuration attached to a root, independent of DNS."""
import re
from uuid import uuid4

from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models
from django.db.models.functions import Lower

from cms.themes import BootswatchThemeCatalog


def normalize_hostname(value):
    if not value:
        return None
    if str(value).strip().endswith(".."):
        raise ValidationError("Enter a valid hostname with at most one trailing dot.")
    value = str(value).strip().rstrip(".").lower()
    try:
        value = value.encode("idna").decode("ascii")
    except UnicodeError as exc:
        raise ValidationError("Enter a valid hostname.") from exc
    if len(value) > 253 or any(not re.fullmatch(r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?", part) for part in value.split(".")):
        raise ValidationError("Use a hostname without scheme, port, path or wildcard.")
    return value


class SiteProfile(models.Model):
    """The public configuration of one site: its own values, never inherited (CMS 1.3.0).

    Columns stay nullable at the database level so a code-only rollback to 1.2.1
    keeps working; the profile editor requires complete values.
    """

    root = models.OneToOneField("cms.WebPage", on_delete=models.CASCADE, related_name="site_profile",
                               limit_choices_to={"parent__isnull": True})
    canonical_host = models.CharField(max_length=253, null=True, blank=True, unique=True,
        help_text="Optional. One canonical DNS hostname; aliases belong in the reverse proxy. Configure DNS, TLS, ALLOWED_HOSTS and CSRF trusted origins in the host project.")
    light_theme = models.CharField(max_length=30, blank=True, default="b", choices=BootswatchThemeCatalog.get_choices,
                                  help_text="Public theme in light mode. b: Bootstrap default.")
    dark_theme = models.CharField(max_length=30, blank=True, default="darkly", choices=BootswatchThemeCatalog.get_choices,
                                 help_text="Public theme in dark mode. b: Bootstrap default.")
    base_font_size = models.PositiveSmallIntegerField(default=16, db_default=16,
        validators=[MinValueValidator(12), MaxValueValidator(24)], verbose_name="Base font size (px)",
        help_text="Root font size for this site, from 12 to 24 pixels. Default: 16 pixels.")
    site_name = models.CharField(max_length=100, null=True, blank=True, verbose_name="Site name",
        help_text="The official name of the site: og:site_name, the maintenance page and the initial value of the title and brand name.")
    title = models.CharField(max_length=200, null=True, blank=True, verbose_name="Site title",
        help_text="Shown in the site header (and as logo text) and appended to page titles in the browser tab: \"Page | Site title\".")
    logo = models.CharField(max_length=255, null=True, blank=True, editable=False)
    favicon = models.CharField(max_length=255, null=True, blank=True, editable=False)
    brand_name = models.CharField(max_length=200, null=True, blank=True, verbose_name="Brand name",
        help_text="Organization or product name for search engines (structured data).")
    default_description = models.TextField(null=True, blank=True, verbose_name="Default description",
        help_text="Used when a page has no text of its own to describe it.")
    x_default_language = models.CharField(max_length=2, blank=True, verbose_name="Default language",
        help_text="Language of the site root and of hreflang x-default.")
    languages = models.CharField(max_length=255, blank=True, verbose_name="Languages",
        help_text="Comma-separated two-letter codes, for example en, ru, tr.")
    site_up = models.BooleanField(null=True, blank=True, verbose_name="Public site available",
        help_text="If disabled, visitors of this site see the maintenance page.")
    maintenance_message = models.TextField(blank=True, default="", db_default="", verbose_name="Maintenance message",
        help_text="Optional text on the maintenance page of this site.")
    og_image = models.CharField(max_length=255, blank=True, default="", db_default="", editable=False)
    robots_txt = models.TextField(blank=True, default="", db_default="", verbose_name="robots.txt",
        help_text="Rules for search engine crawlers on this site. Empty: the automatic robots.txt. "
                  "Required CMS restrictions and the Sitemap line are always added.")
    llms_txt = models.TextField(blank=True, default="", db_default="", verbose_name="llms.txt",
        help_text="Markdown or plain text for AI agents: what the site is, guidance and links. Empty: no llms.txt (404). "
                  "Not a replacement for robots.txt or access control.")
    contact_form_enabled = models.BooleanField(default=False, db_default=False, verbose_name="Enable contact form",
        help_text="Shows the contact form (a modal window) on this site. Needs a canonical host, a recipient and CMS_CONTACT_DELIVERY in the host project.")
    contact_recipient = models.EmailField(max_length=254, blank=True, default="", db_default="", verbose_name="Recipient email",
        help_text="Where messages from this site's contact form are delivered. Never shown to visitors or sent to the browser.")
    contact_subject_prefix = models.CharField(max_length=60, blank=True, default="", db_default="", verbose_name="Email subject prefix",
        help_text="Starts the subject of every message from this site, for example [Operanda].")
    contact_privacy_url = models.CharField(max_length=255, blank=True, default="", db_default="", verbose_name="Privacy notice",
        help_text="Page or address of the privacy notice linked under the form: /{lang}/privacy/ or https://example.com/privacy/. "
                  "{lang} becomes the visitor's language. Empty: no link.")
    revision = models.UUIDField(default=uuid4, editable=False)

    class Meta:
        constraints = [models.UniqueConstraint(Lower("canonical_host"), name="cms_profile_hostname_ci")]

    def __str__(self):
        return f"{self.root} ({self.canonical_host or 'no domain'})"

    def clean(self):
        from cms.conf import private_roots
        self.canonical_host = normalize_hostname(self.canonical_host)
        if self.root_id:
            from cms.models.webpage import WebPage
            root = WebPage.objects.filter(pk=self.root_id).first()
            if root is None:
                raise ValidationError({"root": "Choose an existing root page."})
            if root.parent_id is not None:
                raise ValidationError({"root": "A site profile requires a root page."})
            if self.canonical_host and (root.slug or "").lower() in private_roots():
                raise ValidationError({"root": "Application/private roots cannot bind public domains."})
        reserved = [normalize_hostname(host) for host in getattr(settings, "CMS_RESERVED_HOSTS", ())]
        legacy = normalize_hostname(getattr(settings, "CMS_LEGACY_HOST", None))
        if self.canonical_host and self.canonical_host in [*reserved, legacy]:
            raise ValidationError({"canonical_host": "This host is reserved by the host project."})
        self.contact_subject_prefix = " ".join((self.contact_subject_prefix or "").split())
        self.contact_privacy_url = (self.contact_privacy_url or "").strip()
        if self.contact_privacy_url and not re.fullmatch(r"(/(?!/)|https?://)\S*", self.contact_privacy_url):
            raise ValidationError({"contact_privacy_url": "Use a site path starting with / or an http(s) address."})
        if self.contact_form_enabled:
            if not self.contact_recipient:
                raise ValidationError({"contact_recipient": "A recipient is required while the contact form is enabled."})
            if not self.canonical_host:
                raise ValidationError({"contact_form_enabled": "The contact form needs the canonical host of the site (General): the site is recognised by its host."})
        for name in ("languages", "x_default_language"):
            value = (getattr(self, name) or "").strip().lower()
            if value and any(not re.fullmatch(r"[a-z]{2}", code.strip()) for code in value.split(",")):
                raise ValidationError({name: "Use two-letter language codes."})
            setattr(self, name, value)
        if self.x_default_language and self.languages:
            if self.x_default_language not in self.language_codes:
                raise ValidationError({"x_default_language": "Choose one of the site languages."})

    @property
    def language_codes(self):
        from cms.services.legacy_site import parse_languages
        return parse_languages(self.languages)

    def save(self, *args, **kwargs):
        previous = type(self).objects.filter(pk=self.pk).first() if self.pk else None
        if previous:
            self._replaced_branding_files = [previous.logo, previous.favicon, previous.og_image]
        self.canonical_host = normalize_hostname(self.canonical_host)
        self.full_clean()
        self.revision = uuid4()
        if kwargs.get("update_fields") is not None:
            kwargs["update_fields"] = set(kwargs["update_fields"]) | {"revision", "canonical_host"}
        super().save(*args, **kwargs)
