from types import SimpleNamespace

import pytest
import django

django.setup()
from django.core.exceptions import ImproperlyConfigured
from django.test import override_settings

from cms.services.config import SiteConfigurationService
from cms.siteprofile_form import SiteProfileForm
from cms.themes import BootswatchThemeCatalog


THEME = {"label": "Host Light", "css": "website/vendors/bootswatch/flatly/bootstrap.min.css", "mode": "light"}


@override_settings(CMS_PUBLIC_THEMES={"host-light": THEME})
def test_host_theme_modes_and_rendering():
    assert ("host-light", "Host Light") in BootswatchThemeCatalog.get_choices("light")
    assert "host-light" not in dict(BootswatchThemeCatalog.get_choices("dark"))
    form = SiteProfileForm()
    assert "host-light" in dict(form.fields["light_theme"].choices)
    assert "host-light" not in dict(form.fields["dark_theme"].choices)
    service = SiteConfigurationService()
    paths = service.get_bootswatch_css_urls(SimpleNamespace(light_theme="host-light", dark_theme="host-light"))
    assert paths == {"light": THEME["css"], "dark": "website/vendors/bootswatch/darkly/bootstrap.min.css"}


@override_settings(CMS_PUBLIC_THEMES={"host-light": {**THEME, "css": "missing/theme.css"}})
def test_missing_host_theme_falls_back():
    assert "host-light" not in dict(BootswatchThemeCatalog.get_choices("light"))
    paths = SiteConfigurationService().get_bootswatch_css_urls(SimpleNamespace(light_theme="host-light", dark_theme="b"))
    assert paths == {"light": None, "dark": None}


@override_settings(CMS_PUBLIC_THEMES={"flatly": THEME})
def test_conflicting_identifier_is_configuration_error():
    with pytest.raises(ImproperlyConfigured):
        BootswatchThemeCatalog.get_choices()
