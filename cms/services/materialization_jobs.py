# -*- coding: utf-8 -*-
"""
Website materialization job queue service.

Version: 1.0.0
Author: Timur Kady
email: kadyevtr@yandex.com
"""

from __future__ import annotations

from cms.models import BlockItem, MaterializationJob, PageBlock, WebPage
from cms.tasks import WebsiteTaskDispatcher


class MaterializationJobQueueService:
    """Create and enqueue materialization jobs for Celery worker execution."""

    def __init__(self, *, task_dispatcher: WebsiteTaskDispatcher | None = None) -> None:
        """Initialize queue service with overridable task dispatcher dependency."""
        self.task_dispatcher = task_dispatcher or WebsiteTaskDispatcher()

    def create_job(
        self,
        *,
        instance: WebPage | PageBlock | BlockItem,
        batch_id: str | None = None,
        input_file_id: str | None = None,
        output_file_id: str | None = None,
    ) -> MaterializationJob:
        """Create a pending materialization job linked to a supported entity instance."""
        return MaterializationJob.objects.create(
            entity_type=self._resolve_entity_type(instance),
            entity_id=instance.pk,
            status=MaterializationJob.Status.PENDING,
            batch_id=batch_id,
            input_file_id=input_file_id,
            output_file_id=output_file_id,
        )

    def enqueue_job(self, *, job: MaterializationJob, payload: dict) -> None:
        """Dispatch Celery task for materialization using created job identifier."""
        self.task_dispatcher.enqueue_page_content_change(payload=payload, job_id=job.pk)

    def create_and_enqueue(
        self,
        *,
        instance: WebPage | PageBlock | BlockItem,
        payload: dict,
        batch_id: str | None = None,
        input_file_id: str | None = None,
        output_file_id: str | None = None,
    ) -> MaterializationJob:
        """Create a pending job and enqueue Celery execution with the generated job id."""
        job = self.create_job(
            instance=instance,
            batch_id=batch_id,
            input_file_id=input_file_id,
            output_file_id=output_file_id,
        )
        self.enqueue_job(job=job, payload=payload)
        return job

    def resolve_latest_status_for_page_block(self, *, page_block_id: int) -> str:
        """Return latest materialization status label for a page block entity."""
        latest_job = (
            MaterializationJob.objects.filter(
                entity_type=MaterializationJob.EntityType.PAGEBLOCK,
                entity_id=page_block_id,
            )
            .order_by("-created_at")
            .first()
        )
        if latest_job is None:
            return "—"
        return latest_job.get_status_display()

    def _resolve_entity_type(self, instance: WebPage | PageBlock | BlockItem) -> str:
        if isinstance(instance, WebPage):
            return MaterializationJob.EntityType.WEBPAGE
        if isinstance(instance, PageBlock):
            return MaterializationJob.EntityType.PAGEBLOCK
        return MaterializationJob.EntityType.BLOCKITEM


# The End
