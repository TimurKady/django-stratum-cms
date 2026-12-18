# -*- coding: utf-8 -*-
"""
Technical writes of materialized translations (#10).

Materialization, batch finalization and similar machinery write ``PageBlockI18n`` and
``BlockItemI18n`` rows. Those writes are not editorial changes: they must not reset the
row's freshness fingerprint or schedule another rebuild through the model signals, which
is what fed the endless ``rebuild_page_i18n`` chain. Inside ``technical_i18n_writes`` the
signal handlers only record the affected rows; when the outermost scope ends, every page
whose rows really changed gets one revision bump and one HTML rewarm after commit.

Version: 1.0.0
Author: Timur Kady
email: kadyevtr@yandex.com
"""

from __future__ import annotations

from contextlib import contextmanager
from contextvars import ContextVar

from django.db import IntegrityError, transaction

_SCOPE: ContextVar["TechnicalWriteScope | None"] = ContextVar("cms_technical_i18n_scope", default=None)


class TechnicalWriteScope:
    """Collect localized rows written by machinery while the scope is open."""

    def __init__(self) -> None:
        self.rows: set[tuple[str, int]] = set()

    def record(self, instance) -> None:
        """Remember one saved localized row (model name, primary key)."""
        if getattr(instance, "pk", None):
            self.rows.add((type(instance).__name__, int(instance.pk)))

    def page_ids(self) -> set[int]:
        """Return the pages owning the recorded rows."""
        from cms.models import BlockItemI18n, PageBlockI18n

        block_rows = [pk for name, pk in self.rows if name == "PageBlockI18n"]
        item_rows = [pk for name, pk in self.rows if name == "BlockItemI18n"]
        pages: set[int] = set()
        if block_rows:
            pages.update(PageBlockI18n.objects.filter(pk__in=block_rows).values_list("block__page_id", flat=True))
        if item_rows:
            pages.update(BlockItemI18n.objects.filter(pk__in=item_rows).values_list("item__block__page_id", flat=True))
        pages.discard(None)
        return pages


def current_scope() -> TechnicalWriteScope | None:
    """Return the open technical write scope, if any."""
    return _SCOPE.get()


@contextmanager
def technical_i18n_writes(*, publish: bool = True):
    """Mark localized row writes in this block as technical.

    Nested scopes join the outermost one. With ``publish`` the outermost scope bumps the
    render revision and rewarms the public HTML of every page whose rows changed, after the
    surrounding transaction commits. Callers that refresh the HTML themselves pass
    ``publish=False`` and read ``scope.page_ids()``.
    """
    outer = _SCOPE.get()
    if outer is not None:
        yield outer
        return
    scope = TechnicalWriteScope()
    token = _SCOPE.set(scope)
    try:
        yield scope
    finally:
        _SCOPE.reset(token)
        if publish and scope.rows:
            publish_page_changes(scope.page_ids())


def publish_page_changes(page_ids) -> None:
    """After commit: one revision bump and one public HTML rewarm per changed page."""
    page_ids = sorted({int(page_id) for page_id in page_ids if page_id})
    if not page_ids:
        return

    def _publish() -> None:
        from cms.cache import PageCacheKeyManager
        from cms.tasks import WebsiteTaskDispatcher

        dispatcher = WebsiteTaskDispatcher()
        for page_id in page_ids:
            PageCacheKeyManager.bump_render_revision_by_id(page_id)
            dispatcher.enqueue_page_rewarm(page_id=page_id)

    transaction.on_commit(_publish)


def write_localized_row(model, *, parent_field: str, parent, lang: str, values: dict):
    """Create or update one localized row only when a value really differs.

    A no-op write saves nothing, so it fires no signal, does not touch ``updated_at`` and
    starts nothing. Returns ``(row, changed)``. Must run inside ``transaction.atomic``.
    """
    lookup = {parent_field: parent, "lang": lang}
    row = model.objects.select_for_update().filter(**lookup).first()
    if row is None:
        try:
            with transaction.atomic():
                return model.objects.create(**lookup, **values), True
        except IntegrityError:
            row = model.objects.select_for_update().get(**lookup)
    changed = [name for name, value in values.items() if getattr(row, name) != value]
    if not changed:
        return row, False
    for name in changed:
        setattr(row, name, values[name])
    row.save(update_fields=[*changed, "updated_at"])
    return row, True


# The End
