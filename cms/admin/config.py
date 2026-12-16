# -*- coding: utf-8 -*-
"""
Web Site Configuration Admin Model

Version: 1.0.0
Author: Timur Kady
email: kadyevtr@yandex.com
"""

from __future__ import annotations

from django import forms
from django.contrib import admin
from django.core.exceptions import ValidationError
from django.conf import settings
from django.core.exceptions import PermissionDenied
from django.http import HttpResponseRedirect
from django.urls import reverse

from ..models import SiteConfiguration
from .base import ModelAdmin


DEPRECATED_COLUMNS = ("site_name", "languages", "light_theme", "dark_theme", "site_up")


def deprecated_metadata(metadata):
    """The CMS 1.2 public-site keys of the singleton metadata, frozen since 1.3.0 (#5)."""
    metadata = metadata if isinstance(metadata, dict) else {}
    branding = metadata.get("branding")
    return {
        "branding.public_website": branding.get("public_website") if isinstance(branding, dict) else None,
        "seo": metadata.get("seo"),
        "maintenance_message": metadata.get("maintenance_message"),
    }


class SiteConfigurationForm(forms.ModelForm):
    class Meta:
        model = SiteConfiguration
        fields = ("metadata",)

    def clean_metadata(self):
        value = self.cleaned_data.get("metadata")
        if deprecated_metadata(value) != deprecated_metadata(self.instance.metadata):
            raise ValidationError(
                "branding.public_website, seo and maintenance_message are legacy public site settings. "
                "They are read-only here; edit each site's values in Sites.")
        return value


@admin.register(SiteConfiguration)
class SiteConfigurationAdmin(ModelAdmin):
    """Advanced, CMS-wide configuration. Legacy public site values are read-only (#5)."""

    form = SiteConfigurationForm
    fields = ("metadata", *DEPRECATED_COLUMNS)
    readonly_fields = DEPRECATED_COLUMNS
    editor_fieldsets = (
        ("Advanced", {"fields": ("metadata",)}),
        ("Legacy public values (read-only)", {"fields": DEPRECATED_COLUMNS,
            "description": "Values used by CMS 1.2 and by root pages that have no site profile yet. Configure sites in Sites."}),
    )

    def get_fieldsets(self, request, obj=None):
        fieldsets = super().get_fieldsets(request, obj)
        if getattr(settings, "CMS_EDITOR_ENABLED", False) and not request.user.is_superuser:
            return [(name, options) for name, options in fieldsets if "metadata" not in options["fields"]]
        return fieldsets

    def has_add_permission(self, request):
        """Return whether user can create a new configuration instance."""
        if SiteConfiguration.objects.exists():
            return False
        return super().has_add_permission(request)

    def has_delete_permission(self, request, obj=None):
        """Disable delete permission for singleton configuration."""
        return False

    def changelist_view(self, request, extra_context=None):
        """Redirect changelist to singleton object change page."""
        if not self.has_view_or_change_permission(request):
            raise PermissionDenied
        obj = SiteConfiguration.objects.filter(pk=1).first()
        if obj is None:
            if not self.has_add_permission(request):
                raise PermissionDenied
            return HttpResponseRedirect(reverse(f"{self.admin_site.name}:cms_siteconfiguration_add"))
        return self.change_view(request, str(obj.pk), extra_context=extra_context)


# The End

