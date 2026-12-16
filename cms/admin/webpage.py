# -*- coding: utf-8 -*-
"""
Web Site Pages Admin Models

Version: 1.0.0
Author: Timur Kady
email: kadyevtr@yandex.com
"""

from __future__ import annotations

from contextvars import ContextVar

from django.contrib import admin
from django.urls import reverse
from django.utils.html import format_html
from .base import ModelAdmin, TreeNodeModelAdmin, TabularInline
from cms.editor.content import ContentEditorMixin

from ..forms import WebPageForm
from ..models import WebPage, PageBlock, WebPagePlacement


_current_request = ContextVar("cms_webpage_admin_request", default=None)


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
class WebPageAdmin(ContentEditorMixin, TreeNodeModelAdmin):
    """Pages hold structure and content. SEO and Open Graph are automatic (#5).

    A root page shows its site's profile; the profile itself is edited only in
    Sites, through one form, whichever entry point is used.
    """

    editor_fieldsets = (
        ("Content", {"fields": ("parent", ("title", "slug"), "template", "priority")}),
        ("Access", {"fields": ("visibility", "published", "allowed_groups")}),
        ("Site Profile", {"fields": ("site_profile_status",)}),
        ("Advanced", {"fields": ("redirect_to", "assets", "created_at", "updated_at")}),
    )
    form = WebPageForm
    treenode_display_mode = TreeNodeModelAdmin.TREENODE_DISPLAY_MODE_ACCORDION

    list_filter = ("published", "created_at", "updated_at")
    search_fields = ("title", "slug")
    readonly_fields = ("created_at", "updated_at", "site_profile_status")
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
        ("Site Profile", {"fields": ["site_profile_status"]}),
    ]
    inlines = [PageBlockInline, WebPagePlacementInline]

    def get_fieldsets(self, request, obj=None):
        fieldsets = super().get_fieldsets(request, obj)
        if obj is None or obj.parent_id is not None:
            return [(name, options) for name, options in fieldsets if name != "Site Profile"]
        return fieldsets

    def changeform_view(self, request, object_id=None, form_url="", extra_context=None):
        token = _current_request.set(request)
        try:
            response = super().changeform_view(request, object_id, form_url, extra_context)
            if hasattr(response, "render") and not getattr(response, "is_rendered", True):
                response.render()
            return response
        finally:
            _current_request.reset(token)

    @admin.display(description="Site profile")
    def site_profile_status(self, obj):
        from cms.conf import private_roots
        from cms.models import SiteProfile
        if obj is None or obj.pk is None or obj.parent_id is not None:
            return "-"
        request = _current_request.get()
        profile_admin = self.admin_site._registry.get(SiteProfile)
        profile = SiteProfile.objects.filter(root_id=obj.pk).first()
        private = (obj.slug or "").lower() in private_roots()
        note = " This is an application root: it can have a profile, but never a public domain." if private else ""
        if profile is not None:
            if request is not None and profile_admin and profile_admin.has_view_or_change_permission(request, profile):
                url = reverse(f"{self.admin_site.name}:cms_siteprofile_change", args=[profile.pk])
                return format_html('Site "{}" ({}). <a class="text-primary-600 underline" href="{}">Edit site profile →</a>{}', profile.site_name or obj.title,
                                   profile.canonical_host or "no domain", url, note)
            return format_html("This root has a site profile. You have no permission to view it.{}", note)
        message = "This root has no site profile yet and uses transitional settings from CMS 1.2."
        if request is not None and profile_admin and profile_admin.has_add_permission(request):
            url = reverse(f"{self.admin_site.name}:cms_siteprofile_add") + f"?root={obj.pk}"
            return format_html('{} <a class="text-primary-600 underline" href="{}">Create site profile →</a>{}', message, url, note)
        return format_html("{}{}", message, note)


@admin.register(WebPagePlacement)
class WebPagePlacementAdmin(ModelAdmin):
    list_display = ("page", "area", "order", "label", "icon")
    list_filter = ("area",)
    search_fields = ("page__title", "label")
    ordering = ("area", "order")
    editor_fieldsets = (("Menu entry", {"fields": ("page", "area", "order", "label", "icon")}),)

    def get_form(self, request, obj=None, **kwargs):
        from cms.editor.content import permitted
        base = super().get_form(request, obj, **kwargs)
        site = self.admin_site

        class PlacementForm(base):
            def __init__(form, *args, **form_kwargs):
                super().__init__(*args, **form_kwargs)
                if "area" in form.fields:
                    form.fields["area"].help_text = "Footer entries require a footer block on the page. Sidebar entries require a sidebar layout. Page access rules still apply."

            def clean(form):
                values = super().clean()
                if values.get("page"):
                    permitted(site, request, WebPage, "change", values["page"])
                if obj:
                    permitted(site, request, WebPage, "change", obj.page)
                return values
        return PlacementForm


# The End
