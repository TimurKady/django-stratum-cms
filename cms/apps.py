"""Django application configuration of the CMS."""

from django.apps import AppConfig


class CmsConfig(AppConfig):
    name = "cms"
    label = "cms"
    verbose_name = "Web Site Pages"
    default_auto_field = "django.db.models.BigAutoField"

    def ready(self):
        """Application is ready."""
        from . import signals  # noqa: F401
