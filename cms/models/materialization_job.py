# -*- coding: utf-8 -*-
"""
Website materialization job model.

Version: 1.0.0
Author: Timur Kady
email: kadyevtr@yandex.com
"""

from __future__ import annotations

from django.db import models
from django.utils import timezone


class MaterializationJob(models.Model):
    """Track asynchronous materialization workflows and their execution status."""

    class EntityType(models.TextChoices):
        """Supported entity types for materialization job source objects."""

        WEBPAGE = "webpage", "WebPage"
        PAGEBLOCK = "pageblock", "PageBlock"
        BLOCKITEM = "blockitem", "BlockItem"

    class Status(models.TextChoices):
        """Lifecycle statuses for a materialization job."""

        PENDING = "pending", "Pending"
        IN_PROGRESS = "in_progress", "In progress"
        WAITING_BATCH = "waiting_batch", "Waiting batch"
        COMPLETED = "completed", "Completed"
        COMPLETED_WITH_WARNINGS = "completed_with_warnings", "Completed with warnings"
        FAILED = "failed", "Failed"
        FAILED_PARTIAL = "failed_partial", "Failed partially"

    entity_type = models.CharField(max_length=32, choices=EntityType.choices)
    entity_id = models.PositiveIntegerField()
    status = models.CharField(max_length=32, choices=Status.choices, default=Status.PENDING)
    error = models.TextField(blank=True, default="")
    started_at = models.DateTimeField(null=True, blank=True)
    finished_at = models.DateTimeField(null=True, blank=True)
    batch_id = models.CharField(max_length=128, null=True, blank=True)
    input_file_id = models.CharField(max_length=128, null=True, blank=True)
    output_file_id = models.CharField(max_length=128, null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        """Configure model ordering and indexes for common admin queries."""

        ordering = ["-created_at"]
        indexes = [
            models.Index(fields=["entity_type", "entity_id"]),
            models.Index(fields=["status", "created_at"]),
        ]

    def __str__(self) -> str:
        """Return compact human-readable representation for admin listings."""
        return f"{self.entity_type}:{self.entity_id} [{self.status}]"

    def mark_in_progress(self) -> None:
        """Switch job status to in progress and set start timestamp."""
        self.status = self.Status.IN_PROGRESS
        self.error = ""
        if self.started_at is None:
            self.started_at = timezone.now()
        self.finished_at = None
        self.save(update_fields=["status", "error", "started_at", "finished_at", "updated_at"])

    def mark_completed(self) -> None:
        """Switch job status to completed and set finish timestamp."""
        now = timezone.now()
        self.status = self.Status.COMPLETED
        if self.started_at is None:
            self.started_at = now
        self.finished_at = now
        self.error = ""
        self.save(update_fields=["status", "error", "started_at", "finished_at", "updated_at"])

    def mark_waiting_batch(
        self,
        *,
        batch_id: str | None = None,
        input_file_id: str | None = None,
    ) -> None:
        """Switch job status to waiting_batch while external provider executes translation."""
        now = timezone.now()
        self.status = self.Status.WAITING_BATCH
        if self.started_at is None:
            self.started_at = now
        self.finished_at = None
        self.error = ""
        self.batch_id = batch_id
        self.input_file_id = input_file_id
        self.save(
            update_fields=[
                "status",
                "error",
                "started_at",
                "finished_at",
                "batch_id",
                "input_file_id",
                "updated_at",
            ]
        )

    def mark_completed_with_warnings(self, warning_message: str) -> None:
        """Switch job status to completed_with_warnings and persist warning details."""
        now = timezone.now()
        self.status = self.Status.COMPLETED_WITH_WARNINGS
        if self.started_at is None:
            self.started_at = now
        self.finished_at = now
        self.error = (warning_message or "")[:4000]
        self.save(update_fields=["status", "error", "started_at", "finished_at", "updated_at"])

    def mark_failed(self, error_message: str) -> None:
        """Switch job status to failed, persist error message, and set finish timestamp."""
        now = timezone.now()
        self.status = self.Status.FAILED
        if self.started_at is None:
            self.started_at = now
        self.finished_at = now
        self.error = (error_message or "")[:4000]
        self.save(update_fields=["status", "error", "started_at", "finished_at", "updated_at"])

    def mark_failed_partial(self, error_message: str) -> None:
        """Switch job status to failed_partial with details when only part of result set succeeded."""
        now = timezone.now()
        self.status = self.Status.FAILED_PARTIAL
        if self.started_at is None:
            self.started_at = now
        self.finished_at = now
        self.error = (error_message or "")[:4000]
        self.save(update_fields=["status", "error", "started_at", "finished_at", "updated_at"])


# The End
