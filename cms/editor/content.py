"""Small admin adapters for the existing content models and renderer."""
from copy import copy, deepcopy
import re

from django.contrib import messages
from django.core import signing
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import transaction
from django.http import HttpResponse, HttpResponseNotAllowed, HttpResponseRedirect
from django.shortcuts import get_object_or_404
from django.template.response import TemplateResponse
from django.utils.cache import patch_cache_control
from django.utils.html import escape

from cms.models import BlockItem, PageBlock, WebPage
from cms.cache import PageCacheKeyManager
from cms.services.cache_builder import WebPageCacheBuilder


def permitted(site, request, model, action, obj=None):
    admin = site._registry[model]
    check = getattr(admin, f"has_{action}_permission")
    if not (check(request) if action == "add" else check(request, obj)):
        raise PermissionDenied
    return admin


def order_token(objects):
    return signing.dumps([(obj.pk, obj.position) for obj in objects], salt="cms.editor.order")


def content_snapshot(obj):
    values = {field.attname: field.value_to_string(obj) for field in obj._meta.concrete_fields
            if field.name not in {"render_rev", "created_at", "updated_at", "text_html"}}
    if isinstance(obj, WebPage):
        values["groups"] = list(obj.allowed_groups.order_by("pk").values_list("pk", flat=True))
        values["blocks"] = [content_snapshot(block) for block in obj.blocks.order_by("pk")]
        values["placements"] = list(obj.placements.order_by("pk").values("pk", "page_id", "area", "order", "label", "icon"))
    elif isinstance(obj, PageBlock):
        values["items"] = [content_snapshot(item) for item in obj.items.order_by("pk")]
    return values


class ContentEditorMixin:
    """Keep native forms, fieldsets, inlines, validation and delete confirmation."""
    warn_unsaved_form = True

    def has_delete_permission(self, request, obj=None):
        from django.conf import settings
        allowed = super().has_delete_permission(request, obj)
        if not allowed or not getattr(settings, "CMS_EDITOR_ENABLED", False) or obj is None or isinstance(obj, WebPage):
            return allowed
        page = obj.page if isinstance(obj, PageBlock) else obj.block.page
        allowed = self.admin_site._registry[WebPage].has_change_permission(request, page)
        if isinstance(obj, BlockItem):
            allowed = allowed and self.admin_site._registry[PageBlock].has_change_permission(request, obj.block)
        return allowed

    def get_form(self, request, obj=None, **kwargs):
        from django.conf import settings
        base = super().get_form(request, obj, **kwargs)
        if not getattr(settings, "CMS_EDITOR_ENABLED", False):
            return base
        site = self.admin_site

        class ContentForm(base):
            def clean(form):
                cleaned = super().clean()
                if obj:
                    current = obj._meta.model.objects.select_for_update().get(pk=obj.pk)
                    try:
                        expected = signing.loads(request.POST.get("content_snapshot", ""), salt="cms.editor.content")
                    except signing.BadSignature:
                        raise ValidationError("Reload this form before saving.")
                    if expected != content_snapshot(current):
                        raise ValidationError("This content changed in another window. Reload before saving.")
                for field, model in (("page", WebPage), ("block", PageBlock), ("parent", WebPage)):
                    parent = cleaned.get(field)
                    if parent:
                        permitted(site, request, model, "change", parent)
                        model.objects.select_for_update().get(pk=parent.pk)
                    if obj and field in form.fields:
                        old_parent = getattr(obj, field, None)
                        if old_parent:
                            permitted(site, request, model, "change", old_parent)
                return cleaned
        return ContentForm

    def save_model(self, request, obj, form, change):
        from django.conf import settings
        if not getattr(settings, "CMS_EDITOR_ENABLED", False):
            return super().save_model(request, obj, form, change)
        from cms.services.page_content_change_orchestrator import PageContentChangeOrchestrator
        old_page = None
        if change and isinstance(obj, (PageBlock, BlockItem)):
            before = obj._meta.model.objects.select_related("page" if isinstance(obj, PageBlock) else "block__page").get(pk=obj.pk)
            old_page = before.page if isinstance(before, PageBlock) else before.block.page
        super().save_model(request, obj, form, change)
        if isinstance(obj, (PageBlock, BlockItem)):
            new_page = obj.page if isinstance(obj, PageBlock) else obj.block.page
            # Heavy processing is deduplicated; every editor save must still expire HTML.
            PageCacheKeyManager.bump_render_revision_by_id(new_page.pk)
        if old_page:
            new_page = obj.page if isinstance(obj, PageBlock) else obj.block.page
            old_parent_id = before.page_id if isinstance(before, PageBlock) else before.block_id
            new_parent_id = obj.page_id if isinstance(obj, PageBlock) else obj.block_id
            if old_parent_id != new_parent_id:
                siblings = PageBlock.objects.filter(page_id=old_parent_id) if isinstance(obj, PageBlock) else BlockItem.objects.filter(block_id=old_parent_id)
                for position, sibling in enumerate(siblings.order_by("position", "pk")):
                    if sibling.position != position:
                        sibling.position = position
                        sibling.save()
            if old_page.pk != new_page.pk:
                PageCacheKeyManager.bump_render_revision_by_id(old_page.pk)
                PageContentChangeOrchestrator().schedule_page_content_change(old_page, include_materialization=False)

    def delete_model(self, request, obj):
        from django.conf import settings
        if not getattr(settings, "CMS_EDITOR_ENABLED", False):
            return super().delete_model(request, obj)
        page = obj.page if isinstance(obj, PageBlock) else obj.block.page if isinstance(obj, BlockItem) else None
        super().delete_model(request, obj)
        if page:
            PageCacheKeyManager.bump_render_revision_by_id(page.pk)

    def delete_queryset(self, request, queryset):
        from django.conf import settings
        if not getattr(settings, "CMS_EDITOR_ENABLED", False) or self.model is WebPage:
            return super().delete_queryset(request, queryset)
        page_field = "page_id" if self.model is PageBlock else "block__page_id"
        page_ids = set(queryset.values_list(page_field, flat=True))
        for obj in queryset:
            if not self.has_delete_permission(request, obj):
                raise PermissionDenied
        super().delete_queryset(request, queryset)
        for page_id in page_ids:
            PageCacheKeyManager.bump_render_revision_by_id(page_id)

    def changeform_view(self, request, object_id=None, form_url="", extra_context=None):
        from django.conf import settings
        if getattr(settings, "CMS_EDITOR_ENABLED", False):
            self.change_form_template = "admin/cms/editor/content_form.html"
            obj = self.get_object(request, object_id) if object_id else None
            page = obj if isinstance(obj, WebPage) else (obj.page if isinstance(obj, PageBlock) else obj.block.page if obj else None)
            context = {"editor_page": page, "editor_tree": [], "editor_blocks": []}
            context["can_pick_media"] = request.user.has_perm("cms.view_mediafile")
            if obj:
                # Retain the original token on invalid POST; never silently approve a stale form.
                context["content_snapshot"] = request.POST.get("content_snapshot", "") if request.method == "POST" else signing.dumps(content_snapshot(obj), salt="cms.editor.content")
            if page and self.has_view_or_change_permission(request, obj):
                site = self.admin_site
                page_admin = permitted(site, request, WebPage, "view", page)
                context["editor_tree"] = [p for p in page_admin.get_queryset(request).order_by("_path") if page_admin.has_view_permission(request, p)]
                for tree_page in context["editor_tree"]:
                    tree_page.editor_indent = min(tree_page._depth * 12, 96)
                block_admin = site._registry[PageBlock]
                if block_admin.has_view_permission(request):
                    from cms.models import BlockTemplate
                    template_names = {f"user:{pk}": name for pk, name in BlockTemplate.objects.values_list("pk", "name")}
                    blocks = list(block_admin.get_queryset(request).filter(page=page).prefetch_related("items").order_by("position", "pk"))
                    for block in blocks:
                        block.editor_template_name = template_names.get(block.template, block.template)
                        block.editor_token = order_token(block.items.all())
                        block.editor_items = [item for item in block.items.all() if site._registry[BlockItem].has_view_permission(request, item)]
                    context["editor_blocks"] = [b for b in blocks if block_admin.has_view_permission(request, b)]
                    context["editor_order"] = order_token(blocks)
                    context["can_edit_blocks"] = block_admin.has_change_permission(request) and page_admin.has_change_permission(request, page)
                    context["can_add_blocks"] = block_admin.has_add_permission(request) and page_admin.has_change_permission(request, page)
                    context["can_edit_items"] = site._registry[BlockItem].has_change_permission(request) and context["can_edit_blocks"]
                    context["can_add_items"] = site._registry[BlockItem].has_add_permission(request) and context["can_edit_blocks"]
                    context["can_clone_blocks"] = context["can_add_blocks"] and site._registry[BlockItem].has_add_permission(request)
            extra_context = {**context, **(extra_context or {})}
        return super().changeform_view(request, object_id, form_url, extra_context)


def content_action(site, request, page_id):
    if request.method != "POST":
        return HttpResponseNotAllowed(["POST"])
    page = get_object_or_404(WebPage, pk=page_id)
    permitted(site, request, WebPage, "change", page)
    redirect = site.url("cms_webpage_change", page.pk)
    try:
        with transaction.atomic():
            WebPage.objects.select_for_update().get(pk=page.pk)
            block_id = request.POST.get("block")
            block = get_object_or_404(PageBlock.objects.select_for_update(), pk=block_id, page=page) if block_id else None
            model, parent = (BlockItem, {"block": block}) if block else (PageBlock, {"page": page})
            if block:
                permitted(site, request, PageBlock, "change", block)
            objects = list(model.objects.select_for_update().filter(**parent).order_by("position", "pk"))
            admin = permitted(site, request, model, "change")
            for obj in objects:
                permitted(site, request, model, "change", obj)
            expected = signing.loads(request.POST.get("snapshot", ""), salt="cms.editor.order")
            if expected != [[obj.pk, obj.position] for obj in objects]:
                raise ValidationError("The order changed in another window. Reload before trying again.")
            action = request.POST.get("action")
            if action == "clone":
                source = get_object_or_404(model, pk=request.POST.get("object"), **parent)
                permitted(site, request, model, "add")
                if model is PageBlock:
                    permitted(site, request, BlockItem, "add")
                    children = list(source.items.all())
                    for item in children:
                        permitted(site, request, BlockItem, "view", item)
                else:
                    children = []
                clone = deepcopy(source)
                clone.pk = None
                clone._state.adding = True
                clone.position = len(objects)
                clone.save()
                for item in children:
                    item.pk = None
                    item._state.adding = True
                    item.block = clone
                    item.save()
                admin.log_addition(request, clone, "Cloned author content; translations were not copied.")
                redirect = site.url(f"cms_{model._meta.model_name}_change", clone.pk)
            elif action == "reorder":
                ids = [int(value) for value in request.POST.getlist("order")]
                if len(ids) != len(objects) or set(ids) != {obj.pk for obj in objects}:
                    raise ValidationError("Invalid order. Reload before trying again.")
                # Existing saves perform normalization and trigger the existing signals.
                for position, pk in enumerate(ids):
                    obj = model.objects.get(pk=pk)
                    obj.position = position
                    obj.save()
                admin.log_change(request, page if model is PageBlock else block, "Reordered content.")
            else:
                raise ValidationError("Unknown content action.")
            PageCacheKeyManager.bump_render_revision_by_id(page.pk)
    except (ValidationError, signing.BadSignature, ValueError) as exc:
        messages.error(request, exc.messages[0] if isinstance(exc, ValidationError) else "Invalid request. Reload before trying again.")
    return HttpResponseRedirect(redirect)


def preview(site, request, page_id, rendered=False):
    if request.method != "GET":
        return HttpResponseNotAllowed(["GET"])
    page = get_object_or_404(WebPage, pk=page_id)
    permitted(site, request, WebPage, "view", page)
    from cms.services.langs import LanguageResolver
    languages = LanguageResolver().get_active_languages(page)
    lang = request.GET.get("lang", languages[0] if languages else "en")
    if lang not in languages:
        return HttpResponse("Unknown website language", status=400)
    if rendered:
        adapter = copy(request)
        builder = WebPageCacheBuilder()
        adapter.path = adapter.path_info = builder._build_page_request_path(page=page, lang=lang)
        adapter.LANGUAGE_CODE = adapter.lang = lang
        adapter.website_preview_page = page
        from cms.services.preview_assets import preview_icon_font
        adapter.cms_preview_icon_font = preview_icon_font()
        html = builder.build_page_html(page, lang, request=adapter)
        # The browser knows the actual origin (including an SSH-forwarded port),
        # while the application behind a proxy may see a different host/scheme.
        public_url = escape(adapter.path)
        html = re.sub(r"(<head(?:\s[^>]*)?>)", lambda match: match[0] + f'<base href="{public_url}">', html, count=1, flags=re.IGNORECASE)
        response = HttpResponse(html)
        # Both direct navigation and embedding isolate arbitrary authored HTML/JS.
        response["Content-Security-Policy"] = "sandbox allow-scripts; frame-ancestors 'self'"
        response["X-Frame-Options"] = "SAMEORIGIN"
        response["Referrer-Policy"] = "no-referrer"
    else:
        response = TemplateResponse(request, "admin/cms/editor/preview.html", {
            **site.each_context(request), "title": "Preview · " + page.title,
            "preview_page": page, "preview_lang": lang, "preview_languages": languages,
        })
    patch_cache_control(response, private=True, no_store=True)
    return response
