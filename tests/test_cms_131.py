"""Permanent contracts of CMS 1.3.1: SVG cleaning, Site Profile images, Blocks filters and search.

SVG cleaning is a security boundary (uploaded markup is served from the site's own
origin). The profile contract guards against losing a stored image on save. The Blocks
contract keeps filtering and search on the server, scoped to the selected site.
"""
import os
from io import BytesIO

import pytest

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "tests.settings")
import django
django.setup()

from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.core.exceptions import ValidationError
from django.core.files.storage import default_storage
from django.core.files.uploadedfile import SimpleUploadedFile
from django.core.management import call_command
from django.db import connection
from django.test import Client, override_settings
from PIL import Image

from cms.models import BlockTemplate, MediaFile, PageBlock, SiteConfiguration, SiteProfile, WebPage
from cms.services.svg import clean_svg

editor_only = pytest.mark.skipif(not getattr(settings, "CMS_EDITOR_ENABLED", False), reason="Optional editor host only")


@pytest.fixture(scope="module", autouse=True)
def database():
    connection.settings_dict.setdefault("TEST", {}).update(MIGRATE=True, NAME="test_cms_131")
    name = connection.creation.create_test_db(verbosity=0, autoclobber=True, serialize=False)
    yield
    connection.creation.destroy_test_db(name, verbosity=0)


@pytest.fixture(autouse=True)
def clean(database, tmp_path):
    call_command("flush", verbosity=0, interactive=False)
    cache.clear()
    with override_settings(MEDIA_ROOT=str(tmp_path)):
        yield


def svg(markup):
    return SimpleUploadedFile("logo.svg", markup.encode(), content_type="image/svg+xml")


def png(name="image.png", size=(40, 20)):
    output = BytesIO()
    Image.new("RGB", size, "steelblue").save(output, "PNG")
    return SimpleUploadedFile(name, output.getvalue(), content_type="image/png")


def superuser_client():
    user = get_user_model().objects.create_superuser("owner", "owner@example.test", "fixture-only")
    client = Client()
    client.force_login(user)
    return client


# SVG cleaning

HOSTILE = """<svg xmlns="http://www.w3.org/2000/svg" xmlns:xlink="http://www.w3.org/1999/xlink" viewBox="0 0 64 32" onload="alert(1)">
  <script>alert(2)</script>
  <style>@import url(https://evil.test/x.css); .a{fill:url(#g);background:url(https://evil.test/t.png)} .b{stroke:red}</style>
  <defs><linearGradient id="g"><stop offset="0" stop-color="#123"/></linearGradient></defs>
  <a href="javascript:alert(3)"><rect class="a" width="10" height="10" onclick="alert(4)"/></a>
  <a xlink:href="#g"><circle r="4" style="fill:url(#g);filter:url(https://evil.test/f.svg#x)"/></a>
  <use href="https://evil.test/sprite.svg#icon"/>
  <image href="https://evil.test/track.png" width="1" height="1"/>
  <image href="data:image/png;base64,iVBORw0KGgo=" width="1" height="1"/>
  <foreignObject><iframe xmlns="http://www.w3.org/1999/xhtml" src="https://evil.test"/></foreignObject>
  <animate attributeName="href" to="javascript:alert(5)"/>
  <path d="M0 0L10 10" fill="url(https://evil.test/p.svg#p)" stroke="url(#g)"/>
</svg>"""


def test_svg_cleaning_removes_executable_content_and_external_references_but_keeps_vector_shapes():
    data, width, height, removed = clean_svg(HOSTILE)
    text = data.decode()
    for forbidden in ("script", "onload", "onclick", "javascript", "evil.test", "foreignObject", "iframe", "@import", "attributeName"):
        assert forbidden not in text, forbidden
    # Still vector, still drawing, internal references kept, xlink:href normalized to href.
    for kept in ("<svg", "<rect", "<circle", "<path", 'stop-color="#123"', 'stroke="url(#g)"', 'href="#g"',
                 "fill:url(#g)", ".b{stroke:red}", "data:image/png;base64"):
        assert kept in text, kept
    assert text.startswith('<?xml version="1.0" encoding="UTF-8"?>\n<svg xmlns="http://www.w3.org/2000/svg"')
    assert (width, height) == (64, 32) and removed >= 10


@pytest.mark.parametrize("markup", [
    '<?xml version="1.0"?><!DOCTYPE svg [<!ENTITY a "aaaa">]><svg xmlns="http://www.w3.org/2000/svg">&a;</svg>',
    '<!DOCTYPE svg SYSTEM "http://evil.test/x.dtd"><svg xmlns="http://www.w3.org/2000/svg"/>',
    '<html><body/></html>',
    '<svg xmlns="http://www.w3.org/2000/svg"><g>',
    'not xml at all',
])
def test_svg_cleaning_rejects_declarations_broken_xml_and_non_svg_documents(markup):
    with pytest.raises(ValidationError):
        clean_svg(markup)


def test_svg_size_comes_from_attributes_or_viewbox_and_namespace_is_added():
    assert clean_svg('<svg width="120px" height="30"/>')[1:3] == (120, 30)
    assert clean_svg('<svg width="50" viewBox="0 0 200 100"/>')[1:3] == (50, 25)
    assert clean_svg('<svg width="100%" height="100%"/>')[1:3] == (300, 150)
    data = clean_svg('<svg><rect width="1" height="1"/></svg>')[0].decode()
    assert '<svg xmlns="http://www.w3.org/2000/svg"><rect height="1" width="1" /></svg>' in data or \
        '<svg xmlns="http://www.w3.org/2000/svg"><rect width="1" height="1" /></svg>' in data


# Media library

def test_svg_upload_is_an_image_of_the_library_stored_as_cleaned_vector():
    from cms.services.media_library import upload_file
    media = upload_file(svg('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 48 24"><path d="M0 0h48v24z" onclick="x()"/></svg>'))
    assert media.file.name.endswith("/logo.svg") and not media.thumbnail
    assert (media.width, media.height, media.removed_parts) == (48, 24, 1)
    with media.file.open("rb") as stored:
        content = stored.read()
    assert content.startswith(b"<?xml") and b"<path" in content and b"onclick" not in content and media.size == len(content)
    # Pickers list library images by their dimensions: the SVG is offered with raster images.
    assert MediaFile.objects.filter(width__isnull=False, pk=media.pk).exists()


@editor_only
def test_media_page_uploads_several_svg_files_and_block_picker_assigns_one():
    client = superuser_client()
    root = WebPage.objects.create(title="Root", slug="root")
    block = PageBlock.objects.create(page=root, template="image.html", title="Logo strip")
    response = client.post("/admin/media/", {"action": "upload", "files": [
        svg('<svg xmlns="http://www.w3.org/2000/svg" width="10" height="10"/>'),
        SimpleUploadedFile("mark.svg", b'<svg xmlns="http://www.w3.org/2000/svg" width="20" height="5"><script/></svg>'),
    ]}, follow=True)
    html = response.content.decode()
    assert MediaFile.objects.count() == 2 and "Removed 1 unsafe" in html and "SVG, vector" in html
    mark = MediaFile.objects.get(name="mark.svg")
    assert f'src="{mark.file.url}"' in html  # the vector file is its own thumbnail
    page = client.get(f"/admin/media/?kind=block&id={block.pk}").content.decode()
    assert f'data-select-image="{mark.file.name}"' in page
    from django.core import signing
    from cms.editor.content import content_snapshot
    snapshot = signing.dumps(content_snapshot(block), salt="cms.media")
    client.post(f"/admin/media/?kind=block&id={block.pk}", {"action": "assign", "selected": mark.file.name, "snapshot": snapshot})
    block.refresh_from_db()
    assert block.data["image"] == mark.file.name


# Site Profile images

def profile_data(profile, **changes):
    data = {"root": profile.root_id, "canonical_host": profile.canonical_host or "", "site_name": profile.site_name,
            "title": profile.title, "brand_name": profile.brand_name, "languages": profile.languages,
            "x_default_language": profile.x_default_language, "light_theme": "b", "dark_theme": "darkly", "base_font_size": 16,
            "default_description": "", "maintenance_message": "", "site_up": "on" if profile.site_up else "",
            "logo_mode": "none", "favicon_mode": "default", "og_image_mode": "none"}
    data.update(changes)
    return data


def make_profile(label="a", **values):
    root = values.pop("root", None) or WebPage.objects.create(title=f"Root {label}", slug=f"root-{label}")
    data = dict(root=root, site_name=f"Site {label}", title=f"Title {label}", brand_name=f"Brand {label}",
                languages="en", x_default_language="en", site_up=False, light_theme="b", dark_theme="darkly")
    data.update(values)
    return SiteProfile.objects.create(**data)


def test_profile_accepts_svg_logo_and_favicon_keeps_open_graph_raster_and_keeps_files_without_new_upload():
    from cms.siteprofile_form import SiteProfileForm
    SiteConfiguration.objects.create(pk=1, site_name="G", languages="en", site_up=False)
    profile = make_profile()
    mark = '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 8 8"><script/><circle r="4"/></svg>'
    form = SiteProfileForm(data=profile_data(profile, logo_mode="none"), files={
        "logo_upload": svg(mark), "favicon_upload": SimpleUploadedFile("icon.svg", mark.encode()), "og_image_upload": png("share.png")},
        instance=profile)
    assert form.is_valid(), form.errors
    profile = form.save()
    # A chosen file is used even when the option above still said "No logo".
    assert profile.logo.endswith("/logo.svg") and profile.favicon.endswith("/icon.svg") and profile.og_image.endswith("/share.png")
    with default_storage.open(profile.logo) as stored:
        assert b"<script" not in stored.read()
    paths = (profile.logo, profile.favicon, profile.og_image)
    # Saving again without new files keeps every stored image.
    form = SiteProfileForm(data=profile_data(profile, logo_mode="custom", favicon_mode="custom", og_image_mode="custom",
                                             title="Renamed"), instance=profile)
    assert form.is_valid(), form.errors
    profile = form.save()
    profile.refresh_from_db()
    assert (profile.logo, profile.favicon, profile.og_image) == paths and profile.title == "Renamed"
    assert all(default_storage.exists(path) for path in paths)
    # Open Graph stays raster; broken raster files are refused.
    form = SiteProfileForm(data=profile_data(profile, og_image_mode="custom"),
                           files={"og_image_upload": SimpleUploadedFile("share.svg", mark.encode())}, instance=profile)
    assert not form.is_valid() and "og_image_upload" in form.errors
    form = SiteProfileForm(data=profile_data(profile, logo_mode="custom"),
                           files={"logo_upload": SimpleUploadedFile("fake.png", b"not an image")}, instance=profile)
    assert not form.is_valid() and "logo_upload" in form.errors


def test_public_page_declares_svg_favicon_type():
    from cms.services.branding import image_type
    assert image_type("cms/branding/x/icon.svg") == "image/svg+xml" and image_type("cms/branding/x/icon.png") == ""


@editor_only
def test_profile_editor_shows_current_images_after_save_and_reopen():
    SiteConfiguration.objects.create(pk=1, site_name="G", languages="en", site_up=False)
    profile = make_profile()
    client = superuser_client()
    url = f"/admin/cms/siteprofile/{profile.pk}/change/"
    response = client.post(url, {**profile_data(profile, logo_mode="custom", favicon_mode="custom", og_image_mode="custom"),
                                 "logo_upload": svg('<svg xmlns="http://www.w3.org/2000/svg" width="4" height="4"/>'),
                                 "favicon_upload": png("favicon.png", (32, 32)), "og_image_upload": png("share.png", (1200, 630))})
    assert response.status_code == 302, response.content.decode()[:2000]
    profile.refresh_from_db()
    html = client.get(url).content.decode()
    for field, name in (("logo", "logo.svg"), ("favicon", "favicon.png"), ("og_image", "share.png")):
        path = getattr(profile, field)
        assert f'data-current-image="{field}"' in html and default_storage.url(path) in html, field
        assert f"data-current-image-name>{name}<" in html
    assert html.count("Open image") == 3 and "New logo image" in html
    # No new file: the same images stay and are shown again.
    paths = (profile.logo, profile.favicon, profile.og_image)
    response = client.post(url, profile_data(profile, logo_mode="custom", favicon_mode="custom", og_image_mode="custom"))
    assert response.status_code == 302
    profile.refresh_from_db()
    assert (profile.logo, profile.favicon, profile.og_image) == paths
    # Remove the logo: the component shows the empty state.
    client.post(url, profile_data(profile, logo_mode="none", favicon_mode="custom", og_image_mode="custom"))
    html = client.get(url).content.decode()
    assert '<span data-current-image="logo">No logo (site title as text)</span>' in html


# Blocks: filters and search

def two_sites():
    a = WebPage.objects.create(title="Cortex Suite", slug="cortex")
    a_child = WebPage.objects.create(title="Capabilities", slug="capabilities", parent=a)
    a_grandchild = WebPage.objects.create(title="Deep", slug="deep", parent=a_child)
    b = WebPage.objects.create(title="Operanda", slug="operanda")
    b_child = WebPage.objects.create(title="Pricing", slug="pricing", parent=b)
    make_profile("x", root=a, site_name="Cortex Suite")
    blocks = {
        "hero": PageBlock.objects.create(page=a, template="hero.html", title="AI Worker Platform"),
        "why": PageBlock.objects.create(page=a, template="image.html", title="Why now", subtitle="Momentum"),
        "cards": PageBlock.objects.create(page=a_child, template="cards.html", title="Capabilities", text="Unique needle"),
        "deep": PageBlock.objects.create(page=a_grandchild, template="text_cards.html", title="Deep block"),
        "price": PageBlock.objects.create(page=b_child, template="cards.html", title="Plans"),
        "b_hero": PageBlock.objects.create(page=b, template="hero.html", title="Operanda hero"),
    }
    return (a, a_child, b, b_child), blocks


def listed(client, query):
    response = client.get(f"/admin/cms/pageblock/?{query}")
    assert response.status_code == 200, response.status_code
    return {block.title for block in response.context_data["cl"].result_list}


def test_blocks_filter_by_site_tree_and_page_on_the_server_with_search_and_sorting():
    (a, a_child, b, b_child), blocks = two_sites()
    client = superuser_client()
    assert listed(client, f"site={a.pk}") == {"AI Worker Platform", "Why now", "Capabilities", "Deep block"}
    assert listed(client, f"site={b.pk}") == {"Plans", "Operanda hero"}
    # Root pages are pages: only the blocks placed on the root itself.
    assert listed(client, f"site={a.pk}&page={a.pk}") == {"AI Worker Platform", "Why now"}
    assert listed(client, f"page={b_child.pk}") == {"Plans"}
    # A page of another site does not mix sites: the site choice wins.
    assert listed(client, f"site={a.pk}&page={b_child.pk}") == {"AI Worker Platform", "Why now", "Capabilities", "Deep block"}
    assert listed(client, "site=999999") == set() and listed(client, "page=x") == set()
    # Search: title, subtitle, text and template, within the selected site and page.
    assert listed(client, f"site={a.pk}&q=cards") == {"Capabilities", "Deep block"}
    assert listed(client, "q=cards") == {"Capabilities", "Deep block", "Plans"}
    assert listed(client, f"site={a.pk}&q=momentum") == {"Why now"}
    assert listed(client, f"site={a.pk}&page={a_child.pk}&q=needle") == {"Capabilities"}
    assert listed(client, f"site={b.pk}&q=needle") == set()
    designer = BlockTemplate.objects.create(name="Pricing table", html_source="<p>{{ title }}</p>")
    PageBlock.objects.filter(pk=blocks["price"].pk).update(template=f"user:{designer.pk}")
    assert listed(client, f"site={b.pk}&q=pricing table") == {"Plans"}
    # Sorting and pagination keep the filters.
    response = client.get(f"/admin/cms/pageblock/?site={a.pk}&o=1")
    assert [block.title for block in response.context_data["cl"].result_list] == ["AI Worker Platform", "Capabilities", "Deep block", "Why now"]
    assert f"site={a.pk}" in response.context_data["cl"].get_query_string({"p": 2})
    # Page choices follow the site, roots included.
    filters = {spec.parameter_name: spec for spec in response.context_data["cl"].filter_specs}
    assert [label for _, label in filters["page"].lookup_choices] == ["Cortex Suite", "— Capabilities", "— — Deep"]
    assert [label for _, label in filters["site"].lookup_choices] == ["Cortex Suite", "Operanda"]


def test_blocks_list_remembers_filters_for_the_return_from_a_block_editor():
    (a, a_child, b, b_child), blocks = two_sites()
    client = superuser_client()
    client.get(f"/admin/cms/pageblock/?site={a.pk}&page={a_child.pk}&q=cap&o=2&p=1")
    response = client.get("/admin/cms/pageblock/")
    assert response.status_code == 302 and response["Location"] == f"/admin/cms/pageblock/?site={a.pk}&page={a_child.pk}&q=cap&o=2"
    # Explicitly cleared values are a choice too: they are remembered as "everything".
    client.get("/admin/cms/pageblock/?site=&page=&q=")
    assert client.get("/admin/cms/pageblock/").status_code == 200
    # Saving a block returns to the list it was opened from (Django's preserved filters).
    html = client.get(f"/admin/cms/pageblock/?site={a.pk}").content.decode()
    assert f"_changelist_filters=site%3D{a.pk}" in html


@editor_only
def test_blocks_editor_list_has_filters_above_the_list_block_title_column_and_live_search():
    (a, a_child, b, b_child), blocks = two_sites()
    client = superuser_client()
    html = client.get(f"/admin/cms/pageblock/?site={a.pk}").content.decode()
    assert 'data-cms-block-filter="site"' in html and 'data-cms-block-filter="page"' in html
    assert html.index('data-cms-block-filter="site"') < html.index('id="result_list"')
    assert f'<option value="{a.pk}" selected>Cortex Suite</option>' in html
    assert "Block title" in html and "Page title" not in html and "Template Name" not in html
    assert "cms/editor/blocks.js" in html and 'id="cms-block-pagination"' in html
    assert 'id="changelist-filter"' not in html  # no second, vertical copy of the filters
