"""Templates (CMS 1.4.0): the template library on the existing admin site.

Block templates and page layouts in one catalogue with readable names, categories,
status, usage and visual previews; the Template Designer stays the editor of Custom
definitions. Previews reuse the public runtime: the block dispatcher
(``cms_render_block``), the restricted user renderer, the page builder and the
site's own base template, themes and assets.
"""
from copy import copy, deepcopy
from hashlib import sha256
import logging
import re
from types import SimpleNamespace
from urllib.parse import urlencode

from django import forms
from django.conf import settings
from django.contrib import messages
from django.contrib.admin.models import ADDITION, CHANGE, DELETION, LogEntry
from django.core import signing
from django.core.cache import cache
from django.core.exceptions import PermissionDenied, ValidationError
from django.core.paginator import Paginator
from django.db import transaction
from django.db.models import F
from django.http import HttpResponse, HttpResponseBadRequest, HttpResponseNotAllowed, HttpResponseRedirect
from django.shortcuts import get_object_or_404
from django.template import RequestContext
from django.template.response import TemplateResponse
from django.utils.cache import patch_cache_control
from django.utils.html import escape
from unfold.widgets import UnfoldAdminSelectWidget, UnfoldAdminTextareaWidget, UnfoldAdminTextInputWidget

from cms.cache import PageCacheKeyManager
from cms.models import BlockTemplate, MediaFile, PageBlock, TemplateCategory, TemplateMeta, WebPage
from cms.services import template_library as library
from cms.services.template_library import BLOCK, LAYOUT

logger = logging.getLogger(__name__)
SESSION_KEY = "cms.templates.library"
REMEMBERED = ("tab", "q", "category", "source", "status", "site", "page", "o")
PER_PAGE = 24
PREVIEW_WIDTHS = {"desktop": 1280, "mobile": 390}


# Permissions ---------------------------------------------------------------------------------

def can_view_library(user):
    return any(user.has_perm(f"cms.{perm}") for perm in (
        "view_blocktemplate", "change_blocktemplate", "view_templatemeta", "change_templatemeta"))


def can_pick(site, request):
    """Block editors may see the picker's thumbnails and sample previews without catalogue rights."""
    admin = site._registry[PageBlock]
    return can_view_library(request.user) or admin.has_add_permission(request) or admin.has_change_permission(request)


def require_library(request):
    if not can_view_library(request.user):
        raise PermissionDenied


def audit(request, obj, flag, message):
    LogEntry.objects.log_actions(user_id=request.user.pk, queryset=type(obj).objects.filter(pk=obj.pk), action_flag=flag, change_message=message)


def kind_of(value):
    if value not in library.KINDS:
        raise PermissionDenied  # unknown kinds are not a catalogue of this user
    return value


# Sites, pages and languages ------------------------------------------------------------------

def site_roots():
    roots = WebPage.objects.filter(parent__isnull=True).select_related("site_profile")
    named = [(root, getattr(getattr(root, "site_profile", None), "site_name", None) or root.title) for root in roots]
    return sorted(named, key=lambda pair: (pair[1].lower(), pair[0].pk))


def root_map():
    """{page_id: root page} from parent_id (one query); ``_path`` is not a reliable site boundary."""
    pages = {page.pk: page for page in WebPage.objects.only("pk", "parent_id", "title", "slug")}
    roots = {}
    for page in pages.values():
        node, seen = page, set()
        while node.parent_id and node.parent_id in pages and node.pk not in seen:
            seen.add(node.pk)
            node = pages[node.parent_id]
        roots[page.pk] = node
    return roots


def site_names():
    return {root.pk: name for root, name in site_roots()}


def languages_of(page):
    from cms.services.langs import LanguageResolver
    return list(LanguageResolver().get_active_languages(page)) or [settings.LANGUAGE_CODE[:2]]


def scope_page_ids(site_value, page_value):
    from cms.admin.pageblock import selected_root, tree_ids
    if page_value and str(page_value).isdecimal():
        return [int(page_value)]
    root = selected_root(site_value)
    if site_value and root is None:
        return []
    return tree_ids(root) if root else None


# Catalogue ------------------------------------------------------------------------------------

def thumbnail_version(row):
    if row.custom:
        return f"r{row.definition.revision}"
    if row.path:
        from cms.services.template_library import template_origin
        origin = template_origin(row.path)
        if origin is not None:
            stat = origin.stat()
            return sha256(f"{origin}:{stat.st_mtime_ns}:{stat.st_size}".encode()).hexdigest()[:12]
    return "0"


def card(site, request, row):
    perms = request.user
    query = urlencode({"kind": row.kind, "key": row.key})
    data = {
        "row": row, "query": query,
        "usage_url": site.url("cms_template_usage") + "?" + query,
        "preview_url": site.url("cms_template_preview") + "?" + query if not row.missing else "",
        "meta_url": site.url("cms_template_meta") + "?" + query if perms.has_perm("cms.change_templatemeta") and not row.missing else "",
        "thumbnail_frame": "",
    }
    if row.kind == BLOCK and not row.missing and not row.thumbnail_url:
        data["thumbnail_frame"] = site.url("cms_template_thumbnail") + "?" + urlencode({"key": row.key, "v": thumbnail_version(row)})
    if row.kind == BLOCK and (perms.has_perm("cms.view_blocktemplate") or perms.has_perm("cms.change_blocktemplate")):
        if row.custom:
            data["designer_url"] = site.url("cms_designer_edit", row.definition.pk)
        elif row.builtin:
            data["designer_url"] = site.url("cms_designer_new") + "?" + urlencode({"builtin": row.key})
        if perms.has_perm("cms.add_blocktemplate") and not row.missing:
            data["clone_url"] = site.url("cms_designer_new") + "?" + urlencode({"clone": row.key})
    return data


def filtered(rows, params):
    query = params.get("q", "").strip().lower()
    category, source, status = params.get("category", ""), params.get("source", ""), params.get("status", "active")
    result = []
    for row in rows:
        if query and query not in " ".join((row.name, row.description, row.key)).lower():
            continue
        if category == "none" and row.category is not None or category.isdecimal() and (row.category is None or str(row.category.pk) != category):
            continue
        if source and row.source != source:
            continue
        if status == "active" and row.archived or status == "archived" and not row.archived:
            continue
        result.append(row)
    order = params.get("o", "name")
    if order == "uses":
        result.sort(key=lambda row: (-row.uses, row.name.lower(), row.key))
    else:
        result.sort(key=lambda row: (row.name.lower(), row.key), reverse=order == "-name")
    return result


def library_view(site, request):
    require_library(request)
    if request.method != "GET":
        return HttpResponseNotAllowed(["GET"])
    if not request.GET:
        remembered = request.session.get(SESSION_KEY)
        if remembered:
            return HttpResponseRedirect(f"{request.path}?{remembered}")
    params = request.GET
    tab = params.get("tab", "blocks")
    kind = LAYOUT if tab == "layouts" else BLOCK
    page_ids = scope_page_ids(params.get("site", ""), params.get("page", ""))
    rows = library.entries(kind, page_ids=page_ids)
    if page_ids is not None:
        rows = [row for row in rows if row.uses]
    rows = filtered(rows, params)
    paginator = Paginator(rows, PER_PAGE)
    page_of_rows = paginator.get_page(params.get("p"))
    remembered = params.copy()
    for key in list(remembered):
        if key not in REMEMBERED or not remembered.get(key):
            del remembered[key]
    request.session[SESSION_KEY] = remembered.urlencode()
    from cms.admin.pageblock import page_tree, selected_root
    root = selected_root(params.get("site"))
    base = {key: value for key, value in params.items() if key in REMEMBERED and key != "tab"}
    context = {
        **site.each_context(request), "title": "Templates", "tab": tab, "kind": kind, "params": params,
        "tabs": [
            {"title": "Block templates", "link": "?" + urlencode({**base, "tab": "blocks"}), "active": kind == BLOCK, "has_permission": True},
            {"title": "Page layouts", "link": "?" + urlencode({**base, "tab": "layouts"}), "active": kind == LAYOUT, "has_permission": True},
        ],
        "cards": [card(site, request, row) for row in page_of_rows.object_list],
        "page_of_rows": page_of_rows, "total": paginator.count,
        "categories": TemplateCategory.objects.all(), "sources": library.SOURCES.items(),
        "sites": site_roots(), "pages": [(page, depth) for page, depth in page_tree(root)] if root else [],
        "can_add": kind == BLOCK and request.user.has_perm("cms.add_blocktemplate"),
        "can_categories": any(request.user.has_perm(f"cms.{perm}_templatecategory") for perm in ("view", "add", "change", "delete")),
        "pagination_query": urlencode({key: value for key, value in params.items() if key in REMEMBERED}),
    }
    if context["can_add"]:
        from unfold.widgets import UnfoldAdminFileFieldWidget
        context["import_widget"] = UnfoldAdminFileFieldWidget().render("template_file", None, attrs={"id": "id_template_import", "accept": ".json", "required": True})
    template = "admin/cms/editor/templates_results.html" if request.headers.get("X-Requested-With") == "fetch" else "admin/cms/editor/templates_library.html"
    return TemplateResponse(request, template, context)


# Catalogue entry: metadata, archive, restore ---------------------------------------------------

def image_choices():
    return [("", "Automatic preview")] + [(name, label) for name, label in MediaFile.objects.filter(width__isnull=False).order_by("name").values_list("file", "name")]


class MetaForm(forms.Form):
    display_name = forms.CharField(max_length=160, label="Display name", widget=UnfoldAdminTextInputWidget,
                                   help_text="Shown to editors. Changing it does not change the technical identifier, content or pages.")
    description = forms.CharField(max_length=library.DESCRIPTION_LIMIT, required=False, label="Description",
                                  widget=UnfoldAdminTextareaWidget(attrs={"rows": 3}), help_text="What the template is for, in a sentence or two.")
    category = forms.ModelChoiceField(TemplateCategory.objects.all(), required=False, empty_label=library.UNCATEGORIZED, widget=UnfoldAdminSelectWidget)
    thumbnail = forms.ChoiceField(required=False, label="Thumbnail", widget=UnfoldAdminSelectWidget,
                                  help_text="An image from Media, or an automatic preview from sample data.")

    def __init__(self, *args, current_thumbnail="", **kwargs):
        super().__init__(*args, **kwargs)
        options = image_choices()
        if current_thumbnail and current_thumbnail not in {value for value, _ in options}:
            options.append((current_thumbnail, current_thumbnail))
        self.fields["thumbnail"].choices = options


def meta_view(site, request):
    require_library(request)
    if request.method not in ("GET", "POST"):
        return HttpResponseNotAllowed(["GET", "POST"])
    kind = kind_of(request.GET.get("kind"))
    row = library.entry(kind, request.GET.get("key", ""))
    if row is None or row.missing:
        return HttpResponseBadRequest("Unknown template.")
    can_change = request.user.has_perm("cms.change_templatemeta")
    initial = {"display_name": row.name, "description": row.description, "category": row.category, "thumbnail": row.thumbnail}
    form = MetaForm(request.POST if request.method == "POST" and request.POST.get("action") == "save" else None, initial=initial, current_thumbnail=row.thumbnail)
    if not can_change:
        for field in form.fields.values():
            field.disabled = True
    query = urlencode({"kind": kind, "key": row.key})
    if request.method == "POST":
        if not can_change:
            raise PermissionDenied
        action = request.POST.get("action")
        if action in ("archive", "restore"):
            with transaction.atomic():
                meta = library.materialize(row)
                meta = TemplateMeta.objects.select_for_update().get(pk=meta.pk)
                meta.archived = action == "archive"
                meta.save(update_fields=["archived", "updated_at"])
                audit(request, meta, CHANGE, f"{'Archived' if meta.archived else 'Restored'} {kind} template {row.key}.")
            messages.success(request, f"“{row.name}” {'archived: existing pages keep rendering it; it is no longer offered for new blocks' if meta.archived else 'restored: it is offered again'}.")
            return HttpResponseRedirect(request.POST.get("next") if request.POST.get("next", "").startswith(site.url("cms_templates")) else site.url("cms_template_meta") + "?" + query)
        if action != "save":
            return HttpResponseBadRequest("Unknown action.")
        if form.is_valid():
            values = form.cleaned_data
            with transaction.atomic():
                meta = library.materialize(row)
                meta = TemplateMeta.objects.select_for_update().get(pk=meta.pk)
                changed = [name for name in ("display_name", "description", "category", "thumbnail") if form.initial.get(name) != values[name]]
                meta.description, meta.category, meta.thumbnail = values["description"], values["category"], values["thumbnail"]
                if row.custom:
                    if values["display_name"] != row.definition.name:
                        # The name of a Custom template is its BlockTemplate name. A revision step makes
                        # an open Designer form reload instead of writing the old name back.
                        BlockTemplate.objects.filter(pk=row.definition.pk).update(name=values["display_name"], revision=F("revision") + 1)
                        audit(request, row.definition, CHANGE, "Renamed in the template catalogue (definition unchanged).")
                else:
                    default = library.declared(kind).get(row.key, {}).get("name") or library.humanize(row.key)
                    meta.display_name = "" if values["display_name"] == default else values["display_name"]
                meta.save()
                audit(request, meta, CHANGE, f"Changed catalogue entry of {kind} template {row.key}: {', '.join(changed) or 'no changes'}.")
            messages.success(request, "Catalogue details saved. Pages, blocks and the template code are unchanged.")
            return HttpResponseRedirect(site.url("cms_template_meta") + "?" + query)
    return TemplateResponse(request, "admin/cms/editor/template_meta.html", {
        **site.each_context(request), "title": f"Templates · {row.name}", "row": row, "card": card(site, request, row),
        "form": form, "can_change": can_change, "query": query,
    })


# Categories ----------------------------------------------------------------------------------

def categories_view(site, request):
    user = request.user
    if not (can_view_library(user) or user.has_perm("cms.view_templatecategory")):
        raise PermissionDenied
    if request.method not in ("GET", "POST"):
        return HttpResponseNotAllowed(["GET", "POST"])
    errors = []
    if request.method == "POST":
        action = request.POST.get("action")
        required = {"add": ("add_templatecategory",), "rename": ("change_templatecategory",),
                    "delete": ("delete_templatecategory", "change_templatemeta")}.get(action)
        if required is None:
            return HttpResponseBadRequest("Unknown action.")
        if not all(user.has_perm(f"cms.{perm}") for perm in required):
            raise PermissionDenied
        try:
            if action == "add":
                category = library.create_category(request.POST.get("name"))
                audit(request, category, ADDITION, "Added template category.")
            else:
                category = get_object_or_404(TemplateCategory, pk=request.POST.get("category"))
                if action == "rename":
                    library.rename_category(category, request.POST.get("name"))
                    audit(request, category, CHANGE, "Renamed template category.")
                else:
                    target_id = request.POST.get("target", "")
                    target = get_object_or_404(TemplateCategory, pk=target_id) if target_id else None
                    audit(request, category, DELETION, f"Deleted template category; its templates moved to {target or library.UNCATEGORIZED}.")
                    moved = library.delete_category(category, target)
                    messages.success(request, f"Category deleted. {moved} template(s) moved to {target or library.UNCATEGORIZED}.")
        except ValidationError as exc:
            errors = exc.messages
        else:
            if action != "delete":
                messages.success(request, "Categories saved.")
            return HttpResponseRedirect(site.url("cms_template_categories"))
    counts = {}
    for kind in library.KINDS:
        for row in library.entries(kind, with_uses=False):
            counts[row.category.pk if row.category else None] = counts.get(row.category.pk if row.category else None, 0) + 1
    categories = list(TemplateCategory.objects.all())
    for category in categories:
        category.template_count = counts.get(category.pk, 0)
    return TemplateResponse(request, "admin/cms/editor/template_categories.html", {
        **site.each_context(request), "title": "Templates · Categories", "categories": categories, "errors": errors,
        "uncategorized": counts.get(None, 0),
        "can_add": user.has_perm("cms.add_templatecategory"), "can_change": user.has_perm("cms.change_templatecategory"),
        "can_delete": user.has_perm("cms.delete_templatecategory") and user.has_perm("cms.change_templatemeta"),
    })


# Where used -----------------------------------------------------------------------------------

def usage_view(site, request):
    require_library(request)
    if request.method != "GET":
        return HttpResponseNotAllowed(["GET"])
    kind = kind_of(request.GET.get("kind"))
    key = request.GET.get("key", "")
    row = library.entry(kind, key)
    name = row.name if row else library.humanize(key)
    roots, names = root_map(), site_names()
    rows = []
    hidden = 0
    if kind == BLOCK:
        admin = site._registry[PageBlock]
        if not admin.has_view_permission(request):
            raise PermissionDenied
        queryset = PageBlock.objects.filter(template=key).select_related("page").order_by("page_id", "position", "pk")
        total = queryset.count()
        visible = admin.get_queryset(request).filter(template=key).select_related("page").order_by("page_id", "position", "pk")
        for block in visible:
            if not admin.has_view_permission(request, block):
                continue
            root = roots.get(block.page_id)
            rows.append({"site": names.get(root.pk, root.title) if root else "", "page": block.page, "block": block,
                         "url": site.url("cms_pageblock_change", block.pk), "page_url": site.url("cms_webpage_change", block.page_id)})
    else:
        admin = site._registry[WebPage]
        if not admin.has_view_permission(request):
            raise PermissionDenied
        total = WebPage.objects.filter(template=key).count()
        for page in admin.get_queryset(request).filter(template=key).order_by("pk"):
            if not admin.has_view_permission(request, page):
                continue
            root = roots.get(page.pk)
            rows.append({"site": names.get(root.pk, root.title) if root else "", "page": page, "page_url": site.url("cms_webpage_change", page.pk)})
    hidden = total - len(rows)
    paginator = Paginator(rows, 50)
    page_of_rows = paginator.get_page(request.GET.get("p"))
    return TemplateResponse(request, "admin/cms/editor/template_usage.html", {
        **site.each_context(request), "title": f"Where used · {name}", "row": row, "kind": kind, "key": key, "name": name,
        "page_of_rows": page_of_rows, "total": total, "hidden": hidden,
        "query": urlencode({"kind": kind, "key": key}),
    })


# Rendering for previews and thumbnails ----------------------------------------------------------

def preview_request(request, page, lang, *, icon_font=True):
    """The admin request as the public renderer sees it for ``page`` (site, theme, language)."""
    adapter = copy(request)
    adapter.website_preview_page = page
    adapter.LANGUAGE_CODE = adapter.lang = lang
    if icon_font:
        from cms.services.preview_assets import preview_icon_font
        adapter.cms_preview_icon_font = preview_icon_font()
    return adapter


def sample_block(values, key):
    from cms.models.blockitem import render_block_item_markdown
    items = [SimpleNamespace(**item, text_html=render_block_item_markdown(item["text"])) for item in values["items"]]
    block = SimpleNamespace(pk=0, template=key, **{name: values["block"][name] for name in ("title", "subtitle", "text")},
                            data=values["data"], items=SimpleNamespace(all=lambda: items))
    page = SimpleNamespace(title=values["page"]["title"], get_absolute_url=lambda: values["page"]["url"])
    return block, page


def render_sample(row, lang, adapter, sample=None):
    """Sample data through the same dispatcher and renderers as a public page."""
    from cms.services.block_templates import get_definition, sample_values, validate_definition
    from cms.templatetags.block_render import cms_render_block
    if row.custom:
        definition = copy(get_definition(row.key))
        definition.sample_data = deepcopy(sample if sample is not None else definition.sample_data)
        definition.sample_data["lang"] = lang
        return validate_definition(definition, existing=False)
    payload = deepcopy(sample if sample is not None else library.BUILTIN_SAMPLE)
    payload["lang"] = lang
    values = sample_values(payload)
    block, page = sample_block(values, row.key)
    context = RequestContext(adapter, {"MEDIA_URL": settings.MEDIA_URL, "lang": lang})
    return cms_render_block(context, block, page, lang)


def render_existing(block, key, lang, adapter):
    """Read-only localized data of an existing block, rendered with template ``key``. Nothing is saved."""
    from cms.services.cache_builder import WebPageCacheBuilder
    from cms.templatetags.block_render import cms_render_block
    proxies = WebPageCacheBuilder().load_localized_blocks(block.page, lang)
    shown = next((proxy for proxy in proxies if proxy.pk == block.pk), None) or copy(block)
    shown.template = key
    context = RequestContext(adapter, {"MEDIA_URL": settings.MEDIA_URL, "lang": lang})
    return cms_render_block(context, shown, block.page, lang)


def theme_script(theme):
    if theme != "dark":
        return ""
    return ('<script>(function(){var t=window.CortexPublicTheme;if(t&&t.applyTheme){t.applyTheme("dark");}'
            '})();</script>')


def sandboxed(response, scripts=True):
    response["Content-Security-Policy"] = ("sandbox allow-scripts" if scripts else "sandbox") + "; frame-ancestors 'self'"
    response["X-Frame-Options"] = "SAMEORIGIN"
    response["Referrer-Policy"] = "no-referrer"
    patch_cache_control(response, private=True, no_store=True)
    return response


ICON_CLASS = re.compile(r"""class\s*=\s*["'][^"']*\bbi-[a-z0-9-]""")


def block_document(adapter, html, lang, theme="light", base_url="/", thumbnail=False):
    if thumbnail:
        # The opaque-origin sandbox cannot fetch the static font (CORS), so a thumbnail embeds it like the
        # full preview does, but only when the block shows icons; the document is cached as a whole.
        from cms.services.preview_assets import preview_icon_font
        icon_font = preview_icon_font() if ICON_CLASS.search(str(html)) else "data:font/woff2;base64,"
    else:
        icon_font = getattr(adapter, "cms_preview_icon_font", None)
    response = TemplateResponse(adapter, "admin/cms/editor/block_preview.html", {
        "rendered_block": html, "lang": lang, "preview_base_url": base_url,
        "preview_icon_font": icon_font, "preview_theme_script": theme_script(theme),
    })
    response.render()
    return response


def failure(message):
    return sandboxed(HttpResponse("Preview failed:\n" + message, status=400, content_type="text/plain; charset=utf-8"), scripts=False)


def thumbnail_view(site, request):
    """Small sample preview for a card: lazy-loaded by the browser and cached on the server."""
    if not can_pick(site, request):
        raise PermissionDenied
    if request.method != "GET":
        return HttpResponseNotAllowed(["GET"])
    row = library.entry(BLOCK, request.GET.get("key", ""))
    if row is None or row.missing:
        return failure("Unknown template.")
    cache_key = "cms:template-thumbnail:2:" + sha256(f"{row.key}:{thumbnail_version(row)}:{settings.LANGUAGE_CODE}".encode()).hexdigest()
    html = cache.get(cache_key)
    if html is None:
        lang = settings.LANGUAGE_CODE[:2]
        adapter = copy(request)
        adapter.LANGUAGE_CODE = adapter.lang = lang
        try:
            html = block_document(adapter, render_sample(row, lang, adapter), lang, thumbnail=True).content.decode()
        except Exception as exc:  # shown in the card instead of a successful-looking preview
            logger.warning("Template thumbnail failed for %s: %s", row.key, exc)
            return failure(str(exc))
        cache.set(cache_key, html, 3600)
    response = HttpResponse(html)
    # Same isolation as every preview: an opaque-origin sandbox; the site's own base scripts may run.
    sandboxed(response)
    response["Cache-Control"] = "private, max-age=600"
    return response


def preview_choices(site, request, kind, key, root, lang):
    """Sites, languages and (read-only, permitted) existing uses for the preview controls."""
    uses = []
    if kind == BLOCK:
        admin = site._registry[PageBlock]
        if admin.has_view_permission(request):
            for block in admin.get_queryset(request).filter(template=key).select_related("page").order_by("page_id", "position")[:100]:
                if admin.has_view_permission(request, block):
                    uses.append((block.pk, f"{block.page.title} · {block.title or 'Block #%s' % block.pk}"))
    else:
        admin = site._registry[WebPage]
        if admin.has_view_permission(request):
            for page in admin.get_queryset(request).filter(template=key).order_by("pk")[:100]:
                uses.append((page.pk, page.title))
    return uses


def preview_params(request):
    params = request.GET
    roots = site_roots()
    root = next((root for root, _ in roots if str(root.pk) == params.get("site")), roots[0][0] if roots else None)
    languages = languages_of(root) if root else [settings.LANGUAGE_CODE[:2]]
    lang = params.get("lang") if params.get("lang") in languages else languages[0]
    theme = "dark" if params.get("theme") == "dark" else "light"
    width = params.get("width") if params.get("width") in PREVIEW_WIDTHS else "desktop"
    return roots, root, languages, lang, theme, width


def preview_view(site, request):
    if request.method != "GET":
        return HttpResponseNotAllowed(["GET"])
    kind = kind_of(request.GET.get("kind"))
    if not (can_view_library(request.user) or kind == BLOCK and can_pick(site, request)):
        raise PermissionDenied
    key = request.GET.get("key", "")
    row = library.entry(kind, key)
    if row is None or row.missing:
        return HttpResponseBadRequest("Unknown template.")
    roots, root, languages, lang, theme, width = preview_params(request)
    uses = preview_choices(site, request, kind, key, root, lang)
    source = request.GET.get("data", "")
    render_query = {"kind": kind, "key": key, "site": root.pk if root else "", "lang": lang, "theme": theme, "data": source}
    return TemplateResponse(request, "admin/cms/editor/template_preview.html", {
        **site.each_context(request), "title": f"Preview · {row.name}", "row": row, "kind": kind, "card": card(site, request, row),
        "roots": roots, "root": root, "languages": languages, "lang": lang, "theme": theme, "width": width,
        "width_px": PREVIEW_WIDTHS[width], "uses": uses, "data": source,
        "render_url": site.url("cms_template_preview_render") + "?" + urlencode(render_query),
        "back": request.GET.get("back", "") if request.GET.get("back", "").startswith("/") and not request.GET.get("back", "").startswith("//") else "",
    })


def preview_render(site, request):
    if request.method != "GET":
        return HttpResponseNotAllowed(["GET"])
    kind = kind_of(request.GET.get("kind"))
    if not (can_view_library(request.user) or kind == BLOCK and can_pick(site, request)):
        raise PermissionDenied
    row = library.entry(kind, request.GET.get("key", ""))
    if row is None or row.missing:
        return failure("Unknown template.")
    _, root, _, lang, theme, _ = preview_params(request)
    source = request.GET.get("data", "")
    try:
        if kind == LAYOUT:
            page = get_object_or_404(WebPage, pk=source) if source.isdecimal() else root
            if page is None:
                return failure("There is no page to show this layout with. Create a site first.")
            if not site._registry[WebPage].has_view_permission(request, page):
                raise PermissionDenied
            languages = languages_of(page)
            lang = lang if lang in languages else languages[0]
            from cms.services.cache_builder import WebPageCacheBuilder
            builder = WebPageCacheBuilder()
            adapter = preview_request(request, page, lang)
            adapter.path = adapter.path_info = builder._build_page_request_path(page=page, lang=lang)
            shown = copy(page)
            shown.template = row.key  # in memory only; the page keeps its own layout
            html = builder.build_page_html(shown, lang, request=adapter)
            extra = f'<base href="{escape(adapter.path)}">' + theme_script(theme)
            html = re.sub(r"(<head(?:\s[^>]*)?>)", lambda match: match[0] + extra, html, count=1, flags=re.IGNORECASE)
            return sandboxed(HttpResponse(html))
        if source.isdecimal():
            block = get_object_or_404(PageBlock.objects.select_related("page"), pk=source)
            admin = site._registry[PageBlock]
            if not (admin.has_view_permission(request, block) and site._registry[WebPage].has_view_permission(request, block.page)):
                raise PermissionDenied
            languages = languages_of(block.page)
            lang = lang if lang in languages else languages[0]
            adapter = preview_request(request, block.page, lang)
            html = render_existing(block, row.key, lang, adapter)
            base = block.page.get_absolute_url()
        else:
            adapter = preview_request(request, root, lang) if root else preview_request(request, None, lang)
            html = render_sample(row, lang, adapter)
            base = "/"
        return sandboxed(block_document(adapter, html, lang, theme, base))
    except PermissionDenied:
        raise
    except Exception as exc:  # an explicit error, never a successful-looking preview
        logger.info("Template preview failed for %s %s: %s", kind, row.key, exc)
        message = "; ".join(exc.messages) if isinstance(exc, ValidationError) else f"{type(exc).__name__}: {exc}"
        return failure(message)


# Add block / change template -----------------------------------------------------------------

def picker_view(site, request):
    from cms.editor.content import content_snapshot, permitted
    source = request.POST if request.method == "POST" else request.GET
    if request.method not in ("GET", "POST"):
        return HttpResponseNotAllowed(["GET", "POST"])
    block = None
    if source.get("block"):
        block = get_object_or_404(PageBlock.objects.select_related("page"), pk=source.get("block"))
        permitted(site, request, PageBlock, "change", block)
        page = block.page
    else:
        page = get_object_or_404(WebPage, pk=source.get("page"))
        permitted(site, request, PageBlock, "add")
        if request.method == "POST":
            return HttpResponseNotAllowed(["GET"])
    permitted(site, request, WebPage, "change", page)
    problems, hidden, chosen = [], [], source.get("template", "")
    if request.method == "POST":
        try:
            with transaction.atomic():
                current = PageBlock.objects.select_for_update().select_related("page").get(pk=block.pk)
                try:
                    expected = signing.loads(request.POST.get("content_snapshot", ""), salt="cms.editor.content")
                except signing.BadSignature:
                    raise ValidationError("Reload this page before changing the template.")
                if expected != content_snapshot(current):
                    raise ValidationError("This block changed in another window. Reload before changing its template.")
                if chosen == current.template:
                    raise ValidationError("This block already uses this template.")
                library.check_assignable(BLOCK, chosen, current.template)
                problems, hidden = library.compatibility(current, chosen)
                if not problems and (not hidden or request.POST.get("confirm_hidden") == "yes"):
                    previous = current.template
                    current.template = chosen
                    current.save()
                    PageCacheKeyManager.bump_render_revision_by_id(page.pk)
                    site._registry[PageBlock].log_change(request, current, f"Changed template from {previous} to {chosen}; content unchanged.")
                    messages.success(request, "Template changed. All content fields keep their values.")
                    return HttpResponseRedirect(site.url("cms_pageblock_change", current.pk))
        except ValidationError as exc:
            problems = exc.messages
    rows = [row for row in library.entries(BLOCK, with_uses=False) if row.selectable]
    params = request.GET
    query, category = params.get("q", "").strip().lower(), params.get("category", "")
    shown = []
    for row in sorted(rows, key=lambda row: (row.category.position if row.category else 1 << 30, row.name.lower())):
        if query and query not in " ".join((row.name, row.description, row.key)).lower():
            continue
        if category == "none" and row.category is not None or category.isdecimal() and (row.category is None or str(row.category.pk) != category):
            continue
        shown.append(card(site, request, row))
    roots = root_map()
    root = roots.get(page.pk, page)
    languages = languages_of(page)
    for item in shown:
        extra = {"site": root.pk, "lang": languages[0], "back": request.get_full_path()}
        if block:
            extra["data"] = block.pk
        item["preview_url"] = site.url("cms_template_preview") + "?" + item["query"] + "&" + urlencode(extra)
    current_row = library.entry(BLOCK, block.template) if block else None
    context = {
        **site.each_context(request), "title": "Change block template" if block else "Select block template",
        "page": page, "picked_block": block, "cards": shown, "categories": TemplateCategory.objects.all(), "params": params,
        "site_name": site_names().get(root.pk, root.title), "languages": languages, "problems": problems, "hidden": hidden,
        "chosen": chosen, "current_row": current_row,
        "add_url": site.url("cms_pageblock_add"), "back_url": site.url("cms_pageblock_change", block.pk) if block else site.url("cms_webpage_change", page.pk),
        "content_snapshot": signing.dumps(content_snapshot(block), salt="cms.editor.content") if block else "",
    }
    template = "admin/cms/editor/template_picker_results.html" if request.headers.get("X-Requested-With") == "fetch" else "admin/cms/editor/template_picker.html"
    return TemplateResponse(request, template, context)
