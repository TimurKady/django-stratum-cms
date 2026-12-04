# -*- coding: utf-8 -*-
"""
Website page content change orchestration service.

Version: 1.0.0
Author: Timur Kady
email: kadyevtr@yandex.com
"""

from __future__ import annotations

from django.db import transaction

from cms.models import BlockItem, BlockItemI18n, PageBlock, PageBlockI18n, WebPage
from cms.services.render import PageRenderService


class PageContentChangeOrchestrator:
    """Coordinate request-safe and transactional content-change scheduling."""

    def __init__(self, *, page_render_service: PageRenderService | None = None) -> None:
        """Initialize dependencies for content-change enqueue workflows."""
        self.page_render_service = page_render_service or PageRenderService()

    def schedule_page_content_change(
        self,
        instance: WebPage | PageBlock | BlockItem,
        *,
        include_materialization: bool,
    ) -> None:
        """Schedule page-content processing after commit with configurable heavy stage."""
        transaction.on_commit(
            lambda: self.page_render_service.handle_page_content_change(
                instance,
                include_materialization=include_materialization,
            )
        )

    def schedule_i18n_content_change(self, instance: PageBlockI18n | BlockItemI18n) -> None:
        """Schedule localized content-change processing after transaction commit."""
        transaction.on_commit(lambda: self.page_render_service.handle_i18n_content_change(instance))


# The End
