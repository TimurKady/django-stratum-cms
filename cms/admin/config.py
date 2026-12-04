# -*- coding: utf-8 -*-
"""
Web Site Configuration Admin Model

Version: 1.0.0
Author: Timur Kady
email: kadyevtr@yandex.com
"""

from __future__ import annotations

from django.contrib import admin

from ..models import SiteConfiguration


@admin.register(SiteConfiguration)
class SiteConfigurationAdmin(admin.ModelAdmin):
    """Admin model for singleton site configuration."""

    fields = (
        "site_name",
        "languages",
        "light_theme",
        "dark_theme",
        "site_up",
        "metadata",
    )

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
        obj, _ = SiteConfiguration.objects.get_or_create(pk=1)
        return self.change_view(request, str(obj.pk), extra_context=extra_context)


# The End

