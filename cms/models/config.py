# -*- coding: utf-8 -*-
"""
Created on Mon May 26 12:05:19 2025

@author: kadye
"""

from django.db import models, transaction, connection
from django.core.cache import cache
from cms.translator.utils import translate as _
from cms.themes import BootswatchThemeCatalog


# Dynamic cache-backed catalog of available themes.
BOOTSWATCH_THEMES = BootswatchThemeCatalog.get_choices


class SiteConfiguration(models.Model):
    """Site Configuration class."""

    translator_api_key_encrypted = models.TextField(default="", blank=True, editable=False, serialize=False)

    site_name = models.CharField(
        max_length=100,
        verbose_name=_("Site name"),
        help_text=_("The name of the site to be used in headers and templates.")
    )

    languages = models.CharField(
        max_length=255,
        default="en",
        verbose_name=_("Supported languages"),
        help_text=_("Example: en, ru, kz, uz")
    )

    light_theme = models.CharField(
        max_length=30,
        choices=BOOTSWATCH_THEMES,
        null=True,
        blank=True,
        verbose_name=_("Light Theme"),
        help_text=_("Theme for light mode. Use 'b' to disable Bootswatch and keep Bootstrap default."),
    )

    dark_theme = models.CharField(
        max_length=30,
        choices=BOOTSWATCH_THEMES,
        null=True,
        blank=True,
        verbose_name=_("Dark Theme"),
        help_text=_("Theme for dark mode. Use 'b' to disable Bootswatch and keep Bootstrap default."),
    )

    site_up = models.BooleanField(
        default=False,
        verbose_name=_("Site up"),
        help_text=_("If disabled, visitors will see the maintenance page."),
    )

    metadata = models.JSONField(
        default=dict,
        null=True,
        blank=True,
        verbose_name=_("Additional data"),
    )

    class Meta:
        """Meta class."""

        verbose_name = _("Site Configuration")
        verbose_name_plural = _("Site Configuration")

    def __str__(self):
        """Return object string."""
        return self.site_name or str(_("Site Configuration"))

    @property
    def langs(self):
        """Return supported language codes."""
        return self.get_supported_languages()

    def get_supported_languages(self):
        """Return supported languages list."""
        from cms.services.langs import LanguageResolver

        resolver = LanguageResolver()
        return resolver.parse_language_csv(self.languages)

    @classmethod
    def get_solo(cls):
        """Return singleton, cached."""
        cache_key = "site_configuration"
        if connection.in_atomic_block:
            return cls.objects.get_or_create(pk=1)[0]
        config = cache.get(cache_key)

        if config is None:
            config, _ = cls.objects.get_or_create(pk=1)
            cache.set(cache_key, config, timeout=60 * 60)

        return config

    def save(self, *args, **kwargs):
        """Save singleton."""
        self.pk = 1  # enforce singleton
        super().save(*args, **kwargs)
        cache_key = "site_configuration"
        transaction.on_commit(lambda: cache.delete(cache_key))


#TheEnd
