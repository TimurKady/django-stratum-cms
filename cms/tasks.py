# -*- coding: utf-8 -*-
"""
Website Celery tasks

Version: 1.0.0
Author: Timur Kady
email: kadyevtr@yandex.com
"""

from __future__ import annotations

import os
import logging

from dataclasses import dataclass

from celery import shared_task # pyright: ignore[reportMissingImports]
from django.conf import settings

logger = logging.getLogger(__name__)


def _transient_errors() -> tuple[type[BaseException], ...]:
    """Errors a later attempt can cure: database, network, broker/cache connection."""
    from django.db import InterfaceError, OperationalError
    errors: list[type[BaseException]] = [OperationalError, InterfaceError, OSError]
    try:
        from redis.exceptions import ConnectionError as RedisConnectionError, TimeoutError as RedisTimeoutError
    except ImportError:
        pass
    else:
        errors += [RedisConnectionError, RedisTimeoutError]
    return tuple(errors)


# Page rendering fails the same way on every attempt for configuration errors (for example a
# missing static manifest): retrying those only multiplies the log, so only transient errors retry.
TRANSIENT_ERRORS = _transient_errors()


@dataclass(frozen=True)
class WebsiteTaskDispatchContext:
    """Store runtime flags that drive task dispatch strategy selection."""

    always_eager: bool
    force_sync: bool


class WebsiteTaskDispatchBackend:
    """Base backend contract for website task dispatch implementations."""

    def dispatch_page_rebuild(self, page_id: int, languages: list[str]) -> None:
        """Dispatch page rebuild workflow using backend-specific strategy."""
        raise NotImplementedError

    def dispatch_page_content_change(self, payload: dict, job_id: int | None = None) -> None:
        """Dispatch heavy page-content materialization workflow using backend-specific strategy."""
        raise NotImplementedError

    def dispatch_page_rewarm(self, page_id: int) -> None:
        """Dispatch a public HTML refresh that never materializes or translates content."""
        raise NotImplementedError


class CeleryWebsiteTaskDispatchBackend(WebsiteTaskDispatchBackend):
    """Dispatch website workflows through Celery tasks."""

    def dispatch_page_rebuild(self, page_id: int, languages: list[str]) -> None:
        """Queue page rebuild with Celery delay API."""
        rebuild_page_i18n.delay(page_id=page_id, languages=languages)

    def dispatch_page_content_change(self, payload: dict, job_id: int | None = None) -> None:
        """Queue heavy content-change processing with Celery delay API."""
        process_page_content_change.delay(payload=payload, job_id=job_id)

    def dispatch_page_rewarm(self, page_id: int) -> None:
        """Queue public HTML refresh with Celery delay API."""
        rewarm_public_page.delay(page_id=page_id)


class InlineWebsiteTaskDispatchBackend(WebsiteTaskDispatchBackend):
    """Execute website workflows synchronously in-process for tests/eager mode."""

    def dispatch_page_rebuild(self, page_id: int, languages: list[str]) -> None:
        """Run page rebuild task body immediately without broker dependency."""
        rebuild_page_i18n(page_id=page_id, languages=languages)

    def dispatch_page_content_change(self, payload: dict, job_id: int | None = None) -> None:
        """Run heavy content-change processing immediately without broker dependency."""
        process_page_content_change(payload=payload, job_id=job_id)

    def dispatch_page_rewarm(self, page_id: int) -> None:
        """Refresh public HTML immediately without broker dependency."""
        rewarm_public_page(page_id=page_id)


class WebsiteTaskDispatcher:
    """Dispatch background tasks for website rebuild workflows."""

    TEST_SYNC_ENV_FLAG = "WEBSITE_TASK_DISPATCH_FORCE_SYNC"

    def __init__(self, *, backend: WebsiteTaskDispatchBackend | None = None) -> None:
        """Create dispatcher with overridable backend for test isolation."""
        self.backend = backend or self._build_backend()

    def enqueue_page_rebuild(self, page_id: int, languages: list[str]) -> None:
        """Queue asynchronous i18n page rebuild in worker context."""
        self.backend.dispatch_page_rebuild(page_id=page_id, languages=languages)

    def enqueue_page_content_change(self, payload: dict, job_id: int | None = None) -> None:
        """Queue asynchronous heavy content-change processing in worker context."""
        self.backend.dispatch_page_content_change(payload=payload, job_id=job_id)

    def enqueue_page_rewarm(self, page_id: int) -> None:
        """Queue a public HTML refresh of one page (no materialization, no translation)."""
        self.backend.dispatch_page_rewarm(page_id=page_id)

    def _build_backend(self) -> WebsiteTaskDispatchBackend:
        """Resolve default dispatch backend from runtime settings and environment."""
        context = self._build_context()
        if context.always_eager or context.force_sync:
            return InlineWebsiteTaskDispatchBackend()
        return CeleryWebsiteTaskDispatchBackend()

    def _build_context(self) -> WebsiteTaskDispatchContext:
        """Build task dispatch context from Django settings and environment flags."""
        always_eager = self._parse_runtime_bool(getattr(settings, "CELERY_TASK_ALWAYS_EAGER", False))
        force_sync = self._parse_runtime_bool(os.getenv(self.TEST_SYNC_ENV_FLAG, False))
        return WebsiteTaskDispatchContext(always_eager=always_eager, force_sync=force_sync)

    @staticmethod
    def _parse_runtime_bool(value: object) -> bool:
        """Normalize runtime setting/env flag values into deterministic booleans."""
        if isinstance(value, bool):
            return value
        if value is None:
            return False
        if isinstance(value, str):
            return value.strip().lower() in {"1", "true", "yes", "on"}
        return bool(value)


@shared_task(bind=True, autoretry_for=TRANSIENT_ERRORS, retry_backoff=True, max_retries=5)
def rewarm_public_page(self, page_id: int) -> None:
    """Refresh public HTML only; configuration changes never translate content."""
    from cms.models import WebPage
    from cms.services.cache_builder import WebPageCacheBuilder
    from cms.services.langs import LanguageResolver
    page = WebPage.objects.filter(pk=page_id).first()
    if page:
        WebPageCacheBuilder().rebuild_cache(page, LanguageResolver().get_active_languages(page))


@shared_task(bind=True, autoretry_for=TRANSIENT_ERRORS, retry_backoff=True, max_retries=5)
def rebuild_page_i18n(self, page_id: int, languages: list[str]) -> None:
    """Perform i18n materialization for a page in a background worker."""
    from cms.services.render import PageRenderService

    PageRenderService().process_rebuild_task(page_id=page_id, languages=languages)


@shared_task(bind=True, autoretry_for=(Exception,), retry_backoff=True, max_retries=5)
def process_page_content_change(self, payload: dict, job_id: int | None = None) -> None:
    """Perform heavy page-content materialization/translation in a background worker."""
    from cms.translator.batch import TranslationBatchOrchestrator
    from cms.models import MaterializationJob
    from cms.services.render import PageRenderService

    materialization_job = None
    if job_id:
        materialization_job = MaterializationJob.objects.filter(pk=job_id).first()
    if materialization_job is not None:
        materialization_job.mark_in_progress()

    try:
        from cms.translator.config import runtime_settings
        config = runtime_settings()
        if not config["TRANSLATOR_AUTOMATIC_ENABLED"]:
            if materialization_job is not None:
                materialization_job.mark_completed_with_warnings("Automatic translation is disabled; existing translations were preserved.")
            return
        translation_mode = str(config["WEBSITE_TRANSLATION_MODE"]).strip().lower()
        if translation_mode == "batch" and config["TRANSLATOR_AUTOMATIC_ENABLED"]:
            if materialization_job is None:
                raise ValueError("Batch mode requires materialization job id")
            batch_orchestrator = TranslationBatchOrchestrator()
            batch_id, input_file_id = batch_orchestrator.submit_job(
                materialization_job=materialization_job,
                payload=payload,
            )
            if batch_id:
                materialization_job.mark_waiting_batch(batch_id=batch_id, input_file_id=input_file_id)
                return
            if materialization_job.status in {
                MaterializationJob.Status.COMPLETED,
                MaterializationJob.Status.COMPLETED_WITH_WARNINGS,
            }:
                return  # Every node reused an existing TranslationEntry: no provider batch needed (#49).
            raise ValueError("Unable to submit translation batch")

        result = PageRenderService().process_page_content_change_task(payload=payload)
        if materialization_job is not None:
            failures = result["failures"]
            if failures:
                from cms.translator.models import TranslationEntry

                failed_keys = {
                    (failure.get("lang", ""), failure.get("source_hash", ""))
                    for failure in failures
                }
                resolved_keys = set(TranslationEntry.objects.filter(
                    lang__in={lang for lang, _source_hash in failed_keys},
                    hash__in={source_hash for _lang, source_hash in failed_keys},
                ).values_list("lang", "hash"))
                resolved_keys &= failed_keys
                unresolved = failed_keys - resolved_keys
                required_count = len(result["required"])
                failed_count = len(unresolved)
                examples = "; ".join(
                    f"{failure.get('entity', '')} {failure.get('path', '')} ({failure.get('error_type', 'translation_error')})"
                    for failure in failures
                    if (failure.get("lang", ""), failure.get("source_hash", "")) in unresolved
                )
                examples = "; ".join(dict.fromkeys(examples.split("; ")))[:800]
                if unresolved:
                    message = f"Translation failed for {failed_count} of {required_count} required items: {examples}"
                    if required_count and failed_count >= required_count:
                        materialization_job.mark_failed(message)
                    else:
                        materialization_job.mark_failed_partial(message)
                else:
                    materialization_job.mark_completed()
            else:
                materialization_job.mark_completed()
    except Exception as exc:
        if materialization_job is not None:
            materialization_job.mark_failed("Content processing failed (" + type(exc).__name__ + ").")
        raise RuntimeError("Content processing failed.") from None


@shared_task(bind=True, autoretry_for=(Exception,), retry_backoff=True, max_retries=5)
def poll_waiting_translation_batches(self) -> None:
    """Poll translation provider batches for waiting jobs and finalize materialization statuses."""
    from cms.translator.batch import TranslationBatchOrchestrator
    from cms.models import MaterializationJob

    batch_orchestrator = TranslationBatchOrchestrator()
    waiting_jobs = MaterializationJob.objects.filter(status=MaterializationJob.Status.WAITING_BATCH).order_by("created_at")
    for waiting_job in waiting_jobs:
        instance_type_map = {
            MaterializationJob.EntityType.WEBPAGE: "WebPage",
            MaterializationJob.EntityType.PAGEBLOCK: "PageBlock",
            MaterializationJob.EntityType.BLOCKITEM: "BlockItem",
        }
        payload = {
            "instance_type": instance_type_map.get(waiting_job.entity_type, ""),
            "instance_id": waiting_job.entity_id,
            "languages": list(
                waiting_job.translation_batch_items.values_list("lang", flat=True).distinct()
            ),
        }
        try:
            batch_orchestrator.sync_batch_result(materialization_job=waiting_job, payload=payload)
        except Exception:
            raise RuntimeError("Translation batch polling failed; verify provider configuration and access.") from None


# The End
