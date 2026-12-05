# -*- coding: utf-8 -*-
"""
Website materialization job admin registration.

Version: 1.0.0
Author: Timur Kady
email: kadyevtr@yandex.com
"""

from __future__ import annotations

from django.contrib import admin

from cms.models import MaterializationJob
from .base import ModelAdmin


@admin.register(MaterializationJob)
class MaterializationJobAdmin(ModelAdmin):
    """Admin presentation for asynchronous materialization jobs."""

    list_display = (
        "id",
        "entity_type",
        "entity_id",
        "status",
        "batch_id",
        "input_file_id",
        "output_file_id",
        "started_at",
        "finished_at",
        "created_at",
    )
    list_filter = ("status", "entity_type", "created_at")
    search_fields = ("id", "entity_id", "batch_id", "error")
    editor_fieldsets = (
        ("Job", {"fields": ("entity_type", "entity_id", "status", "error")}),
        ("Provider files", {"fields": ("batch_id", "input_file_id", "output_file_id")}),
        ("Dates", {"fields": ("started_at", "finished_at", "created_at", "updated_at")}),
    )
    readonly_fields = (
        "entity_type",
        "entity_id",
        "status",
        "error",
        "batch_id",
        "input_file_id",
        "output_file_id",
        "started_at",
        "finished_at",
        "created_at",
        "updated_at",
    )


# The End

