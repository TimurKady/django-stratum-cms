"""Permanent security/data contracts for editable templates and media deletion."""
import os
from copy import deepcopy
from io import BytesIO
import json
import re

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "tests.settings")
import django
django.setup()
import pytest
from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.core.files.uploadedfile import SimpleUploadedFile
from django.core.files.base import ContentFile
from django.test import Client, override_settings
from django.db import connection
from PIL import Image

from cms.models import BlockItem, BlockTemplate, MediaFile, PageBlock, PageBlockI18n, WebPage, MaterializationJob
from cms.services.block_templates import BUILTIN_SAMPLE, DEFAULT_CSS, DEFAULT_HTML, DEFAULT_SAMPLE, builtin_source, catalogue, convert_builtin, export_definition, import_definition, sample_values, save_definition, user_key, validate_definition
from cms.services.cache_builder import WebPageCacheBuilder
from cms.services.media_library import adopt_earlier_uploads, delete_unused, file_usages, upload_file
from cms.services.user_block_renderer import project, render_user
from tests.test_editor_security import editor_database, editor_site, staff  # noqa: F401


@pytest.fixture(scope="module", autouse=True)
def close_designer_database_connection(editor_database):
    yield
    # SQLite keeps in-memory connections open on close(); the next module uses
    # a named test DB. Do not leave this module's physical connection attached.
    if connection.vendor == "sqlite" and connection.connection is not None:
        connection.connection.close()
        connection.connection = None


def definition(**fields):
    return BlockTemplate(name="Fixture block", html_source=DEFAULT_HTML, css_source=DEFAULT_CSS, sample_data=deepcopy(DEFAULT_SAMPLE), **fields)


@pytest.mark.parametrize("source", [
    "{{ request }}", "{{ settings.SECRET_KEY }}", "{{ block.page }}", "{{ block.items.all }}", "{{ block.title.__class__ }}",
    '{% load i18n %}', '{% include "admin/base.html" %}', '{% extends "website/base.html" %}', '{% debug %}',
    '{% autoescape off %}x{% endautoescape %}', '{% load website_extras %}', '{{ data.items }}', '{{ block.data.keys }}',
    '{{ data.__class__ }}', '{% with x=request %}{{ x }}{% endwith %}', '{% for x in data %}{{ x }}{% endfor %}',
    '{{ items }}', '{{ items|first }}', '{% with block=items|first %}{{ block.title }}{% endwith %}',
    '{% for x in block.title %}{{ x }}{% endfor %}',
    '{% for x in items %}{% for y in items %}x{% endfor %}{% endfor %}',
])
def test_user_engine_denies_host_context_tags_methods_and_unsafe_filters(source):
    obj = definition()
    obj.html_source = source
    with override_settings(SECRET_KEY="SENTINEL-DESIGNER-SECRET"), pytest.raises(ValidationError) as error:
        validate_definition(obj)
    assert "SENTINEL-DESIGNER-SECRET" not in str(error.value)


@pytest.mark.parametrize("source", [
    '<script>alert(1)</script>', '<img src="/x.png" onerror="alert(1)">', '<iframe src="/admin/"></iframe>',
    '<svg></svg>', '<a href="java&#x73;cript:alert(1)">x</a>', '</div><p>x</p>', '<form></form>',
])
def test_unsafe_html_is_rejected_instead_of_silently_removed(source):
    obj = definition()
    obj.html_source = source
    with pytest.raises(ValidationError):
        validate_definition(obj)


@pytest.mark.parametrize("css", [
    'body { color:red; }', '.x,html { color:red; }', ':root { color:red; }', '@import "https://x";',
    '@font-face { font-family:x; }', '@keyframes x { to { opacity:0; } }', '.x { position:fixed; }',
    '.x { background-color:url(https://x); }', '.x { color:expression(alert(1)); }', '.x { color:red !important; }',
    '.x { width:999999px; }', '@media screen { body { color:red; } }', '.x..bad { color:red; }',
])
def test_css_is_parsed_scoped_and_constrained(css):
    obj = definition()
    obj.css_source = css
    with pytest.raises(ValidationError):
        validate_definition(obj)


def test_profile_safe_renders_formatted_html_only_after_sanitizing_it():
    obj = definition()
    obj.html_source = '<div class="x">{{ block.text|safe }}</div><p>{{ block.text }}</p>'
    obj.sample_data["block"]["text"] = '<p class="lead">Rich <strong>text</strong></p><script>alert(1)</script><img src="/x.png" onerror="alert(1)"><a href="javascript:alert(1)">x</a><div style="position:fixed">y</div>'
    html = validate_definition(obj, existing=False)
    rendered = html.split('class="x">', 1)[1].split("</div><p>", 1)[0]
    assert '<p class="lead">Rich <strong>text</strong></p>' in rendered and '<img src="/x.png">' in rendered
    assert "<script" not in rendered and "onerror" not in rendered and "javascript:" not in rendered and "position:fixed" not in rendered
    assert "<script" not in html and "&lt;script&gt;" in html  # without |safe the same value stays escaped text


def test_sample_and_real_content_share_one_value_contract():
    page = WebPage.objects.create(title="Contract", slug="contract", published=False)
    block = PageBlock.objects.create(page=page, template="hero.html", title="T", subtitle="S", text="<p>x</p>",
                                     data={"section_style": "bg-light", "custom_key": "v", "nested": {"no": 1}, "items": "shadow"})
    BlockItem.objects.create(block=block, title="Card", text="**bold**", icon="bi bi-star", link="/en/x/")
    sample = {"block": {"title": "T", "subtitle": "S", "text": "<p>x</p>"}, "data": {"section_style": "bg-light", "custom_key": "v"},
              "items": [{"title": "Card", "text": "**bold**", "icon": "bi bi-star", "link": "/en/x/"}],
              "page": {"title": "Contract", "url": page.get_absolute_url()}, "lang": "en"}
    real, test = project(PageBlock.objects.get(pk=block.pk), page, "en"), sample_values(sample)
    assert real["block"].pop("pk") == real["block"].pop("id") == block.pk and test["block"].pop("pk") == test["block"].pop("id") == 0
    assert real == test
    assert real["items"][0]["text_html"].startswith("<p><strong>bold</strong>") and real["MEDIA_URL"] == settings.MEDIA_URL
    assert "nested" not in real["data"] and "items" not in real["data"] and real["data"]["custom_key"] == "v"


def test_builtin_templates_clone_into_working_user_templates():
    html, css = convert_builtin(builtin_source("text_cards.html"))
    assert "<style" not in html and "block.items|slice" in html and "block.items.all" not in html
    assert ".pb-text-cards-grid" in css and "grid-auto-rows" in css
    host_only = {"cases.html": "item.button_text", "footer.html": "Loops run over items", "gallery.html": "request.user"}
    for key in (row["key"] for row in catalogue() if row["builtin"]):
        html, css = convert_builtin(builtin_source(key))
        obj = BlockTemplate(name=key, html_source=html, css_source=css, sample_data=deepcopy(BUILTIN_SAMPLE))
        if key in host_only:
            with pytest.raises(ValidationError, match=re.escape(host_only[key])):
                validate_definition(obj, existing=False)
        else:
            assert f'id="cms-block-sample-' in validate_definition(obj, existing=False), key
    obj = BlockTemplate(name="cards", html_source=convert_builtin(builtin_source("text_cards.html"))[0], css_source="", sample_data=deepcopy(BUILTIN_SAMPLE))
    html = validate_definition(obj, existing=False)
    assert html.count('class="card border rounded-1"') == 4 and "bi bi-shield-check" in html and 'id="pb-0"' in html


@pytest.mark.parametrize("css", [
    ".g { display:grid; grid-template-columns:repeat(2, minmax(0, 1fr)); grid-auto-rows:1fr; grid-auto-flow:row dense; gap:calc(1rem + 4px); }",
    ".g { width:clamp(10rem, 50%, 40rem); min-height:min(20vh, 200px); max-width:max(50%, 300px); grid-auto-columns:minmax(10rem, 1fr); }",
    "@media (min-width: 576px) { .g > .card:nth-child(2n+1):hover { align-self:stretch; justify-self:center; place-items:center; order:2; } }",
    "#pb-1 [aria-expanded=\"true\"], .x:not(.y), li:first-child { position:relative; inset:0; z-index:2; transition:opacity 300ms; }",
])
def test_css_supports_grid_flex_functions_queries_and_safe_selectors(css):
    obj = definition()
    obj.css_source = css
    assert "#cms-block-sample-" in validate_definition(obj, existing=False)


@pytest.mark.parametrize("css", [
    ".x::before { color:red; }", ".x:visited { color:red; }", "[onclick] { color:red; }", ".x { grid-template-columns:repeat(2, url(x)); }",
    ".x { width:var(--x); }", ".x { position: fixed; }", ".x:has(.y) { color:red; }",
])
def test_css_extensions_stay_closed(css):
    obj = definition()
    obj.css_source = css
    with pytest.raises(ValidationError):
        validate_definition(obj, existing=False)


@pytest.mark.parametrize("source", [
    '<section id="pb-{{ block.pk }}" aria-label="{{ block.title|default:\'x\'|striptags }}" role="region" style="width:44px;height:44px"></section>',
    '<button type="button" data-bs-toggle="collapse" data-bs-target="#more" aria-expanded="false">x</button><div id="more" class="collapse"></div>',
    '{% for item in block.items|slice:":4" %}{{ forloop.revcounter }}{{ item.text_html|safe }}{% endfor %}{% with first=items|first %}{{ first.title }}{% endwith %}',
    '{% comment %}note{% endcomment %}{% with some=items|slice:"0:2" %}{% for item in some %}{{ item.href }}{% endfor %}{% endwith %}{{ items|length }}',
])
def test_profile_accepts_markup_used_by_builtin_templates(source):
    obj = definition()
    obj.html_source = source
    validate_definition(obj, existing=False)


@pytest.mark.parametrize("source", [
    '<div style="position:fixed">x</div>', '<div style="background:url(x)">x</div>', '<button type="submit">x</button>',
    '<div data-x="1">x</div>', '<div data-bs-target="body">x</div>', '<div id="1x">x</div>', '<div onclick="x">x</div>',
])
def test_profile_attributes_stay_constrained(source):
    obj = definition()
    obj.html_source = source
    with pytest.raises(ValidationError):
        validate_definition(obj, existing=False)


def test_dynamic_html_primitive_projection_and_resource_limits():
    obj = definition()
    obj.html_source = '<a href="{{ block.title }}">Test</a>'
    obj.sample_data["block"]["title"] = "javascript:alert(1)"
    with pytest.raises(ValidationError):
        validate_definition(obj)
    obj = definition()
    with pytest.raises(ValidationError):
        render_user(obj, {"block": get_user_model()()}, "cms-test")
    obj.sample_data["items"] *= 101
    with pytest.raises(ValidationError):
        validate_definition(obj)
    obj = definition()
    obj.sample_data["block"]["text"] = "x" * 8001
    with pytest.raises(ValidationError):
        validate_definition(obj)
    obj = definition()
    obj.html_source = ('<p>{{ block.text }}</p>' * 100)
    obj.sample_data["block"]["text"] = "x" * 8000
    with pytest.raises(ValidationError, match="budget"):
        validate_definition(obj)


def test_same_renderer_localized_content_scopes_revision_and_import_contract():
    obj = definition(field_schema=[{"path": "block.title", "type": "choice", "choices": ["Your block", "Source"]}])
    save_definition(obj, 0)
    pages = [WebPage.objects.create(title=f"Page {i}", slug=f"page-{i}", published=False) for i in range(2)]
    blocks = [PageBlock.objects.create(page=page, template=user_key(obj), title="Source", text="Original") for page in pages]
    PageBlockI18n.objects.update_or_create(block=blocks[0], lang="fr", defaults={"title": "Titre traduit", "text": "Texte traduit", "data_json": {}})
    html = WebPageCacheBuilder().build_page_html(pages[0], "fr")
    assert "Titre traduit" in html and f'#{"cms-block-" + str(blocks[0].pk)} .feature' in html
    revisions = [WebPage.objects.get(pk=page.pk).render_rev for page in pages]
    job_count = MaterializationJob.objects.count()
    obj.html_source = '<section class="feature"><h2>{{ block.title }}</h2><p>New layout</p></section>'
    save_definition(obj, 1)
    assert all(WebPage.objects.get(pk=page.pk).render_rev > before for page, before in zip(pages, revisions))
    assert MaterializationJob.objects.count() == job_count
    assert "New layout" in WebPageCacheBuilder().build_page_html(pages[0], "fr")
    assert "Titre traduit" in WebPageCacheBuilder().build_page_html(pages[0], "fr")
    with pytest.raises(ValidationError, match="another window"):
        save_definition(obj, 1)
    clone = import_definition(json.loads(json.dumps(export_definition(obj))))
    assert clone.pk != obj.pk and export_definition(clone) == export_definition(obj)
    save_definition(clone, 0)
    assert render_user(clone, sample_values(clone.sample_data), "cms-block-one") != render_user(clone, sample_values(clone.sample_data), "cms-block-two")
    payload = export_definition(obj)
    payload["format_version"] = 999
    with pytest.raises(ValidationError):
        import_definition(payload)


def test_schema_cannot_expand_content_contract_or_invalidate_existing_uses():
    obj = definition()
    for schema in ([{"path": "data.new_key"}], [{"path": ["bad"]}], [{"path": "block.title", "type": {"bad": 1}}]):
        obj.field_schema = schema
        with pytest.raises(ValidationError):
            validate_definition(obj)
    obj.field_schema = []
    save_definition(obj, 0)
    page = WebPage.objects.create(title="Existing", slug="existing", published=False)
    PageBlock.objects.create(page=page, template=user_key(obj), title="Existing")
    obj.field_schema = [{"path": "data.badge_text", "type": "text", "required": True}]
    obj.sample_data["data"] = {"badge_text": "Example"}
    with pytest.raises(ValidationError, match="incompatible"):
        save_definition(obj, 1)
    assert BlockTemplate.objects.get(pk=obj.pk).revision == 1
    from cms.forms import PageBlockForm
    block = PageBlock.objects.get(page=page)
    obj = BlockTemplate.objects.get(pk=obj.pk)
    obj.field_schema = [{"path": "data.badge_text", "type": "text"}]
    save_definition(obj, 1)
    form = PageBlockForm({"page": page.pk, "template": user_key(obj), "position": 0, "title": "Existing", "data": "[]"}, instance=block)
    assert not form.is_valid() and "data" in form.errors
    assert "JSON object" in str(form["data"])


def test_rapid_content_edits_materialize_latest_values_for_custom_templates():
    obj = definition(); save_definition(obj, 0)
    page = WebPage.objects.create(title="Rapid edits", slug="rapid", published=False)
    block = PageBlock.objects.create(page=page, template=user_key(obj), title="First edit")
    block.title = "Latest edit"
    block.save()
    assert PageBlockI18n.objects.get(block=block, lang="en").title == "Latest edit"
    block.title = "First edit"
    block.save()
    assert PageBlockI18n.objects.get(block=block, lang="en").title == "First edit"


def png_upload(name="unused-image.png"):
    output = BytesIO()
    Image.new("RGB", (800, 400), "steelblue").save(output, "PNG")
    return SimpleUploadedFile(name, output.getvalue(), content_type="image/png")


def test_library_keeps_unused_uploads_and_protects_source_translation_and_template_references(tmp_path):
    with override_settings(MEDIA_ROOT=str(tmp_path)):
        media = upload_file(png_upload())
        assert media.width == 800 and media.height == 400 and media.size > 0
        assert media.file.storage.exists(media.file.name) and media.thumbnail.storage.exists(media.thumbnail.name)
        assert not file_usages(media)
        page = WebPage.objects.create(title="Media use", slug="media-use", published=False)
        block = PageBlock.objects.create(page=page, template="hero.html", title="Image", data={"image": media.file.name})
        with pytest.raises(ValidationError):
            delete_unused(media.pk)
        PageBlock.objects.filter(pk=block.pk).update(data={})
        PageBlockI18n.objects.update_or_create(block=block, lang="fr", defaults={"data_json": {"image": media.file.name}})
        with pytest.raises(ValidationError):
            delete_unused(media.pk)
        PageBlockI18n.objects.filter(block=block).delete()
        obj = definition()
        obj.sample_data["data"]["image"] = media.file.name
        obj.save()
        with pytest.raises(ValidationError):
            delete_unused(media.pk)
        obj.delete()
        path, thumb = media.file.name, media.thumbnail.name
        delete_unused(media.pk)
        assert not MediaFile.objects.filter(pk=media.pk).exists()
        assert not media.file.storage.exists(path) and not media.file.storage.exists(thumb)
        with pytest.raises(ValidationError):
            upload_file(SimpleUploadedFile("attack.svg", b'<svg onload="alert(1)"/>'))


def test_adopt_registers_only_public_cms_images_without_changing_paths_and_is_idempotent(tmp_path):
    output = BytesIO()
    Image.new("RGB", (24, 12), "steelblue").save(output, "PNG")
    payload = output.getvalue()
    with override_settings(MEDIA_ROOT=str(tmp_path)):
        storage = MediaFile._meta.get_field("file").storage
        storage.save("cms/content/legacy.png", ContentFile(payload))
        storage.save("cms/media/legacy/portrait.png", ContentFile(payload))
        storage.save("cms/media/legacy/thumbnail.webp", ContentFile(payload))
        storage.save("support-private/secret.png", ContentFile(payload))

        assert adopt_earlier_uploads() == 2
        rows = {item.file.name: item for item in MediaFile.objects.filter(file__startswith="cms/")}
        assert set(rows) == {"cms/content/legacy.png", "cms/media/legacy/portrait.png"}
        assert all((item.width, item.height, item.size) == (24, 12, len(payload)) for item in rows.values())
        urls = {path: item.file.url for path, item in rows.items()}
        assert adopt_earlier_uploads() == 0
        assert {path: item.file.url for path, item in rows.items()} == urls
        assert storage.exists("support-private/secret.png")


def test_adopt_honours_explicit_public_prefixes_and_skips_everything_else(tmp_path):
    output = BytesIO()
    Image.new("RGB", (30, 20), "olive").save(output, "PNG")
    payload = output.getvalue()
    with override_settings(MEDIA_ROOT=str(tmp_path), CMS_MEDIA_ADOPT_PREFIXES=("cms/media/", "/home/")):
        storage = MediaFile._meta.get_field("file").storage
        for path in ("home/case 1.png", "home/deep/hero.png", "home/notes.pdf", "admin-interface/logo.png", "private/doc.png"):
            storage.save(path, ContentFile(payload))
        page = WebPage.objects.create(title="Adopt", slug="adopt-prefixes", og_image="private/doc.png")
        try:
            assert adopt_earlier_uploads() == 2
            assert set(MediaFile.objects.filter(file__startswith="home/").values_list("file", flat=True)) == {"home/case 1.png", "home/deep/hero.png"}
            assert not MediaFile.objects.filter(file__in=["private/doc.png", "admin-interface/logo.png", "home/notes.pdf"]).exists()
            assert MediaFile.objects.get(file="home/case 1.png").file.url == "/media/home/case%201.png"
            assert adopt_earlier_uploads() == 0
        finally:
            page.delete()
    for unsafe in (("../etc/",), ("/",), ("a\\b/",), ("home/./x/",)):
        with override_settings(CMS_MEDIA_ADOPT_PREFIXES=unsafe), pytest.raises(ValueError):
            adopt_earlier_uploads()


@pytest.mark.skipif(not getattr(settings, "CMS_EDITOR_ENABLED", False), reason="Optional editor host")
def test_designer_and_library_direct_endpoints_enforce_django_permissions():
    client = staff()
    for path in ("/admin/media/", "/admin/block-designer/", "/admin/block-designer/new/"):
        assert client.get(path).status_code == 403
        assert client.post(path, {"action": "preview"}).status_code == 403
    user = get_user_model().objects.get(username="operator")
    from django.contrib.auth.models import Permission
    user.user_permissions.add(Permission.objects.get(codename="view_mediafile"))
    assert client.get("/admin/media/").status_code == 200
    assert client.post("/admin/media/", {"action": "upload"}).status_code == 403


@pytest.mark.skipif(not getattr(settings, "CMS_EDITOR_ENABLED", False), reason="Optional editor host")
def test_library_explains_blocked_deletes_and_deletes_files_once_unused(tmp_path):
    get_user_model().objects.create_superuser("librarian", "librarian@example.test", "ephemeral-only")
    client = Client()
    client.force_login(get_user_model().objects.get(username="librarian"))
    with override_settings(MEDIA_ROOT=str(tmp_path)):
        used, spare = upload_file(png_upload()), upload_file(png_upload())
        page = WebPage.objects.create(title="Library", slug="library-delete", published=False)
        block = PageBlock.objects.create(page=page, template="hero.html", title="Text", text=f'<img src="{used.file.url}">')
        html = client.get("/admin/media/").content.decode()
        used_card = html.split(f'id="media-{used.pk}"')[1].split("</article>")[0]
        spare_card = html.split(f'id="media-{spare.pk}"')[1].split("</article>")[0]
        assert "Cannot be deleted: used in" in used_card and "data-confirm-delete" not in used_card
        assert f'#media-{spare.pk}"' in spare_card and "data-confirm-delete" in spare_card
        # The no-JS confirmation renders inside the file's own card, not out of view.
        html = client.post("/admin/media/", {"action": "delete", "file_id": str(spare.pk)}).content.decode()
        assert "Confirm deletion" in html.split(f'id="media-{spare.pk}"')[1].split("</article>")[0]
        paths = [used.file.name, used.thumbnail.name, spare.file.name, spare.thumbnail.name]
        assert client.post("/admin/media/", {"action": "confirm_delete", "file_id": str(spare.pk)}).status_code == 302
        assert client.post("/admin/media/", {"action": "confirm_delete", "file_id": str(used.pk)}).status_code == 200
        assert MediaFile.objects.filter(pk=used.pk).exists()
        block.text = ""
        block.save()  # as the editor does: the source-language translation follows
        assert client.post("/admin/media/", {"action": "confirm_delete", "file_id": str(used.pk)}).status_code == 302
        assert not MediaFile.objects.filter(pk__in=[used.pk, spare.pk]).exists()
        assert not any(used.file.storage.exists(path) for path in paths)


@pytest.mark.skipif(not getattr(settings, "CMS_EDITOR_ENABLED", False), reason="Optional editor host")
def test_designer_preview_is_no_store_sandboxed_and_used_template_delete_is_rejected():
    user = get_user_model().objects.create_superuser("owner", "owner@example.test", "ephemeral-only")
    client = Client(); client.force_login(user)
    obj = definition(); save_definition(obj, 0)
    page = WebPage.objects.create(title="Owner page", slug="owner", published=False)
    PageBlock.objects.create(page=page, template=user_key(obj), title="Used")
    url = f"/admin/block-designer/{obj.pk}/"
    payload = {**export_definition(obj), "field_schema": "[]", "sample_data": json.dumps(obj.sample_data), "revision_guard": 1, "action": "preview"}
    response = client.post(url, payload)
    assert response.status_code == 200 and b"Your block" in response.content
    assert b'<base href="/' in response.content
    assert b'<base href="http' not in response.content
    assert "no-store" in response["Cache-Control"] and "sandbox allow-scripts" in response["Content-Security-Policy"]
    response = client.post(url, {"action": "delete", "revision_guard": "1", "confirm_delete": "yes"})
    assert response.status_code == 200 and b"Template is in use" in response.content
    assert BlockTemplate.objects.filter(pk=obj.pk).exists()
