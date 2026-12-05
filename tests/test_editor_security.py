"""Permanent contracts: direct workspace access and scoped singleton writes.

Run with DJANGO_SETTINGS_MODULE=tests.editor_settings. These guard permission
bypasses and loss of host-owned configuration, rather than presentation details.
"""
import os

import django
import pytest

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "tests.settings")
django.setup()

from django.conf import settings
from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group, Permission
from django.contrib.admin.models import LogEntry
from django.core.cache import cache
from django.core.management import call_command
from django.db import connection
from django.test import Client

from cms.models import SiteConfiguration

pytestmark = pytest.mark.skipif(not getattr(settings, "CMS_EDITOR_ENABLED", False), reason="Optional editor host only")


@pytest.fixture(scope="module", autouse=True)
def editor_database():
    name = connection.creation.create_test_db(verbosity=0, autoclobber=True, serialize=False)
    yield
    connection.creation.destroy_test_db(name, verbosity=0)


@pytest.fixture(autouse=True)
def editor_site(editor_database):
    call_command("flush", verbosity=0, interactive=False)
    cache.clear()
    SiteConfiguration.objects.create(pk=1, site_name="Fixture", languages="en", site_up=False,
        metadata={"host": {"retained": 17}, "seo": {"custom": "keep", "brand_name": "Before"}})


def staff(*permissions):
    user = get_user_model().objects.create_user(username="operator", is_staff=True)
    group = Group.objects.create(name="Site operators")
    group.permissions.set(Permission.objects.filter(codename__in=permissions))
    user.groups.add(group)
    client = Client()
    client.force_login(user)
    return client


@pytest.mark.parametrize("route", ["settings", "appearance", "system"])
def test_direct_workspace_urls_enforce_permissions(route):
    path = f"/admin/{route}/"
    assert Client().get(path).status_code == 302
    client = staff()
    assert client.get(path).status_code == 403
    assert client.post(path, {"site_up": "on"}).status_code == 403
    assert not SiteConfiguration.objects.get(pk=1).site_up
    assert b"Fixture" not in client.get("/admin/").content


def test_read_only_permission_and_csrf_are_enforced():
    client = staff("view_siteconfiguration")
    assert client.get("/admin/settings/").status_code == 200
    assert b"read-only access" in client.get("/admin/appearance/").content
    assert client.post("/admin/settings/", {"site_name": "Denied"}).status_code == 403
    user = get_user_model().objects.get(username="operator")
    user.groups.first().permissions.add(Permission.objects.get(codename="change_siteconfiguration"))
    protected = Client(enforce_csrf_checks=True)
    protected.force_login(user)
    assert protected.post("/admin/settings/", {"site_name": "Denied"}).status_code == 403
    assert SiteConfiguration.objects.get(pk=1).site_name == "Fixture"


def test_appearance_does_not_overwrite_settings_or_metadata():
    client = staff("change_siteconfiguration")
    response = client.post("/admin/appearance/", {"light_theme": "b", "dark_theme": "darkly", "site_up": "on", "site_name": "Injected"})
    assert response.status_code == 302
    config = SiteConfiguration.objects.get(pk=1)
    assert (config.light_theme, config.dark_theme) == ("b", "darkly")
    assert config.site_name == "Fixture" and not config.site_up
    assert config.metadata == {"host": {"retained": 17}, "seo": {"custom": "keep", "brand_name": "Before"}}


def test_settings_preserve_host_keys_and_require_availability_confirmation():
    client = staff("change_siteconfiguration")
    data = {"site_name": "Updated", "languages": "en,de", "brand_name": "After", "site_up": "on", "light_theme": "cerulean"}
    assert client.post("/admin/settings/", data).status_code == 200
    assert not SiteConfiguration.objects.get(pk=1).site_up
    data["confirm_availability"] = "on"
    assert client.post("/admin/settings/", data).status_code == 302
    config = SiteConfiguration.objects.get(pk=1)
    assert config.site_up and config.site_name == "Updated"
    assert config.light_theme is None
    assert config.metadata["host"] == {"retained": 17}
    assert config.metadata["seo"] == {"custom": "keep", "brand_name": "After"}
    assert LogEntry.objects.filter(object_id="1", action_flag=2).exists()


def test_malformed_existing_metadata_is_not_silently_erased():
    SiteConfiguration.objects.filter(pk=1).update(metadata={"seo": "host-owned legacy value"})
    client = staff("change_siteconfiguration")
    assert client.post("/admin/settings/", {"site_name": "Fixture", "languages": "en"}).status_code == 200
    assert SiteConfiguration.objects.get(pk=1).metadata == {"seo": "host-owned legacy value"}
