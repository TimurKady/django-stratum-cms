# -*- coding: utf-8 -*-
"""
Website page render orchestration service.

Version: 1.0.0
Author: Timur Kady
email: kadyevtr@yandex.com
"""

from __future__ import annotations

from collections.abc import Iterable
from hashlib import sha256
import logging
from uuid import uuid4

from django.core.cache import cache
from django.http import HttpRequest

from cms.translator.utils import translate as translate_text
from cms.cache import PageCacheKeyManager
from cms.models import BlockItem, BlockItemI18n, PageBlock, PageBlockI18n, WebPage
from cms.services.cache_policy import WebsitePageCachePolicy
from cms.services.i18n_materializer import I18nMaterializer
from cms.services.langs import LanguageResolver
from cms.services.i18n_writes import technical_i18n_writes
from cms.services.materialization_jobs import MaterializationJobQueueService
from cms.tasks import WebsiteTaskDispatcher

logger = logging.getLogger(__name__)


class PageRenderService:
    """Orchestrate page content materialization, revision bumping, and i18n rebuilds."""

    def __init__(
        self,
        *,
        materializer: I18nMaterializer | None = None,
        language_resolver: LanguageResolver | None = None,
        lock_ttl_seconds: int = 30,
        task_dispatcher: WebsiteTaskDispatcher | None = None,
        materialization_job_queue_service: MaterializationJobQueueService | None = None,
    ) -> None:
        """Initialize service dependencies for page render orchestration."""
        self.materializer = materializer or I18nMaterializer()
        self.language_resolver = language_resolver or LanguageResolver()
        self.lock_ttl_seconds = lock_ttl_seconds
        self.change_lock_ttl_seconds = 5
        self.materialization_lock_ttl_seconds = lock_ttl_seconds
        self.rebuild_pending_ttl_seconds = 60 * 60
        # No expiry: under a full cache with volatile-lru eviction (TR-1) an expiring marker would be
        # evicted first and turn every queued duplicate into a full run again. One small key per
        # page and language set.
        self.rebuild_done_ttl_seconds = None
        self.task_dispatcher = task_dispatcher or WebsiteTaskDispatcher()
        self.materialization_job_queue_service = materialization_job_queue_service or MaterializationJobQueueService()
        self.cache_policy = WebsitePageCachePolicy()

    def bump_page_revision(self, page: WebPage) -> None:
        """Increment page render revision by one in a cache-safe way."""
        PageCacheKeyManager.bump_render_revision(page)

    def handle_page_content_change(
        self,
        instance: WebPage | PageBlock | BlockItem,
        languages: Iterable[str] | None = None,
        *,
        include_materialization: bool = True,
    ) -> None:
        """Run request-safe stage and enqueue heavy content processing for worker execution."""
        if not self.acquire_change_lock(instance):
            return

        page = self.resolve_page(instance)
        if page is None:
            return

        target_languages = self._resolve_languages(languages, page=page)
        self.bump_page_revision(page)
        self.enqueue_page_content_change(
            instance=instance,
            page=page,
            languages=target_languages,
            include_materialization=include_materialization,
        )
        if not self._is_page_cache_allowed(page=page, languages=target_languages):
            return
        self.rebuild_for_languages(page=page, languages=target_languages)

    def handle_i18n_content_change(
        self,
        instance: PageBlockI18n | BlockItemI18n,
        languages: Iterable[str] | None = None,
    ) -> None:
        """Publish an editorial translation edit: bump the revision and refresh the public HTML.

        The edited row is what should be shown, so nothing is rematerialized or translated here: a
        rebuild would overwrite the edit and, for technical writes, start the next rebuild (#10).
        """
        if not self.acquire_change_lock_for_instance(instance):
            return

        page = self.resolve_page_from_i18n(instance)
        if page is None:
            return

        target_languages = self._resolve_languages(languages or [getattr(instance, "lang", "")], page=page)
        self.bump_page_revision(page)
        if not self._is_page_cache_allowed(page=page, languages=target_languages or None):
            return
        self.task_dispatcher.enqueue_page_rewarm(page_id=page.pk)

    def materialize_entity(
        self,
        instance: WebPage | PageBlock | BlockItem,
        languages: Iterable[str],
        translation_failures: list[dict] | None = None,
    ) -> None:
        """Materialize only the changed website entity for the given languages."""
        from cms.translator.config import runtime_settings
        if not runtime_settings()["TRANSLATOR_AUTOMATIC_ENABLED"]:
            return
        normalized_languages = self._resolve_languages(languages, page=self.resolve_page(instance))
        if isinstance(instance, WebPage):
            self._materialize_page_content(
                page=instance,
                languages=normalized_languages,
                translation_failures=translation_failures,
            )
            return

        markdown_renderer = self.materializer.build_block_item_markdown_renderer()
        if isinstance(instance, PageBlock):
            self.materializer.materialize_block(
                instance,
                normalized_languages,
                translate_text,
                translation_failures=translation_failures,
            )
            for block_item in instance.items.all():
                self.materializer.materialize_item(
                    block_item,
                    normalized_languages,
                    translate_text,
                    markdown_renderer,
                    translation_failures=translation_failures,
                )
            return

        if isinstance(instance, BlockItem):
            self.materializer.materialize_item(
                instance,
                normalized_languages,
                translate_text,
                markdown_renderer,
                translation_failures=translation_failures,
            )

    def acquire_change_lock(self, instance: WebPage | PageBlock | BlockItem) -> bool:
        """Acquire a short-lived lock to deduplicate concurrent admin and signal processing."""
        return self.acquire_change_lock_for_instance(instance)

    def acquire_change_lock_for_instance(self, instance: object) -> bool:
        """Acquire a lock by model identity to avoid recursive or duplicate orchestration."""
        lock_key = self._build_change_lock_key(instance)
        if lock_key is None:
            return True
        return cache.add(lock_key, "1", timeout=self.change_lock_ttl_seconds)

    def rebuild_for_languages(self, page: WebPage, languages: Iterable[str]) -> bool:
        """Schedule an asynchronous localized rebuild for the given language list."""
        normalized_languages = tuple(self._resolve_languages(languages, page=page))
        if not normalized_languages:
            return False

        if page.pk is None:
            return False

        lock_key = self._build_rebuild_lock_key(page_id=page.pk, languages=normalized_languages)
        if not cache.add(lock_key, "1", timeout=self.lock_ttl_seconds):
            # A rebuild is already queued or running: let it run once more instead of queueing a
            # duplicate, so a change made during that run is not lost (#10).
            cache.set(self._build_rebuild_pending_key(page_id=page.pk, languages=normalized_languages), "1",
                      timeout=self.rebuild_pending_ttl_seconds)
            return False

        self.task_dispatcher.enqueue_page_rebuild(page_id=page.pk, languages=list(normalized_languages))
        return True

    def process_rebuild_task(self, page_id: int, languages: Iterable[str]) -> None:
        """Perform localized rebuild from background task context and release cache locks.

        Idempotent per page, languages and render revision (#10): a queued duplicate of a rebuild
        that already completed for the current revision returns at once. Materialized rows are
        technical writes: unchanged rows are not saved, and a real change bumps the revision once
        before the HTML is rebuilt. The run releases only its own materialization lock and runs
        again when a rebuild was requested while it was busy.
        """
        page = self._get_page_by_id(page_id)
        normalized_languages = tuple(self._resolve_languages(languages, page=page))
        if not normalized_languages:
            self._release_rebuild_locks(page_id=page_id, languages=tuple(languages))
            return

        if page is None:
            self._release_rebuild_locks(page_id=page_id, languages=normalized_languages)
            return

        start_rev = page.render_rev
        done_key = self._build_rebuild_done_key(page_id=page_id, languages=normalized_languages)
        if cache.get(done_key) == start_rev:
            self._finish_rebuild(page=page, languages=normalized_languages, requested=tuple(languages), token=None)
            return

        token = uuid4().hex
        materialization_lock_key = self._build_materialization_lock_key(page_id=page_id, languages=normalized_languages)
        cache.set(materialization_lock_key, token, timeout=self.materialization_lock_ttl_seconds)
        try:
            with technical_i18n_writes(publish=False) as scope:
                self._materialize_page_content(page=page, languages=list(normalized_languages))
            done_rev = start_rev
            if scope.rows:
                self.bump_page_revision(page)
                current_rev = WebPage.objects.filter(pk=page_id).values_list("render_rev", flat=True).first()
                if current_rev == start_rev + 1:
                    done_rev = current_rev  # Only this run's bump happened meanwhile.
            from cms.services.cache_builder import WebPageCacheBuilder
            WebPageCacheBuilder().rebuild_cache(page, normalized_languages)
            cache.set(done_key, done_rev, timeout=self.rebuild_done_ttl_seconds)
        finally:
            self._finish_rebuild(page=page, languages=normalized_languages, requested=tuple(languages), token=token)

    def _finish_rebuild(self, *, page: WebPage, languages: tuple[str, ...], requested: tuple[str, ...],
                        token: str | None) -> None:
        """Release this run's locks and honour a rebuild requested while it was running."""
        if token is not None:
            lock_key = self._build_materialization_lock_key(page_id=page.pk, languages=languages)
            if cache.get(lock_key) == token:
                cache.delete(lock_key)
        cache.delete(self._build_rebuild_lock_key(page_id=page.pk, languages=languages))
        if requested and tuple(requested) != languages:
            cache.delete(self._build_rebuild_lock_key(page_id=page.pk, languages=tuple(requested)))
        pending_key = self._build_rebuild_pending_key(page_id=page.pk, languages=languages)
        if cache.get(pending_key):
            cache.delete(pending_key)
            self.rebuild_for_languages(page=page, languages=languages)


    def enqueue_page_content_change(
        self,
        *,
        instance: WebPage | PageBlock | BlockItem,
        page: WebPage,
        languages: Iterable[str],
        include_materialization: bool,
    ) -> None:
        """Enqueue heavy content materialization/translation to background worker."""
        payload = self._build_page_content_change_payload(
            instance=instance,
            page=page,
            languages=languages,
            include_materialization=include_materialization,
        )
        if payload is None:
            return
        self.materialization_job_queue_service.create_and_enqueue(instance=instance, payload=payload)

    def process_page_content_change_task(self, payload: dict) -> None:
        """Execute heavy page-content processing in worker context only."""
        page_id = int(payload.get("page_id", 0) or 0)
        if not page_id:
            return {"failures": [], "required": set()}

        normalized_languages = tuple(self._resolve_languages(payload.get("languages"), page=self._get_page_by_id(page_id)))
        if not normalized_languages:
            return {"failures": [], "required": set()}

        include_materialization = bool(payload.get("include_materialization", True))
        if include_materialization:
            instance = self._resolve_content_instance(payload=payload)
            if instance is not None:
                translation_failures: list[dict] = []
                self.materializer.translation_requirements = set()
                with technical_i18n_writes():
                    self.materialize_entity(
                        instance=instance,
                        languages=normalized_languages,
                        translation_failures=translation_failures,
                    )
                self._log_translation_failures(payload=payload, translation_failures=translation_failures)
                return {
                    "failures": translation_failures,
                    "required": self.materializer.translation_requirements,
                }
        return {"failures": [], "required": set()}

    def is_materialization_in_progress(self, page: WebPage, languages: Iterable[str]) -> bool:
        """Return True when a page i18n materialization is already running for languages."""
        normalized_languages = tuple(self._resolve_languages(languages, page=page))
        lock_key = self._build_materialization_lock_key(page_id=page.pk, languages=normalized_languages)
        return bool(cache.get(lock_key))

    def _materialize_page_content(
        self,
        page: WebPage,
        languages: list[str],
        translation_failures: list[dict] | None = None,
    ) -> None:
        from cms.translator.config import runtime_settings
        if not runtime_settings()["TRANSLATOR_AUTOMATIC_ENABLED"]:
            return
        markdown_renderer = self.materializer.build_block_item_markdown_renderer()
        page_blocks = PageBlock.objects.filter(page=page).prefetch_related("items")
        for page_block in page_blocks:
            self.materializer.materialize_block(
                page_block,
                languages,
                translate_text,
                translation_failures=translation_failures,
            )
            for block_item in page_block.items.all():
                self.materializer.materialize_item(
                    block_item,
                    languages,
                    translate_text,
                    markdown_renderer,
                    translation_failures=translation_failures,
                )

    def _log_translation_failures(self, *, payload: dict, translation_failures: list[dict]) -> None:
        """Log translation fallback context for asynchronous materialization jobs."""
        if not translation_failures:
            return
        logger.warning(
            "Translation fallback used during materialization. entity_type=%s entity_id=%s failures=%s",
            payload.get("entity_type", ""),
            payload.get("entity_id", ""),
            translation_failures,
        )

    def _resolve_languages(self, languages: Iterable[str] | None, *, page=None) -> list[str]:
        if page is not None:
            active = self.language_resolver.get_active_languages(page)
            if languages is None:
                return active
            return [code for code in self._resolve_languages(languages) if code in active]
        if languages is None:
            return self.language_resolver.get_active_languages()

        unique_languages = []
        for language in languages:
            normalized_language = (language or "").strip().lower()
            if len(normalized_language) != 2 or not normalized_language.isalpha():
                continue
            if normalized_language in unique_languages:
                continue
            unique_languages.append(normalized_language)
        if unique_languages:
            return unique_languages
        return self.language_resolver.get_active_languages()

    def resolve_page(self, instance: WebPage | PageBlock | BlockItem) -> WebPage | None:
        """Resolve a page instance from any supported website content entity."""
        if isinstance(instance, WebPage):
            return instance

        if isinstance(instance, PageBlock):
            page_id = getattr(instance, "page_id", None)
            if page_id is None:
                return None
            return self._get_page_by_id(page_id)

        block_id = getattr(instance, "block_id", None)
        if block_id:
            page_id = PageBlock.objects.filter(pk=block_id).values_list("page_id", flat=True).first()
            if not page_id:
                return None
            return self._get_page_by_id(page_id)

        try:
            block = getattr(instance, "block")
        except PageBlock.DoesNotExist:
            return None

        if block is not None and getattr(block, "page_id", None):
            return self._get_page_by_id(block.page_id)

        block_id = getattr(block, "pk", None)
        if not block_id:
            return None
        page_id = PageBlock.objects.filter(pk=block_id).values_list("page_id", flat=True).first()
        if not page_id:
            return None
        return self._get_page_by_id(page_id)

    def resolve_page_from_i18n(self, instance: PageBlockI18n | BlockItemI18n) -> WebPage | None:
        """Resolve a page from a localized website content entity."""
        if isinstance(instance, PageBlockI18n):
            block_id = getattr(instance, "block_id", None)
            if not block_id:
                return None
            page_id = PageBlock.objects.filter(pk=block_id).values_list("page_id", flat=True).first()
            if not page_id:
                return None
            return self._get_page_by_id(page_id)

        item_id = getattr(instance, "item_id", None)
        if not item_id:
            return None
        page_id = (
            BlockItem.objects.filter(pk=item_id)
            .values_list("block__page_id", flat=True)
            .first()
        )
        if not page_id:
            return None
        return self._get_page_by_id(page_id)

    def _get_page_by_id(self, page_id: int) -> WebPage | None:
        return WebPage.objects.filter(pk=page_id).first()

    def _build_rebuild_lock_key(self, page_id: int, languages: tuple[str, ...]) -> str:
        language_token = ",".join(sorted(languages))
        return f"website:page-render-service:rebuild:{page_id}:{language_token}"


    def _build_materialization_lock_key(self, page_id: int, languages: tuple[str, ...]) -> str:
        language_token = ",".join(sorted(languages))
        return f"website:page-render-service:materialization:{page_id}:{language_token}"

    def _build_rebuild_pending_key(self, page_id: int, languages: tuple[str, ...]) -> str:
        language_token = ",".join(sorted(languages))
        return f"website:page-render-service:rebuild-pending:{page_id}:{language_token}"

    def _build_rebuild_done_key(self, page_id: int, languages: tuple[str, ...]) -> str:
        language_token = ",".join(sorted(languages))
        return f"website:page-render-service:rebuild-done:{page_id}:{language_token}"

    def _build_change_lock_key(self, instance: object) -> str | None:
        instance_id = getattr(instance, "pk", None)
        if not instance_id:
            return None
        # Distinct changes (including A -> B -> A) must not suppress each other.
        # Duplicate callbacks within a change/transaction share its transient token.
        change_event = getattr(instance, "_cms_change_event", None)
        if change_event:
            return f"website:page-render-service:change:{instance.__class__.__name__}:{instance_id}:{change_event}"
        fields = [(field.attname, field.value_to_string(instance)) for field in instance._meta.concrete_fields
                  if field.editable and not field.primary_key and not getattr(field, "auto_now", False) and not getattr(field, "auto_now_add", False)]
        state = sha256(repr(fields).encode("utf8")).hexdigest()[:24]
        return f"website:page-render-service:change:{instance.__class__.__name__}:{instance_id}:{state}"

    def _build_page_content_change_payload(
        self,
        *,
        instance: WebPage | PageBlock | BlockItem,
        page: WebPage,
        languages: Iterable[str],
        include_materialization: bool,
    ) -> dict | None:
        instance_id = getattr(instance, "pk", None)
        if not instance_id:
            return None
        if not getattr(page, "pk", None):
            return None
        return {
            "instance_type": instance.__class__.__name__,
            "instance_id": int(instance_id),
            "page_id": int(page.pk),
            "languages": list(self._resolve_languages(languages, page=page)),
            "include_materialization": include_materialization,
        }

    def _resolve_content_instance(self, *, payload: dict) -> WebPage | PageBlock | BlockItem | None:
        instance_type = str(payload.get("instance_type", "")).strip()
        instance_id = int(payload.get("instance_id", 0) or 0)
        if not instance_type or not instance_id:
            return None

        model_map = {
            "WebPage": WebPage,
            "PageBlock": PageBlock,
            "BlockItem": BlockItem,
        }
        model_class = model_map.get(instance_type)
        if model_class is None:
            return None
        return model_class.objects.filter(pk=instance_id).first()

    def _is_page_cache_allowed(self, page: WebPage, languages: Iterable[str]) -> bool:
        normalized_languages = tuple(self._resolve_languages(languages, page=page))
        if not normalized_languages:
            return False

        policy_request = HttpRequest()
        policy_request.path = page.get_absolute_url()
        return self.cache_policy.is_cache_allowed(page=page, request=policy_request, lang=normalized_languages[0])

    def _release_rebuild_locks(self, page_id: int, languages: tuple[str, ...]) -> None:
        """Release rebuild and materialization locks for the provided page and languages."""
        cache.delete(self._build_materialization_lock_key(page_id=page_id, languages=languages))
        cache.delete(self._build_rebuild_lock_key(page_id=page_id, languages=languages))


# The End
