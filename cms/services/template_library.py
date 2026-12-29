"""Template library (CMS 1.4.0): one catalogue over CMS files, host overrides and Custom definitions.

The technical key stays what it always was: a path below ``website/blocks/`` or
``website/pages/`` (resolved by the Django template loaders, so a host override of
the same path is the same template), or ``user:<uuid>`` for a ``BlockTemplate``.
Display names, descriptions, categories, thumbnails and the archived flag come from
``TemplateMeta`` rows, then from declarative defaults (CMS, then ``CMS_TEMPLATE_METADATA``
of the host project), then from a readable form of the key. Nothing here changes
rendering: archived and renamed templates render exactly as before.
"""
from __future__ import annotations

from dataclasses import dataclass
import os
from pathlib import Path
import re

from django.conf import settings
from django.core.exceptions import ImproperlyConfigured, ValidationError
from django.db import transaction
from django.db.models import Count, Max
from django.template import engines
from django.template.backends.django import DjangoTemplates
from django.utils.text import slugify

import cms
from cms.models import BlockTemplate, PageBlock, TemplateCategory, TemplateMeta, WebPage
from cms.templates import list_templates_in

BLOCK, LAYOUT = TemplateMeta.BLOCK, TemplateMeta.LAYOUT
KINDS = (BLOCK, LAYOUT)
KIND_DIRS = {BLOCK: "website/blocks/", LAYOUT: "website/pages/"}
CMS, HOST, CUSTOM, MISSING = "cms", "host", "custom", "missing"
SOURCES = {CMS: "CMS", HOST: "Host project", CUSTOM: "Custom", MISSING: "Missing"}
UNCATEGORIZED = "Uncategorized"
CMS_TEMPLATE_ROOT = Path(cms.__file__).resolve().parent / "templates"
DESCRIPTION_LIMIT = 500

# Declarative defaults for the files shipped with the CMS. Editors override them in the
# catalogue (stored in TemplateMeta); a host adds or overrides entries with
# CMS_TEMPLATE_METADATA = {"block": {"<key>": {"name", "description", "category", "system"}}, "layout": {...}}.
DEFAULTS = {
    BLOCK: {
        "hero.html": {"name": "Hero — Introduction", "category": "hero", "description": "Opening section with a headline, short text and up to two buttons, optionally over a background image."},
        "hero-small.html": {"name": "Hero — Compact", "category": "hero", "description": "A shorter opening section for inner pages: headline, text and buttons."},
        "banner.html": {"name": "Banner", "category": "cta", "description": "A framed announcement with a heading, text and a call to action."},
        "promo.html": {"name": "Promo Offer", "category": "cta", "description": "A highlighted offer with a badge, text and buttons."},
        "image.html": {"name": "Text with Image", "category": "content", "description": "Heading and text above an image with descriptive items beside it."},
        "video.html": {"name": "Text with Video", "category": "content", "description": "Heading and text above a muted looping video with descriptive items."},
        "doc.html": {"name": "Text Document", "category": "content", "description": "Long-form text: a heading, an introduction and sections from items."},
        "gallery.html": {"name": "Image Gallery", "category": "content", "description": "A grid of images with captions from items."},
        "contacts.html": {"name": "Contacts", "category": "content", "description": "Contact cards with an image, text and a link for each item."},
        "cards.html": {"name": "Feature Cards", "category": "cards", "description": "Cards with an icon, title and text for each feature or advantage."},
        "why.html": {"name": "Advantages", "category": "cards", "description": "Reasons to choose you: icon cards with short explanations."},
        "horizontal_card.html": {"name": "Horizontal Card", "category": "cards", "description": "Full-width card: title header, cover image beside the text, subtitle and two links in the footer."},
        "text_cards.html": {"name": "Text Cards", "category": "cards", "description": "A responsive grid of text cards with optional icons."},
        "cases.html": {"name": "Case Studies", "category": "cards", "description": "Customer stories with an image, text and a button each."},
        "mosaic.html": {"name": "Statistics Mosaic", "category": "data", "description": "Figures and images arranged as a mosaic of tiles."},
        "steps.html": {"name": "Process Steps", "category": "process", "description": "Numbered stages of a process, one item per step."},
        "two_cols.html": {"name": "Two Columns", "category": "layout", "description": "Text on the left and items with icons and links on the right."},
        "two_cols_inverce.html": {"name": "Two Columns — Reversed", "category": "layout", "description": "Items on the left and text on the right."},
        "four_panels.html": {"name": "Four Image Panels", "category": "layout", "description": "Four portrait images side by side, one item each."},
        "tabs.html": {"name": "Tabs", "category": "layout", "description": "Content switched by tabs, one item per tab."},
        "footer.html": {"name": "Footer", "category": "navigation", "description": "Page footer with the footer menu links."},
    },
    LAYOUT: {
        "public.html": {"name": "Public Page", "description": "Standard public page: site header and navigation, then the page blocks."},
        "maintenance.html": {"name": "Maintenance", "system": True, "description": "Shown by the CMS while a site is unavailable. Not assigned to pages."},
    },
}

# Synthetic data for previews and thumbnails of file templates (no production content).
BUILTIN_SAMPLE = {
    "block": {"title": "A clear headline for this section", "subtitle": "One sentence that explains the benefit",
              "text": "A short paragraph tells visitors what this section is about and what to do next."},
    "data": {"badge_text": "New", "icon": "bi bi-stars", "button1_text": "Get started", "button1_link": "#",
             "button2_text": "Learn more", "button2_link": "#"},
    "items": [
        {"title": "First point", "subtitle": "Short subtitle", "text": "A brief description of the first point.", "icon": "bi bi-lightning-charge", "link": "#", "link_text": "Details"},
        {"title": "Second point", "subtitle": "Short subtitle", "text": "A brief description of the second point.", "icon": "bi bi-shield-check", "link": "#", "link_text": "Details"},
        {"title": "Third point", "subtitle": "Short subtitle", "text": "A brief description of the third point.", "icon": "bi bi-graph-up", "link": "#", "link_text": "Details"},
    ],
    "page": {"title": "Sample page", "url": "/en/sample/"},
    "lang": "en",
}


@dataclass
class Entry:
    kind: str
    key: str
    name: str = ""
    source: str = CMS
    overrides_cms: bool = False
    description: str = ""
    category: TemplateCategory | None = None
    archived: bool = False
    system: bool = False
    thumbnail: str = ""
    uses: int = 0
    definition: BlockTemplate | None = None
    meta: TemplateMeta | None = None
    path: str = ""

    @property
    def missing(self):
        return self.source == MISSING

    @property
    def custom(self):
        return self.source == CUSTOM

    @property
    def builtin(self):
        return self.source in (CMS, HOST)

    @property
    def selectable(self):
        """Offered for new assignments. Existing assignments keep rendering regardless."""
        return not (self.archived or self.missing or self.system)

    @property
    def status(self):
        return "Missing" if self.missing else "Archived" if self.archived else "Active"

    @property
    def category_name(self):
        return self.category.name if self.category else UNCATEGORIZED

    @property
    def source_label(self):
        return SOURCES[self.source]

    @property
    def thumbnail_url(self):
        if not self.thumbnail:
            return ""
        from cms.services.user_block_renderer import media_url
        try:
            return media_url(self.thumbnail)
        except ValidationError:
            return ""


def humanize(key):
    """Readable fallback for a key without metadata: ``two_cols.html`` -> ``Two cols``."""
    if key.startswith("user:"):
        return "Custom template " + key.removeprefix("user:")[:8]
    text = key.removesuffix(".html").replace("\\", "/")
    text = " / ".join(re.sub(r"[_\-]+", " ", part).strip() for part in text.split("/") if part)
    return text[:1].upper() + text[1:] if text else key


def declared(kind):
    """CMS defaults updated by the host's CMS_TEMPLATE_METADATA (host wins)."""
    values = {key: dict(value) for key, value in DEFAULTS[kind].items()}
    host = getattr(settings, "CMS_TEMPLATE_METADATA", None) or {}
    if not isinstance(host, dict) or set(host) - set(KINDS):
        raise ImproperlyConfigured('CMS_TEMPLATE_METADATA must be {"block": {...}, "layout": {...}}.')
    entries = host.get(kind, {})
    if not isinstance(entries, dict):
        raise ImproperlyConfigured(f"CMS_TEMPLATE_METADATA[{kind!r}] must be a mapping of template keys.")
    for key, value in entries.items():
        if (not isinstance(key, str) or not isinstance(value, dict) or set(value) - {"name", "description", "category", "system"}
                or any(not isinstance(value.get(name, ""), str) for name in ("name", "description"))
                or not isinstance(value.get("category") or "", str) or not isinstance(value.get("system", False), bool)):
            raise ImproperlyConfigured(f"Invalid CMS_TEMPLATE_METADATA entry for {kind} {key!r}.")
        values.setdefault(key, {}).update(value)
    return values


def django_engine():
    for backend in engines.all():
        if isinstance(backend, DjangoTemplates):
            return backend.engine
    raise ImproperlyConfigured("The CMS requires the Django template backend.")


def template_origin(name):
    """File that the Django loaders would use for ``name`` (first match wins), without compiling it."""
    loaders = []
    for loader in django_engine().template_loaders:
        loaders.extend(getattr(loader, "loaders", None) or [loader])
    for loader in loaders:
        sources = getattr(loader, "get_template_sources", None)
        if sources is None:
            continue
        for origin in sources(name):
            if isinstance(origin.name, str) and os.path.isabs(origin.name) and os.path.isfile(origin.name):
                return Path(origin.name).resolve()
    return None


def file_source(path):
    """(source, overrides_cms) of a template file path; (None, False) when no loader finds it."""
    origin = template_origin(path)
    if origin is None:
        return None, False
    if origin.is_relative_to(CMS_TEMPLATE_ROOT.resolve()):
        return CMS, False
    return HOST, (CMS_TEMPLATE_ROOT / path).is_file()


def usage_counts(kind, page_ids=None):
    """{key: count} in one aggregate query, optionally limited to some pages."""
    if kind == BLOCK:
        queryset = PageBlock.objects.all()
        if page_ids is not None:
            queryset = queryset.filter(page_id__in=page_ids)
    else:
        queryset = WebPage.objects.all()
        if page_ids is not None:
            queryset = queryset.filter(pk__in=page_ids)
    return dict(queryset.order_by().values_list("template").annotate(total=Count("pk")))


def layout_path(key):
    """Resolved template path of a WebPage.template value (``public.html`` or a full path)."""
    from cms.services.cache_builder import WebPageTemplateResolver
    resolver = WebPageTemplateResolver()
    for candidate in resolver._build_candidates(template_name=key):
        if template_origin(candidate) is not None:
            return candidate
    return None


def entries(kind, *, page_ids=None, with_uses=True):
    """Every template of a kind: files, Custom definitions and keys still referenced but gone."""
    if kind not in KINDS:
        raise ValueError(kind)
    defaults = declared(kind)
    metas = {meta.key: meta for meta in TemplateMeta.objects.filter(kind=kind).select_related("category")}
    categories = {category.slug: category for category in TemplateCategory.objects.all()}
    uses = usage_counts(kind, page_ids) if with_uses else {}
    rows = {}
    prefix = KIND_DIRS[kind]
    for path in list_templates_in(prefix.rstrip("/")):
        source, overrides = file_source(path)
        key = path.removeprefix(prefix)
        rows[key] = Entry(kind, key, source=source or HOST, overrides_cms=overrides, path=path)
    if kind == BLOCK:
        for definition in BlockTemplate.objects.only("pk", "name", "revision", "updated_at"):
            key = f"user:{definition.pk}"
            rows[key] = Entry(kind, key, name=definition.name, source=CUSTOM, definition=definition)
    for key in uses:
        if key in rows:
            continue
        path = layout_path(key) if kind == LAYOUT else None
        source, overrides = file_source(path) if path else (MISSING, False)
        rows[key] = Entry(kind, key, source=source, overrides_cms=overrides, path=path or "")
    for key, row in rows.items():
        default = defaults.get(key, {})
        meta = metas.get(key)
        row.meta = meta
        row.system = bool(default.get("system"))
        if not row.custom:
            row.name = (meta.display_name if meta else "") or default.get("name") or humanize(key)
        if meta:
            row.description, row.category, row.archived, row.thumbnail = meta.description, meta.category, meta.archived, meta.thumbnail
        else:
            row.description, row.category = default.get("description", ""), categories.get(default.get("category") or "")
        row.uses = uses.get(key, 0)
    return list(rows.values())


def entry(kind, key):
    for row in entries(kind):
        if row.key == key:
            return row
    return None


def names(kind):
    """{key: display name} for lists that show which template a block or page uses."""
    return {row.key: row.name for row in entries(kind, with_uses=False)}


def choices(kind, current=None):
    """Grouped choices of selectable templates (by category), plus the current one if it is not selectable."""
    rows = entries(kind, with_uses=False)
    counts = {}
    for row in rows:
        counts[row.name.lower()] = counts.get(row.name.lower(), 0) + 1

    def label(row):
        return f"{row.name} ({row.key})" if counts[row.name.lower()] > 1 else row.name

    groups = {}
    order = lambda row: (row.category.position if row.category else 1 << 30, row.category_name.lower(), row.name.lower(), row.key)
    for row in sorted(rows, key=order):
        if row.selectable:
            groups.setdefault(row.category_name, []).append((row.key, label(row)))
    result = list(groups.items())
    if current and not any(current == key for options in groups.values() for key, _ in options):
        row = next((row for row in rows if row.key == current), None)
        state = "missing" if row is None or row.missing else "archived" if row.archived else "not offered for new pages" if row.system else ""
        name = row.name if row else humanize(current)
        result.append(("Current template", [(current, f"{name} ({state})" if state else name)]))
    return result


def check_assignable(kind, key, current=None):
    """New assignments use active templates only; the existing value may stay as it is."""
    if not key or key == current:
        return
    row = next((row for row in entries(kind, with_uses=False) if row.key == key), None)
    if row is None or row.missing:
        raise ValidationError("This template does not exist.")
    if row.archived:
        raise ValidationError(f"“{row.name}” is archived and cannot be assigned. Restore it in Templates or choose another template.")
    if row.system:
        raise ValidationError(f"“{row.name}” is a system layout and cannot be assigned to pages.")


def materialize(row):
    """The TemplateMeta row of an entry; created from its effective values on the first catalogue change."""
    if row.meta is None:
        row.meta, _ = TemplateMeta.objects.get_or_create(kind=row.kind, key=row.key, defaults={
            "description": row.description, "category": row.category,
        })
    return row.meta


def category_for(value):
    """A category from an export (slug or name), or None."""
    if not isinstance(value, str) or not value.strip():
        return None
    value = value.strip()
    return TemplateCategory.objects.filter(slug=value).first() or TemplateCategory.objects.filter(name__iexact=value).first()


def create_category(name):
    name = (name or "").strip()
    if not name or len(name) > 80:
        raise ValidationError("Enter a category name of up to 80 characters.")
    if TemplateCategory.objects.filter(name__iexact=name).exists():
        raise ValidationError("A category with this name already exists.")
    base = slugify(name)[:50] or "category"
    slug, number = base, 2
    while TemplateCategory.objects.filter(slug=slug).exists():
        slug, number = f"{base}-{number}", number + 1
    position = (TemplateCategory.objects.aggregate(top=Max("position"))["top"] or 0) + 1
    return TemplateCategory.objects.create(slug=slug, name=name, position=position)


def rename_category(category, name):
    name = (name or "").strip()
    if not name or len(name) > 80:
        raise ValidationError("Enter a category name of up to 80 characters.")
    if TemplateCategory.objects.filter(name__iexact=name).exclude(pk=category.pk).exists():
        raise ValidationError("A category with this name already exists.")
    category.name = name
    category.save(update_fields=["name"])
    return category


def delete_category(category, target=None):
    """Delete a category; templates in it (including declarative defaults) move to ``target`` or Uncategorized."""
    if target is not None and target.pk == category.pk:
        raise ValidationError("Choose another category for its templates.")
    with transaction.atomic():
        moved = 0
        for kind in KINDS:
            for row in entries(kind, with_uses=False):
                if row.category is not None and row.category.pk == category.pk:
                    meta = materialize(row)
                    meta.category = target
                    meta.save(update_fields=["category", "updated_at"])
                    moved += 1
        category.delete()
    return moved


# Paths a template reads, for the "change template" compatibility notice.
ALIASES = {"text_html": "text", "href": "link", "media_url": "image", "button1_href": "button1_link", "button2_href": "button2_link"}


def referenced_paths(source):
    paths = set()
    for name in re.findall(r"\bblock\.(title|subtitle|text)\b", source):
        paths.add(f"block.{name}")
    for name in re.findall(r"\bdata\.(\w+)", source):
        paths.add(f"data.{ALIASES.get(name, name)}")
    loop_names = set(re.findall(r"{%\s*for\s+(\w+)\s+in\s+(?:block\.)?items\b", source)) | {"item"}
    for loop in loop_names:
        for name in re.findall(rf"\b{re.escape(loop)}\.(\w+)", source):
            paths.add(f"items.{ALIASES.get(name, name)}")
    return paths


def filled_paths(block):
    """Content paths of a block that hold a value (title/subtitle/text, data keys, item fields)."""
    from cms.services.user_block_renderer import BLOCK_FIELDS, DATA_KEYS, ITEM_FIELDS
    paths = [f"block.{name}" for name in sorted(BLOCK_FIELDS) if (getattr(block, name, "") or "").strip()]
    data = block.data if isinstance(block.data, dict) else {}
    paths += [f"data.{name}" for name in sorted(DATA_KEYS) if str(data.get(name) or "").strip() and name not in {"section_style", "content_style"}]
    items = list(block.items.all()) if block.pk else []
    paths += [f"items.{name}" for name in sorted(ITEM_FIELDS) if any(str(getattr(item, name, "") or "").strip() for item in items)]
    return paths


def compatibility(block, key):
    """(problems, hidden): schema errors that block the change, and filled fields the target does not show.

    Changing a template never deletes content: every field keeps its value and is shown
    again when a template that uses it is chosen.
    """
    from cms.services.block_templates import builtin_source, get_definition, validate_values
    from cms.services.user_block_renderer import project
    problems = []
    if key.startswith("user:"):
        definition = get_definition(key)
        values = project(block, block.page, "en")
        for field in definition.field_schema:
            try:
                validate_values([field], values)
            except ValidationError as exc:
                problems.extend(exc.messages)
        used = {field["path"] for field in definition.field_schema} | referenced_paths(definition.html_source)
    else:
        used = referenced_paths(builtin_source(key))
    hidden = [path for path in filled_paths(block) if path not in used]
    return problems, hidden
