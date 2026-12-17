"""Permanent contracts of CMS 1.3.0 (#5): own site profiles, migration, automatic page metadata."""
import os
import re

import pytest

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "tests.settings")
import django
django.setup()

from django.conf import settings
from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group, Permission
from django.core.cache import cache
from django.core.management import call_command
from django.db import connection
from django.db.migrations.executor import MigrationExecutor
from django.test import Client, override_settings
from django.test.utils import CaptureQueriesContext

from cms.models import BlockItem, PageBlock, SiteConfiguration, SiteProfile, WebPage
from cms.services.cache_builder import WebPageCacheBuilder
from cms.services.site_context import context_for_page

BEFORE, AFTER = [("cms", "0007_siteprofile")], [("cms", "0009_materialize_site_profiles")]


@pytest.fixture(scope="module", autouse=True)
def database():
    connection.settings_dict.setdefault("TEST", {}).update(MIGRATE=True, NAME="test_cms_site_profiles")
    name = connection.creation.create_test_db(verbosity=0, autoclobber=True, serialize=False)
    yield
    connection.creation.destroy_test_db(name, verbosity=0)


@pytest.fixture(autouse=True)
def clean(database):
    call_command("flush", verbosity=0, interactive=False)  # post_migrate recreates permissions
    cache.clear()
    yield


def migrate(targets):
    executor = MigrationExecutor(connection)
    executor.loader.build_graph()
    executor.migrate(targets)
    return executor.loader.project_state(targets).apps


def latest():
    """Leaf of the cms migrations: later tests use the current models."""
    executor = MigrationExecutor(connection)
    return executor.loader.graph.leaf_nodes("cms")


def legacy_global(apps, **changes):
    values = dict(site_name="Legacy", languages="en,ru", light_theme=None, dark_theme="cyborg", site_up=False,
                  metadata={"branding": {"public_website": {"title": "Legacy title", "logo": "cms/branding/l.png"}},
                            "seo": {"brand_name": "Legacy brand", "x_default_language": "ru"}, "maintenance_message": "Back soon",
                            "translator": {"keep": True}})
    values.update(changes)
    return apps.get_model("cms", "SiteConfiguration").objects.create(pk=1, **values)


# Migration (gate 3: upgrade 1.2.1 -> 1.3.0)

def test_migration_adopts_single_public_legacy_root_without_opening_or_routing():
    apps = migrate(BEFORE)
    try:
        legacy_global(apps)
        root = WebPage.objects.create(title="Home", meta_description="Root description")
        WebPage.objects.create(title="Console", slug="console")
        with override_settings(CMS_PRIVATE_ROOTS=["console"]):
            migrate(AFTER)
    finally:
        migrate(latest())
    profile = SiteProfile.objects.get()
    assert profile.root_id == root.pk and profile.canonical_host is None
    assert (profile.site_name, profile.title, profile.brand_name) == ("Legacy", "Legacy title", "Legacy brand")
    assert (profile.languages, profile.x_default_language) == ("en,ru", "ru")
    assert (profile.light_theme, profile.dark_theme) == ("b", "cyborg")
    assert profile.site_up is False, "a closed site must stay closed"
    assert (profile.logo, profile.favicon, profile.maintenance_message) == ("cms/branding/l.png", None, "Back soon")
    assert profile.default_description == "Root description"
    config = SiteConfiguration.objects.get(pk=1)
    assert config.site_name == "Legacy" and config.metadata["seo"]["brand_name"] == "Legacy brand", "legacy values are kept"


def test_migration_materializes_existing_overrides_and_skips_ambiguous_roots():
    apps = migrate(BEFORE)
    try:
        legacy_global(apps, site_up=True)
        a = WebPage.objects.create(title="A", slug="a")
        WebPage.objects.create(title="B", slug="b")
        apps.get_model("cms", "SiteProfile").objects.create(root_id=a.pk, canonical_host="a.test", title=None, site_name="",
            light_theme="", dark_theme="slate", languages="", site_up=None, favicon="", logo=None, x_default_language="")
        migrate(AFTER)
    finally:
        migrate(latest())
    assert SiteProfile.objects.count() == 1, "no automatic profile when the public root is ambiguous"
    profile = SiteProfile.objects.get()
    # 1.2.1: explicit empty site name won the title; favicon hidden; others inherited.
    assert (profile.site_name, profile.title, profile.canonical_host) == ("", "", "a.test")
    assert (profile.light_theme, profile.dark_theme, profile.languages, profile.site_up) == ("b", "slate", "en,ru", True)
    assert (profile.favicon, profile.logo, profile.x_default_language) == ("", "cms/branding/l.png", "ru")
    from cms.services.legacy_site import problems
    assert problems({"site_name": profile.site_name, "languages": profile.languages, "x_default_language": "ru"}) == ["site_name is empty"]


def test_migration_never_adopts_application_roots():
    apps = migrate(BEFORE)
    try:
        legacy_global(apps)
        WebPage.objects.create(title="Console", slug="console")
        with override_settings(CMS_PRIVATE_ROOTS=["console"]):
            migrate(AFTER)
    finally:
        migrate(latest())
    assert not SiteProfile.objects.exists()


# Runtime

def site(label, **values):
    root = WebPage.objects.create(title=f"ROOT-{label}", slug=f"root-{label}")
    child = WebPage.objects.create(title=f"Page {label}", slug="about", parent=root, seo_title=f"LEGACY-TITLE-{label}",
                                   meta_description=f"LEGACY-DESC-{label}", og_title=f"LEGACY-OG-{label}")
    data = dict(root=root, canonical_host=f"{label}.test", site_name=f"Site {label}", title=f"Title {label}",
                brand_name=f"Brand {label}", languages="en", x_default_language="en", site_up=True,
                light_theme="b", dark_theme="darkly", default_description=f"Default {label}")
    data.update(values)
    return root, child, SiteProfile.objects.create(**data)


def get(path, host):
    return Client().get(path, HTTP_HOST=host)


@override_settings(ALLOWED_HOSTS=["a.test", "b.test", "legacy.test"], CMS_LEGACY_HOST="legacy.test")
def test_two_sites_are_independent_and_pages_get_own_metadata():
    SiteConfiguration.objects.create(pk=1, site_name="GLOBAL", languages="tr", site_up=False,
                                     metadata={"seo": {"brand_name": "GLOBAL"}})
    a_root, a_page, _ = site("a", dark_theme="cyborg", og_image="cms/branding/og.png")
    b_root, b_page, b_profile = site("b", languages="en,tr", site_up=False, maintenance_message="B is down")
    block = PageBlock.objects.create(page=a_page, template="doc.html", text="<script>alert(1)</script><p>First <b>visible</b> &amp; text.</p>")
    PageBlock.objects.create(page=a_page, template="doc.html", text="Draft text", is_active=False, position=-1)
    BlockItem.objects.create(block=block, text="Item")
    html = get("/en/about/", "a.test").content.decode()
    assert re.search(r"<title>\s*Page a \| Title a\s*</title>", html)
    description = re.search(r'<meta name="description" content="([^"]*)"', html).group(1)
    assert description == "First visible &amp; text."
    assert 'rel="canonical" href="https://a.test/en/about/"' in html
    assert 'property="og:url" content="https://a.test/en/about/"' in html
    assert 'property="og:title" content="Page a"' in html and 'og:site_name" content="Site a"' in html
    assert 'og:image" content="https://a.test/media/cms/branding/og.png"' in html
    assert "LEGACY-" not in html and "GLOBAL" not in html and "cyborg" in html
    root_html = get("/en/", "a.test").content.decode()
    assert 'href="https://a.test/en/"' in root_html and 'content="Default a"' in root_html
    assert 'og:title" content="Title a"' in root_html
    response = get("/en/about/", "b.test")
    assert response.status_code == 503 and b"B is down" in response.content
    response = get("/tr/about/", "b.test")  # the maintenance page carries no (other-language) page metadata
    assert response.status_code == 503 and b'rel="canonical" href="https://b.test/tr/about/"' in response.content
    assert get("/en/about/", "a.test").status_code == 200
    assert context_for_page(b_page).languages == ("en", "tr") and context_for_page(a_page).languages == ("en",)


@override_settings(ALLOWED_HOSTS=["a.test"])
def test_host_template_contract_receives_generated_values():
    """Website reads page.seo_title and similar directly; they carry the automatic values."""
    from cms.services.page_meta import build_page_meta, template_page
    _, page, _ = site("a")
    meta = build_page_meta(page=page, site=context_for_page(page), lang="en")
    shadow = template_page(page, meta)
    assert (shadow.seo_title, shadow.meta_description, shadow.og_title) == ("Page a | Title a", "Default a", "Page a")
    page.refresh_from_db()
    assert page.seo_title == "LEGACY-TITLE-a", "legacy values stay in the database"
    with pytest.raises(RuntimeError):
        shadow.save()


@override_settings(ALLOWED_HOSTS=["a.test"])
def test_hot_html_hit_runs_no_content_or_singleton_query():
    _, page, _ = site("a")
    PageBlock.objects.create(page=page, template="doc.html", text="Body")
    assert get("/en/about/", "a.test").status_code == 200
    with CaptureQueriesContext(connection) as queries:
        assert get("/en/about/", "a.test").status_code == 200
    sql = " ".join(query["sql"] for query in queries.captured_queries)
    # Page metadata is part of the cached HTML: no content, translation or singleton reads on a hit.
    assert "cms_blockitem" not in sql and "i18n" not in sql and "cms_siteconfiguration" not in sql
    assert '"cms_pageblock"."text"' not in sql


def test_cms_languages_are_the_union_of_sites_and_transitional_roots():
    from cms.services.langs import LanguageResolver
    SiteConfiguration.objects.create(pk=1, site_name="G", languages="de")
    site("a", languages="en,ru")
    site("b", languages="en,tr")
    assert LanguageResolver().get_active_languages() == ["en", "ru", "tr"]
    WebPage.objects.create(title="Legacy root", slug="legacy")
    assert LanguageResolver().get_active_languages() == ["de", "en", "ru", "tr"]


# Sites, editor and form

def test_profile_form_requires_complete_values_and_confirmation():
    from cms.siteprofile_form import SiteProfileForm
    SiteConfiguration.objects.create(pk=1, site_name="G", languages="en", site_up=False)
    _, _, profile = site("a")
    SiteProfile.objects.filter(pk=profile.pk).update(site_name="", x_default_language="de")
    profile.refresh_from_db()
    data = {"root": profile.root_id, "canonical_host": "a.test", "site_name": "", "title": "T", "brand_name": "B",
            "languages": "en", "x_default_language": "de", "light_theme": "b", "dark_theme": "darkly", "base_font_size": 16,
            "logo_mode": "none", "favicon_mode": "default", "og_image_mode": "none", "site_up": "on"}
    form = SiteProfileForm(data=data, instance=profile)
    assert not form.is_valid() and {"site_name", "x_default_language"} <= set(form.errors)
    form = SiteProfileForm(data={**data, "site_name": "A", "x_default_language": "en"}, instance=profile)
    assert form.is_valid(), form.errors
    form = SiteProfileForm(data={**data, "site_name": "A", "x_default_language": "en", "site_up": ""}, instance=profile)
    assert not form.is_valid() and "confirm_availability" in form.errors


def test_sites_creates_root_and_profile_atomically_with_names_from_site_name():
    from cms.siteprofile_form import SiteProfileForm
    data = {"new_root_title": "Shop", "site_name": "Shop Inc", "languages": "en, de", "x_default_language": "de",
            "light_theme": "b", "dark_theme": "darkly", "base_font_size": 16, "logo_mode": "none", "favicon_mode": "default", "og_image_mode": "none"}
    form = SiteProfileForm(data=data)
    assert form.is_valid(), form.errors
    profile = form.save()
    assert profile.root.parent_id is None and profile.root.slug == "shop"
    assert (profile.title, profile.brand_name, profile.languages, profile.site_up) == ("Shop Inc", "Shop Inc", "en,de", False)
    assert profile.canonical_host is None
    form = SiteProfileForm(data={**data, "new_root_title": "Shop"})
    assert not form.is_valid() and "new_root_slug" in form.errors
    count = WebPage.objects.count()
    form = SiteProfileForm(data={**data, "new_root_title": "Other", "languages": "en", "x_default_language": "de"})
    assert not form.is_valid() and WebPage.objects.count() == count


editor_only = pytest.mark.skipif(not getattr(settings, "CMS_EDITOR_ENABLED", False), reason="Optional editor host only")


def staff_client(*codenames, superuser=False):
    user = get_user_model().objects.create_user(username="operator", is_staff=True, is_superuser=superuser)
    group = Group.objects.create(name="Editors")
    group.permissions.set(Permission.objects.filter(codename__in=codenames))
    user.groups.add(group)
    client = Client()
    client.force_login(user)
    return client


@editor_only
def test_root_page_editor_links_its_profile_and_child_has_no_seo():
    root, child, profile = site("a")
    bare = WebPage.objects.create(title="Bare root", slug="bare")
    client = staff_client("view_webpage", "change_webpage", "view_siteprofile", "add_siteprofile", "change_siteprofile")
    html = client.get(f"/admin/cms/webpage/{root.pk}/change/").content.decode()
    assert "Site Profile" in html and f"/admin/cms/siteprofile/{profile.pk}/change/" in html
    assert 'name="seo_title"' not in html and 'name="og_title"' not in html
    html = client.get(f"/admin/cms/webpage/{bare.pk}/change/").content.decode()
    assert f"/admin/cms/siteprofile/add/?root={bare.pk}" in html
    html = client.get(f"/admin/cms/webpage/{child.pk}/change/").content.decode()
    assert "Site Profile" not in html and 'name="meta_description"' not in html and 'name="og_image"' not in html
    limited = Client()
    user = get_user_model().objects.create_user(username="pages-only", is_staff=True)
    user.user_permissions.set(Permission.objects.filter(codename__in=["view_webpage", "change_webpage"]))
    limited.force_login(user)
    html = limited.get(f"/admin/cms/webpage/{root.pk}/change/").content.decode()
    assert "/admin/cms/siteprofile/" not in html


@editor_only
def test_sites_navigation_order_and_transitional_roots_are_listed():
    SiteConfiguration.objects.create(pk=1, site_name="G", languages="en", site_up=True)
    site("a")
    legacy = WebPage.objects.create(title="Legacy root", slug="legacy", meta_description="Legacy root text")
    client = staff_client(superuser=True)
    html = client.get("/admin/").content.decode()
    order = [html.index(label) for label in ("Overview", ">Sites", ">Pages", ">Blocks", ">Appearance", ">Settings")]
    assert order == sorted(order)
    assert f"siteprofile/add/?root={legacy.pk}" in html
    response = client.get("/admin/cms/siteprofile/", follow=True)
    assert f"?root={legacy.pk}" in response.content.decode()
    html = client.get(f"/admin/cms/siteprofile/add/?root={legacy.pk}").content.decode()
    assert 'value="G"' in html and "Legacy root text</textarea>" in html  # prefill = migration 0009
