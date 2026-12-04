# -*- coding: utf-8 -*-
"""
Explicit operator approval and refresh of translations (#49).

An approved translation is a ``TranslationEntry`` whose ``model`` is ``APPROVED_MODEL``. It is keyed
by the same canonical ``(md5(source), lang)`` as every cached translation, so the synchronous
translator and the Batch materializer both prefer it, provider output never replaces it, and the
cache cleanup never expires it. Approval is never implicit: rows are approved only here, from an
accepted #47 manifest group whose source, hash and *every* CMS location are verified under lock
(all-or-nothing, fail closed).

Lock order (shared with sync/Batch materialization, so no deadlock and no interleaving): the
dictionary key advisory lock, then the i18n rows (by table, pk), then the dictionary row.
"""

from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass
from typing import Any

from django.db import transaction

from .models import APPROVED_MODEL, TranslationEntry
from .services import get_translation_hash, lock_translation_keys

_MISSING = object()
_PATH_TOKEN = re.compile(r"([^.\[\]]+)|\[(\d+)\]")


@dataclass(frozen=True)
class Outcome:
    """Result of one approval/refresh decision."""

    action: str  # create | approve | correct | noop | refresh | skip
    lang: str
    hash: str
    pk: int | None = None
    reason: str = ""


class GuardFailed(Exception):
    """A manifest guard does not match the current database state."""


def _i18n_models():
    from cms.models import BlockItemI18n, PageBlockI18n

    # table -> (model, source_object, source FK attribute, plain fields)
    return {
        "PageBlockI18n": (PageBlockI18n, "block", "block", ("title", "subtitle", "text")),
        "BlockItemI18n": (BlockItemI18n, "item", "item", ("title", "subtitle", "text", "link_text")),
    }


def _json_value(data: Any, path: str) -> Any:
    """Return the value at a dotted/indexed path (``a.b[0].c``), or ``_MISSING``."""
    node = data
    for key, index in _PATH_TOKEN.findall(path):
        if index:
            if not isinstance(node, list) or int(index) >= len(node):
                return _MISSING
            node = node[int(index)]
        elif isinstance(node, dict) and key in node:
            node = node[key]
        else:
            return _MISSING
    return node


def _field_values(table: str, row, field: str) -> tuple[Any, Any]:
    """Return ``(current source value, current localized value)`` of one manifest location."""
    _, _, fk, plain = _i18n_models()[table]
    source_object = getattr(row, fk)
    if field in plain:
        return getattr(source_object, field), getattr(row, field)
    if table == "PageBlockI18n" and field.startswith("data_json.") and len(field) > len("data_json."):
        path = field[len("data_json."):]
        return _json_value(source_object.data, path), _json_value(row.data_json, path)
    raise GuardFailed(f"unsupported field {table}.{field}")


def _verify_locations(group: dict, lang: str, source: str, new: str) -> None:
    """Lock and check every location; raise ``GuardFailed`` on the first mismatch.

    Each location must still point at its source object, carry the exact source text, and hold
    either the manifest's ``old`` (deferred groups) or ``new`` (already applied groups) value --
    the same state for every location of the group -- with the matching derived ``text_html``.
    """
    locations = group.get("locations")
    if not isinstance(locations, list) or not locations:
        raise GuardFailed("group has no locations")
    models = _i18n_models()
    ordered = sorted(locations, key=lambda loc: (str(loc.get("table")), int(loc.get("pk") or 0)) if isinstance(loc, dict) else ("", 0))
    states = set()
    for loc in ordered:
        if not isinstance(loc, dict):
            raise GuardFailed("malformed location")
        table, field = loc.get("table"), str(loc.get("field") or "")
        if table not in models:
            raise GuardFailed(f"unsupported table {table!r}")
        model, source_object, fk, _ = models[table]
        if loc.get("source_object") != source_object or not loc.get("pk") or not loc.get("source_pk"):
            raise GuardFailed(f"{table}#{loc.get('pk')}: source object/PK guard missing")
        if (loc.get("lang"), loc.get("source"), loc.get("new")) != (lang, source, new) or not isinstance(loc.get("old"), str):
            raise GuardFailed(f"{table}#{loc.get('pk')}: lang/source/new/old differ from the group")
        row = model.objects.select_for_update().select_related(fk).filter(pk=loc["pk"]).first()
        if row is None:
            raise GuardFailed(f"{table}#{loc['pk']}: row is missing")
        if row.lang != lang or getattr(row, f"{fk}_id") != loc["source_pk"]:
            raise GuardFailed(f"{table}#{loc['pk']}: language or source object changed")
        current_source, current_value = _field_values(table, row, field)
        if not isinstance(current_source, str) or current_source.strip() != source:
            raise GuardFailed(f"{table}#{loc['pk']}.{field}: source text changed")
        if current_value == loc["old"]:
            state = "old"
        elif current_value == new:
            state = "new"
        else:
            raise GuardFailed(f"{table}#{loc['pk']}.{field}: value matches neither old nor new")
        states.add(state)
        html = loc.get("text_html")
        if html is not None:
            if table != "BlockItemI18n" or field != "text" or not isinstance(html, dict):
                raise GuardFailed(f"{table}#{loc['pk']}: unexpected text_html guard")
            if row.text_html != html.get(state):
                raise GuardFailed(f"{table}#{loc['pk']}: text_html does not match the {state} text")
    if len(states) != 1:
        raise GuardFailed("locations are in mixed old/new states")


def approve_group(group: dict, *, apply: bool) -> Outcome:
    """Register one accepted #47 correction group as an approved translation.

    The group must carry ``lang, source, source_sha256, new, cache_pk, cache_old`` and its
    ``locations``; all of them are verified first (see ``_verify_locations``). Then:

    * no entry for the key, cache-less group -> create an approved entry;
    * entry already holds ``new`` -> mark it approved;
    * entry still holds the manifest's ``cache_old`` -> set ``new`` and mark it approved;
    * anything else (other text, source/hash/PK mismatch, a cache-less group whose key gained a
      different entry since the snapshot) -> skip without writing.
    """
    lang = str(group.get("lang") or "").strip().lower()
    source, new = group.get("source"), group.get("new")
    if not lang or not isinstance(source, str) or not isinstance(new, str) or not source.strip() or not new.strip():
        return Outcome("skip", lang, "", reason="incomplete group")
    if source != source.strip():
        return Outcome("skip", lang, "", reason="source is not canonical (surrounding whitespace)")
    key_hash = get_translation_hash(source)
    if group.get("source_sha256") != hashlib.sha256(source.encode("utf-8")).hexdigest():
        return Outcome("skip", lang, key_hash, reason="source_sha256 missing or does not match source")
    if "cache_pk" not in group or "cache_old" not in group:
        return Outcome("skip", lang, key_hash, reason="cache_pk/cache_old guard missing")
    if group.get("cache_hash") and group["cache_hash"] != key_hash:
        return Outcome("skip", lang, key_hash, reason="cache_hash does not match md5(source)")

    with transaction.atomic():
        lock_translation_keys([(source, lang)])
        try:
            _verify_locations(group, lang, source, new)
        except GuardFailed as exc:
            return Outcome("skip", lang, key_hash, reason=str(exc))
        entry = TranslationEntry.objects.select_for_update().filter(hash=key_hash, lang=lang).first()
        if entry is None:
            if group.get("cache_pk"):
                return Outcome("skip", lang, key_hash, reason="manifest cache row is missing")
            if apply:
                entry = TranslationEntry.objects.create(hash=key_hash, source_text=source, lang=lang,
                                                        translated=new, model=APPROVED_MODEL)
            return Outcome("create", lang, key_hash, getattr(entry, "pk", None))
        if entry.source_text != source:
            return Outcome("skip", lang, key_hash, entry.pk, "entry source differs")
        if not group.get("cache_pk"):
            if entry.is_approved and entry.translated == new:
                return Outcome("noop", lang, key_hash, entry.pk)
            return Outcome("skip", lang, key_hash, entry.pk, "cache-less group, but the key now has an entry")
        if entry.pk != group["cache_pk"]:
            return Outcome("skip", lang, key_hash, entry.pk, "entry PK differs from manifest cache_pk")
        if entry.translated == new:
            if entry.is_approved:
                return Outcome("noop", lang, key_hash, entry.pk)
            if apply:
                entry.model = APPROVED_MODEL
                entry.save(update_fields=["model", "last_access"])
            return Outcome("approve", lang, key_hash, entry.pk)
        if group.get("cache_old") is not None and entry.translated == group["cache_old"] and not entry.is_approved:
            if apply:
                entry.translated, entry.model = new, APPROVED_MODEL
                entry.save(update_fields=["translated", "model", "last_access"])
            return Outcome("correct", lang, key_hash, entry.pk)
        return Outcome("skip", lang, key_hash, entry.pk, "entry text matches neither new nor cache_old")


def refresh_entry(*, lang: str, source: str | None = None, key_hash: str | None = None,
                  revoke_approval: bool = False, apply: bool) -> Outcome:
    """Delete one entry so the next materialization retranslates it; approved ones need revocation."""
    lang = (lang or "").strip().lower()
    if source is not None:
        source = source.strip()
        key_hash = get_translation_hash(source)
    if not lang or not key_hash:
        return Outcome("skip", lang, key_hash or "", reason="lang and source/hash are required")
    with transaction.atomic():
        if source is None:
            source = TranslationEntry.objects.filter(hash=key_hash, lang=lang).values_list("source_text", flat=True).first()
        if source is not None:
            lock_translation_keys([(source, lang)])
        entry = TranslationEntry.objects.select_for_update().filter(hash=key_hash, lang=lang).first()
        if entry is None:
            return Outcome("noop", lang, key_hash, reason="no entry")
        if entry.is_approved and not revoke_approval:
            return Outcome("skip", lang, key_hash, entry.pk, "approved: pass --revoke-approval to retranslate")
        pk = entry.pk
        if apply:
            entry.delete()
        return Outcome("refresh", lang, key_hash, pk)


# The End
