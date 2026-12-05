"""Source fingerprints for confirmed, complete materializations."""
import hashlib
import json

from django.conf import settings
from django.db import transaction

from cms.models import BlockItem, BlockItemI18n, PageBlock, PageBlockI18n


def nodes_for(instance, lang):
    # Batch's collector is already the authority for the translatable paths.
    from cms.translator.batch import TranslationBatchOrchestrator
    collector = TranslationBatchOrchestrator()
    if isinstance(instance, PageBlock):
        return collector._collect_page_block_nodes(job_id=0, block=instance, lang=lang)
    return collector._collect_block_item_nodes(job_id=0, item=instance, lang=lang)


def fingerprint(nodes):
    fields = sorted((node.json_path, node.source_text) for node in nodes)
    return hashlib.sha256(json.dumps(fields, ensure_ascii=False, separators=(",", ":")).encode()).hexdigest()


def mark_complete(instance, lang):
    """Mark only rows matching current source and complete dictionary translations.

    Source and localized rows are re-read under lock after translation; missing or
    test-mode dictionary entries leave freshness unknown. No provider is called.
    """
    from cms.services.i18n_materializer import I18nMaterializer
    from cms.translator.services import current_translation, lock_translation_keys

    nodes = nodes_for(instance, lang)
    expected_source = fingerprint(nodes)
    row_model, parent = (PageBlockI18n, "block") if isinstance(instance, PageBlock) else (BlockItemI18n, "item")
    with transaction.atomic():
        lock_translation_keys((node.source_text, lang) for node in nodes)
        row = row_model.objects.select_for_update().filter(**{parent: instance, "lang": lang}).first()
        source = type(instance).objects.select_for_update().filter(pk=instance.pk).first()
        if row is None or source is None or fingerprint(nodes_for(source, lang)) != expected_source:
            return
        entries = {node.source_text: current_translation(node.source_text, lang) for node in nodes}
        source_language = lang == settings.LANGUAGE_CODE[:2].lower()
        if not source_language and any(entry is None or entry.model == "mock" for entry in entries.values()):
            return
        def translate(text, target, context=None):
            if source_language:
                return text
            return entries[text].translated
        materializer = I18nMaterializer()
        if isinstance(source, PageBlock):
            expected = materializer._block_payload(source, lang, translate, None)
        else:
            expected = materializer._item_payload(source, lang, translate, materializer.build_block_item_markdown_renderer(), None)
        if all(getattr(row, name) == value for name, value in expected.items()):
            row_model.objects.filter(pk=row.pk).update(source_fingerprint=expected_source)
