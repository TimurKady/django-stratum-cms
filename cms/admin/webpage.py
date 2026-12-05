# -*- coding: utf-8 -*-
"""
Web Site Pages Admin Models

Version: 1.0.0
Author: Timur Kady
email: kadyevtr@yandex.com
"""

from __future__ import annotations

from django.contrib import admin
from django.urls import reverse
from django.utils.html import format_html
from .base import TreeNodeModelAdmin, TabularInline

from ..forms import WebPageForm
from ..models import WebPage, PageBlock, WebPagePlacement


class PageBlockInline(TabularInline):
    """Inline PageBlock for WebPage Admin."""

    model = PageBlock
    fields = ("template", "is_active", "edit_button")
    readonly_fields = ("template", "edit_button",)
    extra = 0

    def edit_button(self, obj):
        """Edit button for PageBlock inline."""

        if not obj.pk:
            return ""
        url = reverse("admin:cms_pageblock_change", args=[obj.pk])
        return format_html('<a class="button" href="{}">Edit</a>', url)

    edit_button.short_description = "Edit"


class WebPagePlacementInline(TabularInline):
    """Inline WebPagePlacement for WebPage Admin."""

    model = WebPagePlacement
    fields = ("area", "order", "label", "icon",)
    ordering = ("area", "order")
    extra = 0


@admin.register(WebPage)
class WebPageAdmin(TreeNodeModelAdmin):
    editor_fieldsets = (
        ("Content", {"fields": ("parent", ("title", "slug"), "template", "priority")}),
        ("Access", {"fields": ("visibility", "published", "allowed_groups")}),
        ("SEO", {"fields": ("seo_title", "meta_description", "meta_keywords")}),
        ("Open Graph", {"fields": ("og_title", "og_image", "og_description")}),
        ("Advanced", {"fields": ("redirect_to", "assets", "created_at", "updated_at")}),
    )
    form = WebPageForm
    treenode_display_mode = TreeNodeModelAdmin.TREENODE_DISPLAY_MODE_ACCORDION

    # list_display = ("title", "parent", "slug", "published", "visibility")
    list_filter = ("published", "created_at", "updated_at")
    search_fields = ("title", "seo_title", "slug")
    readonly_fields = ("created_at", "updated_at")
    exclude = ("render_rev",)
    prepopulated_fields = {"slug": ["title"]}
    fieldsets = [
        (
            None, {
                "fields": [
                    "parent", 
                    ("title", "slug"),
                    ("template", "redirect_to"),
                    "priority",
                    ("visibility", "published", "allowed_groups"),
                    "assets",
                    ("created_at", "updated_at"),
                ],
            },
        ),
        (
            "Meta tags", {
                "fields": [
                    "seo_title",
                    "meta_description", 
                    "meta_keywords",
                ],
            },
        ),
        (
            "Open Graph", {
                "fields": [
                    "og_title", 
                    "og_image",
                    "og_description",
                ],
            },
        )
    ]
    inlines = [PageBlockInline, WebPagePlacementInline]


# The End
