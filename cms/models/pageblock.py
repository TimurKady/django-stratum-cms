# -*- coding: utf-8 -*-
"""
Pages Blocks Models

Version: 1.0.0
Author: Timur Kady
email: kadyevtr@yandex.com
"""

from __future__ import annotations

from django.core.exceptions import ValidationError
from django.db import models, transaction
from cms.translator.utils import translate as _

from .webpage import WebPage


class PageBlock(models.Model):
    """Model representing a block within a web page."""

    page = models.ForeignKey(WebPage, related_name="blocks", on_delete=models.CASCADE, verbose_name=_("Page"))
    template = models.CharField(max_length=255, help_text="Напр: blocks/hero.html", verbose_name=_("Template Name"))
    position = models.PositiveIntegerField(default=0, verbose_name=_("Position"))
    is_active = models.BooleanField(default=True, verbose_name=_("Is active"))
    title = models.CharField(max_length=200, null=True, blank=True, verbose_name=_("Page title"))
    subtitle = models.CharField(max_length=200, null=True, blank=True, verbose_name=_("Page subtitle"))
    text = models.TextField(null=True, blank=True, verbose_name=_("Page text"))

    data = models.JSONField(
        default=dict,
        blank=True,
        help_text=(
            "Available fields: `section_style`, `badge_text`, `icon`, `image`, "
            "`button1_text`, `button1_link`, `button1_style`, `button1_icon` "
            "`button2_text`, `button2_link`, `button2_style`, `button2_icon`, "
            "`currency`, `period`, `plan_type`"),
        verbose_name="Block Data",
    )

    class Meta:
        """Meta data for PageBlock model."""

        ordering = ["page", "position"]

    def __str__(self) -> str:
        """Return a human-readable representation of the page block."""
        if self.template.startswith("user:"):
            return f"{self.page.title} · {self.title or 'User block'}"
        return f"{self.page.slug} :: {self.template} :: {self.position} — {self.title}"

    def clean(self) -> None:
        """Custom model validation for data field."""
        if not isinstance(self.data, dict):
            raise ValidationError({"data": "Block data must be a JSON object."})
        keys = self.data.keys()
        allowed_keys = {
            "section_style", "content_style", "badge_text", "icon", "image",
            "button1_text", "button1_link", "button1_style", "button1_icon",
            "button2_text", "button2_link", "button2_style", "button2_icon",
            "currency", "period", "plan_type",
            "card_header_text", "card_footer_text", "image_alt_text",
            "image_position", "image_width",
        }
        for key in keys:
            if key not in allowed_keys:
                raise ValidationError(
                    f"Invalid key '{key}' in data field. Allowed keys are: {allowed_keys}"
                )

        return super().clean()

    def save(self, *args, **kwargs):
        """Save method with position management."""
        with transaction.atomic():
            siblings_queryset = PageBlock.objects.select_for_update().filter(page=self.page)
            if self.pk:
                siblings_queryset = siblings_queryset.exclude(pk=self.pk)

            siblings = list(siblings_queryset.order_by("position"))
            for index, block in enumerate(siblings):
                if block.position != index:
                    PageBlock.objects.filter(pk=block.pk).update(position=index)
                    block.position = index

            is_new_block_with_default_position = self.pk is None and self.position == 0
            if is_new_block_with_default_position:
                clamped_position = len(siblings)
            else:
                clamped_position = max(0, min(self.position, len(siblings)))
            PageBlock.objects.filter(page=self.page, position__gte=clamped_position).exclude(pk=self.pk).update(
                position=models.F("position") + 1
            )
            self.position = clamped_position
            super().save(*args, **kwargs)


# The End

