"""Referenced images and assignment through existing model fields/storage."""
from pathlib import PurePosixPath
from uuid import uuid4

from django import forms
from django.contrib import messages
from django.core.files.storage import default_storage
from django.db import transaction
from django.http import HttpResponseNotAllowed, HttpResponseRedirect
from django.template.response import TemplateResponse
from unfold.widgets import UnfoldAdminImageFieldWidget, UnfoldAdminSelectWidget, UnfoldBooleanWidget

from cms.models import BlockItem, PageBlock, WebPage
from cms.cache import PageCacheKeyManager
from .content import content_snapshot, permitted


class MediaForm(forms.Form):
    upload = forms.ImageField(required=False, widget=UnfoldAdminImageFieldWidget, help_text="Image, up to 5 MB. SVG is not accepted.")
    selected = forms.ChoiceField(required=False, widget=UnfoldAdminSelectWidget)
    clear = forms.BooleanField(required=False, widget=UnfoldBooleanWidget, label="Remove image reference (keep file)")

    def clean_upload(self):
        image = self.cleaned_data.get("upload")
        if image and image.size > 5 * 1024 * 1024:
            raise forms.ValidationError("Maximum image size is 5 MB.")
        return image

    def clean(self):
        values = super().clean()
        if sum(bool(values.get(key)) for key in ("upload", "selected", "clear")) != 1:
            raise forms.ValidationError("Upload, select an existing image, or remove the reference.")
        return values


def referenced_images(site, request):
    rows = []
    for model in (WebPage, PageBlock, BlockItem):
        admin = site._registry[model]
        if not admin.has_view_permission(request):
            continue
        for obj in admin.get_queryset(request):
            if not admin.has_view_permission(request, obj):
                continue
            value = obj.og_image.name if model is WebPage else obj.data.get("image") if model is PageBlock else obj.image
            if not isinstance(value, str) or not value:
                continue
            # String fields may refer to host paths; never rewrite or fetch them.
            url = value if value.startswith(("https://", "http://", "/")) else default_storage.url(value)
            if url.startswith("//") or ":" in url.split("/")[0] and not url.startswith(("https://", "http://")):
                continue
            rows.append({"name": value, "url": url, "object": obj, "edit_url": site.url(f"cms_{model._meta.model_name}_change", obj.pk)})
    return rows


def media_view(site, request):
    from django.core import signing
    from django.core.exceptions import PermissionDenied
    from django.shortcuts import get_object_or_404
    if request.method not in ("GET", "POST"):
        return HttpResponseNotAllowed(["GET", "POST"])
    models = {"page": WebPage, "block": PageBlock, "item": BlockItem}
    target = None
    if request.GET.get("kind") in models and request.GET.get("id"):
        model = models[request.GET["kind"]]
        target = get_object_or_404(model, pk=request.GET["id"])
        permitted(site, request, model, "change", target)
        page = target if model is WebPage else target.page if model is PageBlock else target.block.page
        permitted(site, request, WebPage, "change", page)
        if model is BlockItem:
            permitted(site, request, PageBlock, "change", target.block)
    elif not any(site._registry[model].has_view_permission(request) for model in models.values()):
        raise PermissionDenied
    rows = referenced_images(site, request)
    form = MediaForm(request.POST if request.method == "POST" else None, request.FILES or None)
    form.fields["selected"].choices = [("", "— Select referenced image —"), *[(name, name) for name in sorted({row["name"] for row in rows})]]
    snapshot = request.POST.get("snapshot", "") if request.method == "POST" else signing.dumps(content_snapshot(target), salt="cms.media") if target else ""
    if request.method == "POST":
        if target is None:
            raise PermissionDenied
        if form.is_valid():
            stored = None
            try:
                with transaction.atomic():
                    current = model.objects.select_for_update().get(pk=target.pk)
                    if signing.loads(snapshot, salt="cms.media") != content_snapshot(current):
                        form.add_error(None, "Content changed. Reload before assigning an image.")
                    else:
                        upload = form.cleaned_data["upload"]
                        value = form.cleaned_data["selected"]
                        if upload:
                            stored = default_storage.save(f"cms/content/{uuid4().hex}{PurePosixPath(upload.name).suffix.lower()}", upload)
                            value = stored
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
                    messages.success(request, "Image assigned. Existing files were retained.")
                    return HttpResponseRedirect(site.url(f"cms_{model._meta.model_name}_change", target.pk))
            except signing.BadSignature:
                form.add_error(None, "Invalid request. Reload before assigning an image.")
            except Exception:
                if stored:
                    # An on_commit worker error may occur after the assignment committed.
                    persisted = model.objects.filter(pk=target.pk).first()
                    reference = persisted.og_image.name if persisted and model is WebPage else persisted.data.get("image") if persisted and model is PageBlock else persisted.image if persisted else None
                    if reference != stored:
                        default_storage.delete(stored)
                raise
    query = request.GET.get("q", "").lower()
    return TemplateResponse(request, "admin/cms/editor/media.html", {
        **site.each_context(request), "title": "Media", "media_rows": [row for row in rows if query in row["name"].lower()],
        "target": target, "form": form, "snapshot": snapshot,
    })
