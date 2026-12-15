"""Root profiles reuse the existing administrative frontend and permissions."""
from django.contrib import admin
from django.urls import reverse
from django.utils.html import format_html

from cms.admin.base import ModelAdmin
from cms.siteprofile_form import SiteProfileForm
from cms.models import SiteProfile


@admin.register(SiteProfile)
class SiteProfileAdmin(ModelAdmin):
    form = SiteProfileForm
    list_display = ("root", "canonical_host", "light_theme", "dark_theme", "site_up")
    readonly_fields = ("root_link", "effective_values")
    fieldsets = (
        ("Site", {"fields": ("root", "root_link", "canonical_host", "effective_values")}),
        ("Appearance", {"fields": ("override_site_name", "site_name", "override_title", "title", "light_theme", "dark_theme", "logo_mode", "logo_upload", "favicon_mode", "favicon_upload")}),
        ("SEO and availability", {"fields": ("override_brand_name", "brand_name", "override_default_description", "default_description", "x_default_language", "languages", "site_up")}),
    )

    def root_link(self, obj):
        if obj and obj.root_id:
            return format_html('<a href="{}">Edit root page</a>', reverse(f"{self.admin_site.name}:cms_webpage_change", args=[obj.root_id]))
        return "Save a root to configure its profile."

    def effective_values(self, obj):
        from cms.services.site_context import context_for_page
        site = context_for_page(root_id=obj.root_id if obj else None)
        config = site.config
        from cms.services.branding import branding
        public = branding(config, "public_website")
        title = config.site_name if public.get("use_site_name") else public.get("title", config.site_name)
        return f"Saved effective values: title={title!r}, light={config.light_theme!r}, dark={config.dark_theme!r}, logo={public.get('logo', '')!r}, favicon={public.get('favicon', '')!r}, languages={','.join(site.languages)}, available={config.site_up}. Empty themes inherit; b selects Bootstrap."

    def get_form(self, request, obj=None, **kwargs):
        form = super().get_form(request, obj, **kwargs)
        # Domain changes require a trusted superuser as well as model permissions.
        form.base_fields["canonical_host"].disabled = not request.user.is_superuser
        if obj and obj.canonical_host and not request.user.is_superuser:
            form.base_fields["root"].disabled = True
        return form

    def save_model(self, request, obj, form, change):
        if not request.user.is_superuser:
            original = SiteProfile.objects.filter(pk=obj.pk).first() if obj.pk else None
            if obj.canonical_host != (original.canonical_host if original else None) or (original and original.canonical_host and original.root_id != obj.root_id):
                from django.core.exceptions import PermissionDenied
                raise PermissionDenied
        super().save_model(request, obj, form, change)

