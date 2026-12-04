"""#52: request-time CMS ACLs and isolation of rendered user/session HTML.

Permanent security contract coverage: a shared HTML hit must never bypass a
current page/ancestor ACL, nor reuse another user's personalized rendering.
Uses a disposable test database, real CMS resolution and template rendering.
"""

from __future__ import annotations

import os
from unittest.mock import patch

import pytest

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "tests.settings")

import django  # noqa: E402

django.setup()

from django.conf import settings  # noqa: E402
from django.contrib.auth import get_user_model  # noqa: E402
from django.contrib.auth.models import AnonymousUser, Group  # noqa: E402
from django.core.cache import cache  # noqa: E402
from django.core.exceptions import PermissionDenied  # noqa: E402
from django.core.management import call_command  # noqa: E402
from django.db import connection  # noqa: E402
from django.http import Http404, HttpResponse, HttpResponseRedirect  # noqa: E402
from django.test import Client, RequestFactory, override_settings  # noqa: E402
from cms.models import SiteConfiguration, WebPage  # noqa: E402
from cms.services.cache_builder import WebPageCacheBuilder  # noqa: E402
from cms.views.page import PageViewResolver  # noqa: E402

SENTINEL = b"PROTECTED-CONTENT-52"
TEMPLATE = "security-52.html"
templates = [dict(settings.TEMPLATES[0])]
templates[0]["APP_DIRS"] = False
templates[0]["OPTIONS"] = dict(templates[0]["OPTIONS"], loaders=[
    ("django.template.loaders.locmem.Loader", {
        TEMPLATE: "PROTECTED-CONTENT-52 {{ request.user.username }} {{ request.session.marker }}",
    }),
    "django.template.loaders.filesystem.Loader",
    "django.template.loaders.app_directories.Loader",
])


@pytest.fixture(scope="module", autouse=True)
def disposable_database():
    connection.settings_dict.setdefault("TEST", {}).update(MIGRATE=True, NAME="test_cms_access_52")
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
    with override_settings(TEMPLATES=templates):
        yield


def page(parent=None, slug=None, **fields):
    return WebPage.objects.create(title="Security fixture", parent=parent, slug=slug, template=TEMPLATE, **fields)


def user(name, *, staff=False, groups=()):
    account = get_user_model().objects.create_user(username=name, email=f"{name}@example.test", is_staff=staff)
    account.groups.set(groups)
    return account


def request(account=None, *, lang="en", path="/en/", marker=""):
    req = RequestFactory().get(path)
    req.user = account or AnonymousUser()
    req.session = {"marker": marker}
    req.LANGUAGE_CODE = lang
    return req


def assert_private(response):
    assert {"private", "no-store"} <= set(response["Cache-Control"].split(", "))


def assert_denied(req, url="", lang="en"):
    resolver = PageViewResolver()
    with patch.object(resolver.cache_orchestrator, "resolve_response") as downstream:
        response = resolver.handle_request(req, lang, url)
    downstream.assert_not_called()  # No root/menu/key/read/rebuild/render/fallback.
    assert response.status_code == 404
    assert SENTINEL not in response.content
    assert "Location" not in response
    assert_private(response)


@pytest.mark.parametrize("visibility", ["public", "auth", "staff", "groups", "unknown"])
@pytest.mark.parametrize("identity", ["anon", "auth", "staff", "member"])
def test_visibility_matrix(visibility, identity):
    group = Group.objects.create(name="readers")
    target = page(visibility=visibility)
    target.allowed_groups.add(group)
    account = None if identity == "anon" else user(identity, staff=identity == "staff", groups=[group] if identity == "member" else [])
    allowed = visibility == "public" or (visibility == "auth" and account is not None) or (visibility == "staff" and identity == "staff") or (visibility == "groups" and identity == "member")
    if not allowed:
        assert_denied(request(account))
    else:
        response = PageViewResolver().handle_request(request(account), "en")
        assert response.status_code == 200 and SENTINEL in response.content
        if visibility != "public" or account is not None:
            assert_private(response)


def test_ancestor_constraints_are_conjunctive_and_read_fresh():
    first, second = [Group.objects.create(name=name) for name in ("first", "second")]
    root = page(visibility="groups")
    root.allowed_groups.add(first)
    parent = page(root, "parent", visibility="groups")
    parent.allowed_groups.add(second)
    page(parent, "child")
    account = user("reader", groups=[first])
    assert_denied(request(account), "parent/child")
    account.groups.add(second)
    response = PageViewResolver().handle_request(request(account), "en", "parent/child")
    assert response.status_code == 200
    assert_private(response)
    # QuerySet updates deliberately bypass render/menu revision signals.
    WebPage.objects.filter(pk=root.pk).update(visibility="staff")
    assert_denied(request(account), "parent/child")


@pytest.mark.parametrize("field", ["membership", "allowed_groups", "visibility", "published", "ancestor_published"])
def test_warm_cache_cannot_survive_revocation(field):
    group = Group.objects.create(name="readers")
    root = page()
    target = page(root, "inside", visibility="groups")
    target.allowed_groups.add(group)
    account = user("reader", groups=[group])
    builder = WebPageCacheBuilder()
    key = builder.build_cache_key(target, "en", account)
    cache.set(key, SENTINEL.decode() + " OLD-USER")
    response = PageViewResolver().handle_request(request(account), "en", "inside")
    assert response.status_code == 200 and b"OLD-USER" not in response.content
    if field == "membership":
        account.groups.clear()
    elif field == "allowed_groups":
        target.allowed_groups.clear()
    elif field == "ancestor_published":
        WebPage.objects.filter(pk=root.pk).update(published=False)
    else:
        WebPage.objects.filter(pk=target.pk).update(**{field: False if field == "published" else "staff"})
    assert_denied(request(account), "inside")


def test_protected_html_uses_each_real_request_and_never_shared_cache():
    group = Group.objects.create(name="readers")
    root = page(visibility="groups")
    root.allowed_groups.add(group)
    accounts = [user(name, groups=[group]) for name in ("reader-a", "reader-c")]
    resolver = PageViewResolver()
    builder = resolver.cache_orchestrator.cache_builder
    for account in accounts:
        with patch.object(builder, "build_cache_key") as key, patch.object(builder, "rebuild_cache") as rebuild:
            response = resolver.handle_request(request(account, marker=account.username + "-session"), "en")
        key.assert_not_called()
        rebuild.assert_not_called()
        assert_private(response)
        assert account.username.encode() in response.content
        assert (account.username + "-session").encode() in response.content
        assert all(other.username.encode() not in response.content for other in accounts if other != account)
    assert_denied(request(user("nonmember")))
    with patch.object(builder, "build_page_html") as render:
        builder.rebuild_cache(root, ["en"], user=accounts[0])
        builder.rebuild_cache(root, ["en"])
    render.assert_not_called()


@pytest.mark.parametrize("root_slug,url", [(None, "inside"), ("en", "inside"), ("members", "members/inside"), ("members", "inside")])
@pytest.mark.parametrize("lang", ["en", "de"])
def test_locale_root_default_and_alias_paths_cannot_bypass(root_slug, url, lang):
    root = page(slug=root_slug, visibility="auth")
    page(root, "inside")
    assert_denied(request(lang=lang), url, lang)
    client_response = Client().get(f"/{lang}/{url}/")
    assert client_response.status_code == 404 and SENTINEL not in client_response.content
    assert_private(client_response)


@pytest.mark.parametrize("ancestor", [False, True])
def test_unpublished_page_or_parent_is_denied(ancestor):
    root = page(published=not ancestor)
    page(root, "inside", published=ancestor)
    assert_denied(request(user("staff", staff=True)), "inside")


@pytest.mark.parametrize("result", ["redirect", "error", "not_found", "forbidden"])
def test_view_driven_render_is_after_gate_and_redirect_is_private(result):
    page(visibility="auth", assets={"page_mode": "view_driven_page"})
    req = request()
    with patch("cms.views.page.PageViewCacheOrchestrator._render_view_driven_response") as render:
        assert_denied(req)
    render.assert_not_called()
    req = request(user("reader"))
    def runtime_renderer(**kwargs):
        if result == "not_found":
            raise Http404
        if result == "forbidden":
            raise PermissionDenied
        return HttpResponse(status=404) if result == "error" else HttpResponseRedirect("/en/next/")
    req.website_runtime_renderer = runtime_renderer
    response = PageViewResolver().handle_request(req, "en")
    assert response.status_code == (302 if result == "redirect" else 404)
    assert_private(response)


def test_public_cache_hit_and_acl_transition_with_old_entry():
    root = page()
    child = page(root, "inside")
    resolver = PageViewResolver()
    builder = resolver.cache_orchestrator.cache_builder
    response = resolver.handle_request(request(), "en", "inside")
    assert response.status_code == 200
    with patch.object(builder, "rebuild_cache") as rebuild, patch.object(builder, "build_page_html") as render:
        assert resolver.handle_request(request(), "en", "inside").content == response.content
    rebuild.assert_not_called()
    render.assert_not_called()
    # Parent ACL changes do not bump the child's revision; the gate still wins.
    WebPage.objects.filter(pk=root.pk).update(visibility="auth")
    assert cache.get(builder.build_cache_key(child, "en")) is not None
    assert_denied(request(), "inside")
    authorized = resolver.handle_request(request(user("new-reader")), "en", "inside")
    assert b"new-reader" in authorized.content
    assert_private(authorized)


def test_public_personalization_bypasses_cached_anonymous_html():
    page()
    PageViewResolver().handle_request(request(), "en")  # Warm anonymous HTML.
    for name in ("reader-a", "reader-b"):
        response = PageViewResolver().handle_request(request(user(name), marker=name), "en")
        assert name.encode() in response.content
        assert_private(response)
    req = request(marker="anonymous-session")
    req.COOKIES["sessionid"] = "opaque-test-cookie"
    response = PageViewResolver().handle_request(req, "en")
    assert b"anonymous-session" in response.content
    assert_private(response)


def test_real_authenticated_clients_do_not_share_protected_html():
    page(visibility="auth")
    first, second = Client(), Client()
    first.force_login(user("first-reader"))
    second.force_login(user("second-reader"))
    for client, own, other in ((first, b"first-reader", b"second-reader"), (second, b"second-reader", b"first-reader")):
        response = client.get("/en/")
        assert response.status_code == 200 and own in response.content
        assert other not in response.content
        assert_private(response)
    response = Client().get("/de/")
    assert response.status_code == 404 and SENTINEL not in response.content
    assert_private(response)


def test_pre_fix_cache_namespace_is_not_read():
    target = page()
    # Seed the exact legacy key rather than relying on cache expiry/invalidation.
    from cms.cache import PageCacheKeyManager
    cache.set(f"website:page:{target.pk}:en:{target.render_rev}:{PageCacheKeyManager.build_variant(None, target)}", "OLD-PRIVATE-HTML")
    response = PageViewResolver().handle_request(request(), "en")
    assert b"OLD-PRIVATE-HTML" not in response.content
    assert SENTINEL in response.content
