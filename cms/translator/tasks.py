"""Scheduled maintenance of the translation cache."""

import logging
from datetime import timedelta

from celery import shared_task
from django.utils import timezone

from .models import TranslationEntry

logger = logging.getLogger(__name__)


@shared_task(name="cms.translator.tasks.cleanup_expired_cache")
def cleanup_expired_cache():
    """Delete at most 10,000 non-approved entries per run, rechecking access on deletion."""
    cutoff = timezone.now() - timedelta(days=90)
    deleted = 0
    try:
        for _ in range(10):
            ids = list(TranslationEntry.expirable().filter(last_access__lt=cutoff)
                       .order_by("pk").values_list("pk", flat=True)[:1000])
            if not ids:
                break
            count, _ = TranslationEntry.expirable().filter(pk__in=ids, last_access__lt=cutoff).delete()
            deleted += count
    except Exception:
        logger.exception("translator cache cleanup failed after deleting %s entries", deleted)
        raise
    logger.info("translator cache cleanup deleted %s entries", deleted)
    return deleted
