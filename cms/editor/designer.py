"""Template Designer (formerly Block Designer): the editor of Custom definitions, opened from Templates (CMS 1.4.0)."""
from copy import copy, deepcopy
import json
from types import SimpleNamespace
from urllib.parse import urlencode, urlsplit

from django import forms
from django.conf import settings
from django.contrib import messages
from django.contrib.admin.helpers import AdminForm
from django.contrib.admin.models import ADDITION, CHANGE, DELETION, LogEntry
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import transaction
from django.http import HttpResponse, HttpResponseBadRequest, HttpResponseNotAllowed, HttpResponseRedirect, JsonResponse
from django.shortcuts import get_object_or_404
from django.template import RequestContext
from django.template.response import TemplateResponse
from django.utils.cache import patch_cache_control
from unfold.widgets import UnfoldAdminFileFieldWidget, UnfoldAdminTextInputWidget, UnfoldAdminTextareaWidget

from cms.models import BlockTemplate, PageBlock, TemplateMeta
from cms.services.block_templates import DEFAULT_CSS, DEFAULT_HTML, DEFAULT_SAMPLE, DEFINITION_KEYS, apply_imported_metadata, builtin_source, export_definition, import_definition, sample_values, save_definition, user_key, validate_definition, variable_reference
from cms.services import template_library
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


def builtin_name(key):
    entry = template_library.entry(template_library.BLOCK, key)
    return entry.name if entry else key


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
    """The 1.1-1.3 library URL: GET opens Templates with the same search, POST imports a definition."""
    require(request)
    if request.method not in ("GET", "POST"):
        return HttpResponseNotAllowed(["GET", "POST"])
    if request.method == "GET":
        params = {"tab": "blocks"}
        if request.GET.get("q"):
            params["q"] = request.GET["q"]
        if request.GET.get("kind") == "user":
            params["source"] = "custom"
        return HttpResponseRedirect(site.url("cms_templates") + "?" + urlencode(params))
    require(request, "add")
    try:
        definition = read_import(request.FILES.get("template_file"))
        save_definition(definition, 0)
        apply_imported_metadata(definition)
    except ValidationError as exc:
        for error in exc.messages:
            messages.error(request, error)
        return HttpResponseRedirect(site.url("cms_templates") + "?tab=blocks")
    audit(request, definition, ADDITION, "Imported user block template.")
    return HttpResponseRedirect(site.url("cms_designer_edit", definition.pk))


def copy_catalogue_details(source_key, definition):
    """A clone starts with the description and category of its source (a new, independent entry)."""
    source = template_library.entry(template_library.BLOCK, source_key)
    if source and (source.description or source.category):
        TemplateMeta.objects.update_or_create(kind=TemplateMeta.BLOCK, key=user_key(definition), defaults={
            "description": source.description, "category": source.category})


def preview_context(request):
    """Site and theme chosen next to the Designer preview (default: the first site, light)."""
    from .library import preview_request, site_roots
    roots = site_roots()
    root = next((root for root, _ in roots if str(root.pk) == request.POST.get("preview_site")), roots[0][0] if roots else None)
    theme = "dark" if request.POST.get("preview_theme") == "dark" else "light"
    return roots, root, theme, preview_request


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
        definition = BlockTemplate(name=builtin_name(builtin), html_source=source, css_source="", sample_data=deepcopy(DEFAULT_SAMPLE))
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
                definition.name = (builtin_name(clone) + " (copy)")[:160]
                try:
                    definition.html_source = builtin_source(clone)
                except ValidationError:
                    return HttpResponseBadRequest("Unknown built-in template.")
                definition.css_source = ""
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
                    TemplateMeta.objects.filter(kind=TemplateMeta.BLOCK, key=user_key(current)).delete()
                    current.delete()
                    messages.success(request, "Template deleted.")
                    return HttpResponseRedirect(site.url("cms_templates") + "?tab=blocks")
        elif action == "replace":
            require(request, "change")
            try:
                imported = read_import(request.FILES.get("template_file"))
                # Update the stored row in place: an unsaved instance with this UUID would be INSERTed again.
                replacement = copy(definition)
                for key in DEFINITION_KEYS:
                    setattr(replacement, key, getattr(imported, key))
                replacement.imported_metadata = imported.imported_metadata
                if usage_count and request.POST.get("confirm_replace") != "yes":
                    raise ValidationError("Confirm applying replacement to existing blocks.")
                expected = int(request.POST.get("revision_guard", "-1"))
                with transaction.atomic():
                    save_definition(replacement, expected)
                    apply_imported_metadata(replacement)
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
                    from cms.models.blockitem import render_block_item_markdown
                    sample_items = [SimpleNamespace(**item, text_html=render_block_item_markdown(item["text"])) for item in values["items"]]
                    sample_block = SimpleNamespace(pk=0, template=builtin, **{name: values["block"][name] for name in ("title", "subtitle", "text")}, data=values["data"], items=SimpleNamespace(all=lambda: sample_items))
                    sample_page = SimpleNamespace(title=values["page"]["title"], get_absolute_url=lambda: values["page"]["url"])
                    _, root, _, adapt = preview_context(request)
                    context = RequestContext(adapt(request, root, values["lang"]), {"MEDIA_URL": settings.MEDIA_URL, "lang": values["lang"]})
                    html = cms_render_block(context, sample_block, sample_page, values["lang"])
                else:
                    html = validate_definition(candidate, existing=action != "preview")
                if action == "preview":
                    from .library import block_document, sandboxed
                    sample_path = urlsplit(candidate.sample_data.get("page", {}).get("url") or "/").path
                    if not sample_path.startswith("/") or sample_path.startswith("//"):
                        sample_path = "/"
                    lang = candidate.sample_data.get("lang", "en")
                    _, root, theme, adapt = preview_context(request)
                    # The selected site's base template, theme, brand and assets; same renderer as before.
                    return sandboxed(block_document(adapt(request, root, lang), html, lang, theme, sample_path))
                if action == "save":
                    if usage_count and not form.cleaned_data["confirm_apply"]:
                        raise ValidationError("Confirm applying changes to existing blocks and published pages.")
                    save_definition(candidate, form.cleaned_data["revision_guard"])
                    if not existing and request.GET.get("clone"):
                        copy_catalogue_details(request.GET["clone"], candidate)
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
    from .library import site_roots
    entry = template_library.entry(template_library.BLOCK, key) if existing or builtin else None
    return TemplateResponse(request, "admin/cms/editor/designer.html", {
        **site.each_context(request), "title": "Template Designer · " + definition.name, "form": form,
        "entry": entry, "preview_sites": site_roots(), "meta_query": urlencode({"kind": "block", "key": key}),
        "adminform": AdminForm(form, form.fieldsets, {}), "definition": definition, "builtin": builtin,
        "can_change": can_change, "can_add": request.user.has_perm("cms.add_blocktemplate"),
        "can_delete": existing and request.user.has_perm("cms.delete_blocktemplate"),
        "existing": existing, "usage_count": usage_count, "uses": uses, "reference": variable_reference(),
        "import_widget": UnfoldAdminFileFieldWidget().render("template_file", None, attrs={"id": "id_template_replace", "accept": ".json", "required": True}),
    })
