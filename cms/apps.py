"""Django application configuration of the CMS."""

from django.apps import AppConfig


class CmsConfig(AppConfig):
    name = "cms"
    label = "cms"
    verbose_name = "Web Site Pages"
    default_auto_field = "django.db.models.BigAutoField"

    def ready(self):
        """Application is ready."""
        from django.conf import settings
        if getattr(settings, "CMS_EDITOR_ENABLED", False):
            from django.apps import apps
            from django.core.exceptions import ImproperlyConfigured
            from cms.editor.apps import CmsAdminConfig
            if not isinstance(apps.get_app_config("admin"), CmsAdminConfig):
                raise ImproperlyConfigured("CMS_EDITOR_ENABLED requires cms.editor.apps.CmsAdminConfig instead of django.contrib.admin.")
        from . import signals  # noqa: F401
        # Storage backends and static/media serving guess Content-Type from the name; some
        # platforms (the Windows registry, minimal containers) lack or misreport SVG.
        import mimetypes
        mimetypes.add_type("image/svg+xml", ".svg")
