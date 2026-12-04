# -*- coding: utf-8 -*-
"""
Web Site Pages Models

Version: 1.0.0
Author: Timur Kady
email: kadyevtr@yandex.com
"""

from __future__ import annotations

import markdown # pyright: ignore[reportMissingModuleSource]
import re
from urllib.parse import urlsplit
from django.core.exceptions import ValidationError
from django.core.validators import URLValidator
from django.db import models
from django.utils.safestring import mark_safe
from cms.translator.utils import translate as _

from .pageblock import PageBlock


MARKDOWN_EXTENSIONS = [
    "markdown.extensions.extra",         # включает attr_list, tables и др.
    "markdown.extensions.admonition",    # блоки-подсказки
    "markdown.extensions.nl2br",         # \n → <br>, если текст идёт без параграфов
    "markdown.extensions.meta",
    # "markdown.extensions.toc",           # оглавление (если нужно)
]

FLAG_TOKEN_PATTERN = re.compile(r"\[flag:([a-z]{2})\]")


absolute_url_validator = URLValidator(schemes=("http", "https"))


def validate_block_item_link(value: str) -> None:
    """Allow absolute URLs plus relative site paths and anchors."""
    if not value:
        return

    if any(char.isspace() for char in value):
        raise ValidationError(_("Enter a valid link."))

    if value.startswith(("mailto:", "tel:")):
        return

    parts = urlsplit(value)
    if parts.scheme or parts.netloc:
        absolute_url_validator(value)
        return

    if value.startswith("//"):
        raise ValidationError(_("Enter a valid link."))

    if value.startswith(("/", "./", "../", "#", "?")):
        return

    if parts.path:
        return

    raise ValidationError(_("Enter a valid link."))


def _replace_flag_tokens(text: str) -> str:
    """Replace custom ``[flag:xx]`` tokens with stable flag image markup."""

    def _render_flag(match: re.Match[str]) -> str:
        country_code = match.group(1)
        return (
            f'<img class="flag-icon" src="/static/website/images/{country_code}.svg" '
            'alt="flag">'
        )

    return FLAG_TOKEN_PATTERN.sub(_render_flag, text)


def render_block_item_markdown(text: str | None) -> str:
    """Render block item markdown with custom inline flag token support."""

    markdown_source = _replace_flag_tokens(text or "")
    md = markdown.Markdown(extensions=MARKDOWN_EXTENSIONS, output_format="html5") # pyright: ignore[reportArgumentType]
    html = md.convert(markdown_source)
    return str(mark_safe(html))


class BlockItem(models.Model):
    """Model representing an item within a page block."""

    block = models.ForeignKey(
        PageBlock,
        related_name="items",
        on_delete=models.CASCADE,
        verbose_name="Block",
    )
    position = models.PositiveIntegerField(default=0)
    is_active = models.BooleanField(default=True)

    title = models.CharField(max_length=255, blank=True, verbose_name=_("Title"))
    subtitle = models.CharField(max_length=255, blank=True, verbose_name=_("Subtitle"))
    text = models.TextField(null=True, blank=True, verbose_name=_("Text"))
    icon = models.CharField(max_length=255, blank=True, verbose_name=_("Icon"))
    image = models.CharField(max_length=255, blank=True, verbose_name=_("Image"))
    link = models.CharField(
        max_length=200,
        blank=True,
        validators=[validate_block_item_link],
        verbose_name=_("Link"),
    )
    link_text = models.CharField(max_length=255, blank=True, verbose_name=_("Link Text"))
    
    text_html = models.TextField(null=True, blank=True, editable=False)

    class Meta:
        """Meta data for BlockItem model."""

        ordering = ["position"]

    def __str__(self) -> str:
        """Return a human-readable representation of the block item."""
        return f"{self.block} :: {self.position}"

    def save(self, *args, **kwargs):
        """Save method with position management within the parent block."""
        sibling_items = list(
            BlockItem.objects.filter(block=self.block).exclude(pk=self.pk).order_by("position")
        )

        if self.pk is None and not self.position:
            requested_position = len(sibling_items)
        else:
            requested_position = self.position or 0
        clamped_position = min(max(requested_position, 0), len(sibling_items))

        ordered_items = list(sibling_items)
        ordered_items.insert(clamped_position, self)

        updated_positions = []
        for index, item in enumerate(ordered_items):
            if item is self:
                self.position = index
                continue
            if item.position != index:
                updated_positions.append((item.pk, index))

        if self.text:
            self.text_html = self._render_text()

        super().save(*args, **kwargs)

        for item_pk, new_position in updated_positions:
            BlockItem.objects.filter(pk=item_pk).update(position=new_position)

    def _render_text(self) -> str:
        """Render html and meta from text"""
        return render_block_item_markdown(self.text)


# The End

