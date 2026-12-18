# -*- coding: utf-8 -*-
"""
Signal handlers for website cache invalidation.

Version: 1.0.0
Author: Timur Kady
email: kadyevtr@yandex.com
"""

from __future__ import annotations

from django.apps import apps
from uuid import uuid4

from django.core.cache import cache
from django.db import transaction
from django.db.models.signals import m2m_changed, post_delete, post_save, pre_save

from .cache import MenuCacheKeyManager, PageCacheKeyManager
from .models import BlockItem, BlockItemI18n, PageBlock, PageBlockI18n, SiteConfiguration, SiteProfile, WebPage, WebPagePlacement
from .services.config_cache_orchestrator import SiteConfigurationCacheOrchestrator
from .services.i18n_writes import current_scope
from .services.page_content_change_orchestrator import PageContentChangeOrchestrator
from .services.render import PageRenderService
from .services.site_globals import SiteGlobalsBuilder


class WebsiteSignalOrchestrator:
    """Register and process website model signals with transactional orchestration."""

    ADMIN_THEME_MODEL = None

    def __init__(
        self,
        *,
        page_render_service: PageRenderService | None = None,
        page_content_change_orchestrator: PageContentChangeOrchestrator | None = None,
        site_configuration_cache_orchestrator: SiteConfigurationCacheOrchestrator | None = None,
    ) -> None:
        """Initialize signal orchestrator dependencies."""
        self.page_render_service = page_render_service or PageRenderService()
        self.page_content_change_orchestrator = (
            page_content_change_orchestrator
            or PageContentChangeOrchestrator(page_render_service=self.page_render_service)
        )
        self.site_configuration_cache_orchestrator = (
            site_configuration_cache_orchestrator or SiteConfigurationCacheOrchestrator()
        )

    def register(self) -> None:
        """Connect all website signal handlers."""
        post_save.connect(self.handle_webpage_save, sender=WebPage, dispatch_uid="website.webpage.post_save")
        post_delete.connect(self.handle_webpage_delete, sender=WebPage, dispatch_uid="website.webpage.post_delete")
        post_save.connect(
            self.handle_webpageplacement_save,
            sender=WebPagePlacement,
            dispatch_uid="website.webpageplacement.post_save",
        )
        post_delete.connect(
            self.handle_webpageplacement_delete,
            sender=WebPagePlacement,
            dispatch_uid="website.webpageplacement.post_delete",
        )
        m2m_changed.connect(
            self.handle_webpage_allowed_groups_change,
            sender=WebPage.allowed_groups.through,
            dispatch_uid="website.webpage.allowed_groups.m2m_changed",
        )

        pre_save.connect(self.remember_source_fingerprint, sender=PageBlock, dispatch_uid="website.pageblock.pre_save")
        pre_save.connect(self.remember_source_fingerprint, sender=BlockItem, dispatch_uid="website.blockitem.pre_save")
        pre_save.connect(self.normalize_media, sender=PageBlock, dispatch_uid="website.pageblock.media")
        pre_save.connect(self.normalize_media, sender=BlockItem, dispatch_uid="website.blockitem.media")
        post_save.connect(self.handle_pageblock_save, sender=PageBlock, dispatch_uid="website.pageblock.post_save")
        post_delete.connect(self.handle_pageblock_delete, sender=PageBlock, dispatch_uid="website.pageblock.post_delete")
        post_save.connect(self.handle_blockitem_save, sender=BlockItem, dispatch_uid="website.blockitem.post_save")
        post_delete.connect(self.handle_blockitem_delete, sender=BlockItem, dispatch_uid="website.blockitem.post_delete")

        post_save.connect(
            self.handle_pageblock_i18n_save,
            sender=PageBlockI18n,
            dispatch_uid="website.pageblocki18n.post_save",
        )
        post_delete.connect(
            self.handle_pageblock_i18n_delete,
            sender=PageBlockI18n,
            dispatch_uid="website.pageblocki18n.post_delete",
        )
        post_save.connect(
            self.handle_blockitem_i18n_save,
            sender=BlockItemI18n,
            dispatch_uid="website.blockitemi18n.post_save",
        )
        post_delete.connect(
            self.handle_blockitem_i18n_delete,
            sender=BlockItemI18n,
            dispatch_uid="website.blockitemi18n.post_delete",
        )
        post_save.connect(
            self.handle_site_configuration_save,
            sender=SiteConfiguration,
            dispatch_uid="website.siteconfiguration.post_save",
        )

        self._register_theme_signals()
        post_save.connect(self.handle_profile_change, sender=SiteProfile, dispatch_uid="cms.profile.save")
        post_delete.connect(self.handle_profile_change, sender=SiteProfile, dispatch_uid="cms.profile.delete")

    def handle_profile_change(self, sender, instance, **kwargs):
        from .services.branding import remove_unused_branding
        paths = getattr(instance, "_replaced_branding_files", [])
        if kwargs.get("signal") is post_delete:
            paths = [instance.logo, instance.favicon, instance.og_image]
        transaction.on_commit(lambda: remove_unused_branding(paths))

    def handle_webpage_save(self, sender, instance: WebPage, **kwargs) -> None:
        """Bump render and menu revisions whenever a web page is saved."""
        PageCacheKeyManager.bump_render_revision(instance)
        from django.db.models import F
        instance.get_descendants_queryset().update(render_rev=F("render_rev") + 1)
        transaction.on_commit(MenuCacheKeyManager.bump_revision)

    def handle_webpage_delete(self, sender, instance: WebPage, **kwargs) -> None:
        """Bump render and menu revisions whenever a web page is deleted."""
        PageCacheKeyManager.bump_render_revision(instance)
        transaction.on_commit(MenuCacheKeyManager.bump_revision)

    def handle_webpageplacement_save(self, sender, instance: WebPagePlacement, **kwargs) -> None:
        """Bump menu revision and clear cached page HTML when a placement is saved."""
        MenuCacheKeyManager.bump_revision()
        self.site_configuration_cache_orchestrator.invalidate_page_cache_entries()

    def handle_webpageplacement_delete(self, sender, instance: WebPagePlacement, **kwargs) -> None:
        """Bump menu revision and clear cached page HTML when a placement is deleted."""
        MenuCacheKeyManager.bump_revision()
        self.site_configuration_cache_orchestrator.invalidate_page_cache_entries()

    def handle_webpage_allowed_groups_change(self, sender, instance: WebPage, action: str, **kwargs) -> None:
        """Bump menu revision when page access groups are changed."""
        if action in {"post_add", "post_remove", "post_clear"}:
            transaction.on_commit(MenuCacheKeyManager.bump_revision)

    def normalize_media(self, sender, instance, raw=False, **kwargs) -> None:
        """Store own-storage image references as storage names, whatever host the editor used (#11)."""
        if raw:
            return
        from .services.media_refs import normalize_block_media
        normalize_block_media(instance)

    def remember_source_fingerprint(self, sender, instance, raw=False, **kwargs) -> None:
        """Keep the translatable-source fingerprint of the stored row before an edit (#10)."""
        instance._cms_previous_source_fingerprint = None
        if raw or not instance.pk:
            return
        from .services.translation_freshness import fingerprint, nodes_for
        stored = sender.objects.filter(pk=instance.pk).first()
        if stored is not None:
            instance._cms_previous_source_fingerprint = fingerprint(nodes_for(stored, ""))

    def mark_unverified_translations_stale(self, instance) -> None:
        """Localized rows of unknown freshness belong to the previous source once its text changes.

        Rows with a fingerprint already compare against the current source; a row without one
        (manual edit, unverified fallback) is trusted only while the source text is unchanged.
        """
        previous = getattr(instance, "_cms_previous_source_fingerprint", None)
        if not previous:
            return
        from .services.translation_freshness import fingerprint, nodes_for
        if fingerprint(nodes_for(instance, "")) == previous:
            return
        model, parent = (PageBlockI18n, "block") if isinstance(instance, PageBlock) else (BlockItemI18n, "item")
        model.objects.filter(**{parent: instance, "source_fingerprint__isnull": True}).update(source_fingerprint=previous)

    def handle_pageblock_save(self, sender, instance: PageBlock, **kwargs) -> None:
        """Schedule content orchestration for a page block save."""
        self.mark_unverified_translations_stale(instance)
        instance._cms_change_event = uuid4().hex
        self.page_content_change_orchestrator.schedule_page_content_change(
            instance,
            include_materialization=True,
        )

    def handle_pageblock_delete(self, sender, instance: PageBlock, **kwargs) -> None:
        """Schedule content orchestration for a page block delete."""
        instance._cms_change_event = uuid4().hex
        self.page_content_change_orchestrator.schedule_page_content_change(
            instance,
            include_materialization=False,
        )

    def handle_blockitem_save(self, sender, instance: BlockItem, **kwargs) -> None:
        """Schedule content orchestration for a block item save."""
        self.mark_unverified_translations_stale(instance)
        instance._cms_change_event = uuid4().hex
        self.page_content_change_orchestrator.schedule_page_content_change(
            instance,
            include_materialization=True,
        )

    def handle_blockitem_delete(self, sender, instance: BlockItem, **kwargs) -> None:
        """Schedule content orchestration for a block item delete."""
        instance._cms_change_event = uuid4().hex
        self.page_content_change_orchestrator.schedule_page_content_change(
            instance,
            include_materialization=False,
        )

    def handle_pageblock_i18n_save(self, sender, instance: PageBlockI18n, **kwargs) -> None:
        """Schedule i18n orchestration for an editorial localized page block save.

        Technical writes (materialization, batch finalization) are only recorded: they are not
        an edit, keep the freshness fingerprint and must not start another rebuild (#10).
        """
        scope = current_scope()
        if scope is not None:
            scope.record(instance)
            return
        PageBlockI18n.objects.filter(pk=instance.pk).update(source_fingerprint=None)
        instance._cms_change_event = uuid4().hex
        self.page_content_change_orchestrator.schedule_i18n_content_change(instance)

    def handle_pageblock_i18n_delete(self, sender, instance: PageBlockI18n, **kwargs) -> None:
        """Schedule i18n orchestration for a localized page block delete."""
        instance._cms_change_event = uuid4().hex
        self.page_content_change_orchestrator.schedule_i18n_content_change(instance)

    def handle_blockitem_i18n_save(self, sender, instance: BlockItemI18n, **kwargs) -> None:
        """Schedule i18n orchestration for an editorial localized block item save.

        Technical writes (materialization, batch finalization) are only recorded: they are not
        an edit, keep the freshness fingerprint and must not start another rebuild (#10).
        """
        scope = current_scope()
        if scope is not None:
            scope.record(instance)
            return
        BlockItemI18n.objects.filter(pk=instance.pk).update(source_fingerprint=None)
        instance._cms_change_event = uuid4().hex
        self.page_content_change_orchestrator.schedule_i18n_content_change(instance)

    def handle_blockitem_i18n_delete(self, sender, instance: BlockItemI18n, **kwargs) -> None:
        """Schedule i18n orchestration for a localized block item delete."""
        instance._cms_change_event = uuid4().hex
        self.page_content_change_orchestrator.schedule_i18n_content_change(instance)

    def handle_theme_save(self, sender, instance, **kwargs) -> None:
        """Invalidate site title cache when a theme is saved."""
        cache.delete(SiteGlobalsBuilder.cache_key)
        from cms.services.site_context import ADMIN_THEME_TITLE_KEY
        cache.delete(ADMIN_THEME_TITLE_KEY)
        transaction.on_commit(self.site_configuration_cache_orchestrator.invalidate_page_cache_entries)
        transaction.on_commit(MenuCacheKeyManager.bump_revision)

    def handle_theme_delete(self, sender, instance, **kwargs) -> None:
        """Invalidate site title cache when a theme is deleted."""
        cache.delete(SiteGlobalsBuilder.cache_key)
        from cms.services.site_context import ADMIN_THEME_TITLE_KEY
        cache.delete(ADMIN_THEME_TITLE_KEY)
        transaction.on_commit(self.site_configuration_cache_orchestrator.invalidate_page_cache_entries)
        transaction.on_commit(MenuCacheKeyManager.bump_revision)

    def handle_site_configuration_save(self, sender, instance: SiteConfiguration, **kwargs) -> None:
        """Schedule configuration cache orchestration only after transaction commit."""
        transaction.on_commit(
            lambda: self.site_configuration_cache_orchestrator.invalidate_and_optionally_rewarm(instance)
        )

    def _register_theme_signals(self) -> None:
        """Register optional admin theme model signals when package is installed."""
        if not apps.is_installed("admin_interface"):
            return

        from admin_interface.models import Theme as AdminInterfaceTheme

        self.ADMIN_THEME_MODEL = AdminInterfaceTheme
        post_save.connect(
            self.handle_theme_save,
            sender=self.ADMIN_THEME_MODEL,
            dispatch_uid="website.admin_theme.post_save",
        )
        post_delete.connect(
            self.handle_theme_delete,
            sender=self.ADMIN_THEME_MODEL,
            dispatch_uid="website.admin_theme.post_delete",
        )


website_signal_orchestrator = WebsiteSignalOrchestrator()
website_signal_orchestrator.register()



# The End
