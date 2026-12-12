"""Task-oriented Block Designer using native Unfold fieldset tabs and Django forms."""
from copy import deepcopy
import json
from types import SimpleNamespace
from urllib.parse import urlsplit

from django import forms
from django.conf import settings
from django.contrib import messages
from django.contrib.admin.helpers import AdminForm
from django.contrib.admin.models import ADDITION, CHANGE, DELETION, LogEntry
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import transaction
from django.http import HttpResponse, HttpResponseBadRequest, HttpResponseNotAllowed, HttpResponseRedirect, JsonResponse
from django.shortcuts import get_object_or_404
from django.template import Context
from django.template.response import TemplateResponse
from django.utils.cache import patch_cache_control
from unfold.widgets import UnfoldAdminFileFieldWidget, UnfoldAdminTextInputWidget, UnfoldAdminTextareaWidget

from cms.models import BlockTemplate, PageBlock
from cms.services.block_templates import BUILTIN_SAMPLE, DEFAULT_CSS, DEFAULT_HTML, DEFAULT_SAMPLE, builtin_source, catalogue, convert_builtin, export_definition, import_definition, profile_reference, sample_values, save_definition, user_key, validate_definition, variable_reference
from cms.services.user_block_renderer import render_user
from cms.templatetags.block_render import cms_render_block


class DesignerForm(forms.ModelForm):
    revision_guard = forms.IntegerField(min_value=0, widget=forms.HiddenInput)
    confirm_apply = forms.BooleanField(required=False, label="Apply immediately to existing blocks and published pages")
    fieldsets = (
        ("General", {"classes": ("tab",), "fields": ("name",)}),
        ("HTML / Django", {"classes": ("tab",), "fields": ("html_source",)}),
        ("CSS", {"classes": ("tab",), "fields": ("css_source",)}),
        ("Fields", {"classes": ("tab",), "fields": ("field_schema",)}),
        ("Test data", {"classes": ("tab",), "fields": ("sample_data",)}),
    )

    class Meta:
        model = BlockTemplate
        fields = ("name", "html_source", "css_source", "field_schema", "sample_data")
        widgets = {
            "name": UnfoldAdminTextInputWidget,
            "html_source": UnfoldAdminTextareaWidget(attrs={"data-code-language": "django", "rows": 20}),
            "css_source": UnfoldAdminTextareaWidget(attrs={"data-code-language": "css", "rows": 20}),
            "field_schema": UnfoldAdminTextareaWidget(attrs={"data-code-language": "json", "rows": 20}),
            "sample_data": UnfoldAdminTextareaWidget(attrs={"data-code-language": "json", "rows": 20}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["revision_guard"].initial = 0 if self.instance._state.adding else self.instance.revision
        self.fields["html_source"].max_length = 50_000
        self.fields["css_source"].max_length = 20_000
        self.fields["field_schema"].help_text = 'JSON list: {"path":"data.badge_text","label":"Badge","type":"text","required":false}. Existing content fields only. Types: text, textarea, markdown, image, link, choice (with choices list).'
        self.fields["sample_data"].help_text = "Synthetic JSON only: block {title, subtitle, text}, data {existing keys}, items [{existing fields}], page {title, url}, lang. No secrets or production data."


def require(request, action="view"):
    if action == "view" and request.user.has_perm("cms.change_blocktemplate"):
        return
    if not request.user.has_perm(f"cms.{action}_blocktemplate"):
        raise PermissionDenied


def audit(request, definition, flag, message):
    LogEntry.objects.log_actions(user_id=request.user.pk, queryset=BlockTemplate.objects.filter(pk=definition.pk), action_flag=flag, change_message=message)


def read_import(upload):
    if not upload or upload.size > 512_000:
        raise ValidationError("Select a UTF-8 template JSON file up to 512 KB.")
    try:
        return import_definition(json.loads(upload.read().decode("utf8")))
    except (UnicodeDecodeError, json.JSONDecodeError, RecursionError, ValueError) as exc:
        raise ValidationError("Invalid UTF-8 template JSON.") from exc


def designer_index(site, request):
    require(request)
    if request.method not in ("GET", "POST"):
        return HttpResponseNotAllowed(["GET", "POST"])
    errors = []
    if request.method == "POST":
        require(request, "add")
        try:
            definition = read_import(request.FILES.get("template_file"))
            save_definition(definition, 0)
        except ValidationError as exc:
            errors = exc.messages
        else:
            audit(request, definition, ADDITION, "Imported user block template.")
            return HttpResponseRedirect(site.url("cms_designer_edit", definition.pk))
    query = request.GET.get("q", "").lower()
    kind = request.GET.get("kind", "")
    entries = []
    for entry in catalogue():
        if query not in entry["name"].lower() or kind == "builtin" and not entry["builtin"] or kind == "user" and entry["builtin"]:
            continue
        entry["uses"] = PageBlock.objects.filter(template=entry["key"]).count()
        entries.append(entry)
    return TemplateResponse(request, "admin/cms/editor/designer_library.html", {
        **site.each_context(request), "title": "Block Designer", "entries": entries, "query": request.GET.get("q", ""), "kind": kind,
        "can_add": request.user.has_perm("cms.add_blocktemplate"), "errors": errors,
        "import_widget": UnfoldAdminFileFieldWidget().render("template_file", None, attrs={"id": "id_template_import", "accept": ".json", "required": True}),
    })


def designer_edit(site, request, template_id=None):
    require(request)
    if request.method not in ("GET", "POST"):
        return HttpResponseNotAllowed(["GET", "POST"])
    builtin = request.GET.get("builtin") if template_id is None else None
    existing = template_id is not None
    if existing:
        definition = get_object_or_404(BlockTemplate, pk=template_id)
    elif builtin:
        try:
            source = builtin_source(builtin)
        except ValidationError:
            return HttpResponseBadRequest("Unknown built-in template.")
        definition = BlockTemplate(name=builtin, html_source=source, css_source="", sample_data=deepcopy(BUILTIN_SAMPLE))
    else:
        require(request, "add")
        definition = BlockTemplate(name="New block", html_source=DEFAULT_HTML, css_source=DEFAULT_CSS, sample_data=deepcopy(DEFAULT_SAMPLE))
        clone = request.GET.get("clone")
        if request.method == "GET" and clone:
            if clone.startswith("user:"):
                from cms.services.block_templates import get_definition
                try:
                    source = get_definition(clone)
                except ValidationError:
                    return HttpResponseBadRequest("Unknown user template.")
                definition = BlockTemplate(**{key: deepcopy(getattr(source, key)) for key in ("name", "html_source", "css_source", "field_schema", "sample_data")})
                definition.name = (source.name + " (copy)")[:160]
            else:
                definition.name = (clone + " (copy)")[:160]
                try:
                    definition.html_source, definition.css_source = convert_builtin(builtin_source(clone))
                except ValidationError:
                    return HttpResponseBadRequest("Unknown built-in template.")
                definition.sample_data = deepcopy(BUILTIN_SAMPLE)
    key = builtin or user_key(definition)
    uses = PageBlock.objects.filter(template=key).select_related("page")
    usage_count = uses.count()
    can_change = not builtin and request.user.has_perm("cms.change_blocktemplate" if existing else "cms.add_blocktemplate")
    if existing and request.GET.get("download") == "1":
        response = JsonResponse(export_definition(definition), json_dumps_params={"ensure_ascii": False, "indent": 2})
        response["Content-Disposition"] = f'attachment; filename="block-template-{definition.pk}.json"'
        return response
    form = DesignerForm(request.POST if request.method == "POST" else None, instance=definition)
    if not can_change:
        for name, field in form.fields.items():
            if name not in {"sample_data", "revision_guard"}:
                field.disabled = True
    if request.method == "POST":
        action = request.POST.get("action")
        if builtin and action != "preview":
            raise PermissionDenied
        if not builtin and action not in {"delete"} and not can_change:
            raise PermissionDenied
        if action == "delete":
            require(request, "delete")
            with transaction.atomic():
                current = get_object_or_404(BlockTemplate.objects.select_for_update(), pk=definition.pk)
                if str(current.revision) != request.POST.get("revision_guard"):
                    form.add_error(None, "Template changed. Reload before deleting.")
                elif PageBlock.objects.filter(template=user_key(current)).exists():
                    form.add_error(None, "Template is in use. Reassign its blocks before deleting.")
                elif request.POST.get("confirm_delete") != "yes":
                    form.add_error(None, "Confirm deletion explicitly.")
                else:
                    audit(request, current, DELETION, "Deleted unused user block template.")
                    current.delete()
                    return HttpResponseRedirect(site.url("cms_designer"))
        elif action == "replace":
            require(request, "change")
            try:
                replacement = read_import(request.FILES.get("template_file"))
                replacement.pk = definition.pk
                if usage_count and request.POST.get("confirm_replace") != "yes":
                    raise ValidationError("Confirm applying replacement to existing blocks.")
                expected = int(request.POST.get("revision_guard", "-1"))
                save_definition(replacement, expected)
            except (ValidationError, ValueError) as exc:
                form.add_error(None, exc if isinstance(exc, ValidationError) else "Invalid revision.")
            else:
                audit(request, replacement, CHANGE, "Replaced user template from JSON.")
                return HttpResponseRedirect(site.url("cms_designer_edit", replacement.pk))
        elif form.is_valid():
            candidate = form.save(commit=False)
            try:
                if action == "preview" and builtin:
                    values = sample_values(candidate.sample_data)
                    # The same projected values the user engine gets, shaped like the host objects.
                    sample_items = [SimpleNamespace(**item) for item in values["items"]]
                    sample_block = SimpleNamespace(pk=0, id=0, template=builtin, **{name: values["block"][name] for name in ("title", "subtitle", "text")}, data=values["data"], items=SimpleNamespace(all=lambda: sample_items))
                    sample_page = SimpleNamespace(title=values["page"]["title"], get_absolute_url=lambda: values["page"]["url"])
                    html = cms_render_block(Context({"MEDIA_URL": settings.MEDIA_URL, "menu_footer": [], "menu_nav": []}), sample_block, sample_page, values["lang"])
                else:
                    html = validate_definition(candidate, existing=action != "preview")
                if action == "preview":
                    from cms.services.preview_assets import preview_icon_font
                    sample_path = urlsplit(candidate.sample_data.get("page", {}).get("url") or "/").path
                    if not sample_path.startswith("/") or sample_path.startswith("//"):
                        sample_path = "/"
                    response = TemplateResponse(request, "admin/cms/editor/block_preview.html", {"rendered_block": html, "lang": candidate.sample_data.get("lang", "en"), "preview_icon_font": preview_icon_font(), "preview_base_url": sample_path})
                    response["Content-Security-Policy"] = "sandbox allow-scripts; frame-ancestors 'self'"
                    response["X-Frame-Options"] = "SAMEORIGIN"
                    response["Referrer-Policy"] = "no-referrer"
                    patch_cache_control(response, private=True, no_store=True)
                    return response
                if action == "save":
                    if usage_count and not form.cleaned_data["confirm_apply"]:
                        raise ValidationError("Confirm applying changes to existing blocks and published pages.")
                    save_definition(candidate, form.cleaned_data["revision_guard"])
                    audit(request, candidate, CHANGE if existing else ADDITION, "Saved user block template definition.")
                    messages.success(request, "Template saved. Existing pages use it immediately; no deployment is needed.")
                    return HttpResponseRedirect(site.url("cms_designer_edit", candidate.pk))
                if action != "validate":
                    raise ValidationError("Unknown designer action.")
                messages.success(request, "Template, CSS, fields, test data and existing uses are valid.")
            except ValidationError as exc:
                form.add_error(None, exc)
        if action == "preview":
            response = HttpResponse("Preview validation failed:\n" + "; ".join(str(error) for errors in form.errors.values() for error in errors), status=400, content_type="text/plain; charset=utf-8")
            patch_cache_control(response, private=True, no_store=True)
            response["Content-Security-Policy"] = "sandbox; frame-ancestors 'self'"
            return response
    return TemplateResponse(request, "admin/cms/editor/designer.html", {
        **site.each_context(request), "title": "Block Designer · " + definition.name, "form": form,
        "adminform": AdminForm(form, form.fieldsets, {}), "definition": definition, "builtin": builtin,
        "can_change": can_change, "can_add": request.user.has_perm("cms.add_blocktemplate"),
        "can_delete": existing and request.user.has_perm("cms.delete_blocktemplate"),
        "existing": existing, "usage_count": usage_count, "uses": uses, "reference": variable_reference(), "profile": profile_reference(),
        "import_widget": UnfoldAdminFileFieldWidget().render("template_file", None, attrs={"id": "id_template_replace", "accept": ".json", "required": True}),
    })
