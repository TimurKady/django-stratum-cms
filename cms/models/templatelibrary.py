"""Catalogue metadata of the template library (CMS 1.4.0).

Templates themselves stay where they are: files found by the Django template
loaders (CMS and host project) and ``BlockTemplate`` rows (Custom). These rows only
describe them for editors. The technical key (``PageBlock.template`` or
``WebPage.template``) is never changed through the catalogue.
"""
from django.db import models


class TemplateCategory(models.Model):
    """Purpose of a template, chosen by an administrator. Not a closed enum."""

    slug = models.SlugField(max_length=60, unique=True, help_text="Stable identifier used by declarative defaults and JSON export.")
    name = models.CharField(max_length=80, unique=True)
    position = models.PositiveIntegerField(default=0)

    class Meta:
        ordering = ("position", "name")
        verbose_name = "template category"
        verbose_name_plural = "template categories"

    def __str__(self):
        return self.name


class TemplateMeta(models.Model):
    """Editor-facing description of one block template or page layout, keyed by its technical identifier."""

    BLOCK = "block"
    LAYOUT = "layout"
    KINDS = ((BLOCK, "Block template"), (LAYOUT, "Page layout"))

    kind = models.CharField(max_length=16, choices=KINDS)
    key = models.CharField(max_length=255, help_text="PageBlock.template or WebPage.template value; read-only.")
    display_name = models.CharField(max_length=160, blank=True, help_text="Custom templates use BlockTemplate.name instead.")
    description = models.TextField(blank=True)
    category = models.ForeignKey(TemplateCategory, null=True, blank=True, on_delete=models.SET_NULL, related_name="templates")
    archived = models.BooleanField(default=False)
    thumbnail = models.CharField(max_length=500, blank=True, help_text="Image from the Media library shown on the catalogue card.")
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ("kind", "key")
        constraints = [models.UniqueConstraint(fields=("kind", "key"), name="cms_template_meta_kind_key")]
        verbose_name = "template catalogue entry"
        verbose_name_plural = "template catalogue entries"

    def __str__(self):
        return f"{self.get_kind_display()} {self.key}"
