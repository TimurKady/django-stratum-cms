# -*- coding: utf-8 -*-
"""
Web Site Pages Admin Models

Version: 1.0.0
Author: Timur Kady
email: kadyevtr@yandex.com
"""

from __future__ import annotations

from contextvars import ContextVar

from django.conf import settings
from django.contrib import admin
from django.http import HttpResponseRedirect
from import_export import resources
from .base import ImportExportModelAdmin, ModelAdmin, StackedInline
from cms.editor.content import ContentEditorMixin

from ..forms import PageBlockForm, BlockItemEditorForm
from ..models import BlockItem, BlockItemI18n, PageBlock, PageBlockI18n, WebPage
from ..services.materialization_jobs import MaterializationJobQueueService

_TEMPLATE_NAMES: ContextVar[dict | None] = ContextVar("cms_block_template_names", default=None)


def block_template_names() -> dict[str, str]:
    """{template key: display name} from Templates, current at every call (renames show at once)."""
    from cms.services.template_library import BLOCK, names
    return names(BLOCK)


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


EDITOR = getattr(settings, "CMS_EDITOR_ENABLED", False)
# Query parameters of the Blocks list remembered for the return from a block editor.
REMEMBERED_PARAMS = ("site", "page", "q", "o")
SESSION_KEY = "cms.blocks.changelist"


def page_tree(root=None):
    """``(page, depth)`` in tree order, for one site (its root and every page below) or all sites.

    Built from ``parent_id``, which is always current; the materialized ``_path`` is not
    a reliable site boundary (roots can share a path segment).
    """
    pages = list(WebPage.objects.only("pk", "parent_id", "title", "priority").order_by("priority", "pk"))
    children = {}
    for page in pages:
        children.setdefault(page.parent_id, []).append(page)
    # Sites in alphabetical order (as in the Site filter); pages in their tree order.
    roots = [root] if root else sorted(children.get(None, []), key=lambda page: (page.title.lower(), page.pk))
    output, stack = [], [(page, 0) for page in reversed(roots)]
    while stack:
        page, depth = stack.pop()
        output.append((page, depth))
        stack.extend((child, depth + 1) for child in reversed(children.get(page.pk, [])))
    return output


def tree_ids(root):
    return [page.pk for page, _ in page_tree(root)]


def selected_root(value):
    if not value or not str(value).isdecimal():
        return None
    return WebPage.objects.filter(pk=value, parent__isnull=True).first()


class BlockListFilter(admin.SimpleListFilter):
    """Server-side filter shown above the Blocks list in the editor (a plain list filter otherwise)."""

    all_label = "All"
    if EDITOR:
        template = "admin/cms/editor/block_filter.html"

    def select_classes(self):
        from unfold.widgets import BASE_INPUT_CLASSES
        return " ".join([*BASE_INPUT_CLASSES, "max-w-md"])


class SiteFilter(BlockListFilter):
    title = "site"
    parameter_name = "site"
    all_label = "All sites"

    def lookups(self, request, model_admin):
        roots = WebPage.objects.filter(parent__isnull=True).select_related("site_profile")
        choices = [(str(root.pk), getattr(getattr(root, "site_profile", None), "site_name", None) or root.title) for root in roots]
        return sorted(choices, key=lambda choice: (choice[1].lower(), int(choice[0])))

    def queryset(self, request, queryset):
        if not self.value():
            return queryset
        root = selected_root(self.value())
        return queryset.filter(page_id__in=tree_ids(root)) if root else queryset.none()


class PageFilter(BlockListFilter):
    title = "page"
    parameter_name = "page"
    all_label = "All pages"

    def lookups(self, request, model_admin):
        root = selected_root(request.GET.get(SiteFilter.parameter_name))
        # Root pages are pages too: choose one to see only the blocks placed on it.
        return [(str(page.pk), f"{'— ' * depth}{page.title}") for page, depth in page_tree(root)]

    def queryset(self, request, queryset):
        value = self.value()
        if not value:
            return queryset
        if not value.isdecimal():
            return queryset.none()
        root = selected_root(request.GET.get(SiteFilter.parameter_name))
        if root and int(value) not in tree_ids(root):
            # A page of another site: the site choice wins (the page list shows "All pages").
            return queryset
        return queryset.filter(page_id=value)


@admin.register(PageBlock)
class PageBlockAdmin(ContentEditorMixin, PageContentRebuildAdminMixin, ImportExportModelAdmin):
    """PageBlock Admin Model."""

    resource_class = PageBlockResource
    list_display = ("block_title", "page", "template_name", "position", "is_active", "materialization_status")
    list_display_links = ("block_title",)
    list_filter = (SiteFilter, PageFilter)
    list_filter_options = {"site": {"horizontal": True}, "page": {"horizontal": True}}
    search_fields = ("title", "subtitle", "text", "template")
    search_help_text = "Title, subtitle, text or template"
    ordering = ("page", "position")
    form = PageBlockForm
    inlines = [BlockItemInline]
    editor_fieldsets = (
        ("Content", {"fields": ("page", "template", "position", "is_active", "title", "subtitle", "text")}),
        ("Appearance", {"fields": ("section_style", "content_style")}),
        ("Block data", {"fields": ("data",)}),
    )

    if EDITOR:
        change_list_template = "admin/cms/editor/block_change_list.html"

    @admin.display(description="Block title", ordering="title")
    def block_title(self, obj: PageBlock) -> str:
        """The block's own title; the page has its own column."""
        return obj.title or "—"

    @admin.display(description="Template", ordering="template")
    def template_name(self, obj: PageBlock) -> str:
        """The template's display name from Templates; the technical key when it has none."""
        names = _TEMPLATE_NAMES.get()
        if names is None:
            names = block_template_names()
        return names.get(obj.template) or obj.template

    def get_search_results(self, request, queryset, search_term):
        """Also find blocks by the display name of their template (built-in, host or Custom)."""
        results, may_have_duplicates = super().get_search_results(request, queryset, search_term)
        term = search_term.strip().lower()
        if term:
            names = _TEMPLATE_NAMES.get() or block_template_names()
            keys = [key for key, name in names.items() if term in (name or "").lower()]
            if keys:
                results = results | queryset.filter(template__in=keys)
        return results, may_have_duplicates

    def changelist_view(self, request, extra_context=None):
        """Remember site, page, search and sorting so a return to Blocks restores them."""
        if request.method == "GET" and not request.GET:
            remembered = request.session.get(SESSION_KEY)
            if remembered:
                return HttpResponseRedirect(f"{request.path}?{remembered}")
        token = _TEMPLATE_NAMES.set(block_template_names())  # One catalogue read per list, not per row.
        try:
            response = super().changelist_view(request, extra_context)
            if hasattr(response, "render") and not getattr(response, "is_rendered", True):
                response.render()
        finally:
            _TEMPLATE_NAMES.reset(token)
        if request.method == "GET" and getattr(response, "status_code", 200) == 200:
            params = request.GET.copy()
            for key in list(params):
                if key not in REMEMBERED_PARAMS or not params.get(key):
                    del params[key]
            request.session[SESSION_KEY] = params.urlencode()
        return response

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
