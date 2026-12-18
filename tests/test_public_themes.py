from types import SimpleNamespace

import pytest
import django

django.setup()
from django.core.exceptions import ImproperlyConfigured
from django.test import override_settings

from cms.services.config import SiteConfigurationService
from cms.siteprofile_form import SiteProfileForm
from cms.themes import BootswatchThemeCatalog


THEME = {"label": "Host Light", "css": "website/vendors/bootswatch/flatly/bootstrap.min.css"}
LEGACY = {**THEME, "label": "Legacy Dark", "mode": "dark"}  # pre-1.4.0 registration: "mode" accepted, ignored


@override_settings(CMS_PUBLIC_THEMES={"host-light": THEME, "legacy-dark": LEGACY})
def test_single_theme_catalogue_for_both_modes():
    catalogue = BootswatchThemeCatalog.get_choices()
    assert ("host-light", "Host Light") in catalogue and ("legacy-dark", "Legacy Dark") in catalogue
    assert BootswatchThemeCatalog.get_choices("light") == BootswatchThemeCatalog.get_choices("dark") == catalogue
    form = SiteProfileForm()
    assert list(form.fields["light_theme"].choices) == list(form.fields["dark_theme"].choices) == catalogue
    service = SiteConfigurationService()
    paths = service.get_bootswatch_css_urls(SimpleNamespace(light_theme="host-light", dark_theme="host-light"))
    assert paths == {"light": THEME["css"], "dark": THEME["css"]}
    paths = service.get_bootswatch_css_urls(SimpleNamespace(light_theme="legacy-dark", dark_theme="darkly"))
    assert paths == {"light": THEME["css"], "dark": "website/vendors/bootswatch/darkly/bootstrap.min.css"}


@override_settings(CMS_PUBLIC_THEMES={"host-light": {**THEME, "css": "missing/theme.css"}})
def test_missing_host_theme_falls_back():
    assert "host-light" not in dict(BootswatchThemeCatalog.get_choices())
    paths = SiteConfigurationService().get_bootswatch_css_urls(SimpleNamespace(light_theme="host-light", dark_theme="b"))
    assert paths == {"light": None, "dark": None}


@override_settings(CMS_PUBLIC_THEMES={"flatly": THEME})
def test_conflicting_identifier_is_configuration_error():
    with pytest.raises(ImproperlyConfigured):
        BootswatchThemeCatalog.get_choices()
