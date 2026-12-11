"""Permanent regression guards for content mutation and private preview boundaries."""
from unittest.mock import patch

import django
import pytest
django.setup()
from django.conf import settings
from django.contrib.auth import get_user_model
from django.core import signing
from django.test import Client, RequestFactory

from cms.editor.content import content_snapshot, order_token
from cms.models import BlockItem, PageBlock, PageBlockI18n, SiteConfiguration, WebPage
from cms.services.request_context import RequestContextResolver
from tests.test_editor_security import editor_database, editor_site, staff  # noqa: F401

pytestmark = pytest.mark.skipif(not getattr(settings, "CMS_EDITOR_ENABLED", False), reason="Optional editor host only")


def setup_content():
    user = get_user_model().objects.create_superuser("owner", "owner@example.test", "fixture-only")
    client = Client()
    client.force_login(user)
    page = WebPage.objects.create(title="Private preview", slug="preview", template="public.html", published=False)
    blocks = [PageBlock.objects.create(page=page, template="hero.html", title=f"Block {i}") for i in range(3)]
    return client, page, blocks


def action_url(page):
    return f"/admin/pages/{page.pk}/content/"


def test_reorder_validates_exact_membership_and_rejects_stale_order():
    client, page, blocks = setup_content()
    token = order_token(blocks)
    ids = [b.pk for b in reversed(blocks)]
    old_rev = WebPage.objects.get(pk=page.pk).render_rev
    assert client.post(action_url(page), {"action": "reorder", "snapshot": token, "order": ids}).status_code == 302
    assert list(page.blocks.values_list("pk", flat=True)) == ids
    assert list(page.blocks.values_list("position", flat=True)) == [0, 1, 2]
    assert WebPage.objects.get(pk=page.pk).render_rev > old_rev
    client.post(action_url(page), {"action": "reorder", "snapshot": token, "order": [b.pk for b in blocks]})
    assert list(page.blocks.values_list("pk", flat=True)) == ids
    fresh = order_token(page.blocks.all())
    client.post(action_url(page), {"action": "reorder", "snapshot": fresh, "order": [ids[0], ids[0], 999999]})
    assert list(page.blocks.values_list("pk", flat=True)) == ids


def test_clone_copies_author_content_and_items_without_translation_records():
    client, page, blocks = setup_content()
    source = blocks[0]
    BlockItem.objects.create(block=source, title="Child", text="**Markdown**", image="host/image.png")
    PageBlockI18n.objects.create(block=source, lang="fr", title="Old translation")
    response = client.post(action_url(page), {"action": "clone", "snapshot": order_token(page.blocks.all()), "object": source.pk})
    assert response.status_code == 302
    clone = page.blocks.order_by("-pk").first()
    assert clone.pk != source.pk and clone.title == source.title
    assert clone.items.get().image == "host/image.png"
    # The normal eager worker may materialize a new source-language row.
    assert not PageBlockI18n.objects.filter(block=clone, lang="fr").exists()


def test_content_actions_enforce_permissions_csrf_and_page_membership():
    client, page, blocks = setup_content()
    limited = staff("view_webpage", "view_pageblock")
    assert limited.post(action_url(page), {"action": "clone"}).status_code == 403
    assert limited.get(f"/admin/pages/{page.pk}/preview/").status_code == 200
    assert limited.post(f"/admin/media/?kind=block&id={blocks[0].pk}", {}).status_code == 403
    csrf_client = Client(enforce_csrf_checks=True)
    csrf_client.force_login(get_user_model().objects.get(username="owner"))
    assert csrf_client.post(action_url(page), {}).status_code == 403
    other = WebPage.objects.create(title="Other", slug="other")
    assert client.post(action_url(other), {"action": "reorder", "block": blocks[0].pk}).status_code == 404


def test_preview_is_private_sandboxed_and_does_not_publish_or_rebuild_public_cache():
    client, page, blocks = setup_content()
    with patch("cms.services.cache_builder.WebPageCacheBuilder.rebuild_cache") as rebuild:
        response = client.get(f"/admin/pages/{page.pk}/preview/render/?lang=en")
    assert response.status_code == 200
    assert b"Block 0" in response.content
    assert b'<base href="/en/preview/">' in response.content
    for secure in (False, True):
        tunneled = client.get(f"/admin/pages/{page.pk}/preview/render/?lang=en", secure=secure, HTTP_HOST="localhost:18443")
        assert b'<base href="/en/preview/">' in tunneled.content
    assert "private" in response["Cache-Control"] and "no-store" in response["Cache-Control"]
    assert response["Content-Security-Policy"] == "sandbox allow-scripts; frame-ancestors 'self'"
    assert not WebPage.objects.get(pk=page.pk).published
    rebuild.assert_not_called()
    assert Client().get(f"/admin/pages/{page.pk}/preview/render/").status_code == 302
    request = RequestFactory().get("/en/preview/")
    assert RequestContextResolver(request).resolve_current_page("en") is None
    request.website_preview_page = page
    assert RequestContextResolver(request).resolve_current_page("en").pk == page.pk


def block_form(block, token, **changes):
    return {"page": block.page_id, "template": block.template, "position": block.position, "is_active": "on", "title": block.title,
            "data": "{}", "content_snapshot": token, "items-TOTAL_FORMS": "0", "items-INITIAL_FORMS": "0", "items-MIN_NUM_FORMS": "0", "items-MAX_NUM_FORMS": "1000", **changes}


def test_native_form_rejects_lost_update_and_move_invalidates_both_pages():
    client, page, blocks = setup_content()
    block = blocks[0]
    token = signing.dumps(content_snapshot(block), salt="cms.editor.content")
    block.title = "Edited elsewhere"
    block.save()
    url = f"/admin/cms/pageblock/{block.pk}/change/"
    response = client.post(url, block_form(block, token, title="Stale overwrite"))
    assert response.status_code == 200 and b"changed in another window" in response.content
    assert PageBlock.objects.get(pk=block.pk).title == "Edited elsewhere"
    other = WebPage.objects.create(title="Destination", slug="destination", published=False)
    token = signing.dumps(content_snapshot(PageBlock.objects.get(pk=block.pk)), salt="cms.editor.content")
    old_rev = WebPage.objects.get(pk=page.pk).render_rev
    new_rev = WebPage.objects.get(pk=other.pk).render_rev
    response = client.post(url, block_form(block, token, page=other.pk))
    assert response.status_code == 302
    assert PageBlock.objects.get(pk=block.pk).page_id == other.pk
    assert WebPage.objects.get(pk=page.pk).render_rev > old_rev
    assert WebPage.objects.get(pk=other.pk).render_rev > new_rev
    assert list(page.blocks.values_list("position", flat=True)) == [0, 1]


def test_delete_requires_parent_permission_and_always_expires_html():
    client, page, blocks = setup_content()
    limited = staff("delete_pageblock", "view_pageblock")
    url = f"/admin/cms/pageblock/{blocks[0].pk}/delete/"
    assert limited.post(url, {"post": "yes"}).status_code == 403
    old_rev = WebPage.objects.get(pk=page.pk).render_rev
    assert client.post(url, {"post": "yes"}).status_code == 302
    assert not PageBlock.objects.filter(pk=blocks[0].pk).exists()
    assert WebPage.objects.get(pk=page.pk).render_rev > old_rev


def test_media_assignment_rejects_stale_content_and_preserves_host_data():
    client, page, blocks = setup_content()
    block = blocks[0]
    block.data = {"badge_text": "Keep", "image": "host/image.png"}
    block.save()
    snapshot = signing.dumps(content_snapshot(block), salt="cms.media")
    url = f"/admin/media/?kind=block&id={block.pk}"
    response = client.post(url, {"clear": "on", "snapshot": snapshot})
    assert response.status_code == 302
    assert PageBlock.objects.get(pk=block.pk).data == {"badge_text": "Keep", "image": ""}
    response = client.post(url, {"clear": "on", "snapshot": snapshot})
    assert response.status_code == 200
    assert b"Content changed" in response.content
    assert not PageBlock.objects.get(pk=block.pk).data["image"]
