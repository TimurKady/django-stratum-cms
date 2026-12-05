"""Select the CMS admin site through Django's standard AdminConfig hook."""
from django.contrib.admin.apps import AdminConfig


class CmsAdminConfig(AdminConfig):
    default_site = "cms.editor.site.CmsAdminSite"

    def ready(self):
        from django.conf import settings
        from django.core.exceptions import ImproperlyConfigured

        if not getattr(settings, "CMS_EDITOR_ENABLED", False):
            raise ImproperlyConfigured("CmsAdminConfig requires CMS_EDITOR_ENABLED=True.")
        apps = list(settings.INSTALLED_APPS)
        unfold_config = "unfold.apps.BasicAppConfig"
        if unfold_config not in apps or apps.index(unfold_config) > apps.index("cms.editor.apps.CmsAdminConfig"):
            raise ImproperlyConfigured("Place unfold.apps.BasicAppConfig before cms.editor.apps.CmsAdminConfig; the default unfold config replaces the custom site.")
        if "unfold.contrib.import_export" not in apps:
            raise ImproperlyConfigured("CMS editor requires unfold.contrib.import_export.")
        if any(app.startswith("admin_interface") for app in apps):
            raise ImproperlyConfigured("Do not combine CMS editor with django-admin-interface.")
        super().ready()

        # Adapt only Django's stock registrations. Host-owned user admins stay untouched.
        from django.contrib import admin
        from django.contrib.auth import get_user_model
        from django.contrib.auth.admin import UserAdmin, GroupAdmin
        from django.contrib.auth.models import Group
        from cms.admin.base import ModelAdmin, tab_fieldsets

        class CmsUserAdmin(UserAdmin, ModelAdmin):
            def get_fieldsets(self, request, obj=None):
                return tab_fieldsets(super().get_fieldsets(request, obj))

        class CmsGroupAdmin(GroupAdmin, ModelAdmin):
            editor_fieldsets = (("Group", {"fields": ("name",)}), ("Permissions", {"fields": ("permissions",)}))

        for model, original, replacement in (
            (get_user_model(), UserAdmin, CmsUserAdmin), (Group, GroupAdmin, CmsGroupAdmin),
        ):
            registered = admin.site._registry.get(model)
            if registered is not None and type(registered) is original:
                admin.site.unregister(model)
                admin.site.register(model, replacement)
