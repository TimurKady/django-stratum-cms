"""Media library and picker over the configured Django storage."""
from django import forms
from django.contrib import messages
from django.core import signing
from django.core.exceptions import PermissionDenied, ValidationError
from django.core.paginator import Paginator
from django.db import transaction
from django.http import HttpResponseBadRequest, HttpResponseNotAllowed, HttpResponseRedirect
from django.shortcuts import get_object_or_404
from django.template.response import TemplateResponse
from unfold.widgets import UnfoldAdminFileFieldWidget, UnfoldAdminSelectWidget, UnfoldBooleanWidget

from cms.models import BlockItem, BlockItemI18n, BlockTemplate, MediaFile, PageBlock, PageBlockI18n, WebPage
from cms.cache import PageCacheKeyManager
from cms.services.media_library import adopt_earlier_uploads, delete_unused, file_usages, reference_records, upload_file
from .content import content_snapshot, permitted


class MediaForm(forms.Form):
    selected = forms.ChoiceField(required=False, widget=UnfoldAdminSelectWidget)
    clear = forms.BooleanField(required=False, widget=UnfoldBooleanWidget, label="Remove image reference (keep file)")

    def clean(self):
        values = super().clean()
        if bool(values.get("selected")) == bool(values.get("clear")):
            raise forms.ValidationError("Select an image or remove the reference.")
        return values


MAX_FILES_PER_UPLOAD = 20


class MultipleFileInput(UnfoldAdminFileFieldWidget):
    allow_multiple_selected = True


def usage_link(site, request, obj):
    if isinstance(obj, BlockTemplate):
        if request.user.has_perm("cms.view_blocktemplate"):
            return {"label": "Block template: " + obj.name, "url": site.url("cms_designer_edit", obj.pk)}
    else:
        admin = site._registry.get(type(obj))
        if admin and admin.has_view_permission(request, obj):
            label = str(obj)
            block = obj if isinstance(obj, PageBlock) else obj.block if isinstance(obj, (BlockItem, PageBlockI18n)) else obj.item.block if isinstance(obj, BlockItemI18n) else None
            if block:
                label = f"{block.page.title} → {block.title or 'Block'}"
                if isinstance(obj, BlockItem):
                    label += f" → {obj.title or 'Item'}"
                elif isinstance(obj, BlockItemI18n):
                    label += f" → {obj.item.title or 'Item'}"
                if isinstance(obj, (PageBlockI18n, BlockItemI18n)):
                    label += f" (translation {obj.lang.upper()})"
            return {"label": label, "url": site.url(f"{obj._meta.app_label}_{obj._meta.model_name}_change", obj.pk)}
    return {"label": "Restricted CMS content", "url": ""}


def media_view(site, request):
    if request.method not in ("GET", "POST"):
        return HttpResponseNotAllowed(["GET", "POST"])
    if not request.user.has_perm("cms.view_mediafile"):
        raise PermissionDenied
    # Pages have no image of their own since 1.3.0 (#5): Open Graph images belong to the site profile.
    models = {"block": PageBlock, "item": BlockItem}
    target = None
    if request.GET.get("kind") in models and request.GET.get("id"):
        if not request.GET["id"].isdecimal():
            return HttpResponseBadRequest("Invalid content identifier.")
        model = models[request.GET["kind"]]
        target = get_object_or_404(model, pk=request.GET["id"])
        permitted(site, request, model, "change", target)
        page = target if model is WebPage else target.page if model is PageBlock else target.block.page
        permitted(site, request, WebPage, "change", page)
        if model is BlockItem:
            permitted(site, request, PageBlock, "change", target.block)
    query = request.GET.get("q", "").strip()
    files = MediaFile.objects.all()
    if query:
        files = files.filter(name__icontains=query)
    form = MediaForm(request.POST if request.method == "POST" and request.POST.get("action", "assign") == "assign" else None)
    form.fields["selected"].choices = [("", "— Select library image —"), *[(media.file.name, media.name) for media in MediaFile.objects.filter(width__isnull=False)]]
    snapshot = request.POST.get("snapshot", "") if request.method == "POST" else signing.dumps(content_snapshot(target), salt="cms.media") if target else ""
    upload_errors = []
    deleting = None
    if request.method == "POST":
        action = request.POST.get("action", "assign")
        if action == "adopt":
            if not request.user.has_perm("cms.add_mediafile"):
                raise PermissionDenied
            try:
                count = adopt_earlier_uploads()
                messages.success(request, f"Added {count} earlier CMS uploads to the library.")
            except ValidationError as exc:
                upload_errors.extend(exc.messages)
        elif action == "upload":
            if not request.user.has_perm("cms.add_mediafile"):
                raise PermissionDenied
            uploads = request.FILES.getlist("files")
            if not uploads:
                upload_errors.append("No files were received. Choose or drop the files again.")
            elif len(uploads) > MAX_FILES_PER_UPLOAD:
                # Without JavaScript the whole selection arrives at once; the page script sends batches.
                upload_errors.append(f"{len(uploads)} files were selected; nothing was uploaded. Upload at most "
                                     f"{MAX_FILES_PER_UPLOAD} files at a time.")
            for upload in uploads if len(uploads) <= MAX_FILES_PER_UPLOAD else []:
                try:
                    media = upload_file(upload)
                    if media.removed_parts:
                        messages.warning(request, f"Uploaded {media.name}. Removed {media.removed_parts} unsafe or unsupported SVG part(s): scripts, event handlers, external links or metadata.")
                    else:
                        messages.success(request, f"Uploaded {media.name}.")
                except ValidationError as exc:
                    upload_errors.append(f"{upload.name}: {'; '.join(exc.messages)}")
        elif action in {"delete", "confirm_delete"}:
            if not request.user.has_perm("cms.delete_mediafile"):
                raise PermissionDenied
            try:
                file_id = forms.UUIDField().clean(request.POST.get("file_id"))
            except ValidationError:
                return HttpResponseBadRequest("Invalid file identifier.")
            deleting = get_object_or_404(MediaFile, pk=file_id)
            if action == "confirm_delete":
                try:
                    name = delete_unused(deleting.pk)
                except ValidationError as exc:
                    upload_errors.extend(exc.messages)
                else:
                    messages.success(request, f"Deleted {name}.")
                    return HttpResponseRedirect(request.get_full_path())
        elif action == "assign":
            if target is None:
                raise PermissionDenied
            if form.is_valid():
                try:
                    with transaction.atomic():
                        current = model.objects.select_for_update().get(pk=target.pk)
                        if signing.loads(snapshot, salt="cms.media") != content_snapshot(current):
                            form.add_error(None, "Content changed. Reload before assigning an image.")
                        else:
                            value = form.cleaned_data["selected"]
                            if value:
                                get_object_or_404(MediaFile.objects.select_for_update(), file=value, width__isnull=False)
                            if model is WebPage:
                                current.og_image = value
                            elif model is PageBlock:
                                current.data = {**current.data, "image": value}
                            else:
                                current.image = value
                            current.save()
                            PageCacheKeyManager.bump_render_revision_by_id(page.pk)
                            site._registry[model].log_change(request, current, "Changed image reference.")
                    if not form.errors:
                        messages.success(request, "Image assigned.")
                        return HttpResponseRedirect(site.url(f"cms_{model._meta.model_name}_change", target.pk))
                except signing.BadSignature:
                    form.add_error(None, "Invalid request. Reload before assigning an image.")
        else:
            return HttpResponseNotAllowed(["GET", "POST"])
    rows = []
    page_of_files = Paginator(files, 24).get_page(request.GET.get("page"))
    records = reference_records()
    for media in page_of_files:
        usages = file_usages(media, records)
        rows.append({"file": media, "uses": [usage_link(site, request, obj) for obj in usages], "used": bool(usages),
                     "svg": media.file.name.lower().endswith(".svg")})
    return TemplateResponse(request, "admin/cms/editor/media.html", {
        **site.each_context(request), "title": "Media", "media_rows": rows,
        "target": target, "form": form, "snapshot": snapshot, "query": query,
        "upload_errors": upload_errors, "deleting": deleting,
        "page_of_files": page_of_files,
        "upload_widget": MultipleFileInput().render("files", None, attrs={"id": "cms-file-upload", "multiple": True, "required": True}),
        "can_upload": request.user.has_perm("cms.add_mediafile"), "can_delete": request.user.has_perm("cms.delete_mediafile"),
    })
