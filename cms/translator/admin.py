# -*- coding: utf-8 -*-
"""
Created on Tue May 27 11:33:18 2025

@author: kadye
"""
from django.contrib import admin
from cms.admin.base import ModelAdmin
from .models import APPROVED_MODEL, TranslationBatchItem, TranslationEntry
from datetime import timedelta
from django.utils.timezone import now


@admin.register(TranslationEntry)
class TranslationEntryAdmin(ModelAdmin):
    editor_fieldsets = (
        ("Translation", {"fields": ("lang", "source_text", "translated")}),
        ("Record", {"fields": ("hash", "model", "created_at", "last_access")}),
    )
    list_display = ("lang", "source_text", "translated",
                    "model", "created_at", "last_access")
    search_fields = ("source_text", "translated")
    list_filter = ("lang", "model", "created_at")
    ordering = ("-last_access",)

    def get_queryset(self, request):
        """
        Extend queryset to annotate translations by age if needed.
        """
        qs = super().get_queryset(request)
        return qs

    # ``model`` is never editable: Admin can neither create nor remove an approval (#49). Approved
    # entries are read-only and undeletable here, including the bulk delete action; only the guarded
    # ``translation_approval`` command approves, and ``refresh --revoke-approval`` removes them.
    readonly_fields = ("model", "created_at", "last_access")

    def has_change_permission(self, request, obj=None):
        if obj is not None and obj.is_approved:
            return False
        return super().has_change_permission(request, obj)

    def has_delete_permission(self, request, obj=None):
        if obj is not None and obj.is_approved:
            return False
        return super().has_delete_permission(request, obj)

    def delete_queryset(self, request, queryset):
        """Bulk delete never removes approved entries, even if a caller bypasses the object check."""
        super().delete_queryset(request, queryset.exclude(model=APPROVED_MODEL))

    actions = ["delete_old_entries"]

    def delete_old_entries(self, request, queryset):
        threshold = now() - timedelta(days=90)
        old_entries = queryset.filter(last_access__lt=threshold).exclude(model=APPROVED_MODEL)
        count = old_entries.count()
        old_entries.delete()
        self.message_user(
            request, f"{count} translation entries older than 90 days were deleted.")
    delete_old_entries.short_description = "Delete non-approved entries not used in the last 90 days"


@admin.register(TranslationBatchItem)
class TranslationBatchItemAdmin(ModelAdmin):
    editor_fieldsets = (
        ("Translation", {"fields": ("lang", "source_text", "translated_text", "is_translated")}),
        ("Batch record", {"fields": ("materialization_job", "custom_id", "entity", "json_path")}),
    )
    """Admin presentation for translation batch mapping records."""

    list_display = (
        "materialization_job",
        "custom_id",
        "entity",
        "lang",
        "json_path",
        "is_translated",
        "updated_at",
    )
    list_filter = ("lang", "is_translated", "created_at")
    search_fields = ("custom_id", "entity", "json_path", "source_text", "translated_text")
