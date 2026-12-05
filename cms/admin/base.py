"""Explicitly selected admin presentation; no Unfold dependency in legacy mode."""
from django.conf import settings
from django.contrib import admin
from django.db import models
from cms.widgets import FlatJsonWidget
from import_export.admin import ImportExportModelAdmin as DjangoImportExportModelAdmin
from treenode.admin import TreeNodeModelAdmin as DjangoTreeNodeModelAdmin

if getattr(settings, "CMS_EDITOR_ENABLED", False):
    from unfold.admin import ModelAdmin as UnfoldModelAdmin, StackedInline as UnfoldStackedInline, TabularInline as UnfoldTabularInline
    from unfold.contrib.import_export.forms import ExportForm, ImportForm

    def tab_fieldsets(fieldsets):
        return [(name or "General", {**options, "classes": tuple(set(options.get("classes", ())) | {"tab"})}) for name, options in fieldsets]

    class ModelAdmin(UnfoldModelAdmin):
        def formfield_for_dbfield(self, db_field, request, **kwargs):
            field = super().formfield_for_dbfield(db_field, request, **kwargs)
            if isinstance(db_field, models.JSONField) and field and not isinstance(field.widget, FlatJsonWidget):
                field.widget.attrs["data-code-language"] = "json"
            return field

        class Media:
            css = {"all": ("cms/editor/designer.css",)}
            js = ("widgets/js/ace/ace.js", "widgets/js/ace/theme-github.js", "widgets/js/ace/mode-json.js", "widgets/js/ace/theme-tomorrow_night.js", "cms/editor/designer.js")

        def get_fieldsets(self, request, obj=None):
            return tab_fieldsets(getattr(self, "editor_fieldsets", None) or super().get_fieldsets(request, obj))

    class StackedInline(UnfoldStackedInline):
        tab = True

    class TabularInline(UnfoldTabularInline):
        tab = True

    class ImportExportModelAdmin(ModelAdmin, DjangoImportExportModelAdmin):
        import_form_class = ImportForm
        export_form_class = ExportForm

    class TreeNodeModelAdmin(DjangoTreeNodeModelAdmin, ModelAdmin):
        change_list_template = "admin/cms/editor/tree_change_list.html"
else:
    ModelAdmin = admin.ModelAdmin
    StackedInline = admin.StackedInline
    TabularInline = admin.TabularInline
    ImportExportModelAdmin = DjangoImportExportModelAdmin
    TreeNodeModelAdmin = DjangoTreeNodeModelAdmin
