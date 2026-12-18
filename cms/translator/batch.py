# -*- coding: utf-8 -*-
"""
Batch translation orchestrator for website materialization jobs.

Version: 0.1.0
Author: Timur Kady
Email: timurkady@yandex.com
"""

from __future__ import annotations

import json
import logging
from dataclasses import dataclass
from typing import Any

from django.conf import settings
from django.db import transaction
from django.views.decorators.debug import sensitive_variables
from .config import runtime_settings, client_options

from cms.translator.models import TranslationBatchItem, TranslationEntry
from cms.translator.services import lock_translation_keys
from cms.models import BlockItem, BlockItemI18n, MaterializationJob, PageBlock, PageBlockI18n, WebPage
from cms.services.i18n_materializer import I18nMaterializer

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class TranslatableNode:
    """Describe a single source text that should be translated."""

    custom_id: str
    entity: str
    lang: str
    json_path: str
    source_text: str


class TranslationBatchOrchestrator:
    """Orchestrate translation batching lifecycle and result materialization."""

    def __init__(self, *, materializer: I18nMaterializer | None = None) -> None:
        """Create orchestrator with materializer dependency used for markdown rendering parity."""
        self.materializer = materializer or I18nMaterializer()

    def submit_job(self, *, materialization_job: MaterializationJob, payload: dict) -> tuple[str | None, str | None]:
        """Collect translation nodes, upload JSONL input, create provider batch, and persist item mapping.

        Precedence (#49, shared with the synchronous ``translate``): a ``TranslationEntry`` for the
        canonical ``(hash(source), lang)`` -- approved or generated -- is reused without spending
        tokens; only keys without an entry are sent, once per distinct source/language. When every
        node is already resolvable the job is materialized immediately and no batch is created.
        """
        if not runtime_settings()["TRANSLATOR_AUTOMATIC_ENABLED"]:
            materialization_job.mark_completed_with_warnings("Automatic translation is disabled; existing translations were preserved.")
            return None, None
        nodes = self.collect_translatable_nodes(materialization_job=materialization_job, payload=payload)
        if not nodes:
            materialization_job.mark_completed()  # Nothing translatable: a successful no-op.
            return None, None

        pending = self.nodes_to_send(nodes=nodes)
        if not pending:
            self.persist_batch_mapping(materialization_job=materialization_job, nodes=nodes)
            self.apply_results(materialization_job=materialization_job, payload=payload, translation_map={})
            return None, None

        input_content = self.build_jsonl_payload(nodes=pending)
        input_file_id = self.upload_file(content=input_content)
        batch_id = self.create_batch(input_file_id=input_file_id)
        if not batch_id:
            return None, input_file_id

        self.persist_batch_mapping(materialization_job=materialization_job, nodes=nodes)
        return batch_id, input_file_id

    def collect_translatable_nodes(self, *, materialization_job: MaterializationJob, payload: dict) -> list[TranslatableNode]:
        """Collect all translatable paths for supported website entity types and languages."""
        instance = self._resolve_instance(payload=payload)
        if instance is None:
            return []

        languages = self._resolve_languages(payload)
        nodes: list[TranslatableNode] = []
        for lang in languages:
            if isinstance(instance, PageBlock):
                nodes.extend(self._collect_page_block_nodes(job_id=materialization_job.pk, block=instance, lang=lang))
            elif isinstance(instance, BlockItem):
                nodes.extend(self._collect_block_item_nodes(job_id=materialization_job.pk, item=instance, lang=lang))
            elif isinstance(instance, WebPage):
                for block in PageBlock.objects.filter(page=instance).prefetch_related("items"):
                    nodes.extend(self._collect_page_block_nodes(job_id=materialization_job.pk, block=block, lang=lang))
                    for item in block.items.all():
                        nodes.extend(self._collect_block_item_nodes(job_id=materialization_job.pk, item=item, lang=lang))
        return [node for node in nodes if (node.source_text or "").strip()]

    def nodes_to_send(self, *, nodes: list[TranslatableNode]) -> list[TranslatableNode]:
        """Return one node per distinct ``(lang, source)`` that has no ``TranslationEntry`` yet."""
        from cms.translator.services import get_translation_hash

        pending: dict[tuple[str, str], TranslatableNode] = {}
        for node in nodes:
            pending.setdefault((node.lang, node.source_text), node)
        if not pending:
            return []
        hashes = {get_translation_hash(source) for _, source in pending}
        known = set(
            TranslationEntry.objects.filter(hash__in=hashes, lang__in={lang for lang, _ in pending})
            .values_list("hash", "lang")
        )
        return [node for (lang, source), node in pending.items() if (get_translation_hash(source), lang) not in known]

    def build_jsonl_payload(self, *, nodes: list[TranslatableNode]) -> str:
        """Build JSONL body for OpenAI batch endpoint from collected nodes."""
        # The system text is the project's ``TRANSLATOR_SYSTEM_INSTRUCTION``, exactly as on the
        # interactive path; a missing instruction fails the batch (no code fallback).
        from cms.translator.services import (
            LANGUAGE_NAMES, build_translation_request_options, get_system_instruction, render_instruction,
        )

        instruction = get_system_instruction()
        rows: list[str] = []
        for node in nodes:
            system_text = render_instruction(instruction, language=LANGUAGE_NAMES.get(node.lang, node.lang))
            request_payload = {
                "custom_id": node.custom_id,
                "method": "POST",
                "url": "/v1/responses",
                "body": {
                    **build_translation_request_options(),
                    "input": [
                        {
                            "role": "system",
                            "content": [
                                {
                                    "type": "input_text",
                                    "text": system_text,
                                }
                            ],
                        },
                        {
                            "role": "user",
                            "content": [
                                {
                                    "type": "input_text",
                                    "text": f"Language: {node.lang}\nText: {node.source_text}",
                                }
                            ],
                        },
                    ],
                },
            }
            rows.append(json.dumps(request_payload, ensure_ascii=False))
        return "\n".join(rows)

    def upload_file(self, *, content: str) -> str | None:
        """Upload JSONL payload to translation provider and return file id."""
        client = self._build_openai_client()
        if client is None:
            return None
        uploaded = client.files.create(file=("translations.jsonl", content.encode("utf-8")), purpose="batch")
        return getattr(uploaded, "id", None)

    def create_batch(self, *, input_file_id: str | None) -> str | None:
        """Create batch request from uploaded input file id."""
        if not input_file_id:
            return None
        client = self._build_openai_client()
        if client is None:
            return None
        batch = client.batches.create(
            input_file_id=input_file_id,
            endpoint="/v1/responses",
            completion_window=runtime_settings()["OPENAI_TRANSLATION_BATCH_WINDOW"],
        )
        return getattr(batch, "id", None)

    def sync_batch_result(self, *, materialization_job: MaterializationJob, payload: dict) -> str:
        """Poll provider batch status and apply translated results when completed."""
        batch_id = materialization_job.batch_id or ""
        if not batch_id:
            materialization_job.mark_failed("Missing batch id")
            return materialization_job.status

        batch_status = self.poll_status(batch_id=batch_id)
        if batch_status in {"in_progress", "validating", "finalizing"}:
            return materialization_job.status
        if batch_status in {"failed", "expired", "cancelled"}:
            materialization_job.mark_failed(f"Batch ended with status={batch_status}")
            return materialization_job.status
        if batch_status != "completed":
            return materialization_job.status

        translation_map = self.download_results(batch_id=batch_id)
        return self.apply_results(materialization_job=materialization_job, payload=payload, translation_map=translation_map)

    def poll_status(self, *, batch_id: str) -> str:
        """Fetch current provider batch status."""
        client = self._build_openai_client()
        if client is None:
            return "failed"
        batch = client.batches.retrieve(batch_id)
        return str(getattr(batch, "status", "failed"))

    def download_results(self, *, batch_id: str) -> dict[str, str]:
        """Download provider batch output and convert into custom_id to translated text map."""
        client = self._build_openai_client()
        if client is None:
            return {}
        batch = client.batches.retrieve(batch_id)
        output_file_id = getattr(batch, "output_file_id", None)
        if not output_file_id:
            return {}

        output_content = client.files.content(output_file_id)
        raw_text = output_content.text if hasattr(output_content, "text") else str(output_content)
        translation_map: dict[str, str] = {}
        rejected = 0
        for line in raw_text.splitlines():
            if not line.strip():
                continue
            try:
                parsed_line = json.loads(line)
            except json.JSONDecodeError:
                parsed_line = None
            custom_id = str(parsed_line.get("custom_id", "")) if isinstance(parsed_line, dict) else ""
            translated_text = self._parse_result_line(parsed_line=parsed_line)
            if custom_id and translated_text:
                translation_map[custom_id] = translated_text
            else:
                # Not a translation: the item stays is_translated=False and falls back to source text.
                rejected += 1
                if rejected <= 20:
                    logger.warning("Batch %s: unusable translation result custom_id=%r", batch_id, custom_id[:128])
        if rejected:
            logger.warning("Batch %s: %s result line(s) rejected as fallbacks", batch_id, rejected)
        return translation_map

    def apply_results(self, *, materialization_job: MaterializationJob, payload: dict, translation_map: dict[str, str]) -> str:
        """Apply completed batch results to i18n tables with partial-failure fallback policy.

        Each item is re-resolved immediately before writing, under the target i18n row lock: the
        current ``TranslationEntry`` for ``(hash(source), lang)`` wins over the (possibly late) batch
        reply, so an operator correction approved after submission is never overwritten. A valid
        reply for a key without an entry becomes its generated entry; failed/malformed/missing replies
        never create one and fall back to the source text. All items sharing a source/language get
        the same value. An entity/language whose source changed since submission is not written.
        """
        replies: dict[tuple[str, str], str] = {}
        item_queryset = TranslationBatchItem.objects.filter(materialization_job=materialization_job).order_by("pk")
        for item in item_queryset:
            translated_text = translation_map.get(item.custom_id)
            if translated_text:
                replies.setdefault((item.lang, item.source_text), translated_text)

        counts = {"translated": 0, "missing": 0, "stale": 0}
        self._materialize_i18n_entities(materialization_job=materialization_job, payload=payload,
                                        replies=replies, counts=counts)
        translated_count, missing_count, stale_count = counts["translated"], counts["missing"], counts["stale"]
        if missing_count == 0 and stale_count == 0:
            materialization_job.mark_completed()
            return materialization_job.status
        if missing_count or stale_count:
            message = (
                f"Batch translation incomplete: {missing_count} required item(s) fell back to source text"
                f"; {stale_count} entity/language row(s) skipped because source changed"
            )
            if translated_count:
                materialization_job.mark_failed_partial(message)
            else:
                materialization_job.mark_failed(message)
            return materialization_job.status
        materialization_job.mark_completed()
        return materialization_job.status

    def _resolve_item(self, *, item: TranslationBatchItem, replies: dict[tuple[str, str], str]) -> bool:
        """Set the item's text by the shared precedence; return True when it is a real translation."""
        from cms.translator.services import current_translation, store_generated_translation

        key = (item.lang, item.source_text)
        entry = current_translation(item.source_text, item.lang)  # Fresh read under the key lock.
        if entry is None and replies.get(key):
            entry = store_generated_translation(text=item.source_text, lang=item.lang, translated=replies[key],
                                                model=runtime_settings()["DEFAULT_TRANSLATION_ENGINE"])
        if entry is not None:
            item.translated_text, item.is_translated = entry.translated, True
        else:
            item.translated_text, item.is_translated = item.source_text, False
        item.save(update_fields=["translated_text", "is_translated", "updated_at"])
        return item.is_translated

    def persist_batch_mapping(self, *, materialization_job: MaterializationJob, nodes: list[TranslatableNode]) -> None:
        """Persist mapping table rows for batch custom ids to local translation targets."""
        TranslationBatchItem.objects.filter(materialization_job=materialization_job).delete()
        TranslationBatchItem.objects.bulk_create(
            [
                TranslationBatchItem(
                    materialization_job=materialization_job,
                    custom_id=node.custom_id,
                    entity=node.entity,
                    lang=node.lang,
                    json_path=node.json_path,
                    source_text=node.source_text,
                )
                for node in nodes
            ]
        )

    def _resolve_instance(self, *, payload: dict) -> WebPage | PageBlock | BlockItem | None:
        instance_type = str(payload.get("instance_type", "")).strip()
        instance_id = int(payload.get("instance_id", 0) or 0)
        if not instance_type or not instance_id:
            return None
        model_map = {"WebPage": WebPage, "PageBlock": PageBlock, "BlockItem": BlockItem}
        model_class = model_map.get(instance_type)
        if model_class is None:
            return None
        return model_class.objects.filter(pk=instance_id).first()

    def _resolve_languages(self, payload: dict) -> list[str]:
        instance = self._resolve_instance(payload=payload)
        from cms.services.render import PageRenderService
        page = PageRenderService().resolve_page(instance) if instance else None
        from cms.services.langs import LanguageResolver
        enabled = LanguageResolver().get_active_languages(page) if page else None
        resolved_languages: list[str] = []
        for lang in payload.get("languages", []):
            normalized = (lang or "").strip().lower()
            if len(normalized) == 2 and normalized.isalpha() and normalized not in resolved_languages and (enabled is None or normalized in enabled):
                resolved_languages.append(normalized)
        return resolved_languages

    def _collect_page_block_nodes(self, *, job_id: int, block: PageBlock, lang: str) -> list[TranslatableNode]:
        nodes = [
            self._build_node(job_id=job_id, entity=f"PageBlock:{block.pk}", lang=lang, path="title", text=block.title),
            self._build_node(job_id=job_id, entity=f"PageBlock:{block.pk}", lang=lang, path="subtitle", text=block.subtitle),
            self._build_node(job_id=job_id, entity=f"PageBlock:{block.pk}", lang=lang, path="text", text=block.text),
        ]
        nodes.extend(self._collect_data_nodes(job_id=job_id, entity=f"PageBlock:{block.pk}", lang=lang, data=block.data))
        return [node for node in nodes if node is not None]

    def _collect_block_item_nodes(self, *, job_id: int, item: BlockItem, lang: str) -> list[TranslatableNode]:
        nodes = [
            self._build_node(job_id=job_id, entity=f"BlockItem:{item.pk}", lang=lang, path="title", text=item.title),
            self._build_node(job_id=job_id, entity=f"BlockItem:{item.pk}", lang=lang, path="subtitle", text=item.subtitle),
            self._build_node(job_id=job_id, entity=f"BlockItem:{item.pk}", lang=lang, path="text", text=item.text),
            self._build_node(job_id=job_id, entity=f"BlockItem:{item.pk}", lang=lang, path="link_text", text=item.link_text),
        ]
        return [node for node in nodes if node is not None]

    def _collect_data_nodes(self, *, job_id: int, entity: str, lang: str, data: Any, path: str = "data") -> list[TranslatableNode]:
        if isinstance(data, dict):
            nodes: list[TranslatableNode] = []
            for key, value in data.items():
                nested_path = f"{path}.{key}"
                if isinstance(value, (dict, list)):
                    nodes.extend(
                        self._collect_data_nodes(
                            job_id=job_id,
                            entity=entity,
                            lang=lang,
                            data=value,
                            path=nested_path,
                        )
                    )
                    continue
                if self._is_translatable_key(key) and isinstance(value, str):
                    node = self._build_node(job_id=job_id, entity=entity, lang=lang, path=nested_path, text=value)
                    if node is not None:
                        nodes.append(node)
            return nodes
        if isinstance(data, list):
            nodes: list[TranslatableNode] = []
            for index, value in enumerate(data):
                nodes.extend(
                    self._collect_data_nodes(job_id=job_id, entity=entity, lang=lang, data=value, path=f"{path}[{index}]")
                )
            return nodes
        return []

    def _build_node(self, *, job_id: int, entity: str, lang: str, path: str, text: str | None) -> TranslatableNode | None:
        source_text = (text or "").strip()
        if not source_text:
            return None
        custom_id = f"job:{job_id}|{entity}|{lang}|{path}"
        return TranslatableNode(custom_id=custom_id, entity=entity, lang=lang, json_path=path, source_text=source_text)

    def _materialize_i18n_entities(self, *, materialization_job: MaterializationJob, payload: dict,
                                   replies: dict[tuple[str, str], str] | None = None,
                                   counts: dict[str, int] | None = None) -> None:
        markdown_renderer = self.materializer.build_block_item_markdown_renderer()
        replies = replies or {}
        counts = counts if counts is not None else {"translated": 0, "missing": 0, "stale": 0}
        item_queryset = TranslationBatchItem.objects.filter(materialization_job=materialization_job).order_by("pk")
        grouped: dict[tuple[str, str], list[TranslationBatchItem]] = {}
        for item in item_queryset:
            grouped.setdefault((item.entity, item.lang), []).append(item)

        from cms.services.i18n_writes import technical_i18n_writes, write_localized_row

        # Finalization writes are technical (#10): changed pages get one bump/rewarm at the end.
        with technical_i18n_writes():
            self._write_i18n_groups(grouped=grouped, materialization_job=materialization_job, replies=replies,
                                    counts=counts, markdown_renderer=markdown_renderer,
                                    write_localized_row=write_localized_row)

    def _write_i18n_groups(self, *, grouped, materialization_job, replies, counts, markdown_renderer,
                           write_localized_row) -> None:
        for (entity, lang), items in grouped.items():
            with transaction.atomic():
                # Lock order shared with approval and sync materialization: dictionary keys, then i18n row.
                lock_translation_keys((item.source_text, item.lang) for item in items)
                if entity.startswith("PageBlock:"):
                    block = PageBlock.objects.filter(pk=int(entity.split(":", 1)[1])).first()
                    if block is None:
                        continue
                    from cms.services.langs import LanguageResolver
                    if lang not in LanguageResolver().get_active_languages(block.page):
                        counts["stale"] += 1
                        continue
                    list(PageBlockI18n.objects.select_for_update().filter(block=block, lang=lang))
                    current = self._collect_page_block_nodes(job_id=materialization_job.pk, block=block, lang=lang)
                    mapping = self._resolve_group(items=items, current=current, replies=replies, counts=counts)
                    if mapping is None:
                        continue
                    defaults = {
                        "title": mapping.get("title", block.title or ""),
                        "subtitle": mapping.get("subtitle", block.subtitle or ""),
                        "text": mapping.get("text", block.text or ""),
                        "data_json": self._apply_data_mapping(source_data=block.data, mapping=mapping),
                    }
                    write_localized_row(PageBlockI18n, parent_field="block", parent=block, lang=lang, values=defaults)
                    from cms.services.translation_freshness import mark_complete
                    mark_complete(block, lang)
                    continue

                if entity.startswith("BlockItem:"):
                    block_item = BlockItem.objects.filter(pk=int(entity.split(":", 1)[1])).first()
                    if block_item is None:
                        continue
                    from cms.services.langs import LanguageResolver
                    if lang not in LanguageResolver().get_active_languages(block_item.block.page):
                        counts["stale"] += 1
                        continue
                    existing = BlockItemI18n.objects.select_for_update().filter(item=block_item, lang=lang).first()
                    current = self._collect_block_item_nodes(job_id=materialization_job.pk, item=block_item, lang=lang)
                    mapping = self._resolve_group(items=items, current=current, replies=replies, counts=counts)
                    if mapping is None:
                        continue
                    text_value = mapping.get("text", block_item.text or "")
                    if existing is not None and existing.text == text_value and (existing.text_html or not text_value.strip()):
                        text_html = existing.text_html  # Derived HTML already matches this text.
                    else:
                        text_html = markdown_renderer(text_value) if (text_value or "").strip() else ""
                    defaults = {
                        "title": mapping.get("title", block_item.title or ""),
                        "subtitle": mapping.get("subtitle", block_item.subtitle or ""),
                        "text": text_value,
                        "text_html": text_html,
                        "link_text": mapping.get("link_text", block_item.link_text or ""),
                    }
                    write_localized_row(BlockItemI18n, parent_field="item", parent=block_item, lang=lang, values=defaults)
                    from cms.services.translation_freshness import mark_complete
                    mark_complete(block_item, lang)

    def _resolve_group(self, *, items: list[TranslationBatchItem], current: list[TranslatableNode],
                       replies: dict[tuple[str, str], str], counts: dict[str, int]) -> dict[str, str] | None:
        """Return path->text for one entity/language, or None when its source changed since submission."""
        submitted = {item.json_path: item.source_text for item in items}
        if submitted != {node.json_path: node.source_text for node in current}:
            counts["stale"] += 1
            logger.warning("Batch %s: skipped stale %s/%s (source changed since submission)",
                           items[0].materialization_job_id, items[0].entity, items[0].lang)
            return None
        mapping: dict[str, str] = {}
        for item in items:
            counts["translated" if self._resolve_item(item=item, replies=replies) else "missing"] += 1
            mapping[item.json_path] = item.translated_text or item.source_text
        return mapping

    def _apply_data_mapping(self, *, source_data: Any, mapping: dict[str, str], path: str = "data") -> Any:
        if isinstance(source_data, dict):
            translated_data: dict[str, Any] = {}
            for key, value in source_data.items():
                nested_path = f"{path}.{key}"
                if isinstance(value, (dict, list)):
                    translated_data[key] = self._apply_data_mapping(source_data=value, mapping=mapping, path=nested_path)
                    continue
                translated_data[key] = mapping.get(nested_path, value)
            return translated_data
        if isinstance(source_data, list):
            return [
                self._apply_data_mapping(source_data=value, mapping=mapping, path=f"{path}[{index}]")
                for index, value in enumerate(source_data)
            ]
        return source_data

    def _is_translatable_key(self, key: str) -> bool:
        if key.endswith("_text"):
            return True
        return key in {"badge_text", "button1_text", "button2_text"}

    @sensitive_variables()
    def _build_openai_client(self):
        try:
            from openai import OpenAI
        except ModuleNotFoundError:
            logger.warning("OpenAI SDK is not installed. Batch mode is unavailable.")
            return None
        try:
            return OpenAI(**client_options())
        except Exception:
            raise RuntimeError("Translator client configuration is invalid.") from None

    def _extract_output_text(self, *, response_body: dict) -> str:
        output_text = response_body.get("output_text")
        if output_text:
            return str(output_text)
        output_nodes = response_body.get("output") or []
        chunks: list[str] = []
        for output_node in output_nodes if isinstance(output_nodes, list) else []:
            pieces = output_node.get("content") if isinstance(output_node, dict) else None
            for piece in pieces if isinstance(pieces, list) else []:
                text = piece.get("text") if isinstance(piece, dict) else None
                if isinstance(text, str) and text:
                    chunks.append(text)
        return "".join(chunks)

    def _parse_result_line(self, *, parsed_line: Any) -> str:
        """Return the translation of one Batch output line, or "" for any error/incomplete/malformed row."""
        if not isinstance(parsed_line, dict) or parsed_line.get("error"):
            return ""
        response = parsed_line.get("response")
        if not isinstance(response, dict) or response.get("status_code") != 200:
            return ""
        response_body = response.get("body")
        if not isinstance(response_body, dict) or response_body.get("error"):
            return ""
        if response_body.get("status", "completed") != "completed":
            return ""
        return self._parse_translated_text(output_text=self._extract_output_text(response_body=response_body))

    def _parse_translated_text(self, *, output_text: str) -> str:
        from cms.translator.services import parse_translated_payload

        translated = parse_translated_payload(output_text)
        return translated.strip() if translated is not None else ""


# The End

