"""Permanent contracts: direct workspace access and scoped singleton writes.

Run with DJANGO_SETTINGS_MODULE=tests.editor_settings. These guard permission
bypasses and loss of host-owned configuration, rather than presentation details.
"""
import os

import django
import pytest

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "tests.settings")
django.setup()

from django.conf import settings
from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group, Permission
from django.contrib.admin.models import LogEntry
from django.core.cache import cache
from django.core.management import call_command
from django.db import connection
from django.test import Client

from cms.models import SiteConfiguration

pytestmark = pytest.mark.skipif(not getattr(settings, "CMS_EDITOR_ENABLED", False), reason="Optional editor host only")


@pytest.fixture(scope="module", autouse=True)
def editor_database():
    name = connection.creation.create_test_db(verbosity=0, autoclobber=True, serialize=False)
    yield
    connection.creation.destroy_test_db(name, verbosity=0)


@pytest.fixture(autouse=True)
def editor_site(editor_database):
    call_command("flush", verbosity=0, interactive=False)
    cache.clear()
    SiteConfiguration.objects.create(pk=1, site_name="Fixture", languages="en", site_up=False,
        metadata={"host": {"retained": 17}, "seo": {"custom": "keep", "brand_name": "Before"}})


def staff(*permissions):
    user = get_user_model().objects.create_user(username="operator", is_staff=True)
    group = Group.objects.create(name="Site operators")
    group.permissions.set(Permission.objects.filter(codename__in=permissions))
    user.groups.add(group)
    client = Client()
    client.force_login(user)
    return client


@pytest.mark.parametrize("route", ["settings", "appearance", "system"])
def test_direct_workspace_urls_enforce_permissions(route):
    path = f"/admin/{route}/"
    assert Client().get(path).status_code == 302
    client = staff()
    assert client.get(path).status_code == 403
    assert client.post(path, {"site_up": "on"}).status_code == 403
    assert not SiteConfiguration.objects.get(pk=1).site_up
    assert b"Fixture" not in client.get("/admin/").content


def test_read_only_permission_and_csrf_are_enforced():
    client = staff("view_siteconfiguration")
    assert client.get("/admin/settings/").status_code == 200
    assert b"read-only access" in client.get("/admin/appearance/").content
    assert client.post("/admin/settings/", {"site_name": "Denied"}).status_code == 403
    user = get_user_model().objects.get(username="operator")
    user.groups.first().permissions.add(Permission.objects.get(codename="change_siteconfiguration"))
    protected = Client(enforce_csrf_checks=True)
    protected.force_login(user)
    assert protected.post("/admin/settings/", {"site_name": "Denied"}).status_code == 403
    assert SiteConfiguration.objects.get(pk=1).site_name == "Fixture"


PUBLIC_POST = {"site_name": "Injected", "languages": "en,de", "site_up": "on", "confirm_availability": "on",
               "light_theme": "cerulean", "dark_theme": "slate", "brand_name": "After", "default_description": "Injected",
               "x_default_language": "de"}


def public_state():
    config = SiteConfiguration.objects.get(pk=1)
    return (config.site_name, config.languages, config.site_up, config.light_theme, config.dark_theme, config.metadata.get("seo"),
            (config.metadata.get("branding") or {}).get("public_website"))


def test_appearance_edits_only_administration_and_keeps_metadata():
    """#5: Appearance is the administration interface only; public site values are not reachable."""
    client = staff("change_siteconfiguration")
    before = public_state()
    assert client.post("/admin/appearance/", {**PUBLIC_POST, "administration_title": "Back office", "palette": "graphite-slate"}).status_code == 302
    config = SiteConfiguration.objects.get(pk=1)
    assert public_state() == before
    assert config.metadata["branding"]["administration"] == {"title": "Back office", "palette": "graphite-slate"}
    assert config.metadata["host"] == {"retained": 17}
    assert LogEntry.objects.filter(object_id="1", action_flag=2).exists()
    assert b"Website logo" not in client.get("/admin/appearance/").content


def test_settings_do_not_edit_public_site_properties():
    """#5: no duplicate of a site's name, languages, availability or SEO in global Settings."""
    client = staff("change_siteconfiguration")
    before = public_state()
    client.post("/admin/settings/", PUBLIC_POST)
    assert public_state() == before and not SiteConfiguration.objects.get(pk=1).site_up
    content = client.get("/admin/settings/").content
    assert b'name="site_name"' not in content and b'name="site_up"' not in content and b'name="brand_name"' not in content


def test_malformed_existing_metadata_is_not_silently_erased():
    SiteConfiguration.objects.filter(pk=1).update(metadata={"seo": "host-owned legacy value"})
    client = staff("change_siteconfiguration")
    client.post("/admin/settings/", {"site_name": "Fixture", "languages": "en"})
    assert SiteConfiguration.objects.get(pk=1).metadata == {"seo": "host-owned legacy value"}


def test_advanced_json_cannot_edit_legacy_public_values():
    """#5: the raw metadata editor is no back door to deprecated public site settings."""
    import json
    client = translator_admin()
    url = "/admin/cms/siteconfiguration/1/change/"
    metadata = {"host": {"retained": 17}, "seo": {"custom": "keep", "brand_name": "Back door"}}
    response = client.post(url, {"metadata": json.dumps(metadata)})
    assert response.status_code == 200 and SiteConfiguration.objects.get(pk=1).metadata["seo"]["brand_name"] == "Before"
    for key, value in (("branding", {"public_website": {"title": "Back door"}}), ("maintenance_message", "x")):
        client.post(url, {"metadata": json.dumps({**SiteConfiguration.objects.get(pk=1).metadata, key: value})})
    assert public_state()[5:] == ({"custom": "keep", "brand_name": "Before"}, None)
    assert "maintenance_message" not in SiteConfiguration.objects.get(pk=1).metadata
    allowed = {**SiteConfiguration.objects.get(pk=1).metadata, "host": {"retained": 18}}
    assert client.post(url, {"metadata": json.dumps(allowed), "site_name": "Injected"}).status_code == 302
    config = SiteConfiguration.objects.get(pk=1)
    assert config.metadata["host"] == {"retained": 18} and config.site_name == "Fixture"


def translator_admin():
    user = get_user_model().objects.create_superuser(username="administrator", password=None, email="admin@example.test")
    client = Client()
    client.force_login(user)
    return client


def translator_data(**overrides):
    from cms.translator.config import runtime_settings
    return {**runtime_settings(), **overrides}


def test_translator_requires_superuser_even_with_site_configuration_permissions():
    client = staff("view_siteconfiguration", "change_siteconfiguration")
    assert client.get("/admin/settings/translator/").status_code == 403
    assert client.post("/admin/settings/translator/", translator_data()).status_code == 403
    assert b'/admin/settings/translator/' not in client.get("/admin/settings/").content
    assert b'Translation configuration' not in client.get("/admin/system/").content
    response = client.get("/admin/cms/siteconfiguration/1/change/")
    assert response.status_code == 200
    assert b'name="metadata"' not in response.content
    response = client.post("/admin/cms/siteconfiguration/1/change/", {
        "site_name": "Fixture", "languages": "en",
        "metadata": '{"translator":{"TRANSLATOR_AUTOMATIC_ENABLED":false}}',
    })
    assert response.status_code == 302
    assert "translator" not in SiteConfiguration.objects.get(pk=1).metadata


def test_translator_key_is_encrypted_hidden_and_excluded_from_export():
    from django.core import serializers
    from cms.translator.config import api_key
    client = translator_admin()
    secret = "synthetic-key-security-contract"
    response = client.post("/admin/settings/translator/", translator_data(api_key=secret))
    assert response.status_code == 302
    config = SiteConfiguration.objects.get(pk=1)
    assert secret not in config.translator_api_key_encrypted
    assert config.translator_api_key_encrypted and api_key() == secret
    assert secret not in str(config.metadata)
    assert secret not in serializers.serialize("json", [config])
    assert config.translator_api_key_encrypted not in serializers.serialize("json", [config])
    assert secret not in str(list(LogEntry.objects.values_list("change_message", flat=True)))
    assert secret.encode() not in client.get("/admin/settings/translator/").content
    from django.test import override_settings
    from cryptography.fernet import InvalidToken
    with override_settings(SECRET_KEY="different-server-secret", OPENAI_API_KEY="server-fallback"):
        with pytest.raises(InvalidToken):
            api_key()  # Corruption/key mismatch never silently uses a different credential.
    assert client.post("/admin/settings/translator/", translator_data()).status_code == 302
    assert api_key() == secret
    with override_settings(OPENAI_API_KEY="server-fallback"):
        assert client.post("/admin/settings/translator/", translator_data(reset_api_key=True)).status_code == 302
        assert api_key() == "server-fallback"
        assert not SiteConfiguration.objects.get(pk=1).translator_api_key_encrypted


def test_host_translator_values_are_initial_and_runtime_changes_are_immediate():
    from django.test import override_settings
    from cms.translator.config import runtime_settings, client_options
    from cms.translator.services import build_translation_request_options, get_system_instruction
    with override_settings(DEFAULT_TRANSLATION_ENGINE="openai", WEBSITE_TRANSLATION_MODE="batch",
        OPENAI_TRANSLATION_MODEL="host-model", TRANSLATOR_SYSTEM_INSTRUCTION="Translate to {language}", OPENAI_API_KEY="host-test-key"):
        assert runtime_settings()["OPENAI_TRANSLATION_MODEL"] == "host-model"
        assert client_options()["api_key"] == "host-test-key"
        client = translator_admin()
        data = translator_data(OPENAI_TRANSLATION_MODEL="new-model", WEBSITE_TRANSLATION_MODE="sync")
        assert client.post("/admin/settings/translator/", data).status_code == 302
        assert build_translation_request_options()["model"] == "new-model"
        assert runtime_settings()["WEBSITE_TRANSLATION_MODE"] == "sync"
        assert get_system_instruction() == "Translate to {language}"
        assert client_options()["api_key"] == "host-test-key"
        SiteConfiguration.objects.filter(pk=1).update(metadata={"translator": {"OPENAI_TRANSLATION_MODEL": "second-model"}})
        assert build_translation_request_options()["model"] == "second-model"


def test_provider_check_does_not_save_or_expose_provider_error(monkeypatch, caplog):
    from unittest.mock import MagicMock
    import openai
    client = translator_admin()
    secret = "synthetic-provider-key"
    provider = MagicMock()
    monkeypatch.setattr(openai, "OpenAI", provider)
    data = translator_data(DEFAULT_TRANSLATION_ENGINE="openai", OPENAI_TRANSLATION_MODEL="test-model",
        TRANSLATOR_SYSTEM_INSTRUCTION="Translate to {language}", api_key=secret, action="test")
    assert client.post("/admin/settings/translator/", data).status_code == 200
    provider.return_value.__enter__.return_value.models.retrieve.assert_called_once_with("test-model")
    assert not SiteConfiguration.objects.get(pk=1).translator_api_key_encrypted
    provider.return_value.__enter__.return_value.models.retrieve.side_effect = RuntimeError(secret)
    response = client.post("/admin/settings/translator/", data)
    assert response.status_code == 200 and b"Provider check failed" in response.content
    assert secret.encode() not in response.content and secret not in caplog.text


def test_disabling_automatic_translation_preserves_existing_content(monkeypatch):
    from cms.translator.services import translate, get_translation_hash, BACKEND_MAP
    from cms.translator.models import TranslationEntry
    from cms.models import MaterializationJob, WebPage, PageBlock, PageBlockI18n
    from cms.services.render import PageRenderService
    from cms.tasks import process_page_content_change
    from cms.translator.batch import TranslationBatchOrchestrator
    from unittest.mock import MagicMock
    SiteConfiguration.objects.filter(pk=1).update(metadata={"translator": {"TRANSLATOR_AUTOMATIC_ENABLED": False}})
    TranslationEntry.objects.create(hash=get_translation_hash("original"), source_text="original", lang="de", translated="Approved", model="approved")
    backend = MagicMock()
    monkeypatch.setitem(BACKEND_MAP, "mock", backend)
    assert translate("original", "de") == "Approved"
    assert translate("uncached", "de") == "uncached"
    backend.translate_result.assert_not_called()
    page = WebPage.objects.create(title="Source", slug="")
    block = PageBlock.objects.create(page=page, template="hero.html", title="Source title")
    localized = PageBlockI18n.objects.create(block=block, lang="de", title="Manual translation")
    service = PageRenderService()
    service.materialize_entity(instance=block, languages=["de"])
    service._materialize_page_content(page=page, languages=["de"])
    localized.refresh_from_db()
    assert localized.title == "Manual translation"
    job = MaterializationJob.objects.create(entity_type="webpage", entity_id=999)
    process_page_content_change.run(payload={"page_id": 999}, job_id=job.pk)
    job.refresh_from_db()
    assert job.status == "completed_with_warnings"
    assert TranslationBatchOrchestrator().submit_job(materialization_job=job, payload={}) == (None, None)
