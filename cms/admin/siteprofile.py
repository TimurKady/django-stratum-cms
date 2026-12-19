"""Sites: the one place where a site's public configuration is created and edited (#5)."""
from django.contrib import admin, messages
from django.core.exceptions import PermissionDenied
from django.template.loader import render_to_string
from django.urls import reverse
from django.utils.html import format_html, format_html_join

from cms.admin.base import ModelAdmin
from cms.siteprofile_form import SiteProfileForm, save_profile
from cms.models import SiteConfiguration, SiteProfile, WebPage


def roots_without_profile():
    """Root pages that still render from the legacy singleton (transitional fallback)."""
    from cms.conf import private_roots
    roots = WebPage.objects.filter(parent__isnull=True, site_profile__isnull=True).order_by("pk")
    return [(root, (root.slug or "").lower() in private_roots()) for root in roots]


def initial_values(root=None):
    """Prefill: a legacy root's current values (K2), otherwise neutral CMS defaults."""
    from django.conf import settings
    from cms.services.site_context import legacy_values
    if root is not None:
        config = SiteConfiguration.objects.filter(pk=1).first()
        if config is not None:
            values = legacy_values(config)
            values["root"] = root.pk
            # Same as migration 0009: the root's legacy description becomes the site default.
            if not values.get("default_description"):
                values["default_description"] = (root.meta_description or "").strip()
            return values
    language = (getattr(settings, "LANGUAGE_CODE", "en") or "en")[:2].lower()
    values = {"languages": language, "x_default_language": language, "light_theme": "b", "dark_theme": "darkly",
              "site_up": False, "favicon": None, "logo": ""}
    if root is not None:
        values.update(root=root.pk, site_name=root.title)
    return values


IMAGE_LABELS = {
    "logo": ("logo", "No logo (site title as text)"),
    "favicon": ("favicon", "No icon"),
    "og_image": ("Open Graph image", "No image"),
}


def current_image(obj, name):
    """The stored image of a profile field: one presentation for logo, favicon and Open Graph."""
    from pathlib import PurePosixPath
    from django.core.files.storage import default_storage
    path = getattr(obj, name, "") if obj else ""
    label, empty = IMAGE_LABELS[name]
    context = {"label": label, "path": path, "empty": empty, "field": name}
    if name == "favicon" and obj is not None and path is None:
        context["empty"] = "Built-in CMS icon"
    if path:
        context.update(url=default_storage.url(path), filename=PurePosixPath(path).name,
                       missing=not default_storage.exists(path), vector=path.lower().endswith(".svg"))
    return render_to_string("admin/cms/current_image.html", context)


def discovery(obj):
    """What the three discovery files of this site serve now, and the robots.txt at launch."""
    from cms.services.site_context import context_for_page
    from cms.views.seo import SitemapView, canonical_origin, crawl_policy, effective_robots
    if getattr(obj, "_cms_discovery", None) is not None:  # three read-only fields, one computation
        return obj._cms_discovery
    site = context_for_page(root_id=obj.root_id, profile=obj)
    origin = canonical_origin(site)
    if not obj.canonical_host:
        state = ("none", "This site has no canonical host: it has no robots.txt, llms.txt or sitemap.xml of its own. "
                         "Set the canonical host (General) to serve them on its domain.")
    elif crawl_policy() != "launch":
        state = ("closed", "Prelaunch (WEBSITE_CRAWL_POLICY): robots.txt blocks all crawlers on every host; "
                           "sitemap.xml and llms.txt answer 404. The rules below apply after launch.")
    elif not obj.site_up:
        state = ("closed", "The site is unavailable (maintenance): robots.txt blocks all crawlers; "
                           "sitemap.xml and llms.txt answer 503. The rules below apply when it is available.")
    else:
        state = ("open", f"Served now on {origin}.")
    count = len(SitemapView().entries(site=site)) if obj.canonical_host else None
    obj._cms_discovery = {"state": state[0], "message": state[1], "origin": origin, "robots": effective_robots(site, obj).lines,
                          "custom_robots": bool((obj.robots_txt or "").strip()), "has_llms": bool((obj.llms_txt or "").strip()),
                          "count": count, "has_host": bool(obj.canonical_host)}
    return obj._cms_discovery


@admin.register(SiteProfile)
class SiteProfileAdmin(ModelAdmin):
    form = SiteProfileForm
    list_display = ("site_name", "root_link", "canonical_host", "languages", "site_up")
    list_display_links = ("site_name",)
    readonly_fields = ("root_link", "open_root", "logo_current", "favicon_current", "og_image_current",
                       "crawling_discovery", "robots_effective", "sitemap_info")
    search_fields = ("site_name", "title", "canonical_host", "root__title")
    general = ("root", "new_root_title", "new_root_slug", "open_root", "site_name", "canonical_host", "languages",
               "x_default_language", "site_up", "confirm_availability", "maintenance_message")
    fieldsets = (
        ("General", {"fields": general}),
        ("Appearance", {"fields": ("title", "light_theme", "dark_theme", "base_font_size", "logo_mode", "logo_current", "logo_upload",
                                   "favicon_mode", "favicon_current", "favicon_upload")}),
        ("SEO", {"fields": ("brand_name", "default_description", "crawling_discovery", "robots_txt", "robots_effective",
                            "llms_txt", "sitemap_info")}),
        ("Open Graph", {"fields": ("og_image_mode", "og_image_current", "og_image_upload")}),
        ("Contact Form", {"fields": ("contact_form_enabled", "contact_recipient", "contact_subject_prefix", "contact_privacy_url")}),
    )

    @admin.display(description="Crawling & discovery")
    def crawling_discovery(self, obj):
        context = discovery(obj) if obj and obj.pk else None
        return render_to_string("admin/cms/discovery.html", {"part": "status", "discovery": context})

    @admin.display(description="Effective robots.txt")
    def robots_effective(self, obj):
        context = discovery(obj) if obj and obj.pk else None
        return render_to_string("admin/cms/discovery.html", {"part": "robots", "discovery": context})

    @admin.display(description="Sitemap")
    def sitemap_info(self, obj):
        context = discovery(obj) if obj and obj.pk else None
        return render_to_string("admin/cms/discovery.html", {"part": "sitemap", "discovery": context})

    @admin.display(description="Current logo")
    def logo_current(self, obj):
        return current_image(obj, "logo")

    @admin.display(description="Current favicon")
    def favicon_current(self, obj):
        return current_image(obj, "favicon")

    @admin.display(description="Current Open Graph image")
    def og_image_current(self, obj):
        return current_image(obj, "og_image")

    @admin.display(description="Root page")
    def root_link(self, obj):
        if obj and obj.root_id:
            return format_html('<a class="text-primary-600 underline" href="{}">{} →</a>', reverse(f"{self.admin_site.name}:cms_webpage_change", args=[obj.root_id]), obj.root)
        return "—"

    @admin.display(description="Content")
    def open_root(self, obj):
        if obj and obj.root_id:
            return format_html('<a class="text-primary-600 underline" href="{}">Edit the pages of this site, starting at its root page →</a>',
                               reverse(f"{self.admin_site.name}:cms_webpage_change", args=[obj.root_id]))
        return "—"

    def get_fieldsets(self, request, obj=None):
        fieldsets = super().get_fieldsets(request, obj)
        hidden = {"open_root", "logo_current", "favicon_current", "og_image_current"} if obj is None else {"new_root_title", "new_root_slug"}
        if obj is None and not self.admin_site._registry[WebPage].has_add_permission(request):
            hidden |= {"new_root_title", "new_root_slug"}
        return [(name, {**options, "fields": tuple(f for f in options["fields"] if f not in hidden)}) for name, options in fieldsets]

    def get_form(self, request, obj=None, **kwargs):
        kwargs["fields"] = None
        form = super().get_form(request, obj, **kwargs)
        # Domain changes require a trusted superuser as well as model permissions.
        form.base_fields["canonical_host"].disabled = not request.user.is_superuser
        form.base_fields["root"].disabled = bool(obj and obj.canonical_host and not request.user.is_superuser)
        return form

    def get_changeform_initial_data(self, request):
        root = None
        if (root_id := request.GET.get("root", "")).isdecimal():
            root = WebPage.objects.filter(pk=root_id, parent__isnull=True, site_profile__isnull=True).first()
        values = initial_values(root)
        return {name: value for name, value in values.items() if name not in {"logo", "favicon", "og_image"}}

    def changelist_view(self, request, extra_context=None):
        pending = roots_without_profile()
        if pending and request.method == "GET":
            add = reverse(f"{self.admin_site.name}:cms_siteprofile_add")
            can_add = self.has_add_permission(request)
            label = lambda root, private: f"{root} (application root)" if private else str(root)
            if can_add:
                items = format_html_join(", ", '<a href="{}?root={}">{}</a>', ((add, root.pk, label(root, private)) for root, private in pending))
            else:
                items = ", ".join(label(root, private) for root, private in pending)
            messages.warning(request, format_html(
                "Root pages without their own site profile still use transitional settings from CMS 1.2: {}. "
                "Create a profile for each public root to complete the transition.", items))
        return super().changelist_view(request, extra_context)

    def save_model(self, request, obj, form, change):
        if not request.user.is_superuser:
            original = SiteProfile.objects.filter(pk=obj.pk).first() if obj.pk else None
            if obj.canonical_host != (original.canonical_host if original else None) or (original and original.canonical_host and original.root_id != obj.root_id):
                raise PermissionDenied
        if getattr(obj, "_create_root", False) and not self.admin_site._registry[WebPage].has_add_permission(request):
            raise PermissionDenied
        save_profile(obj)
