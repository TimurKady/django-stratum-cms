"""Guarded editorial correction using the existing translation dictionary authority."""
import hashlib
from functools import partial

from django import forms
from django.contrib import messages
from django.contrib.admin.models import CHANGE, LogEntry
from django.core import signing
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import transaction
from django.http import HttpResponseNotAllowed, HttpResponseRedirect
from django.template.response import TemplateResponse
from unfold.widgets import UnfoldAdminSelectWidget, UnfoldAdminTextareaWidget

from cms.models import BlockItem, BlockItemI18n, PageBlock, PageBlockI18n, WebPage
from cms.cache import MenuCacheKeyManager, PageCacheKeyManager
from cms.models.blockitem import render_block_item_markdown
from cms.services.langs import LanguageResolver
from cms.services.translation_freshness import mark_complete, nodes_for
from cms.translator.approval import _field_values, _PATH_TOKEN, approve_group, refresh_entry
from cms.translator.models import APPROVED_MODEL, TranslationEntry
from cms.translator.services import get_translation_hash, lock_translation_keys

SALT = "cms.editor.translation-correction"


class CorrectionForm(forms.Form):
    source = forms.CharField(max_length=8000, widget=UnfoldAdminTextareaWidget(attrs={"rows": 4}))
    lang = forms.ChoiceField(widget=UnfoldAdminSelectWidget)
    translated = forms.CharField(max_length=8000, widget=UnfoldAdminTextareaWidget(attrs={"rows": 4}))
    revoke = forms.BooleanField(required=False, label="Replace an existing approved translation")

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["lang"].choices = [(lang, lang.upper()) for lang in LanguageResolver().get_active_languages()]


def snapshot(source, lang):
    """Find literal uses in the existing content and its materialized rows."""
    locations, uses = [], []
    for model, table, fk in ((PageBlock, "PageBlockI18n", "block"), (BlockItem, "BlockItemI18n", "item")):
        related = "page" if model is PageBlock else "block__page"
        for obj in model.objects.select_related(related).prefetch_related("i18n"):
            page = obj.page if model is PageBlock else obj.block.page
            localized = next((row for row in obj.i18n.all() if row.lang == lang), None)
            for node in nodes_for(obj, lang):
                if node.source_text != source:
                    continue
                field = "data_json." + node.json_path[5:] if node.json_path.startswith("data.") else node.json_path
                uses.append({"page_id": page.pk, "page": page.title, "object": str(obj), "field": field, "localized": localized is not None,
                             "source_type": "block" if model is PageBlock else "item", "source_pk": obj.pk})
                if localized:
                    _, old = _field_values(table, localized, field)
                    if not isinstance(old, str):
                        raise ValidationError("A translation location has incompatible data. Correct it first.")
                    loc = {"table": table, "pk": localized.pk, "source_object": fk, "source_pk": obj.pk,
                           "lang": lang, "source": source, "field": field, "old": old}
                    if table == "BlockItemI18n" and field == "text":
                        loc["text_html_old"] = localized.text_html
                    locations.append(loc)
    # Dictionary translations can also be used by dynamic title/SEO/menu rendering.
    for page in WebPage.objects.all():
        # Legacy page SEO/OG columns are no longer rendered (#5); only the title is.
        for field in ("title",):
            value = getattr(page, field) or ""
            if value.strip() == source:
                uses.append({"page_id": page.pk, "page": page.title, "object": "Page", "field": field, "localized": False})
        for placement in page.placements.all():
            if (placement.label or "").strip() == source:
                uses.append({"page_id": page.pk, "page": page.title, "object": "Menu", "field": "label", "localized": False})
    entry = TranslationEntry.objects.filter(hash=get_translation_hash(source), lang=lang).first()
    cache = None if entry is None else {"pk": entry.pk, "source": entry.source_text, "translated": entry.translated, "model": entry.model}
    return {"locations": locations, "uses": uses, "cache": cache}


def set_path(data, path, value):
    tokens = [(key if key else int(index)) for key, index in _PATH_TOKEN.findall(path)]
    node = data
    for token in tokens[:-1]:
        node = node[token]
    node[tokens[-1]] = value


def invalidate_dictionary_consumers():
    # Dictionary phrases can also occur in shared menus and host templates.
    # Advance CMS page revisions, without clearing the host cache globally.
    for page_id in WebPage.objects.values_list("pk", flat=True).iterator():
        PageCacheKeyManager.bump_render_revision_by_id(page_id)
    transaction.on_commit(MenuCacheKeyManager.bump_revision, robust=True)


def correction_view(site, request):
    # The dictionary applies globally; only a superuser can see every use and change it.
    if not request.user.is_superuser:
        raise PermissionDenied
    if request.method not in ("GET", "POST"):
        return HttpResponseNotAllowed(["GET", "POST"])
    form = CorrectionForm(request.POST or None)
    context = {**site.each_context(request), "title": "Correct translation", "form": form}
    if request.method == "POST" and form.is_valid():
        source, lang, new = (form.cleaned_data[key].strip() for key in ("source", "lang", "translated"))
        if not source or not new:
            form.add_error(None, "Source and translation must not be blank.")
        elif request.POST.get("action") == "review":
            try:
                state = snapshot(source, lang)
            except ValidationError as exc:
                form.add_error(None, exc)
            else:
                context.update(state=state, token=signing.dumps({"source": source, "lang": lang, "new": new,
                    "revoke": form.cleaned_data["revoke"], "state": state}, salt=SALT, compress=True))
        elif request.POST.get("action") == "apply":
            try:
                signed = signing.loads(request.POST.get("token", ""), salt=SALT, max_age=900)
                if (signed["source"], signed["lang"], signed["new"], signed["revoke"]) != (source, lang, new, form.cleaned_data["revoke"]):
                    raise ValidationError("The proposed correction changed. Review it again.")
                with transaction.atomic():
                    lock_translation_keys([(source, lang)])
                    reviewed_uses = signed["state"]["uses"]
                    list(WebPage.objects.select_for_update().filter(pk__in=sorted({use["page_id"] for use in reviewed_uses})).order_by("pk"))
                    for model, kind in ((PageBlock, "block"), (BlockItem, "item")):
                        ids = sorted({use["source_pk"] for use in reviewed_uses if use.get("source_type") == kind})
                        list(model.objects.select_for_update().filter(pk__in=ids).order_by("pk"))
                    state = snapshot(source, lang)
                    if state != signed["state"]:
                        raise ValidationError("The source, uses or dictionary changed. Review again.")
                    if not state["uses"]:
                        raise ValidationError("No CMS content uses this source text.")
                    cache = state["cache"]
                    if cache and cache["source"] != source:
                        raise ValidationError("The dictionary key belongs to a different source.")
                    if cache and cache["model"] == "approved" and cache["translated"] != new:
                        if not form.cleaned_data["revoke"]:
                            raise ValidationError("Replacing an approved value requires the explicit checkbox.")
                        outcome = refresh_entry(source=source, lang=lang, revoke_approval=True, apply=True)
                        if outcome.action != "refresh":
                            raise ValidationError("The approved value could not be revoked.")
                        cache = None
                    locations = []
                    for loc in state["locations"]:
                        value = {k: v for k, v in loc.items() if k != "text_html_old"}
                        value["new"] = new
                        if "text_html_old" in loc:
                            value["text_html"] = {"old": loc["text_html_old"], "new": render_block_item_markdown(new)}
                        locations.append(value)
                    group = {"lang": lang, "source": source, "new": new,
                             "source_sha256": hashlib.sha256(source.encode()).hexdigest(),
                             "cache_pk": cache["pk"] if cache else None,
                             "cache_old": cache["translated"] if cache else None, "locations": locations}
                    if locations:
                        outcome = approve_group(group, apply=True)
                        if outcome.action == "skip":
                            raise ValidationError("Correction refused: " + outcome.reason)
                    else:
                        # No materialized row exists (e.g. a page title). The
                        # reviewed source uses and dictionary snapshot are guarded
                        # under the same key lock; no provider is called here.
                        entry = TranslationEntry.objects.select_for_update().filter(hash=get_translation_hash(source), lang=lang).first()
                        locked_cache = None if entry is None else {"pk": entry.pk, "source": entry.source_text,
                                                                   "translated": entry.translated, "model": entry.model}
                        if locked_cache != cache:
                            raise ValidationError("The dictionary changed. Review again.")
                        if entry is None:
                            TranslationEntry.objects.create(hash=get_translation_hash(source), source_text=source, lang=lang, translated=new, model=APPROVED_MODEL)
                        else:
                            entry.translated, entry.model = new, APPROVED_MODEL
                            entry.save(update_fields=["translated", "model", "last_access"])
                    affected = set()
                    for loc in locations:
                        model = PageBlockI18n if loc["table"] == "PageBlockI18n" else BlockItemI18n
                        row = model.objects.select_for_update().get(pk=loc["pk"])
                        field = loc["field"]
                        if field.startswith("data_json."):
                            set_path(row.data_json, field[len("data_json."):], new)
                            row.save(update_fields=["data_json", "updated_at"])
                        else:
                            setattr(row, field, new)
                            fields = [field, "updated_at"]
                            if field == "text" and model is BlockItemI18n:
                                row.text_html = render_block_item_markdown(new)
                                fields.append("text_html")
                            row.save(update_fields=fields)
                        affected.add((loc["table"], loc["source_pk"]))
                    for table, pk in sorted(affected):
                        model = PageBlock if table == "PageBlockI18n" else BlockItem
                        # Recheck in a separate transaction to retain the global
                        # dictionary lock order when an entity has several keys.
                        instance = model.objects.get(pk=pk)
                        transaction.on_commit(partial(mark_complete, instance, lang), robust=True)
                    entry = TranslationEntry.objects.get(hash=get_translation_hash(source), lang=lang)
                    LogEntry.objects.log_actions(user_id=request.user.pk, queryset=TranslationEntry.objects.filter(pk=entry.pk),
                                                 action_flag=CHANGE, change_message="Approved translation correction.")
                    invalidate_dictionary_consumers()
            except (signing.BadSignature, KeyError, ValidationError) as exc:
                form.add_error(None, str(exc) if isinstance(exc, ValidationError) else "Review expired or invalid. Review again.")
            else:
                messages.success(request, "Translation approved and existing uses updated.")
                return HttpResponseRedirect(site.url("cms_translations"))
        else:
            form.add_error(None, "Select Review before applying a correction.")
    return TemplateResponse(request, "admin/cms/editor/translation_correction.html", context)
