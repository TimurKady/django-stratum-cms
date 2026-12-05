# -*- coding: utf-8 -*-
"""
Web Site Pages Admin Models

Version: 1.0.0
Author: Timur Kady
email: kadyevtr@yandex.com
"""

from __future__ import annotations

from django.contrib import admin
from import_export import resources
from .base import ImportExportModelAdmin, ModelAdmin, StackedInline
from cms.editor.content import ContentEditorMixin

from ..forms import PageBlockForm, BlockItemEditorForm
from ..models import BlockItem, BlockItemI18n, PageBlock, PageBlockI18n, WebPage
from ..services.materialization_jobs import MaterializationJobQueueService


class PageContentRebuildAdminMixin:
    """Provide shared admin helpers for page content entities."""

    def __init__(self, *args, **kwargs):
        """Initialize shared services used by page content admin classes."""
        super().__init__(*args, **kwargs)
        self.materialization_job_queue_service = MaterializationJobQueueService()


class BlockItemResource(resources.ModelResource):
    """Import-export resource for BlockItem."""

    class Meta:
        model = BlockItem


class PageBlockResource(resources.ModelResource):
    """Import-export resource for PageBlock."""

    class Meta:
        model = PageBlock


class BlockItemInline(StackedInline):
    """Inline BlockItem for PageBlock Admin."""

    model = BlockItem
    form = BlockItemEditorForm
    fieldsets = [
        (None,  {
            "fields": (("position", "is_active",), ("title", "subtitle"), "text", ("icon", "image",), ("link", "link_text",))
        }),
    ]
    ordering = ("position",)
    extra = 0


@admin.register(BlockItem)
class BlockItemAdmin(ContentEditorMixin, PageContentRebuildAdminMixin, ImportExportModelAdmin):
    """BlockItem Admin Model."""

    resource_class = BlockItemResource
    form = BlockItemEditorForm
    list_display = ("block", "position", "is_active", "title",)
    list_filter = ("block", "is_active",)
    exclude = ("text_html",)
    search_fields = ("title", "text", "link", "link_text",)
    editor_fieldsets = (
        ("Content", {"fields": ("block", "position", "is_active", "title", "subtitle", "text")}),
        ("Links and image", {"fields": ("icon", "image", "link", "link_text")}),
    )


@admin.register(PageBlock)
class PageBlockAdmin(ContentEditorMixin, PageContentRebuildAdminMixin, ImportExportModelAdmin):
    """PageBlock Admin Model."""

    resource_class = PageBlockResource
    list_display = ("title", "page", "template", "position", "is_active", "materialization_status")
    search_fields = ("template", "title", "subtitle")
    ordering = ("page", "position")
    form = PageBlockForm
    inlines = [BlockItemInline]
    editor_fieldsets = (
        ("Content", {"fields": ("page", "template", "position", "is_active", "title", "subtitle", "text")}),
        ("Block data", {"fields": ("data",)}),
    )

    @admin.display(description="Materialization")
    def materialization_status(self, obj: PageBlock) -> str:
        """Render latest materialization job status for the selected page block."""
        return self.materialization_job_queue_service.resolve_latest_status_for_page_block(page_block_id=obj.pk)

    class Media:
        js = ("admin/flatjson_block_related_modal.js",)

    def formfield_for_foreignkey(self, db_field, request, **kwargs):
        """Return foreign key form fields with stable ordering."""
        if db_field.name == "page" and "queryset" not in kwargs:
            kwargs["queryset"] = WebPage.objects.order_by("title")
        return super().formfield_for_foreignkey(db_field, request, **kwargs)


@admin.register(PageBlockI18n)
class PageBlockI18nAdmin(ModelAdmin):
    """Admin configuration for localized page block content."""

    list_display = ("block", "lang", "updated_at")
    search_fields = ("title", "subtitle", "text")
    list_filter = ("lang",)
    fields = ("block", "lang", "title", "subtitle", "text", "data_json")
    editor_fieldsets = (
        ("Content", {"fields": ("block", "lang", "title", "subtitle", "text")}),
        ("Block data", {"fields": ("data_json",)}),
    )


@admin.register(BlockItemI18n)
class BlockItemI18nAdmin(ModelAdmin):
    """Admin configuration for localized block item content."""

    list_display = ("item", "lang", "updated_at")
    search_fields = ("title", "subtitle", "text")
    list_filter = ("lang",)
    fields = ("item", "lang", "title", "subtitle", "text", "text_html", "link_text")
    editor_fieldsets = (
        ("Content", {"fields": ("item", "lang", "title", "subtitle", "text", "link_text")}),
        ("Rendered HTML", {"fields": ("text_html",)}),
    )


# The End
