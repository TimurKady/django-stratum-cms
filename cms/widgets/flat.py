# -*- coding: utf-8 -*-
"""

Flat-JSON-Widget

Use flatatt for neat HTML attribution.
Added value is None check to avoid NoneType in textarea.
Used mark_safe only once.
Added ability to more easily extend widget via media_additions.
Support for Django 3.2+.

Version: 0.0.1
Author: Timur Kady
Email: timurkady@yandex.com
"""

import json
from django.forms import Widget
from django.utils.safestring import mark_safe
from django.template.loader import render_to_string


class FlatJsonWidget(Widget):
    """Flat Json Wodget Class."""

    class Media:
        """Media class."""

        js = [
            "widgets/js/ace/ace.js",
            "widgets/js/ace/theme-github.js",
            "widgets/js/ace/mode-json.js",
            "widgets/js/flat-json-widget.js",
        ]
        css = {
            "all": ["widgets/css/flat-json-widget.css"]
        }

    def render(self, name, value, attrs=None, renderer=None):
        """Render widget."""
        if isinstance(value, dict):
            value = json.dumps(value, ensure_ascii=False)
        elif not value:
            value = "{}"

        attrs = self.build_attrs(attrs or {})
        attrs.setdefault("id", f"id_{name}")

        context = {
            "name": name,
            "field_id": attrs["id"],
            "value": value,
        }
        return mark_safe(
            render_to_string("widgets/flat_json_widget.html", context)
        )
