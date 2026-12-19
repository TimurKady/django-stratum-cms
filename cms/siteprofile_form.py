"""The one Site Profile form, shared by Unfold and Django's standard admin (#5).

Every value belongs to the site; nothing is inherited from the CMS singleton.
Sites is the main entry point: adding a site either takes an existing root
without a profile or creates a new root together with the profile.
"""
from django import forms
from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.files.storage import default_storage
from django.db import transaction
from django.utils.text import slugify

from cms.models import SiteProfile, WebPage
from cms.themes import BootswatchThemeCatalog
from cms.services.branding import RASTER_ACCEPT, VECTOR_ACCEPT, check_image, remove_unused_branding, store_image

IMAGES = ("logo", "favicon", "og_image")
# Open Graph consumers do not render SVG: that image stays raster.
VECTOR_IMAGES = {"logo", "favicon"}
KEEP = " Leave empty to keep the current image."
MODE_CHOICES = {
    "logo": (("none", "No logo (site title as text)"), ("custom", "Uploaded image")),
    "favicon": (("default", "Built-in CMS icon"), ("none", "No icon"), ("custom", "Uploaded image")),
    "og_image": (("none", "No image"), ("custom", "Uploaded image")),
}


class SiteProfileForm(forms.ModelForm):
    new_root_title = forms.CharField(required=False, max_length=200, label="New root page title",
        help_text="Leave the root empty to create a new root page with this title together with the site.")
    new_root_slug = forms.SlugField(required=False, label="New root page slug",
        help_text="Internal slug of the new root page; derived from the title when empty.")
    confirm_availability = forms.BooleanField(required=False, label="Confirm changing public site availability",
        help_text="Saving takes effect immediately. Turning the site off shows its maintenance page.")
    logo_mode = forms.ChoiceField(choices=MODE_CHOICES["logo"], label="Logo")
    logo_upload = forms.FileField(required=False, label="New logo image",
        help_text="Replaces the current logo when saved. PNG, JPEG, WebP, GIF, ICO or SVG, maximum 5 MB." + KEEP)
    favicon_mode = forms.ChoiceField(choices=MODE_CHOICES["favicon"], label="Favicon")
    favicon_upload = forms.FileField(required=False, label="New favicon image",
        help_text="Replaces the current favicon when saved. SVG, PNG or ICO recommended, maximum 5 MB." + KEEP)
    og_image_mode = forms.ChoiceField(choices=MODE_CHOICES["og_image"], label="Open Graph image")
    og_image_upload = forms.FileField(required=False, label="New Open Graph image",
        help_text="Shown when pages of this site are shared. PNG, JPEG, WebP or GIF (no SVG: social networks do not show it); "
                  "recommended 1200×630, maximum 5 MB." + KEEP)

    class Meta:
        model = SiteProfile
        fields = ("root", "site_name", "canonical_host", "languages", "x_default_language", "site_up",
                  "maintenance_message", "title", "light_theme", "dark_theme", "base_font_size", "brand_name", "default_description",
                  "robots_txt", "llms_txt", "contact_form_enabled", "contact_recipient", "contact_subject_prefix",
                  "contact_privacy_url")
        widgets = {"site_up": forms.CheckboxInput}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        catalogue = BootswatchThemeCatalog.get_choices()  # one catalogue for both selectors
        for name in ("light_theme", "dark_theme"):
            self.fields[name].choices = catalogue
        self._original_site_up = bool(self.instance.site_up) if self.instance.pk else False
        adding = self.instance.pk is None
        self.fields["root"].required = False
        roots = WebPage.objects.filter(parent__isnull=True)
        if adding:
            roots = roots.filter(site_profile__isnull=True)
        else:
            roots = roots.filter(site_profile__isnull=True) | roots.filter(pk=self.instance.root_id)
            for name in ("new_root_title", "new_root_slug"):
                self.fields.pop(name)
        self.fields["root"].queryset = roots.order_by("pk")
        self.fields["root"].help_text = "The root page of the site's page tree."
        self.fields["site_up"] = forms.BooleanField(required=False, label=SiteProfile._meta.get_field("site_up").verbose_name,
                                                    help_text=SiteProfile._meta.get_field("site_up").help_text)
        for name in ("site_name", "languages", "x_default_language", "light_theme", "dark_theme"):
            self.fields[name].required = True
        # K4: on creation the title and brand name start from the site name.
        for name in ("title", "brand_name"):
            self.fields[name].required = not adding
            if adding:
                self.fields[name].help_text += " Leave empty to use the site name."
        for name in IMAGES:
            path = getattr(self.instance, name)
            if name == "favicon" and path is None:
                mode = "default"
            else:
                mode = "custom" if path else "none"
            self.fields[f"{name}_mode"].initial = mode
        if getattr(settings, "CMS_EDITOR_ENABLED", False):
            from unfold.widgets import UnfoldAdminImageFieldWidget, UnfoldAdminSelectWidget, UnfoldAdminTextInputWidget, UnfoldBooleanSwitchWidget
            for name in IMAGES:
                self.fields[f"{name}_upload"].widget = UnfoldAdminImageFieldWidget()
                self.fields[f"{name}_mode"].widget = UnfoldAdminSelectWidget(choices=self.fields[f"{name}_mode"].choices)
            for name in ("new_root_title", "new_root_slug"):
                if name in self.fields:
                    self.fields[name].widget = UnfoldAdminTextInputWidget()
            for name in ("site_up", "confirm_availability", "contact_form_enabled"):
                self.fields[name].widget = UnfoldBooleanSwitchWidget()
        for name, placeholder in (("robots_txt", "User-agent: *\nDisallow: /drafts/\nAllow: /"),
                                  ("llms_txt", "# Site name\n\n> One-line description of the site.\n\n## Key pages\n- [Page](https://example.com/en/page/): what it covers")):
            if getattr(settings, "CMS_EDITOR_ENABLED", False):
                from unfold.widgets import UnfoldAdminTextareaWidget
                self.fields[name].widget = UnfoldAdminTextareaWidget()
            self.fields[name].widget.attrs.update(rows=10, spellcheck="false", placeholder=placeholder,
                                                  style="font-family:ui-monospace,SFMono-Regular,Menlo,Consolas,monospace")
        self.fields["contact_subject_prefix"].widget.attrs["placeholder"] = "[Site name]"
        self.fields["contact_privacy_url"].widget.attrs["placeholder"] = "/{lang}/privacy-notice/"
        for name in IMAGES:
            self.fields[f"{name}_upload"].widget.attrs["accept"] = VECTOR_ACCEPT if name in VECTOR_IMAGES else RASTER_ACCEPT
        self._images = {}

    def clean_languages(self):
        value = (self.cleaned_data.get("languages") or "").strip().lower()
        codes = [code.strip() for code in value.split(",") if code.strip()]
        if not codes or any(len(code) != 2 or not code.isascii() or not code.isalpha() for code in codes):
            raise ValidationError("Enter comma-separated two-letter language codes.")
        return ",".join(dict.fromkeys(codes))

    def clean_robots_txt(self):
        from cms.services.robots import validate
        return validate(self.cleaned_data.get("robots_txt") or "")

    def clean_llms_txt(self):
        from cms.services.robots import normalize_text
        text = normalize_text(self.cleaned_data.get("llms_txt") or "")
        if len(text.encode("utf-8")) > 100 * 1024:
            raise ValidationError("llms.txt must not exceed 100 KB.")
        if any(ord(char) < 32 and char not in "\n\t" for char in text):
            raise ValidationError("llms.txt must not contain control characters.")
        return text

    def clean(self):
        values = super().clean()
        adding = self.instance.pk is None
        if adding and not values.get("root"):
            title = (values.get("new_root_title") or "").strip()
            if not title:
                self.add_error("root", "Choose a root page without a site, or enter a title for a new root page.")
            elif WebPage.objects.filter(parent__isnull=True, slug=values.get("new_root_slug") or new_root_slug(title)).exists():
                self.add_error("new_root_slug", "A root page with this slug already exists.")
        elif adding and values.get("new_root_title"):
            self.add_error("new_root_title", "Choose either an existing root or a new root page, not both.")
        elif not adding and not values.get("root"):
            self.add_error("root", "A site needs its root page.")
        languages = (values.get("languages") or "").split(",")
        x_default = (values.get("x_default_language") or "").strip().lower()
        if values.get("languages") and x_default not in languages:
            self.add_error("x_default_language", "Choose one of the site languages.")
        if adding:
            for name in ("title", "brand_name"):
                if not (values.get(name) or "").strip():
                    values[name] = values.get("site_name") or ""
        original = self._original_site_up
        if adding and values.get("root"):
            # An existing root without a profile is currently served with the legacy value.
            from cms.models import SiteConfiguration
            config = SiteConfiguration.objects.filter(pk=1).first()
            original = bool(config and config.site_up)
        if bool(values.get("site_up")) != original and not values.get("confirm_availability"):
            self.add_error("confirm_availability", "Confirm the availability change before saving.")
        for name in IMAGES:
            upload = values.get(f"{name}_upload")
            if upload:
                try:
                    self._images[name] = check_image(upload, vector=name in VECTOR_IMAGES)
                except ValidationError as exc:
                    self.add_error(f"{name}_upload", exc)
                else:
                    # Choosing a new file means using it, whatever the option above says.
                    values[f"{name}_mode"] = "custom"
            elif values.get(f"{name}_mode") == "custom" and not getattr(self.instance, name):
                self.add_error(f"{name}_upload", "Choose an image or another option.")
        return values

    def _post_clean(self):
        # The new root does not exist yet; the model checks run once it does.
        if self.instance.pk is None and not self.cleaned_data.get("root"):
            from django.forms.models import construct_instance
            opts = self._meta
            self.instance = construct_instance(self, self.instance, opts.fields, opts.exclude)
            return
        super()._post_clean()

    def save(self, commit=True):
        instance = super().save(commit=False)
        if instance.pk is None and not instance.root_id:
            # K6: root and profile are created in the admin's transaction.
            title = self.cleaned_data["new_root_title"].strip()
            instance.root = WebPage(title=title, slug=self.cleaned_data.get("new_root_slug") or new_root_slug(title))
            instance._create_root = True
        old_files, new_files = [], []
        try:
            for name in IMAGES:
                old_files.append(getattr(instance, name))
                mode = self.cleaned_data[f"{name}_mode"]
                upload = self.cleaned_data.get(f"{name}_upload")
                if mode == "default":
                    setattr(instance, name, None)
                elif mode == "none":
                    setattr(instance, name, "")
                elif upload:
                    path = store_image(upload, self._images[name])
                    new_files.append(path)
                    setattr(instance, name, path)
                # "custom" without a new file keeps the stored image unchanged.
            if commit:
                save_profile(instance)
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


def save_profile(instance):
    """Save a profile, creating its new root page first in the same transaction."""
    with transaction.atomic():
        if getattr(instance, "_create_root", False):
            root = instance.root
            root.save()
            instance.root = root
            instance._create_root = False
        instance.save()


def new_root_slug(title):
    return slugify(title)[:50] or None
