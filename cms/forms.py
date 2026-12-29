# -*- coding: utf-8 -*-
"""
Web Site Admin Forms.

Version: 1.0.0
Author: Timur Kady
email: kadyevtr@yandex.com
"""

from __future__ import annotations

import re

from django import forms
from django.utils.html import format_html
from cms.translator.utils import translate as _
from treenode.forms import TreeNodeForm

from cms.widgets import FlatJsonWidget

from .models import WebPage, PageBlock, BlockItem


def template_select():
    """Unfold's select in the editor, Django's elsewhere (legacy admin has no Unfold)."""
    from django.conf import settings
    if getattr(settings, "CMS_EDITOR_ENABLED", False):
        from unfold.widgets import UnfoldAdminSelectWidget
        return UnfoldAdminSelectWidget()
    return forms.Select()


class WebPageForm(TreeNodeForm):
    """WebPage Admin Form."""

    class Meta(TreeNodeForm.Meta):
        """Meta class for WebPageForm."""

        model = WebPage
        fields = (
            "title",
            "parent",
            "slug",
            "template",
            "assets",
            "published",
            "redirect_to",
            "visibility",
            "allowed_groups",
        )
        widgets = {
            "assets": FlatJsonWidget,
        }

    def __init__(self, *args, **kwargs):
        """Page layouts by readable name (CMS 1.4.0); the stored value stays the layout key."""
        super().__init__(*args, **kwargs)
        field = self.fields.get("template")
        if field is not None:
            from cms.services.template_library import LAYOUT, choices
            current = getattr(self.instance, "template", None) if self.instance.pk else None
            self._original_template = current
            self.fields["template"] = forms.ChoiceField(
                label=field.label, required=True, initial=field.initial, disabled=field.disabled, widget=template_select(),
                choices=choices(LAYOUT, current or self.initial.get("template")),
                help_text="Page frame around the blocks. Archived and system layouts are not offered for new assignments.")

    def clean_template(self):
        from cms.services.template_library import LAYOUT, check_assignable
        value = self.cleaned_data["template"]
        check_assignable(LAYOUT, value, getattr(self, "_original_template", None))
        return value


STYLE_CLASSES = re.compile(r"^[A-Za-z0-9_:./-]+(?:\s+[A-Za-z0-9_:./-]+)*$")
STYLE_FIELDS = ("section_style", "content_style")


class PageBlockForm(forms.ModelForm):
    """PageBlock Admin Form."""

    template = forms.ChoiceField(label="Template", required=True,
                                 help_text="Choose by name. Archived templates are not offered for new blocks; Templates shows the technical keys.")
    section_style = forms.CharField(
        label="Section style", required=False, max_length=300,
        help_text="CSS classes of the full-width section: background and outer spacing, e.g. bg-body-tertiary or op-section-dark. "
                  "Stored as data.section_style.")
    content_style = forms.CharField(
        label="Content style", required=False, max_length=300,
        help_text="CSS classes of the inner content container: background, border, radius, padding, e.g. bg-white border rounded-3 p-4. "
                  "Empty keeps the template's own look. Used by Image, Banner and Tabs; stored as data.content_style.")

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

        from cms.services.template_library import BLOCK, choices as template_choices

        stored = getattr(self.instance, "template", None) if self.instance.pk else None
        self._original_template = stored
        current = self.initial.get("template") or getattr(self.instance, "template", None)
        choices = [("", _("— Choose template —")), *template_choices(BLOCK, stored)]
        self.fields["template"].choices = choices
        self.fields["template"].widget = template_select()
        self.fields["template"].widget.choices = self.fields["template"].choices

        stored_data = self.instance.data if isinstance(self.instance.data, dict) else {}
        for key in STYLE_FIELDS:
            self.fields[key].initial = stored_data.get(key, "") if isinstance(stored_data.get(key, ""), str) else ""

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

        data_field = self.fields.get("data")
        if data_field is not None:
            current_help = data_field.help_text or ""
            if selected == "horizontal_card.html":
                current_help = format_html(
                    "{}<br>{}", current_help,
                    'Horizontal Card: optional card_header_text, card_footer_text, image_alt_text, '
                    'image_position (left/right), image_width (25/33/50; default 33). '
                    'Image, icon and button fields are independent.'
                )
            data_field.help_text = format_html(
                "{}<br>{}",
                current_help,
                "Link mode: `<link>` -> `<current_url>/<link>`, `/<link>` -> `<root>/<link>`, `#<link>` -> `<current_url>/#<link>`, `?<link>` -> `<current_url>/?<link>`, `<absolute:link>` -> `<absolute:link>`",
            )

    def clean(self):
        """Write the explicit style fields into block data; an empty field removes only its own key."""
        cleaned = super().clean()
        data = cleaned.get("data")
        if not isinstance(data, dict):
            return cleaned
        data = dict(data)
        for key in STYLE_FIELDS:
            if self.add_prefix(key) not in self.data or key not in self.changed_data:
                continue  # Not submitted or unchanged: the data JSON keeps its value.
            value = " ".join((cleaned.get(key) or "").split())
            if value and not STYLE_CLASSES.match(value):
                self.add_error(key, "Use CSS class names separated by spaces (letters, digits, - _ : / .).")
                continue
            if value:
                data[key] = value
            else:
                data.pop(key, None)
        cleaned["data"] = data
        return cleaned

    def clean_template(self):
        from cms.services.template_library import BLOCK, check_assignable
        value = self.cleaned_data["template"]
        check_assignable(BLOCK, value, self._original_template)
        return value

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
