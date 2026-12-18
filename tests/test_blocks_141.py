"""Permanent contracts of the CMS 1.4.1 built-in template and media fixes (#11).

Cards/Why show an image instead of an icon; Two Columns, Image and Tabs never force 16:9 or
crop; Banner has no forced uppercase or display size and lets an explicit section style win;
content_style styles only the inner container and is independent of section_style; image
references of the own storage are stored as storage names and never published with a local
host; the Blocks list names templates as Templates does and finds them by that name.
"""
import os
import re

import pytest

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "tests.settings")
import django
django.setup()

from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.core.management import call_command
from django.db import connection
from django.template.loader import render_to_string
from django.test import Client, override_settings

from cms.forms import PageBlockForm
from cms.models import BlockItem, PageBlock, TemplateMeta, WebPage
from cms.services.cache_builder import WebPageCacheBuilder
from cms.services.media_refs import media_url, normalize_media_reference

editor_only = pytest.mark.skipif(not getattr(settings, "CMS_EDITOR_ENABLED", False), reason="Optional editor host only")


@pytest.fixture(scope="module", autouse=True)
def database():
    connection.settings_dict.setdefault("TEST", {}).update(MIGRATE=True, NAME="test_cms_blocks_141")
    name = connection.creation.create_test_db(verbosity=0, autoclobber=True, serialize=False)
    yield
    connection.creation.destroy_test_db(name, verbosity=0)


@pytest.fixture(autouse=True)
def clean(database):
    call_command("flush", verbosity=0, interactive=False)
    cache.clear()


def render(template, data=None, items=(), **fields):
    page = WebPage.objects.filter(slug="home").first() or WebPage.objects.create(title="Home", slug="home")
    block = PageBlock.objects.create(page=page, template=template, data=data or {}, **fields)
    for values in items:
        BlockItem.objects.create(block=block, **values)
    proxy = next(b for b in WebPageCacheBuilder().load_localized_blocks(page, "en") if b.pk == block.pk)
    html = render_to_string(f"website/blocks/{template}", {"block": proxy, "lang": "en"})
    return re.sub(r"\s+", " ", html)


@pytest.mark.parametrize("template", ["cards.html", "why.html"])
def test_card_media_prefers_image_then_icon_and_leaves_no_empty_circle(template):
    html = render(template, items=[
        {"title": "Both", "image": "cms/media/a/diagram.svg", "icon": "bi bi-star"},
        {"title": "Icon", "icon": "bi bi-check"},
        {"title": "None"},
    ])
    cards = html.split('class="card h-100')[1:]
    assert 'src="/media/cms/media/a/diagram.svg"' in cards[0] and "bi-star" not in cards[0]
    assert 'class="bi bi-check"' in cards[1] and "<img" not in cards[1]
    circle = re.compile(r'<div class="card-media [^"]*bg-body-secondary rounded-circle[^"]*">')
    assert circle.search(cards[0]) and circle.search(cards[1])  # Same themed circle for image and icon (#12).
    assert "rounded-circle" not in cards[2] and "<img" not in cards[2]


def test_two_columns_show_the_image_between_subtitle_and_text():
    for template in ("two_cols.html", "two_cols_inverce.html"):
        html = render(template, items=[{"title": "Left", "subtitle": "Sub", "image": "images/a.png", "text": "Body"},
                                       {"title": "Right", "text": "Other"}])
        left = html.split("Right")[0]
        assert left.index("Sub") < left.index('src="/media/images/a.png"') < left.index("Body")
        assert "ratio-16x9" not in html and "u-cover" not in html


def test_image_block_is_full_width_alone_and_half_width_with_items():
    alone = render("image.html", data={"image": "images/wide.png"}, title="Alone")
    assert "col-lg-6" not in alone and 'src="/media/images/wide.png"' in alone
    assert "ratio-16x9" not in alone and "u-cover" not in alone
    paired = render("image.html", data={"image": "images/wide.png"}, title="Paired", items=[{"title": "Point"}])
    assert paired.count("col-lg-6") == 2
    # #12: symmetric p-3 columns in a gutterless row; the wrapper stays rounded with any content_style.
    assert paired.count(" p-3") == 2 and 'class="row g-0 mx-0 align-items-center"' in paired
    assert "p-0" not in paired and "px-4" not in paired and "align-self-start" not in paired
    styled = render("image.html", data={"image": "images/wide.png", "content_style": "bg-primary text-light"})
    assert "image-block bg-primary text-light rounded-2 overflow-hidden" in styled and " mt-4" not in styled
    inactive = render("image.html", data={"image": "images/wide.png"}, title="Inactive",
                      items=[{"title": "Hidden", "is_active": False}])
    assert "col-lg-6" not in inactive


def test_tabs_keep_natural_images_and_give_text_the_full_width_without_one():
    html = render("tabs.html", items=[{"title": "With", "text": "A", "image": "images/s.png"}, {"title": "Without", "text": "B"}])
    panes = html.split('class="tab-pane')[1:]
    assert "col-lg-6" in panes[0] and 'src="/media/images/s.png"' in panes[0]
    assert "col-lg-6" not in panes[1] and "<img" not in panes[1]
    assert "ratio-16x9" not in html and "u-cover" not in html


def test_banner_is_compact_and_an_explicit_section_style_replaces_its_surface():
    html = render("banner.html", title="Keep the hierarchy", subtitle="Change the work", text="Short text")
    assert "ccol-12" not in html and "text-uppercase" not in html and "display-3" not in html
    assert "cms-banner-surface" in html
    assert html.index("Keep the hierarchy") < html.index("Change the work") < html.index("Short text")
    styled = render("banner.html", data={"section_style": "bg-body-tertiary"}, title="Styled")
    assert "cms-banner-surface" not in styled and "bg-body-tertiary" in styled
    empty = render("banner.html", title="Only title")
    assert "cms-banner-subtitle" not in empty and "cms-banner-text" not in empty


@pytest.mark.parametrize("template", ["image.html", "banner.html", "tabs.html"])
def test_content_style_styles_the_inner_container_independently(template):
    items = [{"title": "Tab", "text": "Body"}] if template != "banner.html" else []
    html = render(template, data={"image": "images/a.png", "section_style": "outer-x", "content_style": "inner-y border"},
                  title="Styled", items=items)
    section, inner = html.split("<div", 1)
    assert "outer-x" in section and "inner-y" not in section  # section_style: the outer section only.
    assert "inner-y border" in inner and "outer-x" not in inner  # content_style: the inner container only.


def test_style_fields_write_only_their_own_key_and_reject_markup():
    page = WebPage.objects.create(title="Home", slug="home")
    block = PageBlock.objects.create(page=page, template="banner.html", title="T",
                                     data={"section_style": "outer-x", "content_style": "inner-y", "button1_text": "Go"})
    base = {"page": page.pk, "template": "banner.html", "position": 0, "is_active": "on", "title": "T",
            "data": '{"section_style": "outer-x", "content_style": "inner-y", "button1_text": "Go"}',
            "section_style": "outer-x", "content_style": ""}
    form = PageBlockForm(data=base, instance=block)
    assert form.is_valid(), form.errors
    assert form.cleaned_data["data"] == {"section_style": "outer-x", "button1_text": "Go"}
    bad = PageBlockForm(data={**base, "content_style": 'x" onmouseover="alert(1)'}, instance=block)
    assert not bad.is_valid() and "content_style" in bad.errors


@override_settings(ALLOWED_HOSTS=["example.test", "localhost"])
def test_local_media_references_become_storage_names_and_render_without_the_host():
    assert normalize_media_reference("http://localhost:8443/media/cms/media/a/d.svg") == "cms/media/a/d.svg"
    assert normalize_media_reference("https://example.test/media/images/x%20y.png") == "images/x y.png"
    assert normalize_media_reference("/media/images/x.png") == "images/x.png"
    for kept in ("https://cdn.other.test/media/x.png", "data:image/png;base64,AAAA", "images/x.png", "", None):
        assert normalize_media_reference(kept) == kept
    page = WebPage.objects.create(title="Home", slug="home")
    block = PageBlock.objects.create(page=page, template="image.html", data={"image": "http://localhost:8443/media/images/x.png"})
    item = BlockItem.objects.create(block=block, title="T", image="http://127.0.0.1:8000/media/images/y.png")
    block.refresh_from_db()
    item.refresh_from_db()
    assert block.data["image"] == "images/x.png" and item.image == "images/y.png"
    assert media_url("http://localhost:8443/media/images/old.png") == "/media/images/old.png"  # Older stored form.
    assert media_url("https://cdn.other.test/x.png") == "https://cdn.other.test/x.png"


def test_library_names_without_their_folder_resolve_and_non_file_values_render_no_image():
    """Production forms (1.4.1 delivery): ``<id>/name`` saved without ``cms/media/``; an icon class in ``image``."""
    from django.core.files.base import ContentFile
    from django.core.files.storage import default_storage

    name = default_storage.save("cms/media/r141/d.svg", ContentFile(b"<svg/>"))
    try:
        short = name[len("cms/media/"):]
        assert media_url(short) == "/media/" + name and media_url("/" + short) == "/media/" + name
        assert normalize_media_reference(short) == name and normalize_media_reference("/" + short) == name
        assert media_url("missing/x.svg") == "/media/missing/x.svg"  # Unknown names are left alone.
        spaced = default_storage.save("images/r141 a.jpg", ContentFile(b"x"))
        assert media_url(spaced) == "/media/images/r141%20a.jpg"  # A stored name with a space is still an image.
        default_storage.delete(spaced)
        html = render("cards.html", items=[{"title": "Old", "image": short}, {"title": "Class", "image": "bi bi-robot", "icon": "bi bi-robot"}])
        cards = html.split('class="card h-100')[1:]
        assert f'src="/media/{name}"' in cards[0]
        assert "<img" not in cards[1] and 'class="bi bi-robot"' in cards[1]
        assert "<img" not in render("two_cols_inverce.html", items=[{"title": "A", "image": "bi bi-robot"}, {"title": "B"}])
    finally:
        default_storage.delete(name)


@override_settings(ALLOWED_HOSTS=["example.test", "localhost"])
def test_normalize_media_command_reports_then_applies():
    page = WebPage.objects.create(title="Home", slug="home")
    item = BlockItem.objects.create(block=PageBlock.objects.create(page=page, template="cards.html"), title="T")
    BlockItem.objects.filter(pk=item.pk).update(image="http://localhost:8443/media/images/y.png")
    BlockItem.objects.create(block=item.block, title="External", image="https://cdn.other.test/y.png")
    from io import StringIO
    out = StringIO()
    call_command("cms_normalize_media", stdout=out)
    assert "1 reference(s) would change" in out.getvalue()
    assert BlockItem.objects.get(pk=item.pk).image.startswith("http://localhost")
    call_command("cms_normalize_media", "--apply", stdout=StringIO())
    assert BlockItem.objects.get(pk=item.pk).image == "images/y.png"
    assert BlockItem.objects.get(title="External").image == "https://cdn.other.test/y.png"


@editor_only
def test_blocks_list_shows_and_finds_template_display_names():
    page = WebPage.objects.create(title="Home", slug="home")
    PageBlock.objects.create(page=page, template="image.html", title="With image")
    PageBlock.objects.create(page=page, template="cards.html", title="With cards")
    user = get_user_model().objects.create_superuser("owner", "owner@example.test", "fixture-only")
    client = Client()
    client.force_login(user)
    html = client.get("/admin/cms/pageblock/").content.decode()
    assert ">Text with Image<" in html and ">image.html<" not in html
    assert '<label for="searchbar">Search</label>' in html
    TemplateMeta.objects.create(kind="block", key="image.html", display_name="Screenshot")
    html = client.get("/admin/cms/pageblock/?q=screensh").content.decode()
    assert "With image" in html and "With cards" not in html and ">Screenshot<" in html
    html = client.get("/admin/cms/pageblock/?q=cards.html").content.decode()
    assert "With cards" in html  # The technical key is still searchable.
