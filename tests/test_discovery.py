"""Public website discovery contract: robots.txt and sitemap.xml (llms.txt: test_site_discovery).

robots.txt is the production crawler policy: prelaunch block-all must stay the unchanged
default, and launch may open only public content on the canonical host. The sitemap must
never advertise unpublished, non-public, redirect, shadowed or private-route URLs, nor a
non-canonical host. Uses a disposable test database.
"""

from __future__ import annotations

import os
import xml.etree.ElementTree as ET
from urllib.robotparser import RobotFileParser

import pytest

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "tests.settings")

import django  # noqa: E402

django.setup()

from django.core.cache import cache  # noqa: E402
from django.core.management import call_command  # noqa: E402
from django.db import connection  # noqa: E402
from django.test import Client, override_settings  # noqa: E402

from cms.models import SiteConfiguration, WebPage  # noqa: E402

CANONICAL = "example.test"
SITEMAP_NS = "{http://www.sitemaps.org/schemas/sitemap/0.9}"
PRELAUNCH = b"User-agent: *\nDisallow: /\n"


@pytest.fixture(scope="module", autouse=True)
def disposable_database():
    connection.settings_dict.setdefault("TEST", {}).update(MIGRATE=True, NAME="test_cms_discovery")
    name = connection.creation.create_test_db(verbosity=0, autoclobber=True, serialize=False)
    try:
        yield
    finally:
        connection.creation.destroy_test_db(name, verbosity=0)


@pytest.fixture(autouse=True)
def site(disposable_database):
    call_command("flush", verbosity=0, interactive=False, inhibit_post_migrate=True)
    cache.clear()
    config = SiteConfiguration.get_solo()
    config.languages, config.site_up = "en,de", True
    config.save()
    cache.clear()

    def page(title, parent=None, slug=None, **fields):
        return WebPage.objects.create(title=title, parent=parent, slug=slug, **fields)

    home = page("Home")
    capabilities = page("Capabilities", home, "capabilities")
    page("Contract review", capabilities, "contract-review")
    investors = page("Investors", home, "investors")
    draft = page("Draft", home, "draft", published=False)
    page("Under draft", draft, "orphan")
    members = page("Members", home, "members", visibility="auth")
    page("Under members", members, "inside")
    page("Staff", home, "staff-only", visibility="staff")
    page("Moved", home, "moved", redirect_to="/en/capabilities/")
    page("Shadowed by invitation route", home, "invite")
    page("View driven", home, "app-shell", assets={"css": "", "js": "", "page_mode": "view_driven_page"})
    console = page("Console", slug="console")
    page("Console area", console, "operations")
    WebPage.objects.filter(pk=home.pk).update(updated_at="2026-10-18T09:00:00Z")
    # Near midnight: the sitemap uses the UTC date, regardless of local time.
    WebPage.objects.filter(pk=investors.pk).update(updated_at="2026-10-18T23:45:00Z")
    return {"home": home}


def get(path, host=CANONICAL, **extra):
    return Client().get(path, HTTP_HOST=host, **extra)


def robots_for(body: bytes) -> RobotFileParser:
    parser = RobotFileParser()
    parser.parse(body.decode("utf-8").splitlines())
    return parser


def test_prelaunch_robots_is_unchanged_default_on_every_host():
    for host in (CANONICAL, "www.example.test", "staging.example.test", "localhost"):
        response = get("/robots.txt", host=host)
        assert response.status_code == 200 and response.content == PRELAUNCH
        assert response["Content-Type"] == "text/plain; charset=utf-8"


@override_settings(WEBSITE_CRAWL_POLICY="launch")
def test_launch_robots_opens_only_public_content_on_canonical_host():
    response = get("/robots.txt")
    assert response.status_code == 200 and response["Content-Type"] == "text/plain; charset=utf-8"
    parser = robots_for(response.content)
    assert parser.site_maps() == ["https://example.test/sitemap.xml"]
    for public in ("/en/", "/de/capabilities/", "/en/investors/", "/docs/", "/static/website/x.css"):
        assert parser.can_fetch("Googlebot", f"https://{CANONICAL}{public}"), public
    for private in ("/admin/", "/i18n/setlang/", "/en/console/", "/de/console/operations/runs/", "/en/invite/"):
        assert not parser.can_fetch("Googlebot", f"https://{CANONICAL}{private}"), private

    for other in ("www.example.test", "staging.example.test", "localhost:8000"):
        assert get("/robots.txt", host=other).content == PRELAUNCH, other


def test_sitemap_is_not_published_in_prelaunch_or_on_other_hosts():
    # Discovery (issue #8): a closed site does not disclose its tree.
    for host in (CANONICAL, "staging.internal:8000"):
        assert get("/sitemap.xml", host=host).status_code == 404
        assert get("/llms.txt", host=host).status_code == 404
    with override_settings(WEBSITE_CRAWL_POLICY="launch"):
        assert get("/sitemap.xml", host="staging.internal:8000").status_code == 404


@override_settings(WEBSITE_CRAWL_POLICY="launch")
def test_sitemap_lists_only_public_published_served_pages_on_canonical_https():
    response = get("/sitemap.xml", HTTP_X_FORWARDED_PROTO="http")
    assert response.status_code == 200 and response["Content-Type"] == "application/xml; charset=utf-8"
    root = ET.fromstring(response.content)
    entries = {
        url.find(f"{SITEMAP_NS}loc").text: url.find(f"{SITEMAP_NS}lastmod").text
        for url in root.findall(f"{SITEMAP_NS}url")
    }
    locs = [url.find(f"{SITEMAP_NS}loc").text for url in root.findall(f"{SITEMAP_NS}url")]
    expected = [
        f"https://{CANONICAL}/{lang}/{tail}"
        for lang in ("de", "en")
        for tail in ("", "capabilities/", "capabilities/contract-review/", "investors/")
    ]
    assert locs == sorted(expected) and len(set(locs)) == len(locs)
    assert entries[f"https://{CANONICAL}/en/"] == "2026-10-18"
    assert entries[f"https://{CANONICAL}/de/investors/"] == "2026-10-18"

    for loc in locs:  # Every advertised URL really answers 200 without a redirect.
        page = get(loc.removeprefix(f"https://{CANONICAL}"))
        assert page.status_code == 200, loc


def test_unset_discovery_settings_stay_closed_instead_of_500():
    # 1.4.5: WEBSITE_CRAWL_POLICY / WEBSITE_CANONICAL_HOST are optional; unset means prelaunch.
    from django.conf import settings
    with override_settings():
        del settings.WEBSITE_CRAWL_POLICY
        del settings.WEBSITE_CANONICAL_HOST
        assert get("/robots.txt").content == PRELAUNCH
        assert get("/sitemap.xml").status_code == 404
        assert get("/llms.txt").status_code == 404
    with override_settings(WEBSITE_CRAWL_POLICY="launch"):
        del settings.WEBSITE_CANONICAL_HOST  # launch without any fallback host: still closed
        assert get("/robots.txt").content == PRELAUNCH
        assert get("/sitemap.xml").status_code == 404
