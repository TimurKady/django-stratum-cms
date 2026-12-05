"""Typed controls for declared keys; undeclared existing JSON values are retained."""
import json
from django import forms
from django.utils.html import format_html, format_html_join
from .flat import FlatJsonWidget


class SchemaDataWidget(forms.Widget):
    def __init__(self, schema, attrs=None):
        super().__init__(attrs)
        self.schema = [field for field in schema if field["path"].startswith("data.")]

    @property
    def media(self):
        return FlatJsonWidget().media

    def render(self, name, value, attrs=None, renderer=None):
        if isinstance(value, str):
            try:
                value = json.loads(value or "{}")
            except (ValueError, TypeError):
                return format_html('<p>Invalid JSON. Correct the data below.</p>{}', forms.Textarea(attrs={"rows": 8, "data-code-language": "json"}).render(name, value, attrs=attrs))
        value = {} if value is None else value
        if not isinstance(value, dict):
            return format_html('<p>Block data must be a JSON object.</p>{}', forms.Textarea(attrs={"rows": 8, "data-code-language": "json"}).render(name, json.dumps(value), attrs=attrs))
        rows = []
        keys = set()
        for field in self.schema:
            key = field["path"].split(".")[1]
            keys.add(key)
            widget = forms.Textarea(attrs={"rows": 3}) if field.get("type") in {"textarea", "markdown"} else forms.TextInput()
            if field.get("type") == "choice":
                widget = forms.Select(choices=[("", "—"), *[(choice, choice) for choice in field["choices"]]])
            elif field.get("type") == "image":
                from cms.models import MediaFile
                widget = forms.Select(choices=[("", "—"), *MediaFile.objects.filter(width__isnull=False).values_list("file", "name")])
                if value.get(key) and value[key] not in {choice[0] for choice in widget.choices}:
                    widget.choices = [*widget.choices, (value[key], value[key])]
            widget.attrs.update({"aria-label": field.get("label") or key, "class": "cms-schema-control"})
            rows.append(format_html('<div class="cms-schema-field"><label>{}</label>{}<small>{}</small></div>', field.get("label") or key, widget.render(name + "__" + key, value.get(key, "")), field.get("help", "")))
        advanced = FlatJsonWidget().render(name + "__extra", value)
        declared = forms.HiddenInput().render(name + "__keys", json.dumps(sorted(keys)))
        return format_html('{}{}<details><summary>Existing block data (advanced)</summary>{}</details>', format_html_join("", "{}", ((row,) for row in rows)), declared, advanced)

    def value_from_datadict(self, data, files, name):
        if name + "__extra" not in data:
            return data.get(name)
        raw = data.get(name + "__extra", "{}")
        try:
            extra = json.loads(raw)
        except (ValueError, TypeError):
            return raw
        if not isinstance(extra, dict):
            return raw
        try:
            keys = json.loads(data.get(name + "__keys", "[]"))
            from cms.services.user_block_renderer import DATA_KEYS
            if not isinstance(keys, list) or any(key not in DATA_KEYS for key in keys):
                return "invalid schema keys"
        except (ValueError, TypeError):
            return "invalid schema keys"
        return json.dumps({**extra, **{key: data[name + "__" + key] for key in keys if name + "__" + key in data}})
