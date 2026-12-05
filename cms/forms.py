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

from .models import WebPage, PageBlock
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

        self.fields["template"].choices = choices

        current = self.initial.get("template") or getattr(self.instance, "template", None)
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

# The End
