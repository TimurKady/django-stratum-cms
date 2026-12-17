"""Permanent domain isolation, cache identity and root profile contracts (#3)."""
import os
from unittest.mock import patch

import pytest

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "tests.settings")
import django
django.setup()

from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.core.exceptions import ValidationError
from django.core.management import call_command
from django.db import connection, transaction
from django.test import Client, override_settings
from cms.models import SiteConfiguration, SiteProfile, WebPage, WebPagePlacement, Area
from cms.services.cache_builder import WebPageCacheBuilder
from cms.services.site_context import context_for_page, public_url, request_binding
from cms.services.site_globals import SiteGlobalsBuilder


@pytest.fixture(scope="module", autouse=True)
def database():
    connection.settings_dict.setdefault("TEST", {}).update(MIGRATE=True, NAME="test_cms_multisite")
    name = connection.creation.create_test_db(verbosity=0, autoclobber=True, serialize=False)
    yield
    connection.creation.destroy_test_db(name, verbosity=0)


@pytest.fixture(autouse=True)
def sites(database):
    call_command("flush", verbosity=0, interactive=False, inhibit_post_migrate=True)
    cache.clear()
    with override_settings(ALLOWED_HOSTS=["a.test", "b.test", "legacy.test", "unknown.test", "admin.test"],
                           CMS_LEGACY_HOST="legacy.test", CMS_RESERVED_HOSTS=["admin.test"],
                           WEBSITE_CRAWL_POLICY="launch"):
        config = SiteConfiguration.get_solo()
        config.site_up, config.languages, config.light_theme, config.dark_theme = True, "en,ru,tr", "b", "darkly"
        config.metadata = {"unknown": {"keep": True}, "branding": {"public_website": {"title": "GLOBAL"}}}
        config.save()
        data = {}
        for label, langs, light, dark in (("a", "en,ru", "flatly", "cyborg"), ("b", "en,tr", "minty", "slate")):
            root = WebPage.objects.create(title=f"ROOT-{label}", slug=f"internal-{label}")
            child = WebPage.objects.create(title=f"ABOUT-{label}", slug="about", parent=root)
            WebPage.objects.create(title=f"ONLY-{label}", slug=f"only-{label}", parent=root)
            WebPagePlacement.objects.create(page=child, area=Area.NAV)
            profile = SiteProfile.objects.create(root=root, canonical_host=f"{label}.test", site_name=f"SITE-{label}",
                title=f"BRAND-{label}", brand_name=f"SITE-{label}", site_up=True, x_default_language="en",
                light_theme=light, dark_theme=dark, languages=langs, logo=f"cms/branding/{label}.png", favicon=f"cms/branding/{label}.ico")
            data[label] = (root, child, profile)
        data["legacy"] = WebPage.objects.create(title="LEGACY")
        private = WebPage.objects.create(title="PRIVATE", slug="console")
        WebPage.objects.create(title="PRIVATE-CHILD", slug="secret", parent=private, visibility="staff")
        yield data


def get(path="/en/about/", host="a.test", client=None):
    return (client or Client()).get(path, HTTP_HOST=host)


def test_cold_hot_hosts_and_strict_routes(sites):
    for _ in range(3):
        for label in ("a", "b", "a"):
            response = get(host=f"{label}.test")
            assert response.status_code == 200
            html = response.content.decode()
            assert f"ABOUT-{label}" in html and f"BRAND-{label}" in html
            other = "b" if label == "a" else "a"
            assert f"BRAND-{other}" not in html and f"ABOUT-{other}" not in html
            assert f'https://{label}.test/en/about/' in html
            assert "internal-" not in html
    for host, path in (("a.test", "/en/only-b/"), ("b.test", "/en/only-a/"),
                       ("a.test", "/en/internal-b/about/"), ("unknown.test", "/en/"),
                       ("a.test", "/tr/about/"), ("b.test", "/ru/about/"),
                       ("a.test", "/en/console/secret/"), ("legacy.test", "/en/only-b/")):
        assert get(path, host).status_code == 404, (host, path)
    assert get("/en/", "legacy.test").status_code == 200
    assert get(host="A.TEST:8123").status_code == 200
    assert get("/", "b.test").url == "/en/"


def test_worker_and_http_effective_context(sites):
    builder = WebPageCacheBuilder()
    for label in ("a", "b"):
        root, child, profile = sites[label]
        request = builder.fake_request("en", page=child)
        assert request.is_secure() and request.get_host() == f"{label}.test"
        assert request.path == "/en/about/"
        payload = SiteGlobalsBuilder(request).build()
        assert payload["site_title"] == f"BRAND-{label}"
        assert payload["seo"]["canonical_url"] == f"https://{label}.test/en/about/"
        assert payload["menu_root_id"] == root.pk
        assert payload["menu_nav"][0]["url"] == "/en/about/"
        builder.rebuild_cache(child, ["en"])
        assert cache.get(builder.build_cache_key(child, "en")) == get(host=f"{label}.test").content.decode()
        assert public_url(child, "en", absolute=True) == f"https://{label}.test/en/about/"
        assert child.get_absolute_url() == f"/internal-{label}/about/"
        with pytest.raises(TypeError):
            context_for_page(child).config.metadata["seo"]["brand_name"] = "changed"


def test_site_font_size_is_isolated_and_invalidates_cached_page(sites):
    profile = sites["a"][2]
    assert b"font-size: 16px" in get().content
    assert b"font-size: 16px" in get(host="b.test").content
    profile.base_font_size = 18
    profile.save()
    assert b"font-size: 18px" in get().content
    assert b"font-size: 16px" in get(host="b.test").content
    profile.base_font_size = 25
    with pytest.raises(ValidationError):
        profile.full_clean()


def test_config_revisions_rollback_and_stale_render(sites):
    builder = WebPageCacheBuilder()
    child, profile = sites["a"][1:]
    other = sites["b"][1]
    old = builder.build_cache_key(child, "en")
    other_key = builder.build_cache_key(other, "en")
    cache.set("host-owned-sentinel", "keep")
    with pytest.raises(RuntimeError):
        with transaction.atomic():
            profile.title = "ROLLED-BACK"
            profile.save()
            raise RuntimeError
    assert builder.build_cache_key(child, "en") == old
    profile.refresh_from_db()
    original = builder.build_page_html
    def race(*args, **kwargs):
        html = original(*args, **kwargs)
        profile.title = "AFTER-RACE"
        profile.save()
        return html
    with patch.object(builder, "build_page_html", side_effect=race):
        builder.rebuild_cache(child, ["en"])
    new = builder.build_cache_key(child, "en")
    assert new != old and cache.get(new) is None
    assert builder.build_cache_key(other, "en") == other_key
    assert b"AFTER-RACE" in get().content
    assert cache.get("host-owned-sentinel") == "keep"
    from cms.services.config_cache_orchestrator import SiteConfigurationCacheOrchestrator
    with patch.object(cache, "clear", side_effect=AssertionError("global clear forbidden")):
        SiteConfigurationCacheOrchestrator().invalidate_page_cache_entries()
    assert cache.get("host-owned-sentinel") == "keep"


def test_profile_validation_and_root_guard(sites):
    root, child, profile = sites["a"]
    for host in ("https://x.test", "*.test", "x.test:443", "x.test/path", "admin.test", "legacy.test"):
        profile.canonical_host = host
        with pytest.raises(ValidationError):
            profile.save()
    profile.canonical_host = "B.TEST."
    with pytest.raises(ValidationError):
        profile.save()
    profile.canonical_host = "BÜCHER.test."
    profile.save()
    assert profile.canonical_host == "xn--bcher-kva.test"
    root.parent = sites["b"][0]
    with pytest.raises(ValidationError):
        root.save()
    with pytest.raises(ValidationError):
        SiteProfile.objects.create(root=child)


def test_unbound_profile_is_independent_of_global_singleton(sites):
    root = sites["legacy"]
    legacy_old = context_for_page(root).revision
    config = SiteConfiguration.get_solo()
    with pytest.raises(RuntimeError):
        with transaction.atomic():
            config.dark_theme = "slate"
            config.save()
            raise RuntimeError
    assert context_for_page(root).revision == legacy_old
    SiteProfile.objects.create(root=root, site_name="UNBOUND", title="UNBOUND", site_up=True, languages="en,ru",
                               x_default_language="en", light_theme="b", dark_theme="cyborg")
    response = get("/en/", "legacy.test")
    assert response.status_code == 200 and b"UNBOUND" in response.content and b"GLOBAL" not in response.content
    assert b"BRAND-a" in get().content
    # #5: own values only; the singleton no longer reaches a site that has a profile.
    old = context_for_page(root).revision
    config.refresh_from_db()
    config.dark_theme, config.site_up, config.languages = "slate", False, "tr"
    config.metadata = {"branding": {"public_website": {"title": "GLOBAL-2"}}, "seo": {"brand_name": "GLOBAL-2"}}
    config.save()
    site = context_for_page(root)
    assert site.revision == old and site.config.dark_theme == "cyborg" and site.config.site_up and site.languages == ("en", "ru")
    assert get("/en/", "legacy.test").status_code == 200 and b"GLOBAL-2" not in get("/en/", "legacy.test").content


def test_maintenance_and_seo_scope(sites):
    a, b = sites["a"], sites["b"]
    for label in ("a", "b"):
        xml = get("/sitemap.xml", f"{label}.test").content.decode()
        other = "b" if label == "a" else "a"
        assert f"https://{label}.test/en/about/" in xml
        assert f"https://{other}.test" not in xml and "internal-" not in xml and "secret" not in xml
        assert f"Sitemap: https://{label}.test/sitemap.xml" in get("/robots.txt", f"{label}.test").content.decode()
    with override_settings(WEBSITE_CRAWL_POLICY="prelaunch"):
        assert get("/robots.txt").content == b"User-agent: *\nDisallow: /\n"
    a[2].site_up = False
    a[2].save()
    response = get()
    assert response.status_code == 503 and response["Retry-After"] == "300"
    assert b"BRAND-a" in response.content and b"BRAND-b" not in response.content
    assert get(host="b.test").status_code == 200
    assert get("/admin/login/", "admin.test").status_code == 200


def test_ancestor_acl_and_publish_invalidation(sites):
    root, child, profile = sites["a"]
    assert get().status_code == 200
    root.published = False
    root.save()
    assert get().status_code == 404
    root.published, root.visibility = True, "staff"
    root.save()
    assert get().status_code == 404
    account = get_user_model().objects.create_user("staff", is_staff=True)
    client = Client()
    client.force_login(account)
    assert get(client=client).status_code == 200
    assert "private" in get(client=client)["Cache-Control"]


def test_page_languages_and_worker_recheck(sites):
    from cms.services.render import PageRenderService
    from cms.services.langs import LanguageResolver
    from cms.translator.batch import TranslationBatchOrchestrator
    from cms.models import PageBlock, MaterializationJob
    page = sites["a"][1]
    assert LanguageResolver().get_active_languages(page) == ["en", "ru"]
    service = PageRenderService()
    assert service._resolve_languages(None, page=page) == ["en", "ru"]
    assert service._resolve_languages(["tr"], page=page) == []
    with patch.object(service, "_materialize_page_content") as translate:
        service.process_rebuild_task(page.pk, ["tr"])
        translate.assert_not_called()


def test_worker_task_rewarms_both_sites_without_translation(sites):
    from cms.tasks import rewarm_public_page
    builder = WebPageCacheBuilder()
    for label in ("a", "b"):
        page = sites[label][1]
        with patch("cms.services.render.PageRenderService._materialize_page_content", side_effect=AssertionError("theme rewarm must not translate")):
            rewarm_public_page(page_id=page.pk)
        assert f"BRAND-{label}" in cache.get(builder.build_cache_key(page, "en"))


def test_profile_delete_domain_change_and_page_move(sites):
    builder = WebPageCacheBuilder()
    root, page, profile = sites["a"]
    old = builder.build_cache_key(page, "en")
    profile.canonical_host = "new.test"
    profile.save()
    with override_settings(ALLOWED_HOSTS=["new.test", "a.test", "legacy.test"]):
        assert get(host="a.test").status_code == 404
        assert b"https://new.test/en/about/" in get(host="new.test").content
    assert builder.build_cache_key(page, "en") != old
    destination = WebPage.objects.create(title="DEST", parent=sites["b"][0], slug="dest")
    page.parent = destination
    page.save()
    assert context_for_page(page).root_id == sites["b"][0].pk
    assert public_url(page, "en", absolute=True) == "https://b.test/en/dest/about/"
    profile.delete()
    assert context_for_page(root).canonical_host is None


def test_move_invalidates_other_pages_cached_menus_after_commit(sites):
    source, moved, _ = sites["a"]
    target = sites["b"][0]
    source_sibling = WebPage.objects.create(parent=source, title="Source sibling", slug="source-sibling")
    target_sibling = WebPage.objects.create(parent=target, title="Target sibling", slug="target-sibling")
    before_a = get("/en/source-sibling/", "a.test").content
    before_b = get("/en/target-sibling/", "b.test").content
    assert b"ABOUT-a" in before_a and b"ABOUT-a" not in before_b
    builder = WebPageCacheBuilder()
    before_keys = [builder.build_cache_key(page, "en") for page in (source_sibling, target_sibling)]
    with pytest.raises(RuntimeError):
        with transaction.atomic():
            moved.parent, moved.slug = target, "rolled-back-move"
            moved.save()
            raise RuntimeError("rollback")
    moved.refresh_from_db()
    assert [builder.build_cache_key(page, "en") for page in (source_sibling, target_sibling)] == before_keys
    with transaction.atomic():
        moved.parent = target
        moved.slug = "moved-from-a"
        moved.save()
    # These pages did not move; both cached menus must reflect the committed move.
    after_a = get("/en/source-sibling/", "a.test").content
    after_b = get("/en/target-sibling/", "b.test").content
    assert b"ABOUT-a" not in after_a
    assert b"ABOUT-a" in after_b and b"/en/moved-from-a/" in after_b
    # Deletion also changes another page's embedded menu, even on a warm hit.
    moved.delete()
    assert b"ABOUT-a" not in get("/en/target-sibling/", "b.test").content
    # Eviction of the menu generation must not resurrect a former HTML key.
    from cms.cache import MenuCacheKeyManager
    cache.delete(MenuCacheKeyManager.CACHE_REVISION_KEY)
    get("/en/target-sibling/", "b.test")
    sites["b"][1].title = "RENAMED-B"
    sites["b"][1].save()
    cache.delete(MenuCacheKeyManager.CACHE_REVISION_KEY)
    html = get("/en/target-sibling/", "b.test").content
    assert b"RENAMED-B" in html and b"ABOUT-b" not in html


def test_effective_config_ignores_forced_menu_branding(sites):
    builder = WebPageCacheBuilder()
    request = builder.fake_request("en", page=sites["a"][1])
    request.website_forced_menu_root_slug = sites["b"][0].slug
    payload = SiteGlobalsBuilder(request).build()
    assert payload["site_title"] == "BRAND-a" and payload["menu_root_id"] == sites["a"][0].pk
    legacy = sites["legacy"]
    legacy.slug = sites["a"][0].slug
    legacy.save()
    child = WebPage.objects.create(parent=legacy, slug="about", title="LEGACY-ABOUT")
    WebPagePlacement.objects.create(page=child, area=Area.NAV)
    html = get(host="legacy.test").content.decode()
    assert "LEGACY-ABOUT" in html and "ABOUT-a" not in html and "BRAND-a" not in html


def test_shared_branding_survives_replacement_and_delete(sites, tmp_path):
    from django.core.files.storage import default_storage
    from django.core.files.base import ContentFile
    from cms.services.media_library import file_usages
    from types import SimpleNamespace
    from cms.services.branding import remove_unused_branding
    with patch.object(default_storage, "delete") as deletion:
        remove_unused_branding(["host/private.png", "cms/branding/../private.png", "https://external.test/logo.png"])
        deletion.assert_not_called()
    with override_settings(MEDIA_ROOT=tmp_path):
        path = default_storage.save("cms/branding/shared.png", ContentFile(b"owned-file"))
        a, b = sites["a"][2], sites["b"][2]
        a.logo = b.logo = path
        a.save()
        b.save()
        media = SimpleNamespace(file=SimpleNamespace(name=path, url=default_storage.url(path)), thumbnail=None)
        assert len(file_usages(media)) == 2
        a.logo = ""
        a.save()
        assert default_storage.exists(path)
        b.delete()
        assert not default_storage.exists(path)


def profile_data(profile, **changes):
    data = {"root": profile.root_id, "canonical_host": profile.canonical_host or "", "site_name": profile.site_name,
            "title": profile.title, "brand_name": profile.brand_name, "languages": profile.languages,
            "x_default_language": profile.x_default_language, "light_theme": profile.light_theme,
            "dark_theme": profile.dark_theme, "base_font_size": profile.base_font_size, "logo_mode": "custom" if profile.logo else "none",
            "favicon_mode": "default" if profile.favicon is None else "custom" if profile.favicon else "none",
            "og_image_mode": "custom" if profile.og_image else "none", "default_description": profile.default_description or ""}
    if profile.site_up:
        data["site_up"] = "on"
    data.update(changes)
    return data


def test_profile_form_permissions_and_explicit_empty(sites):
    from cms.siteprofile_form import SiteProfileForm
    profile = sites["a"][2]
    form = SiteProfileForm(data=profile_data(profile, favicon_mode="none", logo_mode="none"), instance=profile)
    assert form.is_valid(), form.errors
    form.save()
    profile.refresh_from_db()
    assert profile.favicon == "" and profile.logo == "" and profile.site_name == "SITE-a"
    html = get().content.decode()
    assert "GLOBAL" not in html and 'rel="icon"' not in html
    user = get_user_model().objects.create_user("editor", is_staff=True)
    client = Client()
    client.force_login(user)
    assert get(f"/admin/cms/siteprofile/{profile.pk}/change/", "admin.test", client).status_code == 403


def test_sitemap_excludes_unpublished_ancestors_and_shadowed_paths(sites):
    root = sites["a"][0]
    draft = WebPage.objects.create(title="DRAFT", parent=root, slug="draft", published=False)
    WebPage.objects.create(title="DRAFT-CHILD", parent=draft, slug="child")
    WebPage.objects.create(title="AUTH", parent=root, slug="protected", visibility="auth")
    WebPage.objects.create(title="REDIRECT", parent=root, slug="moved", redirect_to="https://external.test/")
    xml = get("/sitemap.xml").content.decode()
    assert all(tail not in xml for tail in ("draft", "protected", "moved"))


def test_cookie_runtime_menu_context_queries_do_not_grow_with_menu_size(sites):
    """Cookie bypass must keep ACL checks without config/profile N+1 per link."""
    from django.test.utils import CaptureQueriesContext
    client = Client()
    client.cookies["runtime-probe"] = "1"
    root = sites["a"][0]
    counts = []
    for size in (1, 8):
        for i in range(size):
            child = WebPage.objects.create(title=f"Menu {size}-{i}", slug=f"menu-{size}-{i}", parent=root)
            WebPagePlacement.objects.create(page=child, area=Area.NAV)
        with CaptureQueriesContext(connection) as queries:
            response = get(client=client)
        assert response.status_code == 200
        assert "no-cache" in response["Cache-Control"]
        sql = [query["sql"] for query in queries.captured_queries]
        counts.append((sum('FROM "cms_siteconfiguration"' in q for q in sql),
                       sum('FROM "cms_siteprofile"' in q for q in sql)))
    # #5: a site with a profile never reads the singleton.
    assert counts == [(0, 1), (0, 1)]


def test_menu_context_reuse_keeps_forced_root_identity(sites):
    from cms.services.menu_placements import MenuPlacementBuilder
    request = WebPageCacheBuilder().fake_request("en", page=sites["a"][1])
    request.website_site_context = context_for_page(sites["a"][1])
    menu = MenuPlacementBuilder(request, menu_root=sites["b"][0], current_page=sites["a"][1], lang="en")
    assert context_for_page(sites["b"][0]).revision in menu._build_cache_key(Area.NAV)
    assert menu._build_page_url(sites["b"][1]) == "/en/about/"
    assert menu._site_for_root(sites["b"][0]).canonical_host == "b.test"
    assert request.website_site_context.canonical_host == "a.test"
