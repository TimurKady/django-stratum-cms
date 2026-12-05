# -*- coding: utf-8 -*-
"""
Web Site Configuration Admin Model

Version: 1.0.0
Author: Timur Kady
email: kadyevtr@yandex.com
"""

from __future__ import annotations

from django.contrib import admin
from django.conf import settings
from django.core.exceptions import PermissionDenied
from django.http import HttpResponseRedirect
from django.urls import reverse

from ..models import SiteConfiguration
from .base import ModelAdmin


@admin.register(SiteConfiguration)
class SiteConfigurationAdmin(ModelAdmin):
    """Admin model for singleton site configuration."""

    fields = (
        "site_name",
        "languages",
        "light_theme",
        "dark_theme",
        "site_up",
        "metadata",
    )
    editor_fieldsets = (
        ("Website", {"fields": ("site_name", "languages", "site_up")}),
        ("Appearance", {"fields": ("light_theme", "dark_theme")}),
        ("Advanced", {"fields": ("metadata",)}),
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

