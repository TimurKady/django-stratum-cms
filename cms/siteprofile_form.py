"""Site profile form shared by Unfold and Django's standard admin."""
from django import forms
from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.files.storage import default_storage
from django.db import transaction
from pathlib import PurePath
from uuid import uuid4

from cms.models import SiteProfile
from cms.services.branding import remove_unused_branding


class SiteProfileForm(forms.ModelForm):
    logo_upload = forms.ImageField(required=False, help_text="Pillow-validated image, maximum 5 MB. Empty inherits global branding.")
    favicon_upload = forms.ImageField(required=False, help_text="Pillow-validated image, maximum 5 MB.")
    logo_mode = forms.ChoiceField(choices=(("inherit", "Inherit"), ("hide", "Hide"), ("custom", "Uploaded image")))
    favicon_mode = forms.ChoiceField(choices=(("inherit", "Inherit"), ("hide", "Hide"), ("custom", "Uploaded image")))
    override_site_name = forms.BooleanField(required=False, help_text="Unchecked inherits; checked uses the value, including empty.")
    override_title = forms.BooleanField(required=False)
    override_brand_name = forms.BooleanField(required=False)
    override_default_description = forms.BooleanField(required=False)

    class Meta:
        model = SiteProfile
        exclude = ("revision", "logo", "favicon")

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        if getattr(settings, "CMS_EDITOR_ENABLED", False):
            from unfold.widgets import UnfoldAdminImageFieldWidget, UnfoldAdminSelectWidget
            for name in ("logo", "favicon"):
                self.fields[f"{name}_upload"].widget = UnfoldAdminImageFieldWidget()
                self.fields[f"{name}_mode"].widget = UnfoldAdminSelectWidget(choices=self.fields[f"{name}_mode"].choices)
        for name in ("logo", "favicon"):
            path = getattr(self.instance, name)
            self.fields[f"{name}_mode"].initial = "inherit" if path is None else "custom" if path else "hide"
        for name in ("site_name", "title", "brand_name", "default_description"):
            self.fields[f"override_{name}"].initial = getattr(self.instance, name) is not None

    def clean(self):
        values = super().clean()
        for name in ("site_name", "title", "brand_name", "default_description"):
            values[name] = (values.get(name) or "") if values.get(f"override_{name}") else None
        for name in ("logo", "favicon"):
            upload = values.get(f"{name}_upload")
            if upload and (upload.size > 5 * 1024 * 1024 or PurePath(upload.name).suffix.lower() not in {".png", ".jpg", ".jpeg", ".webp", ".gif", ".ico"}):
                self.add_error(f"{name}_upload", "Upload a supported image no larger than 5 MB.")
            if values.get(f"{name}_mode") == "custom" and not upload and not getattr(self.instance, name):
                self.add_error(f"{name}_upload", "Choose an image or select inherit/hide.")
        return values

    def save(self, commit=True):
        instance = super().save(commit=False)
        old_files, new_files = [], []
        try:
            for name in ("logo", "favicon"):
                old_files.append(getattr(instance, name))
                mode = self.cleaned_data[f"{name}_mode"]
                upload = self.cleaned_data.get(f"{name}_upload")
                if mode == "inherit":
                    setattr(instance, name, None)
                elif mode == "hide":
                    setattr(instance, name, "")
                elif upload:
                    path = default_storage.save(f"cms/branding/{uuid4().hex}{PurePath(upload.name).suffix.lower()}", upload)
                    new_files.append(path)
                    setattr(instance, name, path)
            if commit:
                instance.save()
                self.save_m2m()
        except Exception:
            for path in new_files:
                default_storage.delete(path)
            raise
        # Admin uses commit=False; cleanup must run after save_model, not here.
        instance._replaced_branding_files = old_files
        if commit:
            transaction.on_commit(lambda: remove_unused_branding(old_files))
        return instance
