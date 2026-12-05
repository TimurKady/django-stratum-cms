# -*- coding: utf-8 -*-
"""
Website i18n Models

Version: 1.0.0
Author: Timur Kady
email: kadyevtr@yandex.com
"""

from __future__ import annotations

from django.db import models


class PageBlockI18n(models.Model):
    """Model storing localized content for page blocks."""

    block = models.ForeignKey("cms.PageBlock", related_name="i18n", on_delete=models.CASCADE, db_index=True)
    lang = models.CharField(max_length=2, db_index=True)
    title = models.TextField(blank=True, default="")
    subtitle = models.TextField(blank=True, default="")
    text = models.TextField(blank=True, default="")
    data_json = models.JSONField(default=dict, blank=True)
    source_fingerprint = models.CharField(max_length=64, null=True, blank=True, editable=False)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        """Meta data for PageBlockI18n model."""

        constraints = [
            models.UniqueConstraint(fields=["block", "lang"], name="uq_block_lang"),
        ]

    def __str__(self) -> str:
        """Return a human-readable representation of page block localization."""
        return f"{self.block_id}:{self.lang}"


class BlockItemI18n(models.Model):
    """Model storing localized content for block items."""

    item = models.ForeignKey("cms.BlockItem", related_name="i18n", on_delete=models.CASCADE, db_index=True)
    lang = models.CharField(max_length=2, db_index=True)
    title = models.TextField(blank=True, default="")
    subtitle = models.TextField(blank=True, default="")
    text = models.TextField(blank=True, default="")
    text_html = models.TextField(blank=True, default="")
    link_text = models.TextField(blank=True, default="")
    source_fingerprint = models.CharField(max_length=64, null=True, blank=True, editable=False)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        """Meta data for BlockItemI18n model."""

        constraints = [
            models.UniqueConstraint(fields=["item", "lang"], name="uq_item_lang"),
        ]

    def __str__(self) -> str:
        """Return a human-readable representation of block item localization."""
        return f"{self.item_id}:{self.lang}"


#TheEnd

