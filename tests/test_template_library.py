"""Permanent contracts of CMS 1.4.0 Templates (template library).

Guards what existing sites depend on: technical keys stay the identity of a template
(rename and archive never touch blocks, pages or the public HTML), archived templates keep
rendering, a host override of a CMS path is one template, catalogue rights do not grant
definition rights, the 1.1-1.3 JSON format and library URL keep working, and changing a
block's template never loses content silently.
"""
import json
import os

import pytest

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "tests.settings")
import django
django.setup()

from django.conf import settings
from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group, Permission
from django.core.cache import cache
from django.core.exceptions import ValidationError
from django.core.management import call_command
from django.db import connection
from django.test import Client, override_settings

from cms.forms import PageBlockForm, WebPageForm
from cms.models import BlockItem, BlockTemplate, PageBlock, TemplateCategory, TemplateMeta, WebPage
from cms.services import template_library as library
from cms.services.block_templates import DEFAULT_CSS, DEFAULT_HTML, DEFAULT_SAMPLE, export_definition, import_definition, save_definition, user_key
from cms.services.cache_builder import WebPageCacheBuilder

editor_only = pytest.mark.skipif(not getattr(settings, "CMS_EDITOR_ENABLED", False), reason="Optional editor host only")


@pytest.fixture(scope="module", autouse=True)
def database():
    connection.settings_dict.setdefault("TEST", {}).update(MIGRATE=True, NAME="test_cms_templates")
    name = connection.creation.create_test_db(verbosity=0, autoclobber=True, serialize=False)
    yield
    connection.creation.destroy_test_db(name, verbosity=0)


@pytest.fixture(autouse=True)
def clean(database):
    call_command("flush", verbosity=0, interactive=False)
    cache.clear()


def client_with(*codenames, superuser=False):
    model = get_user_model()
    if superuser:
        user = model.objects.create_superuser("owner", "owner@example.test", "fixture-only")
    else:
        user = model.objects.create_user("operator", is_staff=True)
        group = Group.objects.create(name="Template operators")
        group.permissions.set(Permission.objects.filter(content_type__app_label="cms", codename__in=codenames))
        user.groups.add(group)
    client = Client()
    client.force_login(user)
    return client


def custom(name="Business Capabilities", **fields):
    fields.setdefault("sample_data", dict(DEFAULT_SAMPLE))
    definition = BlockTemplate(name=name, html_source=DEFAULT_HTML, css_source=DEFAULT_CSS, **fields)
    return save_definition(definition, 0)


def page_with_block(template="hero.html", **block):
    page = WebPage.objects.create(title="Home", slug="home")
    return page, PageBlock.objects.create(page=page, template=template, title=block.pop("title", "Welcome"), **block)


def test_catalogue_keys_are_the_existing_identifiers_with_readable_names_and_sources():
    definition = custom()
    page, block = page_with_block("hero.html")
    PageBlock.objects.filter(pk=block.pk).update(template="gone.html")  # the file disappeared after an update
    rows = {row.key: row for row in library.entries(library.BLOCK)}
    assert rows["hero.html"].name == "Hero — Introduction" and rows["hero.html"].source == library.CMS
    assert rows[user_key(definition)].name == "Business Capabilities" and rows[user_key(definition)].source == library.CUSTOM
    # A key still referenced by content but without a file is shown, never silently replaced.
    assert rows["gone.html"].missing and rows["gone.html"].uses == 1 and not rows["gone.html"].selectable
    assert library.humanize("two_cols_inverce.html") == "Two cols inverce"
    layouts = {row.key: row for row in library.entries(library.LAYOUT)}
    assert layouts["public.html"].uses == 1 and layouts["maintenance.html"].system


def test_host_override_of_a_cms_path_is_the_same_template(tmp_path):
    blocks = tmp_path / "website" / "blocks"
    blocks.mkdir(parents=True)
    (blocks / "hero.html").write_text("<section>host hero</section>", encoding="utf8")
    (blocks / "host_only.html").write_text("<section>host</section>", encoding="utf8")
    templates = [{**settings.TEMPLATES[0], "DIRS": [str(tmp_path)]}]
    with override_settings(TEMPLATES=templates):
        rows = [row for row in library.entries(library.BLOCK) if row.key in {"hero.html", "host_only.html"}]
        assert sorted((row.key, row.source, row.overrides_cms) for row in rows) == [
            ("hero.html", library.HOST, True), ("host_only.html", library.HOST, False)]


def test_rename_and_archive_change_only_the_catalogue():
    page, block = page_with_block("hero.html", subtitle="Sub")
    definition = custom()
    used = PageBlock.objects.create(page=page, template=user_key(definition), title="Custom")
    before = WebPageCacheBuilder().build_page_html(page, "en")
    for key in ("hero.html", user_key(definition)):
        row = library.entry(library.BLOCK, key)
        meta = library.materialize(row)
        meta.display_name, meta.archived = "Renamed", True
        meta.save()
    BlockTemplate.objects.filter(pk=definition.pk).update(name="Renamed custom")
    assert WebPageCacheBuilder().build_page_html(page, "en") == before
    assert list(PageBlock.objects.order_by("pk").values_list("template", flat=True)) == ["hero.html", user_key(definition)]
    # Archived: not offered for new blocks, rejected as a new assignment, kept on existing blocks.
    offered = [key for _, options in library.choices(library.BLOCK) for key, _ in options]
    assert "hero.html" not in offered and user_key(definition) not in offered
    form = PageBlockForm(instance=block)
    assert "hero.html" in [key for _, options in form.fields["template"].choices[1:] for key, _ in options]
    data = {"page": page.pk, "template": "hero.html", "position": 0, "is_active": "on", "title": "Welcome", "data": "{}"}
    assert "template" not in PageBlockForm(data, instance=block).errors
    assert "template" in PageBlockForm({**data, "position": 2}).errors
    with pytest.raises(ValidationError):
        library.check_assignable(library.BLOCK, user_key(definition), "hero.html")
    assert used.template == PageBlock.objects.get(pk=used.pk).template


def test_page_layouts_are_chosen_by_name_without_system_layouts():
    page = WebPage.objects.create(title="Home", slug="home-layouts")
    form = WebPageForm(instance=page)
    offered = {key: label for _, options in form.fields["template"].choices for key, label in options}
    assert offered.get("public.html") == "Public Page" and "maintenance.html" not in offered
    with pytest.raises(ValidationError):
        library.check_assignable(library.LAYOUT, "maintenance.html", "public.html")


def test_json_export_stays_version_1_without_metadata_and_version_2_imports_metadata():
    definition = custom()
    exported = export_definition(definition)
    assert exported["format_version"] == 1 and "metadata" not in exported
    assert import_definition(json.loads(json.dumps(exported))).name == definition.name
    category = TemplateCategory.objects.create(slug="cards", name="Cards")
    TemplateMeta.objects.create(kind="block", key=user_key(definition), description="Capabilities", category=category)
    exported = export_definition(definition)
    assert exported["format_version"] == 2 and exported["metadata"] == {"description": "Capabilities", "category": "cards"}
    imported = import_definition(exported)
    assert imported.imported_metadata == {"description": "Capabilities", "category": "cards"}
    for payload in ({**exported, "format_version": 1}, {**exported, "metadata": {"owner": "x"}}):
        with pytest.raises(ValidationError):
            import_definition(payload)


@editor_only
def test_replace_from_json_v2_keeps_and_applies_catalogue_details():
    from django.core.files.uploadedfile import SimpleUploadedFile
    client = client_with(superuser=True)
    cards = TemplateCategory.objects.create(slug="cards", name="Cards")
    data = TemplateCategory.objects.create(slug="data", name="Data")
    source, target = custom("Source"), custom("Target")
    TemplateMeta.objects.create(kind="block", key=user_key(source), description="From the file", category=data)
    TemplateMeta.objects.create(kind="block", key=user_key(target), description="Local", category=cards, archived=True)

    def replace(payload):
        upload = SimpleUploadedFile("t.json", json.dumps(payload).encode(), content_type="application/json")
        target.refresh_from_db()
        response = client.post(f"/admin/block-designer/{target.pk}/", {
            "action": "replace", "revision_guard": target.revision, "template_file": upload})
        assert response.status_code == 302, response.content[:500]
        return TemplateMeta.objects.get(kind="block", key=user_key(target))

    exported = export_definition(source)
    assert exported["format_version"] == 2
    meta = replace(exported)
    assert (meta.description, meta.category, meta.archived) == ("From the file", data, True)
    meta = replace({key: value for key, value in exported.items() if key != "metadata"} | {"format_version": 1})
    assert (meta.description, meta.category) == ("From the file", data)
    meta = replace({**exported, "metadata": {"description": "", "category": "unknown"}})
    assert (meta.description, meta.category) == ("From the file", data)
    assert "Template Designer · " in client.get(f"/admin/block-designer/{target.pk}/").content.decode()


@editor_only
def test_templates_replace_block_designer_and_old_urls_keep_working():
    client = client_with(superuser=True)
    html = client.get("/admin/").content.decode()
    assert 'href="/admin/templates/"' in html and "Block Designer" not in html
    response = client.get("/admin/block-designer/?q=hero&kind=user")
    assert response.status_code == 302 and response["Location"] == "/admin/templates/?tab=blocks&q=hero&source=custom"
    html = client.get("/admin/templates/?tab=blocks&q=hero").content.decode()
    assert "Hero — Introduction" in html and "hero.html" in html and "Feature Cards" not in html
    definition = custom()
    assert client.get(f"/admin/block-designer/{definition.pk}/").status_code == 200


@editor_only
def test_catalogue_rights_do_not_grant_definition_rights():
    definition = custom()
    client = client_with("view_templatemeta", "change_templatemeta")
    url = "/admin/templates/entry/?kind=block&key=" + user_key(definition)
    response = client.post(url, {"action": "save", "display_name": "Capabilities", "description": "For products", "category": "", "thumbnail": ""})
    assert response.status_code == 302
    definition.refresh_from_db()
    assert definition.name == "Capabilities" and definition.html_source == DEFAULT_HTML
    payload = {**export_definition(definition), "field_schema": "[]", "sample_data": json.dumps(DEFAULT_SAMPLE), "revision_guard": definition.revision, "action": "save"}
    assert client.post(f"/admin/block-designer/{definition.pk}/", payload).status_code == 403
    reader = Client()
    reader.force_login(get_user_model().objects.create_user("reader", is_staff=True))
    reader_user = get_user_model().objects.get(username="reader")
    reader_user.user_permissions.add(Permission.objects.get(codename="view_blocktemplate"))
    assert reader.get(url).status_code == 200
    assert reader.post(url, {"action": "archive"}).status_code == 403
    assert not TemplateMeta.objects.filter(archived=True).exists()


@editor_only
def test_changing_a_block_template_keeps_content_and_shows_incompatibilities():
    page, block = page_with_block("hero.html", subtitle="Kept subtitle", data={"badge_text": "Badge"})
    BlockItem.objects.create(block=block, title="Item kept", text="Text kept")
    other = PageBlock.objects.create(page=page, template="hero.html", title="Second")
    strict = custom("Strict", field_schema=[{"path": "data.plan_type", "label": "Plan", "type": "text", "required": True}],
                    sample_data={**DEFAULT_SAMPLE, "data": {"plan_type": "Pro"}})
    client = client_with(superuser=True)
    picker = f"/admin/templates/pick/?block={block.pk}"
    import re
    snapshot = re.search(r'name="content_snapshot" value="([^"]+)"', client.get(picker).content.decode())[1]
    response = client.post(picker, {"block": block.pk, "template": user_key(strict), "content_snapshot": snapshot})
    assert response.status_code == 200 and "Plan is required" in response.content.decode()
    assert PageBlock.objects.get(pk=block.pk).template == "hero.html"
    response = client.post(picker, {"block": block.pk, "template": "doc.html", "content_snapshot": snapshot})
    assert response.status_code == 200 and "data.badge_text" in response.content.decode()
    response = client.post(picker, {"block": block.pk, "template": "doc.html", "content_snapshot": snapshot, "confirm_hidden": "yes"})
    assert response.status_code == 302
    changed = PageBlock.objects.get(pk=block.pk)
    assert (changed.template, changed.subtitle, changed.data, changed.position) == ("doc.html", "Kept subtitle", {"badge_text": "Badge"}, 0)
    assert list(changed.items.values_list("title", flat=True)) == ["Item kept"]
    assert PageBlock.objects.get(pk=other.pk).position == 1
