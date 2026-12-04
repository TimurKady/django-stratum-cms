# -*- coding: utf-8 -*-
"""
Data base module for language translations.

Contains translations of texts extracted by language code and hash of the
source text.

Version: 0.1.0
Author: Timur Kady
Email: timurkady@yandex.com
"""

# import hashlib
from datetime import timedelta
from django.db import models
from django.utils.timezone import now


# ``TranslationEntry.model`` value of an operator-approved (editorial) translation (#49). It is not a
# provider name: provider output never replaces such a row, it never expires and only the explicit
# ``translation_approval refresh --revoke-approval`` operator command removes it. No schema change.
APPROVED_MODEL = "approved"


class TranslationEntry(models.Model):
    """Translation Entry Model."""

    hash = models.CharField(max_length=32, db_index=True)
    source_text = models.TextField()
    lang = models.CharField(max_length=8)
    translated = models.TextField()
    created_at = models.DateTimeField(auto_now_add=True)
    last_access = models.DateTimeField(auto_now=True, editable=False)
    model = models.CharField(max_length=64, default="mock")

    class Meta:
        """Meta class."""

        unique_together = ("hash", "lang")
        verbose_name = "Dictionary record"
        verbose_name_plural = "Dictionary"

    @property
    def is_approved(self) -> bool:
        """Return True for an operator-approved translation."""
        return self.model == APPROVED_MODEL

    @classmethod
    def expirable(cls):
        """Return entries the access-age cleanup may delete: never approved ones."""
        return cls.objects.exclude(model=APPROVED_MODEL)

    @classmethod
    def get_translation(cls, hash, lang="en"):
        """
        Find and return translation by hash and language.

        Automatically updates last_access timestamp.
        """
        entry = cls.objects.filter(hash=hash, lang=lang).first()
        if entry:
            # вручную обновляем last_access
            entry.last_access = now()
            entry.save(update_fields=["last_access"])
        return entry

    @classmethod
    def delete_old_entries(cls, months: int = 3):
        """Delete entries not accessed in the last `months` months."""
        cutoff = now() - timedelta(days=30 * months)
        deleted, _ = cls.expirable().filter(last_access__lt=cutoff).delete()
        return deleted


class TranslationBatchItem(models.Model):
    """Store mapping between provider batch custom_id and website translation target."""

    materialization_job = models.ForeignKey(
        "cms.MaterializationJob",
        related_name="translation_batch_items",
        on_delete=models.CASCADE,
    )
    custom_id = models.CharField(max_length=128, unique=True, db_index=True)
    entity = models.CharField(max_length=64)
    lang = models.CharField(max_length=8, db_index=True)
    json_path = models.CharField(max_length=255)
    source_text = models.TextField()
    translated_text = models.TextField(blank=True, default="")
    is_translated = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        """Meta class."""

        indexes = [
            models.Index(fields=["materialization_job", "lang"]),
            models.Index(fields=["materialization_job", "is_translated"]),
        ]


# The End
