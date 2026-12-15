"""Optional public configuration attached to a root, independent of DNS."""
import re
from uuid import uuid4

from django.conf import settings
from django.core.exceptions import ValidationError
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
    root = models.OneToOneField("cms.WebPage", on_delete=models.CASCADE, related_name="site_profile",
                               limit_choices_to={"parent__isnull": True})
    canonical_host = models.CharField(max_length=253, null=True, blank=True, unique=True,
        help_text="Optional. One canonical DNS hostname; aliases belong in the reverse proxy. Configure DNS, TLS, ALLOWED_HOSTS and CSRF trusted origins in the host project.")
    light_theme = models.CharField(max_length=30, blank=True, choices=BootswatchThemeCatalog.get_choices,
                                  help_text="Empty: inherit. b: Bootstrap default.")
    dark_theme = models.CharField(max_length=30, blank=True, choices=BootswatchThemeCatalog.get_choices,
                                 help_text="Empty: inherit. b: Bootstrap default.")
    site_name = models.CharField(max_length=100, null=True, blank=True, help_text="NULL inherits; empty suppresses.")
    title = models.CharField(max_length=200, null=True, blank=True)
    logo = models.CharField(max_length=255, null=True, blank=True, editable=False)
    favicon = models.CharField(max_length=255, null=True, blank=True, editable=False)
    brand_name = models.CharField(max_length=200, null=True, blank=True)
    default_description = models.TextField(null=True, blank=True)
    x_default_language = models.CharField(max_length=2, blank=True)
    languages = models.CharField(max_length=255, blank=True, help_text="Empty inherits global languages; comma-separated two-letter codes.")
    site_up = models.BooleanField(null=True, blank=True, help_text="Unknown inherits global availability; Yes/No override it.")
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
        for name in ("languages", "x_default_language"):
            value = getattr(self, name).strip().lower()
            if value and any(not re.fullmatch(r"[a-z]{2}", code.strip()) for code in value.split(",")):
                raise ValidationError({name: "Use two-letter language codes."})
            setattr(self, name, value)
        if self.x_default_language:
            from cms.models.config import SiteConfiguration
            from cms.services.langs import LanguageResolver
            langs = LanguageResolver().parse_language_csv(self.languages or SiteConfiguration.get_solo().languages)
            if self.x_default_language not in langs:
                raise ValidationError({"x_default_language": "Choose an enabled language."})

    def save(self, *args, **kwargs):
        previous = type(self).objects.filter(pk=self.pk).first() if self.pk else None
        if previous:
            self._replaced_branding_files = [previous.logo, previous.favicon]
        self.canonical_host = normalize_hostname(self.canonical_host)
        self.full_clean()
        self.revision = uuid4()
        if kwargs.get("update_fields") is not None:
            kwargs["update_fields"] = set(kwargs["update_fields"]) | {"revision", "canonical_host"}
        super().save(*args, **kwargs)
