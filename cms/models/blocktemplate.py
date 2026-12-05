"""Editable definitions; page content and localized values stay in existing models."""
from uuid import uuid4
from django.db import models


class BlockTemplate(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid4, editable=False)
    name = models.CharField(max_length=160)
    html_source = models.TextField()
    css_source = models.TextField(blank=True)
    field_schema = models.JSONField(default=list, blank=True)
    sample_data = models.JSONField(default=dict, blank=True)
    revision = models.PositiveIntegerField(default=1, editable=False)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ("name", "pk")

    def __str__(self):
        return self.name
