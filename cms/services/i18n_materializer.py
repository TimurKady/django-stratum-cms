# -*- coding: utf-8 -*-
"""
Website i18n Materializer Services

Version: 1.0.0
Author: Timur Kady
email: kadyevtr@yandex.com
"""

from __future__ import annotations

import logging
from collections.abc import Callable, Iterable
from copy import deepcopy
from typing import Any
from django.db import transaction
from django.utils.safestring import mark_safe

from cms.models import BlockItem, BlockItemI18n, PageBlock, PageBlockI18n
from cms.models.blockitem import MARKDOWN_EXTENSIONS, render_block_item_markdown

logger = logging.getLogger(__name__)


class I18nMaterializer:
    """Service class for creating localized PageBlockI18n entries from PageBlock models."""

    def __init__(self, *, data_key_whitelist: Iterable[str] | None = None) -> None:
        """Initialize materializer settings for data JSON translation."""
        default_data_key_whitelist = {"badge_text", "button1_text", "button2_text", "card_header_text", "card_footer_text", "image_alt_text"}
        self.data_key_whitelist = set(data_key_whitelist or default_data_key_whitelist)

    def materialize_block(
        self,
        block: PageBlock,
        languages: Iterable[str],
        translate_fn: Callable[..., str],
        translation_failures: list[dict] | None = None,
    ) -> list[PageBlockI18n]:
        """Create or update PageBlockI18n records for each language using provided translator."""
        materialized_blocks: list[PageBlockI18n] = []
        for lang in languages:
            localized_block = self._write_authoritative(
                source=block,
                lang=lang,
                translate_fn=translate_fn,
                build=lambda source, fn, lang=lang: self._block_payload(source, lang, fn, translation_failures),
                model=PageBlockI18n,
                parent_field="block",
            )
            if localized_block is None:
                continue
            from cms.services.translation_freshness import mark_complete
            mark_complete(block, lang)
            materialized_blocks.append(localized_block)
        return materialized_blocks

    def _block_payload(self, block: PageBlock, lang: str, translate_fn: Callable[..., str],
                       translation_failures: list[dict] | None) -> dict:
        translated_payload = {
            "title": self._safe_translate_text(
                block.title,
                lang,
                translate_fn,
                context=self._build_translation_context(
                    entity=f"PageBlock:{block.pk}",
                    lang=lang,
                    path="PageBlock.title",
                    translation_failures=translation_failures,
                ),
            ),
            "subtitle": self._safe_translate_text(
                block.subtitle,
                lang,
                translate_fn,
                context=self._build_translation_context(
                    entity=f"PageBlock:{block.pk}",
                    lang=lang,
                    path="PageBlock.subtitle",
                    translation_failures=translation_failures,
                ),
            ),
            "text": self._safe_translate_text(
                block.text,
                lang,
                translate_fn,
                context=self._build_translation_context(
                    entity=f"PageBlock:{block.pk}",
                    lang=lang,
                    path="PageBlock.text",
                    translation_failures=translation_failures,
                ),
            ),
            "data_json": self._materialize_data_payload(
                block.data,
                lang,
                translate_fn,
                entity=f"PageBlock:{block.pk}",
                translation_failures=translation_failures,
            ),
        }
        return translated_payload

    def materialize_item(
        self,
        item: BlockItem,
        languages: Iterable[str],
        translate_fn: Callable[..., str],
        markdown_renderer: Callable[[str], str],
        translation_failures: list[dict] | None = None,
    ) -> list[BlockItemI18n]:
        """Create or update BlockItemI18n records for each language with markdown html materialization."""
        self._validate_markdown_renderer(markdown_renderer)
        materialized_items: list[BlockItemI18n] = []
        for lang in languages:
            localized_item = self._write_authoritative(
                source=item,
                lang=lang,
                translate_fn=translate_fn,
                build=lambda source, fn, lang=lang: self._item_payload(
                    source, lang, fn, markdown_renderer, translation_failures),
                model=BlockItemI18n,
                parent_field="item",
            )
            if localized_item is None:
                continue
            from cms.services.translation_freshness import mark_complete
            mark_complete(item, lang)
            materialized_items.append(localized_item)
        return materialized_items

    def _item_payload(self, item: BlockItem, lang: str, translate_fn: Callable[..., str],
                      markdown_renderer: Callable[[str], str], translation_failures: list[dict] | None) -> dict:
        translated_text = self._safe_translate_text(
            item.text,
            lang,
            translate_fn,
            context=self._build_translation_context(
                entity=f"BlockItem:{item.pk}",
                lang=lang,
                path="BlockItem.text",
                translation_failures=translation_failures,
            ),
        )
        translated_payload = {
            "title": self._safe_translate_text(
                item.title,
                lang,
                translate_fn,
                context=self._build_translation_context(
                    entity=f"BlockItem:{item.pk}",
                    lang=lang,
                    path="BlockItem.title",
                    translation_failures=translation_failures,
                ),
            ),
            "subtitle": self._safe_translate_text(
                item.subtitle,
                lang,
                translate_fn,
                context=self._build_translation_context(
                    entity=f"BlockItem:{item.pk}",
                    lang=lang,
                    path="BlockItem.subtitle",
                    translation_failures=translation_failures,
                ),
            ),
            "text": translated_text,
            "text_html": self._render_translated_text_html(translated_text, markdown_renderer),
            "link_text": self._safe_translate_text(
                item.link_text,
                lang,
                translate_fn,
                context=self._build_translation_context(
                    entity=f"BlockItem:{item.pk}",
                    lang=lang,
                    path="BlockItem.link_text",
                    translation_failures=translation_failures,
                ),
            ),
        }
        return translated_payload

    def _write_authoritative(self, *, source, lang: str, translate_fn: Callable[..., str], build, model, parent_field: str):
        """Translate outside any transaction, then write with the dictionary's current authority (#49).

        Pass one calls ``translate_fn`` (provider calls happen here, no locks held) and records each
        source's result. The write then runs under the shared dictionary key locks: pass two rebuilds
        the payload from the ``TranslationEntry`` read fresh under those locks, falling back to the
        pass-one value only for keys without an entry, so an approval committed meanwhile wins and a
        stale value is never written after it.

        The source object is re-read under lock for pass two (#10): when its translatable text
        changed since pass one, this (late) run writes nothing, because the run started by that
        change owns the row. The write is technical: unchanged rows are not saved and no editorial
        signal chain is started. Returns the row, or ``None`` when the write was skipped.
        """
        from cms.services.i18n_writes import technical_i18n_writes, write_localized_row
        from cms.services.translation_freshness import fingerprint, nodes_for
        from cms.translator.services import current_translation, lock_translation_keys

        seen: dict[str, str] = {}

        def recording(text: str, lang_code: str, context: dict | None = None) -> str:
            seen[text] = translate_fn(text, lang_code, context=context)
            return seen[text]

        build(source, recording)
        expected_source = fingerprint(nodes_for(source, lang))

        def authoritative(text: str, lang_code: str, context: dict | None = None) -> str:
            entry = current_translation(text, lang_code)
            return entry.translated if entry is not None else seen.get(text, text)

        with technical_i18n_writes(), transaction.atomic():
            lock_translation_keys((text, lang) for text in seen)
            current = type(source).objects.select_for_update().filter(pk=source.pk).first()
            if current is None or fingerprint(nodes_for(current, lang)) != expected_source:
                logger.info("Skipped stale materialization of %s:%s/%s (source changed meanwhile)",
                            type(source).__name__, source.pk, lang)
                return None
            row, _changed = write_localized_row(
                model, parent_field=parent_field, parent=current, lang=lang, values=build(current, authoritative))
            return row

    def build_block_item_markdown_renderer(self) -> Callable[[str], str]:
        """Build markdown renderer configured exactly as BlockItem markdown rendering settings."""

        def _renderer(text: str) -> str:
            return str(mark_safe(render_block_item_markdown(text)))

        setattr(_renderer, "__markdown_extensions__", tuple(MARKDOWN_EXTENSIONS))
        setattr(_renderer, "__markdown_output_format__", "html5")
        return _renderer

    def _materialize_data_payload(
        self,
        data_payload: dict[str, Any] | None,
        lang: str,
        translate_fn: Callable[..., str],
        entity: str,
        translation_failures: list[dict] | None = None,
    ) -> dict[str, Any]:
        if not isinstance(data_payload, dict):
            return {}
        translated_payload = deepcopy(data_payload)
        return self._translate_json_node(
            translated_payload,
            lang,
            translate_fn,
            entity=entity,
            path="PageBlock.data_json",
            translation_failures=translation_failures,
        )

    def _translate_json_node(
        self,
        node: Any,
        lang: str,
        translate_fn: Callable[..., str],
        *,
        entity: str,
        path: str,
        translation_failures: list[dict] | None = None,
    ) -> Any:
        if isinstance(node, dict):
            translated_node = {}
            for key, value in node.items():
                translated_node[key] = self._translate_data_field_value(
                    key,
                    value,
                    lang,
                    translate_fn,
                    entity=entity,
                    path=f"{path}.{key}",
                    translation_failures=translation_failures,
                )
            return translated_node
        if isinstance(node, list):
            return [
                self._translate_json_node(
                    item,
                    lang,
                    translate_fn,
                    entity=entity,
                    path=f"{path}[{idx}]",
                    translation_failures=translation_failures,
                )
                for idx, item in enumerate(node)
            ]
        return node

    def _translate_data_field_value(
        self,
        key: str,
        value: Any,
        lang: str,
        translate_fn: Callable[..., str],
        *,
        entity: str,
        path: str,
        translation_failures: list[dict] | None = None,
    ) -> Any:
        if isinstance(value, dict) or isinstance(value, list):
            return self._translate_json_node(
                value,
                lang,
                translate_fn,
                entity=entity,
                path=path,
                translation_failures=translation_failures,
            )
        if self._is_translatable_data_key(key) and isinstance(value, str):
            return self._safe_translate_text(
                value,
                lang,
                translate_fn,
                context=self._build_translation_context(
                    entity=entity,
                    lang=lang,
                    path=path,
                    translation_failures=translation_failures,
                ),
            )
        return value

    def _is_translatable_data_key(self, key: str) -> bool:
        if key.endswith("_text"):
            return True
        return key in self.data_key_whitelist

    def _render_translated_text_html(self, translated_text: str, markdown_renderer: Callable[[str], str]) -> str:
        text_for_rendering = (translated_text or "").strip()
        if not text_for_rendering:
            return ""
        return markdown_renderer(text_for_rendering)

    def _validate_markdown_renderer(self, markdown_renderer: Callable[[str], str]) -> None:
        expected_extensions = tuple(MARKDOWN_EXTENSIONS)
        renderer_extensions = getattr(markdown_renderer, "__markdown_extensions__", None)
        renderer_output_format = getattr(markdown_renderer, "__markdown_output_format__", None)

        if renderer_extensions != expected_extensions or renderer_output_format != "html5":
            raise ValueError(
                "markdown_renderer must use MARKDOWN_EXTENSIONS and output_format='html5' as in BlockItem rendering"
            )

    def _safe_translate_text(
        self,
        source_text: str | None,
        lang: str,
        translate_fn: Callable[..., str],
        *,
        context: dict | None = None,
    ) -> str:
        text_to_translate = (source_text or "").strip()
        if not text_to_translate:
            return ""
        if context is not None:
            from cms.translator.services import get_translation_hash
            context["source_hash"] = get_translation_hash(text_to_translate)
        if context and context.get("translation_requirements") is not None:
            from cms.translator.services import TranslationDirectionResolver, get_translation_hash
            direction = TranslationDirectionResolver()
            if direction.should_translate(direction.get_source_lang(), direction.get_target_lang(lang)):
                context["translation_requirements"].add((lang, get_translation_hash(text_to_translate)))
        try:
            translated_text = translate_fn(text_to_translate, lang, context=context)
        except Exception as exc:
            if context and isinstance(context.get("translation_failures"), list):
                context["translation_failures"].append({
                    "entity": context.get("entity", ""), "lang": lang,
                    "path": context.get("path", ""), "source_hash": context.get("source_hash", ""),
                    "error_type": type(exc).__name__,
                })
            logger.warning(
                "Unable to translate page block field for lang '%s': %s",
                lang,
                exc,
                exc_info=True,
            )
            return text_to_translate
        if isinstance(translated_text, str) and translated_text.strip():
            return translated_text
        return text_to_translate

    def _build_translation_context(
        self,
        *,
        entity: str,
        lang: str,
        path: str,
        translation_failures: list[dict] | None = None,
    ) -> dict:
        return {
            "entity": entity,
            "lang": lang,
            "path": path,
            "translation_failures": translation_failures,
            "translation_requirements": getattr(self, "translation_requirements", None),
        }


# The End
