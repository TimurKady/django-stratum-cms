"""Django application configuration of the CMS widgets (templates and static files)."""

from django.apps import AppConfig


class CmsWidgetsConfig(AppConfig):
    name = "cms.widgets"
    label = "cms_widgets"
    verbose_name = "CMS widgets"
