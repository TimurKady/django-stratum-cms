# -*- coding: utf-8 -*-
"""
Web Site Admin Forms.

Version: 1.0.0
Author: Timur Kady
email: kadyevtr@yandex.com
"""

from __future__ import annotations

from django import forms
from django.utils.html import format_html
from cms.translator.utils import translate as _
from treenode.forms import TreeNodeForm

from cms.widgets import FlatJsonWidget

from .models import WebPage, PageBlock, BlockItem
from .templates import list_templates_in


class WebPageForm(TreeNodeForm):
    """WebPage Admin Form."""

    class Meta(TreeNodeForm.Meta):
        """Meta class for WebPageForm."""

        model = WebPage
        fields = (
            "title",
            "parent",
            "slug",
            "meta_description",
            "meta_keywords",
            "template",
            "assets",
            "published",
            "redirect_to",
            "visibility",
            "allowed_groups",
            "og_title",
            "og_description",
            "og_image",
        )
        widgets = {
            "assets": FlatJsonWidget,
        }


class PageBlockForm(forms.ModelForm):
    """PageBlock Admin Form."""

    template = forms.ChoiceField(label="Template Name", required=True)

    class Meta:
        """Meta class for PageBlockForm."""

        model = PageBlock
        fields = "__all__"
        widgets = {
            "data": FlatJsonWidget
        }

    def __init__(self, *args, **kwargs):
        """Initialize template choices for the page block form."""
        super().__init__(*args, **kwargs)

        templates = list_templates_in("website/blocks")

        choices = [("", _("— Choice template —"))]
        for template in templates:
            value = template.removeprefix("website/blocks/")
            label = value.rsplit("/", 1)[-1]
            choices.append((value, label))

        from cms.models import BlockTemplate
        choices.extend((f"user:{obj.pk}", f"User · {obj.name}") for obj in BlockTemplate.objects.all())

        self.fields["template"].choices = choices

        current = self.initial.get("template") or getattr(self.instance, "template", None)
        selected = self.data.get(self.add_prefix("template")) if self.is_bound else current
        if selected and selected.startswith("user:"):
            from cms.services.block_templates import get_definition
            from cms.widgets.schema import SchemaDataWidget
            try:
                definition = get_definition(selected)
            except forms.ValidationError:
                definition = None
            if definition:
                if any(field["path"].startswith("data.") for field in definition.field_schema):
                    self.fields["data"].widget = SchemaDataWidget(definition.field_schema)
                for field in definition.field_schema:
                    if field["path"].startswith("block."):
                        target = self.fields.get(field["path"].split(".")[1])
                        if target:
                            target.label = field.get("label") or target.label
                            target.help_text = field.get("help", target.help_text)
                            target.required = field.get("required", False)
                            if field.get("type") == "choice":
                                target.widget = forms.Select(choices=[("", "—"), *[(choice, choice) for choice in field["choices"]]], attrs={"class": "cms-schema-control"})
                            elif field.get("type") in {"textarea", "markdown"}:
                                target.widget = forms.Textarea(attrs={"rows": 5, "class": "cms-schema-control"})
        if current and current not in {value for value, label in choices}:
            self.fields["template"].choices.append((current, f"{current.rsplit('/', 1)[-1]} (missing)"))

        data_field = self.fields.get("data")
        if data_field is not None:
            current_help = data_field.help_text or ""
            data_field.help_text = format_html(
                "{}<br>{}",
                current_help,
                "Link mode: `<link>` -> `<current_url>/<link>`, `/<link>` -> `<root>/<link>`, `#<link>` -> `<current_url>/#<link>`, `?<link>` -> `<current_url>/?<link>`, `<absolute:link>` -> `<absolute:link>`",
            )

    def _post_clean(self):
        super()._post_clean()
        if self.errors or not self.instance.template.startswith("user:"):
            return
        from cms.services.block_templates import get_definition, validate_values
        from cms.services.user_block_renderer import project
        try:
            definition = get_definition(self.instance.template)
            from django.db import connection
            from cms.models import BlockTemplate
            if connection.in_atomic_block:
                definition = BlockTemplate.objects.select_for_update().get(pk=definition.pk)
            if self.instance.pk:
                values = project(self.instance, self.instance.page, "en")
            else:
                from types import SimpleNamespace
                values = project(SimpleNamespace(title=self.instance.title, subtitle=self.instance.subtitle, text=self.instance.text, data=self.instance.data, items=SimpleNamespace(all=lambda: [])), self.instance.page, "en")
            validate_values(definition.field_schema, values)
        except forms.ValidationError as exc:
            self.add_error(None, exc)

class BlockItemEditorForm(forms.ModelForm):
    class Meta:
        model = BlockItem
        fields = "__all__"

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        identifier = self.data.get(self.add_prefix("block")) if self.is_bound else self.instance.block_id or self.initial.get("block")
        block = PageBlock.objects.filter(pk=identifier).first() if str(identifier).isdecimal() else None
        if block and block.template.startswith("user:"):
            from cms.services.block_templates import get_definition
            definition = get_definition(block.template)
            for field in definition.field_schema:
                if field["path"].startswith("items."):
                    target = self.fields.get(field["path"].split(".")[1])
                    if target:
                        target.label = field.get("label") or target.label
                        target.help_text = field.get("help", target.help_text)
                        target.required = field.get("required", False)
                        if field.get("type") == "choice":
                            target.widget = forms.Select(choices=[("", "—"), *[(choice, choice) for choice in field["choices"]]], attrs={"class": "cms-schema-control"})
                        elif field.get("type") in {"textarea", "markdown"}:
                            target.widget = forms.Textarea(attrs={"rows": 5, "class": "cms-schema-control"})
                        elif field.get("type") == "image":
                            from cms.models import MediaFile
                            choices = [("", "—"), *MediaFile.objects.filter(width__isnull=False).values_list("file", "name")]
                            current = getattr(self.instance, field["path"].split(".")[1], "")
                            if current and current not in {choice[0] for choice in choices}:
                                choices.append((current, current))
                            target.widget = forms.Select(choices=choices, attrs={"class": "cms-schema-control"})

    def _post_clean(self):
        super()._post_clean()
        if self.errors or not self.instance.block_id or not self.instance.block.template.startswith("user:"):
            return
        from types import SimpleNamespace
        from cms.services.block_templates import get_definition, validate_values
        from cms.services.user_block_renderer import project
        from django.db import connection
        from cms.models import BlockTemplate
        try:
            block = self.instance.block
            definition = get_definition(block.template)
            if connection.in_atomic_block:
                definition = BlockTemplate.objects.select_for_update().get(pk=definition.pk)
            projected_block = SimpleNamespace(title=block.title, subtitle=block.subtitle, text=block.text, data=block.data, items=SimpleNamespace(all=lambda: [self.instance]))
            values = project(projected_block, block.page, "en")
            validate_values([field for field in definition.field_schema if field["path"].startswith("items.")], values)
        except forms.ValidationError as exc:
            self.add_error(None, exc)


# The End
