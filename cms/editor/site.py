"""Task-oriented navigation on the existing Django admin site."""
from django.apps import apps
from django.conf import settings
from django.contrib import messages
from django.contrib.admin.models import ADDITION, CHANGE, LogEntry
from django.core.exceptions import PermissionDenied
from django.http import HttpResponseNotAllowed, HttpResponseRedirect
from django.template.response import TemplateResponse
from django.urls import path, reverse
from django.utils.translation import gettext_lazy as _
from unfold.sites import UnfoldAdminSite

from cms.models import MaterializationJob, SiteConfiguration, WebPage
from .forms import AppearanceForm, SettingsForm


class CmsAdminSite(UnfoldAdminSite):
    site_header = "CMS"
    site_title = "CMS administration"
    index_title = "Overview"
    index_template = "admin/cms/editor/overview.html"
    login_template = "admin/cms/editor/login.html"

    def get_sidebar_list(self, request):
        groups = self.navigation(request)
        for group in groups:
            group["items"] = self._get_navigation_items(request, group["items"])
        return groups

    def get_urls(self):
        return [
            path("settings/", self.admin_view(self.settings_view), name="cms_settings"),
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
        config_admin = self._registry.get(SiteConfiguration)
        can_configure = config_admin is not None and config_admin.has_module_permission(request) and config_admin.has_view_or_change_permission(request)
        user_label = settings.AUTH_USER_MODEL
        groups = [
            (_("Website"), [
                {"title": _("Overview"), "icon": "dashboard", "link": self.url("index")},
                self.model_link(request, "cms.WebPage", _("Pages"), "description"),
                self.model_link(request, "cms.PageBlock", _("Blocks"), "view_quilt"),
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
        if self.model_link(request, "cms.MaterializationJob", ""):
            context["recent_jobs"] = MaterializationJob.objects.order_by("-created_at")[:5]
        return super().index(request, extra_context={**context, **(extra_context or {})})

    def settings_view(self, request):
        return self.configuration_view(request, SettingsForm, _("Settings"), "cms_settings")

    def appearance_view(self, request):
        return self.configuration_view(request, AppearanceForm, _("Appearance"), "cms_appearance")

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
        form = form_class(request.POST if request.method == "POST" else None, instance=obj or SiteConfiguration())
        if not can_change:
            for field in form.fields.values():
                field.disabled = True
        if request.method == "POST" and form.is_valid():
            is_new = obj is None
            saved = form.save()
            LogEntry.objects.log_actions(
                user_id=request.user.pk, queryset=SiteConfiguration.objects.filter(pk=saved.pk),
                action_flag=ADDITION if is_new else CHANGE,
                change_message="Changed CMS " + str(title) + ": " + ", ".join(form.changed_data),
            )
            messages.success(request, _("Settings saved. Changes take effect immediately."))
            return HttpResponseRedirect(self.url(route))
        return TemplateResponse(request, "admin/cms/editor/configuration.html", {
            **self.each_context(request), "title": title, "form": form, "can_change": can_change,
            "is_appearance": route == "cms_appearance", "source_language": settings.LANGUAGE_CODE,
        })

    def system_view(self, request):
        links = self.technical_links(request)
        if not links:
            raise PermissionDenied
        return TemplateResponse(request, "admin/cms/editor/system.html", {
            **self.each_context(request), "title": _("System"), "technical_links": links,
            "translation_engine": getattr(settings, "DEFAULT_TRANSLATION_ENGINE", "mock"),
            "translation_mode": getattr(settings, "WEBSITE_TRANSLATION_MODE", "sync"),
            "source_language": settings.LANGUAGE_CODE,
        })
