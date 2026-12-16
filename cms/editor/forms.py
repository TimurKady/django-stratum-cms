"""CMS-wide forms over the singleton: administration appearance and system settings only.

Public site properties are edited only in Sites (SiteProfile). Unknown metadata is preserved."""
from copy import deepcopy
from pathlib import PurePath
from uuid import uuid4

from django import forms
from django.core.exceptions import ValidationError
from django.core.files.storage import default_storage
from django.db import models, transaction
from django.db.models.fields.files import FieldFile
from unfold.widgets import UnfoldAdminTextInputWidget, UnfoldAdminTextareaWidget, UnfoldAdminImageFieldWidget, UnfoldAdminSelectWidget

from cms.models import SiteConfiguration
from cms.services.branding import PALETTE_CHOICES, branding


class SettingsForm(forms.ModelForm):
    """CMS-wide settings. Public site properties belong to each site profile (Sites)."""

    fieldsets = (("General", {"classes": ("tab",), "fields": ()}),)

    class Meta:
        model = SiteConfiguration
        fields = ()


class AppearanceForm(forms.ModelForm):
    administration_title = forms.CharField(label="Administration title", required=False, widget=UnfoldAdminTextInputWidget)
    palette = forms.ChoiceField(choices=PALETTE_CHOICES, widget=UnfoldAdminSelectWidget, required=False)
    administration_logo = forms.ImageField(label="Administration logo", required=False, widget=UnfoldAdminImageFieldWidget(attrs={"accept": "image/*"}))
    administration_favicon = forms.ImageField(label="Administration favicon", required=False, widget=UnfoldAdminImageFieldWidget(attrs={"accept": "image/*"}))
    fieldsets = (
        ("Administration", {"classes": ("tab",), "fields": ("administration_title", "administration_logo", "administration_favicon", "palette")}),
    )
    images = {"administration_logo": ("administration", "logo"), "administration_favicon": ("administration", "favicon")}

    class Meta:
        model = SiteConfiguration
        fields = ()

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        values = branding(self.instance, "administration")
        self.fields["administration_title"].initial = values.get("title", "")
        self.fields["palette"].initial = values.get("palette", "graphite-blue")
        for name, (section, key) in self.images.items():
            path = branding(self.instance, section).get(key)
            if path:
                self.fields[name].initial = FieldFile(self.instance, models.ImageField(storage=default_storage), path)

    def clean(self):
        cleaned = super().clean()
        metadata = self.instance.metadata
        if metadata is not None and not isinstance(metadata, dict):
            raise ValidationError("Additional data must be a JSON object; correct it in advanced configuration.")
        values = (metadata or {}).get("branding", {})
        if not isinstance(values, dict) or not isinstance(values.get("administration", {}), dict):
            raise ValidationError("Branding must contain JSON objects; correct it in advanced configuration.")
        for name in self.images:
            value = cleaned.get(name)
            if value and getattr(value, "size", 0) > 5 * 1024 * 1024:
                self.add_error(name, "Upload an image no larger than 5 MB.")
        return cleaned

    def save(self, commit=True):
        if not commit:
            raise ValueError("Appearance uploads require a committed save.")
        instance = super().save(commit=False)
        metadata = deepcopy(instance.metadata or {})
        sections = metadata.setdefault("branding", {})
        old_files, new_files = [], []
        for name, (section, key) in self.images.items():
            values = sections.setdefault(section, {})
            value = self.cleaned_data.get(name)
            if value is False or name in self.files:
                old_files.append(values.get(key) or "")
                if value is False:
                    values.pop(key, None)
                else:
                    path = default_storage.save(f"cms/branding/{uuid4().hex}{PurePath(value.name).suffix.lower()}", value)
                    new_files.append(path)
                    values[key] = path
        admin = sections.setdefault("administration", {})
        for field, key in (("administration_title", "title"), ("palette", "palette")):
            if field in self.data:
                admin[key] = self.cleaned_data[field]
        instance.metadata = metadata
        try:
            instance.save()
        except Exception:
            for path in new_files:
                default_storage.delete(path)
            raise
        def remove_replaced():
            from cms.services.branding import remove_unused_branding
            remove_unused_branding(old_files)
        transaction.on_commit(remove_replaced)
        return instance
