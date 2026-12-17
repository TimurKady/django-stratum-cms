"""``site_up`` gates only the public CMS routes named by the host project.

With ``SiteConfiguration.site_up=False`` the CMS root redirect, the catch-all page view,
sitemap.xml and llms.txt (``CMS_MAINTENANCE_VIEW_NAMES`` default) answer the maintenance
503 + ``Retry-After: 300``; robots.txt stays reachable with block-all (discovery, issue #8);
admin and unresolved URLs keep their own pipeline. The host
project widens the gate with ``CMS_MAINTENANCE_VIEW_NAMES`` / ``CMS_MAINTENANCE_NAMESPACES``.
"""

from __future__ import annotations

import os

import pytest

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "tests.settings")

import django  # noqa: E402

django.setup()

from django.core.cache import cache  # noqa: E402
from django.core.management import call_command  # noqa: E402
from django.db import connection  # noqa: E402
from django.test import Client, override_settings  # noqa: E402

from cms.models import SiteConfiguration, WebPage  # noqa: E402

PUBLIC = ["/", "/en/", "/de/", "/en/about/", "/en/missing/deep/", "/sitemap.xml", "/llms.txt", "/en/?next=/x/"]
NOT_GATED = ["/admin/", "/admin/login/", "/static/x.css", "/nolang/"]


@pytest.fixture(scope="module", autouse=True)
def disposable_database():
    connection.settings_dict.setdefault("TEST", {}).update(MIGRATE=True, NAME="test_cms_maintenance")
    name = connection.creation.create_test_db(verbosity=0, autoclobber=True, serialize=False)
    try:
        yield
    finally:
        connection.creation.destroy_test_db(name, verbosity=0)


def configure(site_up: bool):
    call_command("flush", verbosity=0, interactive=False, inhibit_post_migrate=True)
    cache.clear()
    config = SiteConfiguration.get_solo()
    config.site_name, config.languages, config.site_up = "Example", "en,de", site_up
    config.save()
    home = WebPage.objects.create(title="Home")
    WebPage.objects.create(title="About", parent=home, slug="about")
    cache.clear()


@pytest.mark.parametrize("path", PUBLIC)
def test_public_routes_answer_maintenance_while_site_is_down(path):
    configure(site_up=False)
    response = Client().get(path)
    assert response.status_code == 503, path
    assert response["Retry-After"] == "300"
    assert b"temporarily unavailable" in response.content


@override_settings(WEBSITE_CRAWL_POLICY="launch")
def test_robots_stays_reachable_and_blocks_all_while_site_is_down():
    configure(site_up=False)
    response = Client().get("/robots.txt", HTTP_HOST="example.test")
    assert response.status_code == 200 and response.content == b"User-agent: *\nDisallow: /\n"
    with override_settings(CMS_MAINTENANCE_VIEW_NAMES=("robots_txt", "sitemap")):
        assert Client().get("/robots.txt", HTTP_HOST="example.test").status_code == 200


@pytest.mark.parametrize("path", NOT_GATED)
def test_other_routes_keep_their_own_pipeline(path):
    configure(site_up=False)
    response = Client().get(path)
    assert response.status_code != 503, path


def test_site_up_serves_pages():
    configure(site_up=True)
    assert Client().get("/en/about/").status_code == 200
    assert Client().get("/").status_code == 302


@override_settings(CMS_MAINTENANCE_VIEW_NAMES=("cms:page-view",), CMS_MAINTENANCE_NAMESPACES=("admin",))
def test_project_settings_define_the_gated_routes():
    configure(site_up=False)
    assert Client().get("/en/about/").status_code == 503
    assert Client().get("/admin/login/").status_code == 503
    assert Client().get("/robots.txt").status_code == 200
    assert Client().get("/").status_code == 302
