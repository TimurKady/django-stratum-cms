"""Small forms over the existing singleton; unknown metadata is preserved."""
from copy import deepcopy

from django import forms
from django.core.exceptions import ValidationError
from unfold.widgets import UnfoldAdminTextInputWidget, UnfoldAdminTextareaWidget

from cms.models import SiteConfiguration


class SettingsForm(forms.ModelForm):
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
    class Meta:
        model = SiteConfiguration
        fields = ("light_theme", "dark_theme")
