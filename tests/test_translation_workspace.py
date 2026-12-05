"""Translation freshness and administrative authorization contracts."""
import os
os.environ.setdefault("DJANGO_SETTINGS_MODULE", "tests.settings")
import django
django.setup()
import pytest
from django.conf import settings
from django.db import connection
from django.test import Client
from django.contrib.auth import get_user_model
from cms.models import PageBlock, PageBlockI18n, SiteConfiguration, WebPage
from cms.services.translation_freshness import fingerprint, mark_complete, nodes_for
from tests.test_editor_security import editor_database, editor_site, staff  # noqa: F401

pytestmark = pytest.mark.skipif(not getattr(settings, "CMS_EDITOR_ENABLED", False), reason="Optional editor host only")


@pytest.fixture(scope="module", autouse=True)
def close_database(editor_database):
    yield
    if hasattr(WebPage, "_task_queue"):
        WebPage._task_queue.run()
    if connection.vendor == "sqlite" and connection.connection is not None:
        connection.connection.close()
        connection.connection = None


def test_freshness_requires_verified_content_and_is_invalidated_by_manual_edit():
    page = WebPage.objects.create(title="Example", slug="example", published=False)
    block = PageBlock.objects.create(page=page, template="hero.html", title="Hello")
    row = PageBlockI18n.objects.get(block=block, lang="en")
    mark_complete(block, "en")
    row.refresh_from_db()
    assert row.source_fingerprint == fingerprint(nodes_for(block, "en"))
    PageBlock.objects.filter(pk=block.pk).update(title="Out of date")
    block.refresh_from_db()
    assert row.source_fingerprint != fingerprint(nodes_for(block, "en"))
    block.title = "Changed"
    block.save()
    row.refresh_from_db()
    assert row.title == "Changed"
    assert row.source_fingerprint == fingerprint(nodes_for(block, "en"))
    row.title = "Manual override"
    row.save()
    row.refresh_from_db()
    assert row.source_fingerprint is None
    mark_complete(block, "en")
    row.refresh_from_db()
    assert row.source_fingerprint is None


def test_source_fallback_is_not_marked_current():
    from cms.translator.services import store_generated_translation
    page = WebPage.objects.create(title="Example", slug="example", published=False)
    block = PageBlock.objects.create(page=page, template="hero.html", title="Hello")
    row = PageBlockI18n.objects.create(block=block, lang="ru", title="Hello")
    mark_complete(block, "ru")
    row.refresh_from_db()
    assert row.source_fingerprint is None
    store_generated_translation(text="Hello", lang="ru", translated="Hello", model="mock")
    mark_complete(block, "ru")
    row.refresh_from_db()
    assert row.source_fingerprint is None


def test_translation_workspace_rejects_unprivileged_users():
    assert Client().get("/admin/translations/").status_code == 302
    client = staff("view_webpage")
    assert client.get("/admin/translations/").status_code == 403
    assert client.post("/admin/translations/", {"page": "1", "language": "en"}).status_code == 403
    assert client.get("/admin/translations/correct/").status_code == 403


def test_advanced_json_rejects_invalid_input_without_losing_nested_values():
    user = get_user_model().objects.create_superuser("admin", "admin@example.test", "test-password")
    client = Client(); client.force_login(user)
    config = SiteConfiguration.objects.get(pk=1)
    old = config.metadata
    data = {"site_name": config.site_name, "languages": config.languages,
            "light_theme": "", "dark_theme": "", "metadata": '{"host":'}
    response = client.post("/admin/cms/siteconfiguration/1/change/", data)
    assert response.status_code == 200
    config.refresh_from_db()
    assert config.metadata == old


def test_reviewed_correction_is_global_guarded_and_approved():
    from cms.translator.models import TranslationEntry
    config = SiteConfiguration.objects.get(pk=1)
    config.languages = "en,ru"
    config.save()
    page = WebPage.objects.create(title="Example", slug="example", published=False)
    block = PageBlock.objects.create(page=page, template="hero.html", title="Hello")
    row, _ = PageBlockI18n.objects.update_or_create(block=block, lang="ru", defaults={"title": "Old"})
    user = get_user_model().objects.create_superuser("admin", "admin@example.test", "test-password")
    client = Client(); client.force_login(user)
    data = {"source": "Hello", "lang": "ru", "translated": "Привет"}
    before = list(TranslationEntry.objects.filter(source_text="Hello", lang="ru").values("pk", "translated", "model"))
    review = client.post("/admin/translations/correct/", {**data, "action": "review"})
    assert review.status_code == 200 and review.context_data["token"]
    row.title = "Changed since review"; row.save()
    denied = client.post("/admin/translations/correct/", {**data, "action": "apply", "token": review.context_data["token"]})
    assert denied.status_code == 200 and denied.context_data["form"].errors
    assert list(TranslationEntry.objects.filter(source_text="Hello", lang="ru").values("pk", "translated", "model")) == before
    review = client.post("/admin/translations/correct/", {**data, "action": "review"})
    result = client.post("/admin/translations/correct/", {**data, "action": "apply", "token": review.context_data["token"]})
    assert result.status_code == 302
    row.refresh_from_db()
    assert row.title == "Привет"
    assert TranslationEntry.objects.get(source_text="Hello", lang="ru").is_approved
    replacement = {**data, "translated": "Другое"}
    review = client.post("/admin/translations/correct/", {**replacement, "action": "review"})
    denied = client.post("/admin/translations/correct/", {**replacement, "action": "apply", "token": review.context_data["token"]})
    assert denied.status_code == 200 and denied.context_data["form"].errors
    row.refresh_from_db()
    assert row.title == "Привет"
    replacement["revoke"] = "on"
    review = client.post("/admin/translations/correct/", {**replacement, "action": "review"})
    accepted = client.post("/admin/translations/correct/", {**replacement, "action": "apply", "token": review.context_data["token"]})
    assert accepted.status_code == 302
    row.refresh_from_db()
    assert row.title == "Другое"
    assert TranslationEntry.objects.get(source_text="Hello", lang="ru").is_approved


def test_dictionary_correction_of_page_title_invalidates_cms_pages():
    from cms.translator.models import TranslationEntry
    config = SiteConfiguration.objects.get(pk=1); config.languages = "en,ru"; config.save()
    page = WebPage.objects.create(title="Unique page title", slug="example", published=False)
    other = WebPage.objects.create(title="Other page", slug="other", published=False)
    revisions = list(WebPage.objects.order_by("pk").values_list("render_rev", flat=True))
    user = get_user_model().objects.create_superuser("admin", "admin@example.test", "test-password")
    client = Client(); client.force_login(user)
    data = {"source": "Unique page title", "lang": "ru", "translated": "Название страницы"}
    review = client.post("/admin/translations/correct/", {**data, "action": "review"})
    assert review.context_data["token"]
    result = client.post("/admin/translations/correct/", {**data, "action": "apply", "token": review.context_data["token"]})
    assert result.status_code == 302
    assert TranslationEntry.objects.get(source_text=data["source"], lang="ru").is_approved
    assert all(after > before for before, after in zip(revisions, WebPage.objects.order_by("pk").values_list("render_rev", flat=True)))


def test_page_translation_queues_selected_language_without_calling_provider(monkeypatch):
    from cms.models import MaterializationJob
    from cms.tasks import WebsiteTaskDispatcher
    calls = []
    class Backend:
        def dispatch_page_content_change(self, payload, job_id=None):
            calls.append((payload, job_id))
    monkeypatch.setattr(WebsiteTaskDispatcher, "_build_backend", lambda self: Backend())
    config = SiteConfiguration.objects.get(pk=1); config.languages = "en,ru"; config.save()
    page = WebPage.objects.create(title="Page", slug="page", published=False)
    user = get_user_model().objects.create_superuser("admin", "admin@example.test", "test-password")
    client = Client(); client.force_login(user)
    response = client.post("/admin/translations/", {"page": page.pk, "language": "ru"})
    assert response.status_code == 302 and len(calls) == 1
    payload, job_id = calls[0]
    assert payload["languages"] == ["ru"] and payload["instance_id"] == page.pk
    assert MaterializationJob.objects.get(pk=job_id).status == MaterializationJob.Status.PENDING
