"""Permanent security/data contracts for editable templates and media deletion."""
import os
from copy import deepcopy
from io import BytesIO
import json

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

from cms.models import BlockTemplate, MediaFile, PageBlock, PageBlockI18n, WebPage, MaterializationJob
from cms.services.block_templates import DEFAULT_CSS, DEFAULT_HTML, DEFAULT_SAMPLE, export_definition, import_definition, sample_values, save_definition, user_key, validate_definition
from cms.services.cache_builder import WebPageCacheBuilder
from cms.services.media_library import adopt_earlier_uploads, delete_unused, file_usages, upload_file
from cms.services.user_block_renderer import render_user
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
    '{% autoescape off %}x{% endautoescape %}', '{{ block.title|safe }}',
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
        # 1.3.1: SVG is accepted only after cleaning; HTML stays refused.
        cleaned = upload_file(SimpleUploadedFile("attack.svg", b'<svg onload="alert(1)"/>'))
        with cleaned.file.open("rb") as stored:
            assert b"onload" not in stored.read() and cleaned.removed_parts == 1
        with pytest.raises(ValidationError):
            upload_file(SimpleUploadedFile("attack.html", b"<script>alert(1)</script>"))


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
