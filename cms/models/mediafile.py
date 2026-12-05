"""Library metadata; file bytes remain in the configured Django storage."""
from uuid import uuid4
from django.db import models


class MediaFile(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid4, editable=False)
    name = models.CharField(max_length=255)
    file = models.FileField(max_length=500, upload_to="cms/media/", unique=True)
    thumbnail = models.ImageField(max_length=500, blank=True, upload_to="cms/media/")
    size = models.PositiveBigIntegerField(default=0)
    width = models.PositiveIntegerField(null=True, blank=True)
    height = models.PositiveIntegerField(null=True, blank=True)
    uploaded_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ("-uploaded_at",)

    def __str__(self):
        return self.name
