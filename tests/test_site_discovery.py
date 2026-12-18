"""Per-site crawling & discovery contracts (issue #8): robots.txt, llms.txt, sitemap.xml.

Permanent: these files are the public crawler policy of every bound domain. A profile may
add its own rules but never reopen required restrictions nor open a closed site
(prelaunch, maintenance, foreign host); texts and sitemaps never leak between domains.
Uses a disposable test database.
"""
import os
from urllib.robotparser import RobotFileParser

import pytest

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "tests.settings")
import django
django.setup()

from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.core.exceptions import ValidationError
from django.core.management import call_command
from django.db import connection
from django.test import Client, override_settings

from cms.models import SiteConfiguration, SiteProfile, WebPage
from cms.services import robots

BLOCK_ALL = b"User-agent: *\nDisallow: /\n"
HOSTS = ["suite.test", "operanda.test", "legacy.test", "admin.test", "www.suite.test"]


@pytest.fixture(scope="module", autouse=True)
def database():
    connection.settings_dict.setdefault("TEST", {}).update(MIGRATE=True, NAME="test_cms_site_discovery")
    name = connection.creation.create_test_db(verbosity=0, autoclobber=True, serialize=False)
    yield
    connection.creation.destroy_test_db(name, verbosity=0)


@pytest.fixture(autouse=True)
def sites(database):
    call_command("flush", verbosity=0, interactive=False, inhibit_post_migrate=True)
    cache.clear()
    with override_settings(ALLOWED_HOSTS=HOSTS, CMS_LEGACY_HOST="legacy.test", CMS_RESERVED_HOSTS=["admin.test"],
                           WEBSITE_CRAWL_POLICY="launch"):
        SiteConfiguration.objects.create(pk=1, site_name="GLOBAL", languages="en", site_up=True)
        data = {}
        for label, langs in (("suite", "en,ru"), ("operanda", "en,tr")):
            root = WebPage.objects.create(title=f"ROOT-{label}", slug=f"internal-{label}")
            WebPage.objects.create(title="About", slug="about", parent=root)
            WebPage.objects.create(title="Hidden", slug="hidden", parent=root)
            WebPage.objects.create(title="Members", slug="members", parent=root, visibility="auth")
            WebPage.objects.create(title="Moved", slug="moved", parent=root, redirect_to="/en/about/")
            profile = SiteProfile.objects.create(
                root=root, canonical_host=f"{label}.test", site_name=label.title(), title=label.title(),
                brand_name=label.title(), site_up=True, languages=langs, x_default_language="en",
                light_theme="b", dark_theme="darkly")
            data[label] = profile
        cache.clear()
        yield data


def get(path, host="suite.test", client=None):
    return (client or Client()).get(path, HTTP_HOST=host)


def save(profile, **values):
    for name, value in values.items():
        setattr(profile, name, value)
    profile.save()
    cache.clear()


def parser_for(body: bytes) -> RobotFileParser:
    parser = RobotFileParser()
    parser.parse(body.decode().splitlines())
    return parser


# Priority of the effective robots.txt

@override_settings(CMS_ROBOTS_DISALLOW_LOCALE_SEGMENTS=("api",))
def test_required_restrictions_win_over_profile_rules_for_first_and_longest_match_crawlers():
    text = ("User-agent: *\nAllow: /\nAllow: /admin/public/\nAllow: /*admin*\nDisallow: /drafts/\n\n"
            "User-agent: Googlebot\nAllow: /en/api/\nCrawl-delay: 2\nSitemap: https://other.test/s.xml\n")
    result = robots.effective(text, languages=["en", "ru"], sitemap_url="https://suite.test/sitemap.xml")
    body = result.text
    removed = [line.text for line in result.lines if line.origin == "removed"]
    assert len(removed) == 3 and all(line.startswith("# Removed by the CMS") for line in removed)
    assert "Allow: /\n" in body and "Disallow: /drafts/" in body and "Sitemap: https://other.test/s.xml" in body
    assert body.count("Sitemap: https://suite.test/sitemap.xml") == 1
    # Required lines open each group, before the site's own rules (first-match crawlers).
    lines = body.splitlines()
    for agent in ("User-agent: *", "User-agent: Googlebot"):
        start = lines.index(agent)
        assert lines[start + 1] == robots.SYSTEM_NOTE and lines[start + 2] == "Disallow: /admin/", agent
    first_match = parser_for(body.encode())
    for agent in ("*", "Googlebot", "OtherBot"):
        for private in ("/admin/", "/admin/public/x", "/en/api/v1", "/ru/api/", "/i18n/setlang/"):
            assert not first_match.can_fetch(agent, private), (agent, private)
            assert not robots.allowed(robots.rules_for(body, agent), private), (agent, private)
        assert robots.allowed(robots.rules_for(body, agent), "/en/about/")
    assert not robots.allowed(robots.rules_for(body, "*"), "/drafts/x")
    # The same group text twice does not duplicate the Sitemap line.
    again = robots.effective(text + "Sitemap: https://suite.test/sitemap.xml\n", languages=["en"],
                             sitemap_url="https://suite.test/sitemap.xml")
    assert again.text.count("Sitemap: https://suite.test/sitemap.xml") == 1


def test_profile_without_a_star_group_gets_one_and_empty_text_keeps_the_automatic_file():
    result = robots.effective("User-agent: Bingbot\nDisallow: /x/\n", languages=["en"], sitemap_url="https://s.test/sitemap.xml")
    assert "\nUser-agent: *\n" + robots.SYSTEM_NOTE in result.text
    assert not robots.allowed(robots.rules_for(result.text, "OtherBot"), "/admin/")
    automatic = robots.effective("  \n", languages=["en"], sitemap_url="https://s.test/sitemap.xml")
    assert automatic.text == robots.default_robots(["en"], "https://s.test/sitemap.xml")
    assert {line.origin for line in automatic.lines} == {"system"}


@pytest.mark.parametrize("text", [
    "Disallow: /x/\n",                       # rule before User-agent
    "User-agent: *\nDisallow: x/\n",          # relative path
    "User-agent: *\nNoindex: /x/\n",          # unknown directive
    "User-agent: *\nSitemap: /sitemap.xml\n",  # relative sitemap
    "User-agent:\nDisallow: /\n",              # empty agent
    "User-agent: *\nDisallow: /" + "a" * 70000,  # too large
])
def test_invalid_robots_text_is_refused(text):
    with pytest.raises(ValidationError):
        robots.validate(text)


def test_valid_robots_text_is_normalized():
    assert robots.validate("User-agent: *  \r\nDisallow: /x/ # note\r\n\r\n") == "User-agent: *\nDisallow: /x/ # note\n"


# HTTP, per domain

def test_each_domain_serves_its_own_robots_and_llms_text(sites):
    save(sites["suite"], robots_txt="User-agent: *\nDisallow: /en/hidden/\n", llms_txt="# Cortex Suite\n\nSUITE-ONLY\n")
    save(sites["operanda"], robots_txt="User-agent: *\nDisallow: /tr/\n", llms_txt="# Operanda\r\n\r\nOPERANDA-ONLY")
    suite, operanda = get("/robots.txt").content.decode(), get("/robots.txt", "operanda.test").content.decode()
    assert "Disallow: /en/hidden/" in suite and "/tr/" not in suite and "Sitemap: https://suite.test/sitemap.xml" in suite
    assert "Disallow: /tr/" in operanda and "hidden" not in operanda and "Sitemap: https://operanda.test/sitemap.xml" in operanda
    for host, own, other in (("suite.test", b"SUITE-ONLY", b"OPERANDA"), ("operanda.test", b"OPERANDA-ONLY", b"SUITE")):
        response = get("/llms.txt", host)
        assert response.status_code == 200 and response["Content-Type"] == "text/plain; charset=utf-8"
        assert own in response.content and other not in response.content and b"\r" not in response.content
    # Empty llms.txt: 404; empty robots.txt: the automatic file.
    save(sites["operanda"], llms_txt="", robots_txt="")
    assert get("/llms.txt", "operanda.test").status_code == 404
    assert get("/robots.txt", "operanda.test").content.decode() == robots.default_robots(
        ["en", "tr"], "https://operanda.test/sitemap.xml")


def locs(host):
    response = get("/sitemap.xml", host)
    assert response.status_code == 200, host
    return {line.strip()[5:-6] for line in response.content.decode().splitlines() if line.strip().startswith("<loc>")}


def test_sitemap_is_isolated_per_domain_and_follows_publishing_and_robots(sites):
    assert locs("suite.test") == {f"https://suite.test/{lang}/{tail}" for lang in ("en", "ru") for tail in ("", "about/", "hidden/")}
    assert locs("operanda.test") == {f"https://operanda.test/{lang}/{tail}" for lang in ("en", "tr") for tail in ("", "about/", "hidden/")}
    root = sites["suite"].root
    page = WebPage.objects.create(title="New", slug="news", parent=root, published=False)
    assert "https://suite.test/en/news/" not in locs("suite.test")
    page.published = True
    page.save()
    assert {"https://suite.test/en/news/", "https://suite.test/ru/news/"} <= locs("suite.test")
    assert not any("news" in loc for loc in locs("operanda.test"))
    page.published = False
    page.save()
    assert not any("news" in loc for loc in locs("suite.test"))
    # A path the site's robots.txt disallows is not advertised.
    save(sites["suite"], robots_txt="User-agent: *\nDisallow: /en/hidden/\n")
    assert "https://suite.test/en/hidden/" not in locs("suite.test") and "https://suite.test/ru/hidden/" in locs("suite.test")


def test_closed_sites_disclose_nothing(sites):
    save(sites["suite"], llms_txt="# Suite\n", robots_txt="User-agent: *\nAllow: /\n")
    # Foreign or unknown hosts.
    for host in ("www.suite.test", "legacy.test", "admin.test"):
        assert get("/robots.txt", host).content == BLOCK_ALL, host
        assert get("/llms.txt", host).status_code == 404, host
        assert get("/sitemap.xml", host).status_code == 404, host
    # Prelaunch: block-all everywhere, nothing else.
    with override_settings(WEBSITE_CRAWL_POLICY="prelaunch"):
        for host in ("suite.test", "operanda.test"):
            assert get("/robots.txt", host).content == BLOCK_ALL
            assert get("/llms.txt", host).status_code == 404 and get("/sitemap.xml", host).status_code == 404
    # Maintenance of one site: robots stays reachable with block-all; the other files 503.
    save(sites["suite"], site_up=False)
    response = get("/robots.txt")
    assert response.status_code == 200 and response.content == BLOCK_ALL
    for path in ("/sitemap.xml", "/llms.txt"):
        response = get(path)
        assert response.status_code == 503 and response["Retry-After"] == "300", path
        assert b"suite.test/en" not in response.content and b"# Suite" not in response.content
    assert get("/sitemap.xml", "operanda.test").status_code == 200


# Site Profile editor

def test_profile_editor_saves_and_reopens_discovery_texts_with_the_effective_robots(sites):
    profile = sites["suite"]
    user = get_user_model().objects.create_superuser("owner", "owner@example.test", "fixture-only")
    client = Client()
    client.force_login(user)
    url = f"/admin/cms/siteprofile/{profile.pk}/change/"
    data = {"root": profile.root_id, "canonical_host": "suite.test", "site_name": "Suite", "title": "Suite",
            "brand_name": "Suite", "languages": "en,ru", "x_default_language": "en", "light_theme": "b",
            "dark_theme": "darkly", "base_font_size": 16, "default_description": "", "maintenance_message": "", "site_up": "on",
            "confirm_availability": "on", "logo_mode": "none", "favicon_mode": "default", "og_image_mode": "none",
            "robots_txt": "User-agent: *\r\nAllow: /admin/x/\r\nDisallow: /en/hidden/\r\n",
            "llms_txt": "# Suite\r\n\r\nAI-GUIDE"}
    response = client.post(url, {**data, "robots_txt": "Disallow: /x/"}, HTTP_HOST="admin.test")
    assert response.status_code == 200 and "must follow a User-agent line" in response.content.decode()
    response = client.post(url, data, HTTP_HOST="admin.test")
    assert response.status_code == 302, response.content.decode()[:3000]
    profile.refresh_from_db()
    assert profile.robots_txt == "User-agent: *\nAllow: /admin/x/\nDisallow: /en/hidden/\n" and profile.llms_txt == "# Suite\n\nAI-GUIDE\n"
    html = client.get(url, HTTP_HOST="admin.test").content.decode()
    assert "Crawling &amp; discovery" in html and 'data-discovery-status="open"' in html
    assert "Disallow: /en/hidden/\n</textarea>" in html and "AI-GUIDE\n</textarea>" in html
    assert '<span data-origin="system"' in html and '<span data-origin="removed"' in html
    assert "Removed by the CMS (would reopen a required restriction): Allow: /admin/x/" in html
    assert 'href="https://suite.test/sitemap.xml"' in html and "<span data-sitemap-count>5</span>" in html
    assert 'href="https://suite.test/llms.txt"' in html
    with override_settings(WEBSITE_CRAWL_POLICY="prelaunch"):
        assert 'data-discovery-status="closed"' in client.get(url, HTTP_HOST="admin.test").content.decode()
