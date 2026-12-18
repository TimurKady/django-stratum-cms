"""Permanent current-content and rebuild-chain contracts (#10).

Public HTML follows the saved source at once (cleared fields stay cleared in every language,
a stale translation never masks a changed source, non-localizable data always comes from the
source); late materialization never restores older content; technical translation writes do
not start another rebuild, and a repeated rebuild of unchanged content is a no-op.
"""
import os

import pytest

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "tests.settings")
import django
django.setup()

from django.core.cache import cache
from django.core.management import call_command
from django.db import connection
from django.test import Client, override_settings

from cms.models import BlockItem, BlockItemI18n, PageBlock, PageBlockI18n, SiteConfiguration, SiteProfile, WebPage
from cms.services.cache_builder import WebPageCacheBuilder
from cms.services.render import PageRenderService
from cms.translator.models import TranslationEntry
from cms.translator.services import get_translation_hash

LANGS = ("en", "ru", "de")


@pytest.fixture(scope="module", autouse=True)
def database():
    connection.settings_dict.setdefault("TEST", {}).update(MIGRATE=True, NAME="test_cms_freshness")
    name = connection.creation.create_test_db(verbosity=0, autoclobber=True, serialize=False)
    yield
    connection.creation.destroy_test_db(name, verbosity=0)


@pytest.fixture(autouse=True)
def sites(database):
    call_command("flush", verbosity=0, interactive=False, inhibit_post_migrate=True)
    cache.clear()
    with override_settings(ALLOWED_HOSTS=["a.test", "b.test"], WEBSITE_CRAWL_POLICY="launch"):
        config = SiteConfiguration.get_solo()
        config.site_up, config.languages = True, ",".join(LANGS)
        config.save()
        pages = {}
        for label in ("a", "b"):
            root = WebPage.objects.create(title=f"ROOT-{label}", slug=f"internal-{label}")
            SiteProfile.objects.create(root=root, canonical_host=f"{label}.test", site_name=f"SITE-{label}",
                                       title=f"SITE-{label}", brand_name=f"SITE-{label}", site_up=True,
                                       x_default_language="en", languages=",".join(LANGS))
            pages[label] = WebPage.objects.create(title=f"LANDING-{label}", slug="landing", parent=root)
        yield pages


def html(lang, host="a.test"):
    response = Client().get(f"/{lang}/landing/", HTTP_HOST=host)
    assert response.status_code == 200
    return response.content.decode()


def cards(page, **fields):
    block = PageBlock.objects.create(page=page, template="cards.html", title="Alpha heading",
                                     subtitle="Beta subheading", text="Gamma paragraph", **fields)
    item = BlockItem.objects.create(block=block, title="Delta card", subtitle="Epsilon line", text="Zeta body")
    return block, item


def test_cleared_fields_disappear_at_once_in_every_language(sites):
    block, item = cards(sites["a"])
    cards(sites["b"])
    assert PageBlockI18n.objects.filter(block=block, lang="ru").exists()  # Mock translations materialized.
    other_before = {lang: html(lang, "b.test") for lang in LANGS}
    for lang in LANGS:
        page = html(lang)  # Hot cache from here on.
        assert "Alpha heading" in page and "Zeta body" in page
    block.title = ""
    block.save()
    for lang in LANGS:
        page = html(lang)
        assert "Alpha heading" not in page, lang
        assert "Beta subheading" in page and "Delta card" in page, lang
    block.subtitle, block.text = "", ""
    block.save()
    item.title = item.subtitle = item.text = ""
    item.save()
    for lang in LANGS:
        page = html(lang)
        for old in ("Alpha", "Beta", "Gamma", "Delta", "Epsilon", "Zeta"):
            assert old not in page, (lang, old)
    assert {lang: html(lang, "b.test") for lang in LANGS} == other_before


def test_changed_source_is_not_masked_and_data_comes_from_source(sites):
    block, _ = cards(sites["a"], data={"image": "images/old.png", "button1_text": "Open"})
    row = PageBlockI18n.objects.get(block=block, lang="ru")
    assert row.title == "[translate:ru] Alpha heading" and row.data_json["image"] == "images/old.png"
    assert "[translate:ru] Alpha heading" in html("ru")
    SiteConfiguration.objects.filter(pk=1).update(metadata={"translator": {"TRANSLATOR_AUTOMATIC_ENABLED": False}})
    block.title = "Alpha renamed"
    block.data = {"image": "images/new.png", "button1_text": "Open"}
    block.save()
    proxy = WebPageCacheBuilder().load_localized_blocks(sites["a"], "ru")[0]
    assert proxy.title == "Alpha renamed"  # No translation yet: the current source, not the old translation.
    assert proxy.subtitle == "[translate:ru] Beta subheading"  # Unchanged text keeps its translation.
    assert proxy.data == {"image": "images/new.png", "button1_text": "[translate:ru] Open"}
    assert "Alpha renamed" in html("ru") and "[translate:ru] Alpha heading" not in html("ru")
    TranslationEntry.objects.create(hash=get_translation_hash("Alpha renamed"), source_text="Alpha renamed",
                                    lang="ru", translated="Альфа", model="approved")
    PageRenderService().bump_page_revision(sites["a"])
    assert WebPageCacheBuilder().load_localized_blocks(sites["a"], "ru")[0].title == "Альфа"
    assert WebPageCacheBuilder().load_localized_blocks(sites["a"], "en")[0].title == "Alpha renamed"


def test_late_materialization_never_restores_older_source(sites, monkeypatch):
    block, _ = cards(sites["a"])
    late = PageBlock.objects.get(pk=block.pk)  # A job that read the source before the edit.
    block.title = ""
    block.save()
    from cms.tasks import WebsiteTaskDispatcher
    for name in ("enqueue_page_rebuild", "enqueue_page_content_change"):  # Nothing else repairs the row.
        monkeypatch.setattr(WebsiteTaskDispatcher, name, lambda self, **kwargs: None)
    PageRenderService().materialize_entity(late, ["ru"])
    assert PageBlockI18n.objects.get(block=block, lang="ru").title == ""
    assert "Alpha heading" not in html("ru")


def test_manual_translation_edit_is_shown_and_kept(sites):
    block, _ = cards(sites["a"])
    html("ru")
    row = PageBlockI18n.objects.get(block=block, lang="ru")
    row.title = "Ручной заголовок"
    row.save()
    assert "Ручной заголовок" in html("ru")
    assert PageBlockI18n.objects.get(pk=row.pk).title == "Ручной заголовок"
    SiteConfiguration.objects.filter(pk=1).update(metadata={"translator": {"TRANSLATOR_AUTOMATIC_ENABLED": False}})
    block.title = "Alpha renamed"
    block.save()  # The source changed: the manual row no longer belongs to it.
    assert PageBlockI18n.objects.get(pk=row.pk).title == "Ручной заголовок"
    page = html("ru")
    assert "Ручной заголовок" not in page and "Alpha renamed" in page


def test_rebuild_is_finite_and_repeats_as_a_noop(sites, monkeypatch):
    block, item = cards(sites["a"])
    page = sites["a"]
    service = PageRenderService()
    queued = []
    monkeypatch.setattr(service.task_dispatcher, "enqueue_page_rebuild",
                        lambda page_id, languages: queued.append((page_id, tuple(languages))))
    from cms.tasks import WebsiteTaskDispatcher
    monkeypatch.setattr(WebsiteTaskDispatcher, "enqueue_page_rebuild",
                        lambda self, page_id, languages: queued.append((page_id, tuple(languages))))
    PageBlockI18n.objects.filter(block=block, lang="ru").update(title="outdated")  # Real work for one run.
    service.process_rebuild_task(page_id=page.pk, languages=["ru"])
    assert PageBlockI18n.objects.get(block=block, lang="ru").title == "[translate:ru] Alpha heading"
    assert queued == []  # Technical writes start no further rebuild.
    rev = WebPage.objects.get(pk=page.pk).render_rev
    stamps = {row.pk: row.updated_at for row in [*PageBlockI18n.objects.all(), *BlockItemI18n.objects.all()]}
    for _ in range(3):  # Queued duplicates of an unchanged page.
        service.process_rebuild_task(page_id=page.pk, languages=["ru"])
    assert WebPage.objects.get(pk=page.pk).render_rev == rev and queued == []
    assert stamps == {row.pk: row.updated_at for row in [*PageBlockI18n.objects.all(), *BlockItemI18n.objects.all()]}
    cache.clear()  # Even without the completion marker an unchanged rebuild writes nothing.
    service.process_rebuild_task(page_id=page.pk, languages=["ru"])
    assert WebPage.objects.get(pk=page.pk).render_rev == rev and queued == []


def test_rebuild_requested_while_running_runs_once_more_and_keeps_foreign_lock(sites, monkeypatch):
    page = sites["a"]
    cards(page)
    service = PageRenderService()
    calls = []
    monkeypatch.setattr(service.task_dispatcher, "enqueue_page_rebuild",
                        lambda page_id, languages: calls.append(tuple(languages)))
    assert service.rebuild_for_languages(page, ["ru"]) is True  # Queued.
    assert service.rebuild_for_languages(page, ["ru"]) is False  # Duplicate: remembered, not queued.
    lock_key = service._build_materialization_lock_key(page_id=page.pk, languages=("ru",))
    original = service._materialize_page_content

    def concurrent_run(**kwargs):
        original(**kwargs)
        cache.set(lock_key, "other-run", timeout=30)  # A parallel run took the lock meanwhile.

    monkeypatch.setattr(service, "_materialize_page_content", concurrent_run)
    service.process_rebuild_task(page_id=page.pk, languages=["ru"])
    assert calls == [("ru",), ("ru",)]  # The pending request ran once more.
    assert cache.get(lock_key) == "other-run"  # Only the run's own lock is released.
