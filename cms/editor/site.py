"""Task-oriented navigation on the existing Django admin site."""
from django.apps import apps
from django.conf import settings
from django.contrib import messages
from django.contrib.admin.models import ADDITION, CHANGE, LogEntry
from django.contrib.admin.helpers import AdminForm
from django.core.exceptions import PermissionDenied
from django.core.exceptions import ValidationError
from django.http import HttpResponseNotAllowed, HttpResponseRedirect
from django.template.response import TemplateResponse
from django.urls import path, reverse
from django.utils.translation import gettext_lazy as _
from django.utils.decorators import method_decorator
from django.views.decorators.debug import sensitive_post_parameters
from unfold.sites import UnfoldAdminSite

from cms.models import MaterializationJob, SiteConfiguration, WebPage
from cms.services.branding import branding, image_url, unfold_colors
from .forms import AppearanceForm, SettingsForm
from .translator_form import TranslatorForm


class CmsAdminSite(UnfoldAdminSite):
    site_header = "CMS"
    site_title = "CMS administration"
    index_title = "Overview"
    index_template = "admin/cms/editor/overview.html"
    login_template = "admin/cms/editor/login.html"

    def _get_config(self, key, *args):
        existing = super()._get_config(key, *args)
        if key not in {"COLORS", "SITE_TITLE", "SITE_HEADER", "SITE_LOGO", "SITE_FAVICONS"}:
            return existing
        values = branding(SiteConfiguration.get_solo(), "administration")
        if key == "COLORS":
            if not values.get("palette") and getattr(settings, "UNFOLD", {}).get("COLORS"):
                return existing
            return unfold_colors(existing, values.get("palette") or "graphite-blue")
        if key in {"SITE_TITLE", "SITE_HEADER"}:
            return values.get("title") or existing
        if key == "SITE_LOGO" and values.get("logo"):
            return image_url(values["logo"])
        if key == "SITE_FAVICONS" and values.get("favicon"):
            return [{"rel": "icon", "href": image_url(values["favicon"])}]
        return existing

    def get_sidebar_list(self, request):
        groups = self.navigation(request)
        for group in groups:
            group["items"] = self._get_navigation_items(request, group["items"])
        return groups

    def get_urls(self):
        from .content import content_action, preview
        from .media import media_view
        from .designer import designer_index, designer_edit
        from . import library
        from .translations import translations_view
        from .translation_correction import correction_view
        return [
            path("translations/correct/", self.admin_view(lambda request: correction_view(self, request)), name="cms_translation_correct"),
            path("translations/", self.admin_view(lambda request: translations_view(self, request)), name="cms_translations"),
            path("templates/", self.admin_view(lambda request: library.library_view(self, request)), name="cms_templates"),
            path("templates/entry/", self.admin_view(lambda request: library.meta_view(self, request)), name="cms_template_meta"),
            path("templates/categories/", self.admin_view(lambda request: library.categories_view(self, request)), name="cms_template_categories"),
            path("templates/usage/", self.admin_view(lambda request: library.usage_view(self, request)), name="cms_template_usage"),
            path("templates/preview/", self.admin_view(lambda request: library.preview_view(self, request)), name="cms_template_preview"),
            path("templates/preview/render/", self.admin_view(lambda request: library.preview_render(self, request)), name="cms_template_preview_render"),
            path("templates/thumbnail/", self.admin_view(lambda request: library.thumbnail_view(self, request)), name="cms_template_thumbnail"),
            path("templates/pick/", self.admin_view(lambda request: library.picker_view(self, request)), name="cms_template_pick"),
            # 1.1-1.3 URL of the library; kept for bookmarks and links (GET redirects, POST imports).
            path("block-designer/", self.admin_view(lambda request: designer_index(self, request)), name="cms_designer"),
            path("block-designer/new/", self.admin_view(lambda request: designer_edit(self, request)), name="cms_designer_new"),
            path("block-designer/<uuid:template_id>/", self.admin_view(lambda request, template_id: designer_edit(self, request, template_id)), name="cms_designer_edit"),
            path("media/", self.admin_view(lambda request: media_view(self, request)), name="cms_media"),
            path("pages/<int:page_id>/content/", self.admin_view(lambda request, page_id: content_action(self, request, page_id)), name="cms_content_action"),
            path("pages/<int:page_id>/preview/", self.admin_view(lambda request, page_id: preview(self, request, page_id)), name="cms_preview"),
            path("pages/<int:page_id>/preview/render/", self.admin_view(lambda request, page_id: preview(self, request, page_id, True)), name="cms_preview_render"),
            path("settings/", self.admin_view(self.settings_view), name="cms_settings"),
            path("settings/translator/", self.admin_view(self.translator_view), name="cms_translator"),
            path("appearance/", self.admin_view(self.appearance_view), name="cms_appearance"),
            path("system/", self.admin_view(self.system_view), name="cms_system"),
        ] + super().get_urls()

    def url(self, name, *args):
        return reverse(f"{self.name}:{name}", args=args)

    def model_link(self, request, label, title, icon="table"):
        model = apps.get_model(label)
        model_admin = self._registry.get(model)
        if model_admin is None or not model_admin.has_module_permission(request) or not model_admin.has_view_or_change_permission(request):
            return None
        return {"title": title, "icon": icon, "link": self.url(f"{model._meta.app_label}_{model._meta.model_name}_changelist")}

    def navigation(self, request):
        from .library import can_view_library
        config_admin = self._registry.get(SiteConfiguration)
        can_configure = config_admin is not None and config_admin.has_module_permission(request) and config_admin.has_view_or_change_permission(request)
        user_label = settings.AUTH_USER_MODEL
        groups = [
            (_("Website"), [
                {"title": _("Overview"), "icon": "dashboard", "link": self.url("index")},
                self.model_link(request, "cms.SiteProfile", _("Sites"), "language"),
                self.model_link(request, "cms.WebPage", _("Pages"), "description"),
                self.model_link(request, "cms.PageBlock", _("Blocks"), "view_quilt"),
                {"title": _("Translations"), "icon": "translate", "link": self.url("cms_translations")} if request.user.has_perm("cms.view_pageblocki18n") and request.user.has_perm("cms.view_blockitemi18n") else None,
                self.model_link(request, "cms.WebPagePlacement", _("Menus"), "menu"),
                {"title": _("Media"), "icon": "image", "link": self.url("cms_media")} if request.user.has_perm("cms.view_mediafile") else None,
                {"title": _("Templates"), "icon": "dashboard_customize", "link": self.url("cms_templates"),
                 "active": lambda request: request.path.startswith((self.url("cms_templates"), self.url("cms_designer")))} if can_view_library(request.user) else None,
                {"title": _("Appearance"), "icon": "palette", "link": self.url("cms_appearance")} if can_configure else None,
                {"title": _("Settings"), "icon": "settings", "link": self.url("cms_settings")} if can_configure else None,
            ]),
            (_("Administration"), [
                self.model_link(request, user_label, _("Users"), "person"),
                self.model_link(request, "auth.Group", _("Groups and permissions"), "group"),
                {"title": _("System"), "icon": "monitor_heart", "link": self.url("cms_system")} if self.technical_links(request) else None,
            ]),
        ]
        return [{"title": title, "separator": True, "items": [item for item in items if item]} for title, items in groups if any(items)]

    def technical_links(self, request):
        models = (
            ("cms.MaterializationJob", _("Content processing jobs")),
            ("cms.PageBlockI18n", _("Translated blocks")),
            ("cms.BlockItemI18n", _("Translated block items")),
            ("translator.TranslationEntry", _("Translation dictionary")),
            ("translator.TranslationBatchItem", _("Translation batch records")),
            ("cms.BlockItem", _("Block items")),
            ("cms.SiteConfiguration", _("Advanced site configuration")),
        )
        return [link for label, title in models if (link := self.model_link(request, label, title))]

    def index(self, request, extra_context=None):
        context = {"workspace_links": self.navigation(request), "page_summary": None, "recent_jobs": None}
        if self.model_link(request, "cms.WebPage", ""):
            context["page_summary"] = {"total": WebPage.objects.count(), "unpublished": WebPage.objects.filter(published=False).count()}
        if self.model_link(request, "cms.SiteProfile", ""):
            from cms.admin.siteprofile import roots_without_profile
            context["roots_without_profile"] = roots_without_profile()
            context["sites_link"] = self.url("cms_siteprofile_changelist")
        if self.model_link(request, "cms.MaterializationJob", ""):
            context["recent_jobs"] = MaterializationJob.objects.order_by("-created_at")[:5]
        return super().index(request, extra_context={**context, **(extra_context or {})})

    def settings_view(self, request):
        return self.configuration_view(request, SettingsForm, _("Settings"), "cms_settings")

    def appearance_view(self, request):
        return self.configuration_view(request, AppearanceForm, _("Appearance"), "cms_appearance")

    def translator_view(self, request):
        if not request.user.is_superuser:
            raise PermissionDenied
        return self.configuration_view(request, TranslatorForm, _("Translator"), "cms_translator")

    @method_decorator(sensitive_post_parameters("api_key"))
    def configuration_view(self, request, form_class, title, route):
        model_admin = self._registry[SiteConfiguration]
        obj = SiteConfiguration.objects.filter(pk=1).first()
        if not model_admin.has_view_or_change_permission(request, obj):
            raise PermissionDenied
        can_change = model_admin.has_change_permission(request, obj)
        if obj is None:
            can_change = can_change and model_admin.has_add_permission(request)
        if request.method not in ("GET", "POST"):
            return HttpResponseNotAllowed(["GET", "POST"])
        if request.method == "POST" and not can_change:
            raise PermissionDenied
        form = form_class(request.POST if request.method == "POST" else None, request.FILES or None, instance=obj or SiteConfiguration())
        if not can_change:
            for field in form.fields.values():
                field.disabled = True
        if request.method == "POST" and form.is_valid():
            if route == "cms_translator" and request.POST.get("action") == "test":
                try:
                    form.check_connection()
                except ValidationError as exc:
                    form.add_error(None, exc)
                else:
                    messages.success(request, _("Provider connection and model access verified. No settings were saved; translation generation was not tested."))
            else:
                return self.save_configuration(request, form, obj, title, route)
        config_tabs = []
        if route in {"cms_settings", "cms_translator"}:
            config_tabs = [{"title": "General", "link": self.url("cms_settings"), "active": route == "cms_settings", "has_permission": True}]
            if request.user.is_superuser:
                config_tabs.append({"title": "Translator", "link": self.url("cms_translator"), "active": route == "cms_translator", "has_permission": True})
        return TemplateResponse(request, "admin/cms/editor/configuration.html", {
            **self.each_context(request), "title": title, "form": form, "can_change": can_change,
            "adminform": AdminForm(form, form.fieldsets, {}, model_admin=model_admin),
            "config_tabs": config_tabs,
            "is_translator": route == "cms_translator",
            "api_key_configured": bool((obj and obj.translator_api_key_encrypted) or getattr(settings, "OPENAI_API_KEY", "")),
            "is_appearance": route == "cms_appearance", "source_language": settings.LANGUAGE_CODE,
            "sites_link": self.url("cms_siteprofile_changelist") if self.model_link(request, "cms.SiteProfile", "") else None,
        })

    def save_configuration(self, request, form, obj, title, route):
        is_new = obj is None
        saved = form.save()
        LogEntry.objects.log_actions(
            user_id=request.user.pk, queryset=SiteConfiguration.objects.filter(pk=saved.pk),
            action_flag=ADDITION if is_new else CHANGE,
            change_message="Changed CMS " + str(title) + ": " + ", ".join(form.changed_data),
        )
        messages.success(request, _("Settings saved. Changes take effect immediately."))
        return HttpResponseRedirect(self.url(route))

    def system_view(self, request):
        from cms.translator.config import runtime_settings
        translator = runtime_settings()
        links = self.technical_links(request)
        if not links:
            raise PermissionDenied
        return TemplateResponse(request, "admin/cms/editor/system.html", {
            **self.each_context(request), "title": _("System"), "technical_links": links,
            "translation_engine": translator["DEFAULT_TRANSLATION_ENGINE"],
            "translation_mode": translator["WEBSITE_TRANSLATION_MODE"],
            "source_language": settings.LANGUAGE_CODE,
        })
