"""Small forms over the existing singleton; unknown metadata is preserved."""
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
    fieldsets = (
        ("Website", {"classes": ("tab",), "fields": ("site_name", "languages", "site_up", "confirm_availability")}),
        ("SEO", {"classes": ("tab",), "fields": ("brand_name", "default_description", "x_default_language")}),
    )
    brand_name = forms.CharField(label="SEO brand name", required=False, widget=UnfoldAdminTextInputWidget)
    default_description = forms.CharField(label="Default SEO description", required=False, widget=UnfoldAdminTextareaWidget)
    x_default_language = forms.CharField(label="SEO fallback language", required=False, max_length=2, widget=UnfoldAdminTextInputWidget,
                                       help_text="Two-letter language code; empty uses the existing renderer default (en).")
    confirm_availability = forms.BooleanField(label="Confirm changing public site availability", required=False,
        help_text="Saving changes takes effect immediately. Turning the site off shows the maintenance page.")

    class Meta:
        model = SiteConfiguration
        fields = ("site_name", "languages", "site_up")
        widgets = {"site_name": UnfoldAdminTextInputWidget, "languages": UnfoldAdminTextInputWidget}
        labels = {"site_up": "Public site available", "languages": "Website languages"}
        help_texts = {"languages": "Comma-separated language codes. The source language is configured by the host project."}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._original_site_up = self.instance.site_up
        metadata = self.instance.metadata
        seo = metadata.get("seo", {}) if isinstance(metadata, dict) else {}
        if isinstance(seo, dict):
            for name in ("brand_name", "default_description", "x_default_language"):
                self.fields[name].initial = seo.get(name, "")

    def clean_x_default_language(self):
        value = self.cleaned_data["x_default_language"].strip().lower()
        if value and (len(value) != 2 or not value.isascii() or not value.isalpha()):
            raise ValidationError("Enter a two-letter language code.")
        return value

    def clean(self):
        cleaned = super().clean()
        if cleaned.get("site_up") != self._original_site_up and not cleaned.get("confirm_availability"):
            self.add_error("confirm_availability", "Confirm the availability change before saving.")
        metadata = self.instance.metadata
        if metadata is not None and (not isinstance(metadata, dict) or not isinstance(metadata.get("seo", {}), dict)):
            raise ValidationError("Additional data / seo must be a JSON object. Correct it in the technical configuration first.")
        return cleaned

    def save(self, commit=True):
        instance = super().save(commit=False)
        metadata = deepcopy(instance.metadata or {})
        seo = metadata.setdefault("seo", {})
        for name in ("brand_name", "default_description", "x_default_language"):
            if name in self.changed_data:
                value = self.cleaned_data[name]
                if value:
                    seo[name] = value
                else:
                    seo.pop(name, None)
        instance.metadata = metadata
        if commit:
            instance.save()
        return instance


class AppearanceForm(forms.ModelForm):
    administration_title = forms.CharField(label="Administration title", required=False, widget=UnfoldAdminTextInputWidget)
    palette = forms.ChoiceField(choices=PALETTE_CHOICES, widget=UnfoldAdminSelectWidget, required=False)
    administration_logo = forms.ImageField(label="Administration logo", required=False, widget=UnfoldAdminImageFieldWidget(attrs={"accept": "image/*"}))
    administration_favicon = forms.ImageField(label="Administration favicon", required=False, widget=UnfoldAdminImageFieldWidget(attrs={"accept": "image/*"}))
    public_logo = forms.ImageField(label="Website logo", required=False, widget=UnfoldAdminImageFieldWidget(attrs={"accept": "image/*"}))
    public_favicon = forms.ImageField(label="Website favicon", required=False, widget=UnfoldAdminImageFieldWidget(attrs={"accept": "image/*"}))
    fieldsets = (
        ("Administration", {"classes": ("tab",), "fields": ("administration_title", "administration_logo", "administration_favicon", "palette")}),
        ("Public Website", {"classes": ("tab",), "fields": ("site_name", "public_logo", "public_favicon", "light_theme", "dark_theme")}),
    )
    images = {"administration_logo": ("administration", "logo"), "administration_favicon": ("administration", "favicon"),
              "public_logo": ("public_website", "logo"), "public_favicon": ("public_website", "favicon")}

    class Meta:
        model = SiteConfiguration
        fields = ("site_name", "light_theme", "dark_theme")
        widgets = {"site_name": UnfoldAdminTextInputWidget, "light_theme": UnfoldAdminSelectWidget, "dark_theme": UnfoldAdminSelectWidget}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        # Existing clients posting just theme fields retain their site name.
        self._apply_public_name = self.is_bound and "site_name" in self.data
        if self.is_bound and "site_name" not in self.data:
            self.data = self.data.copy()
            self.data["site_name"] = self.instance.site_name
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
        if not isinstance(values, dict) or any(not isinstance(values.get(section, {}), dict) for section in ("administration", "public_website")):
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
        if self._apply_public_name or any(name in self.files or self.cleaned_data.get(name) is False for name in ("public_logo", "public_favicon")):
            sections.setdefault("public_website", {})["use_site_name"] = True
        instance.metadata = metadata
        try:
            instance.save()
        except Exception:
            for path in new_files:
                default_storage.delete(path)
            raise
        def remove_replaced():
            current = SiteConfiguration.objects.get(pk=instance.pk)
            referenced = {branding(current, section).get(key) for section, key in self.images.values()}
            for path in old_files:
                if path.startswith("cms/branding/") and path not in referenced:
                    default_storage.delete(path)
        transaction.on_commit(remove_replaced)
        return instance
