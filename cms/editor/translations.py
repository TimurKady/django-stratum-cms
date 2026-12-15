"""Translation overview and explicit jobs using the existing CMS services."""
from django.contrib import messages
from django.core.exceptions import PermissionDenied
from django.db.models import Q
from django.http import HttpResponseNotAllowed, HttpResponseRedirect
from django.template.response import TemplateResponse

from cms.models import BlockItemI18n, MaterializationJob, PageBlockI18n, WebPage
from cms.services.langs import LanguageResolver
from cms.services.render import PageRenderService
from cms.services.translation_freshness import fingerprint, nodes_for
from cms.tasks import InlineWebsiteTaskDispatchBackend
from cms.translator.config import runtime_settings


def translations_view(site, request):
    page_admin = site._registry[WebPage]
    if not page_admin.has_view_or_change_permission(request) or not all(
        site._registry[model].has_view_or_change_permission(request) for model in (PageBlockI18n, BlockItemI18n)
    ):
        raise PermissionDenied
    if request.method not in ("GET", "POST"):
        return HttpResponseNotAllowed(["GET", "POST"])
    languages = LanguageResolver().get_active_languages()
    pages = page_admin.get_queryset(request).prefetch_related("blocks__i18n", "blocks__items__i18n")
    pages = [page for page in pages if page_admin.has_view_or_change_permission(request, page)]
    by_id = {page.pk: page for page in pages}
    config = runtime_settings()
    if request.method == "POST":
        try:
            page = by_id[int(request.POST.get("page", ""))]
        except (ValueError, KeyError):
            raise PermissionDenied
        lang = request.POST.get("language", "")
        if lang not in LanguageResolver().get_active_languages(page) or not page_admin.has_change_permission(request, page) or not all(
            site._registry[model].has_change_permission(request) for model in (PageBlockI18n, BlockItemI18n)
        ):
            raise PermissionDenied
        service = PageRenderService()
        if not config["TRANSLATOR_AUTOMATIC_ENABLED"]:
            messages.error(request, "Automatic translation is disabled in Settings в†’ Translator.")
        elif isinstance(service.task_dispatcher.backend, InlineWebsiteTaskDispatchBackend):
            messages.error(request, "Configure a background worker before starting translation here.")
        else:
            payload = service._build_page_content_change_payload(instance=page, page=page, languages=[lang], include_materialization=True)
            job = service.materialization_job_queue_service.create_job(instance=page)
            try:
                service.materialization_job_queue_service.enqueue_job(job=job, payload=payload)
            except Exception:
                job.mark_failed("Unable to dispatch translation job; check worker configuration.")
                messages.error(request, "Unable to dispatch the job; check the worker configuration.")
            else:
                messages.success(request, "Translation job queued. Its result is shown in System.")
        return HttpResponseRedirect(site.url("cms_translations"))

    languages = sorted({lang for page in pages for lang in LanguageResolver().get_active_languages(page)})
    rows = []
    for page in pages:
        blocks = list(page.blocks.all())
        entities = [(block, list(block.i18n.all())) for block in blocks]
        entities += [(item, list(item.i18n.all())) for block in blocks for item in block.items.all()]
        cells = []
        for lang in LanguageResolver().get_active_languages(page):
            counts = {"missing": 0, "unknown": 0, "stale": 0, "current": 0}
            for entity, records in entities:
                row = next((record for record in records if record.lang == lang), None)
                if row is None:
                    counts["missing"] += 1
                elif row.source_fingerprint is None:
                    counts["unknown"] += 1
                elif row.source_fingerprint != fingerprint(nodes_for(entity, lang)):
                    counts["stale"] += 1
                else:
                    counts["current"] += 1
            cells.append({"lang": lang, "counts": counts})
        block_ids = [block.pk for block in blocks]
        item_ids = [item.pk for block in blocks for item in block.items.all()]
        jobs = MaterializationJob.objects.filter(
            Q(entity_type=MaterializationJob.EntityType.WEBPAGE, entity_id=page.pk)
            | Q(entity_type=MaterializationJob.EntityType.PAGEBLOCK, entity_id__in=block_ids)
            | Q(entity_type=MaterializationJob.EntityType.BLOCKITEM, entity_id__in=item_ids)
        ).order_by("-created_at")[:5]
        rows.append({"page": page, "cells": cells, "jobs": jobs})
    return TemplateResponse(request, "admin/cms/editor/translations.html", {
        **site.each_context(request), "title": "Translations", "rows": rows, "languages": languages,
        "engine": config["DEFAULT_TRANSLATION_ENGINE"], "enabled": config["TRANSLATOR_AUTOMATIC_ENABLED"],
        "dictionary_url": site.url("translator_translationentry_changelist"),
        "jobs_url": site.url("cms_materializationjob_changelist"),
        "correction_url": site.url("cms_translation_correct") if request.user.is_superuser else None,
    })
