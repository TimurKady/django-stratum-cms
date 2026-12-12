"""Catalogue, schema and persistence helpers for one editable definition model."""
import re
from uuid import UUID

from django.core.exceptions import ValidationError
from django.db import transaction
from django.template.loader import get_template

from cms.cache import PageCacheKeyManager
from cms.models import BlockTemplate, PageBlock
from cms.templates import list_templates_in
from .i18n_materializer import I18nMaterializer
from . import user_block_renderer as profile_rules
from .user_block_renderer import BLOCK_FIELDS, DATA_KEYS, ITEM_FIELDS, assemble, checked_json, data_key_allowed, project, render_user, safe_url

FORMAT_VERSION = 1
FIELD_TYPES = {"text", "textarea", "markdown", "image", "link", "choice"}
EDITABLE_PATHS = {*(f"block.{field}" for field in BLOCK_FIELDS), *(f"data.{field}" for field in DATA_KEYS), *(f"items.{field}" for field in ITEM_FIELDS)}
DEFAULT_HTML = '''<section class="feature">
  <h2>{{ block.title }}</h2>
  <p>{{ block.text }}</p>
  {% for item in items %}
    <article>
      <h3>{{ item.title }}</h3>
      <p>{{ item.text }}</p>
    </article>
  {% empty %}
    <p>No items yet.</p>
  {% endfor %}
</section>'''
DEFAULT_CSS = '.feature { padding: 24px; background-color: #f1f5f9; border-radius: 12px; }\n.feature h2 { color: #334155; }'
DEFAULT_SAMPLE = {"block": {"title": "Your block", "subtitle": "", "text": "Example content"}, "data": {}, "items": [{"title": "Example item", "text": "Item content"}], "page": {"title": "Sample page", "url": "/en/sample/"}, "lang": "en"}
# Test data for built-in templates and their clones: formatted text and four Markdown cards.
BUILTIN_SAMPLE = {
    "block": {"title": "Block title", "subtitle": "A short subtitle that introduces the block.",
              "text": "<p>Formatted text from the page editor with <strong>bold</strong> words and a list:</p><ul><li>First point</li><li>Second point</li></ul>"},
    "data": {"section_style": ""},
    "items": [{"title": title, "subtitle": "Card subtitle", "text": text, "icon": icon} for title, icon, text in (
        ("Speed", "bi bi-lightning-charge", "Short card text with **Markdown**."),
        ("Security", "bi bi-shield-check", "A longer card text that wraps onto several lines to show how cards in one row share the same height."),
        ("Scale", "bi bi-graph-up", "- First line\n- Second line"),
        ("Support", "bi bi-headset", "Card text."),
    )],
    "page": {"title": "Sample page", "url": "/en/sample/"}, "lang": "en",
}


def user_key(definition):
    return f"user:{definition.pk}"


def get_definition(key):
    try:
        identifier = UUID(key.removeprefix("user:"))
    except (ValueError, AttributeError) as exc:
        raise ValidationError("Invalid user template identifier.") from exc
    try:
        return BlockTemplate.objects.get(pk=identifier)
    except BlockTemplate.DoesNotExist as exc:
        raise ValidationError("The selected user template no longer exists.") from exc


def catalogue():
    builtins = [{"key": path.removeprefix("website/blocks/"), "name": path.removeprefix("website/blocks/"), "builtin": True} for path in list_templates_in("website/blocks")]
    users = [{"key": user_key(obj), "name": obj.name, "object": obj, "builtin": False} for obj in BlockTemplate.objects.all()]
    return builtins + users


def builtin_source(key):
    if key not in {row["key"] for row in catalogue() if row["builtin"]}:
        raise ValidationError("Unknown built-in template.")
    return get_template(f"website/blocks/{key}").template.source


def convert_builtin(source):
    """Deterministic clone conversion of a built-in template to the user profile.

    Returns ``(html, css)``: inline ``<style>`` moves to the scoped CSS, ``{% load %}`` lines
    are dropped (the profile provides ``resolve_link`` itself) and the ORM call
    ``block.items.all`` becomes the projected list ``block.items``. Nothing else changes.
    """
    css = "\n\n".join(part.strip() for part in re.findall(r"<style\b[^>]*>(.*?)</style>", source, flags=re.DOTALL | re.IGNORECASE))
    html = re.sub(r"[ \t]*<style\b[^>]*>.*?</style>[ \t]*\n?", "", source, flags=re.DOTALL | re.IGNORECASE)
    html = re.sub(r"[ \t]*{%\s*load\s[^%]*%}[ \t]*\n?", "", html)
    html = re.sub(r"\bblock\.items\.all\b", "block.items", html)
    return html.strip() + "\n", css + "\n" if css else ""


def validate_schema(schema):
    checked_json(schema)
    if type(schema) is not list or len(schema) > 40:
        raise ValidationError("Fields must be a JSON list of at most 40 entries.")
    seen = set()
    for field in schema:
        if type(field) is not dict or set(field) - {"path", "label", "type", "required", "help", "choices"}:
            raise ValidationError("Each field uses path, label, type, required, help and choices only.")
        path = field.get("path")
        if type(path) is not str or path not in EDITABLE_PATHS or path in seen:
            raise ValidationError("Unknown or repeated field path. Use the existing content fields.")
        seen.add(path)
        if type(field.get("type", "text")) is not str or field.get("type", "text") not in FIELD_TYPES or type(field.get("required", False)) is not bool:
            raise ValidationError("Unsupported field type or invalid required flag.")
        if field.get("type") == "image" and path not in {"data.image", "items.image"}:
            raise ValidationError("Image widgets use data.image or items.image.")
        if field.get("type") == "link" and path not in {"data.button1_link", "data.button2_link", "items.link"}:
            raise ValidationError("Link widgets use the existing button/item link fields.")
        if any(type(field.get(key, "")) is not str or len(field.get(key, "")) > limit for key, limit in (("label", 120), ("help", 400))):
            raise ValidationError("Field label/help is invalid or too long.")
        choices = field.get("choices", [])
        if type(choices) is not list or len(choices) > 30 or any(type(choice) is not str or len(choice) > 120 for choice in choices):
            raise ValidationError("Choices must be a list of at most 30 short strings.")
        if field.get("type") == "choice" and not choices:
            raise ValidationError("Choice fields need at least one choice.")
    return schema


def sample_values(sample):
    """Test data through the same contract as real content (see ``assemble``)."""
    checked_json(sample)
    if type(sample) is not dict or set(sample) - {"block", "data", "items", "page", "lang"}:
        raise ValidationError("Sample data uses block, data, items, page and lang only.")
    lang = sample.get("lang", "en")
    if type(lang) is not str or len(lang) != 2 or not lang.isalpha():
        raise ValidationError("Sample lang must be a two-letter language code.")
    def strings(value, keys):
        if type(value) is not dict or set(value) - keys or any(type(item) is not str for item in value.values()):
            raise ValidationError("Sample fields must use the documented string paths.")
        return value
    data = sample.get("data", {})
    if type(data) is not dict or any(not data_key_allowed(key) or type(value) not in {str, int, float, bool} for key, value in data.items()):
        raise ValidationError("Sample data keys must be lowercase identifiers with string, number or boolean values.")
    items = sample.get("items", [])
    if type(items) is not list:
        raise ValidationError("Sample items must be a list.")
    return assemble(0, strings(sample.get("block", {}), BLOCK_FIELDS), data, [strings(item, ITEM_FIELDS) for item in items],
                    strings(sample.get("page", {}), {"title", "url"}), lang)


def validate_values(schema, values, localized=False):
    translated = {entry["path"] for entry in variable_reference() if entry["translated"]} if localized else set()
    for field in schema:
        group, name = field["path"].split(".")
        objects = values["items"] if group == "items" else [values[group]]
        for obj in objects:
            value = obj.get(name, "")
            if type(value) is not str:
                raise ValidationError(f"{field['path']} must remain a string.")
            if field.get("required") and not value.strip():
                raise ValidationError(f"{field.get('label') or field['path']} is required.")
            # Choices constrain author input; legitimate translated labels may differ.
            if value and field.get("type") == "choice" and field["path"] not in translated and value not in field["choices"]:
                raise ValidationError(f"{field['path']} is not one of the configured choices.")
            if value and field.get("type") in {"link", "image"}:
                safe_url(value)


def validate_definition(definition, existing=True):
    schema = validate_schema(definition.field_schema)
    values = sample_values(definition.sample_data)
    validate_values(schema, values)
    html = render_user(definition, values, f"cms-block-sample-{definition.pk}")
    if existing:
        for block in PageBlock.objects.filter(template=user_key(definition)).select_related("page").prefetch_related("items"):
            values = project(block, block.page, "en")
            try:
                validate_values(schema, values)
                render_user(definition, values, f"cms-block-{block.pk}")
            except ValidationError as exc:
                raise ValidationError(f"Block #{block.pk} is incompatible: {'; '.join(exc.messages)}") from exc
    return html


def save_definition(definition, expected_revision):
    with transaction.atomic():
        current = BlockTemplate.objects.select_for_update().filter(pk=definition.pk).first()
        if current and current.revision != expected_revision:
            raise ValidationError("Template changed in another window. Reload before saving.")
        if not current and expected_revision:
            raise ValidationError("Template was deleted. Reload before saving.")
        validate_definition(definition)
        definition.revision = current.revision + 1 if current else 1
        definition.save()
        page_ids = set(PageBlock.objects.filter(template=user_key(definition)).values_list("page_id", flat=True))
        for page_id in page_ids:
            PageCacheKeyManager.bump_render_revision_by_id(page_id)
    return definition


def export_definition(definition):
    return {"format_version": FORMAT_VERSION, **{key: getattr(definition, key) for key in ("name", "html_source", "css_source", "field_schema", "sample_data")}}


def import_definition(payload):
    if type(payload) is not dict or set(payload) != {"format_version", "name", "html_source", "css_source", "field_schema", "sample_data"} or type(payload.get("format_version")) is not int or payload.get("format_version") != FORMAT_VERSION:
        raise ValidationError("Unsupported template JSON format/version.")
    for key, maximum in (("name", 160), ("html_source", 50_000), ("css_source", 20_000)):
        if type(payload[key]) is not str or len(payload[key]) > maximum or key == "name" and not payload[key].strip():
            raise ValidationError(f"Invalid {key}.")
    definition = BlockTemplate(**{key: value for key, value in payload.items() if key != "format_version"})
    validate_definition(definition, existing=False)
    return definition


def variable_reference():
    translated = {"block.title", "block.subtitle", "block.text", "items.title", "items.subtitle", "items.text", "items.link_text"}
    translated |= {f"data.{key}" for key in I18nMaterializer().data_key_whitelist}
    return [{"path": path, "translated": path in translated} for path in sorted(EDITABLE_PATHS)]


def profile_reference():
    """The designer's reference, read from the renderer's own rules so it cannot drift."""
    rules = profile_rules
    return {
        "filters": sorted({*rules.FILTERS, "safe", "markdown", "resolve_link"}),
        "item_paths": sorted(rules.ITEM_PATHS), "forloop": sorted(rules.FORLOOP_PATHS),
        "tags": sorted(rules.TAGS), "attributes": sorted(rules.ATTRIBUTES["*"]),
        "tag_attributes": sorted(f"{tag}: {', '.join(sorted(names))}" for tag, names in rules.ATTRIBUTES.items() if tag != "*"),
        "css_properties": sorted(rules.CSS_PROPERTIES), "css_functions": sorted(rules.CSS_FUNCTIONS), "css_units": sorted(rules.CSS_UNITS),
        "pseudo": sorted(rules.PSEUDO_CLASSES | {f"{name}()" for name in rules.PSEUDO_FUNCTIONS}), "positions": sorted(rules.CSS_POSITIONS),
    }
