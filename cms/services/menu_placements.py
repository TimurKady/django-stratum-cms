# -*- coding: utf-8 -*-
"""
Web Site Menu Placement Service

Version: 1.0.0
Author: Timur Kady
email: kadyevtr@yandex.com
"""

from __future__ import annotations

from collections.abc import Iterable

from django.contrib.auth import get_user
from django.core.cache import cache

from cms.access import can_view_page
from cms.cache import MenuCacheKeyManager
from cms.conf import private_roots
from cms.models import Area, WebPage, WebPagePlacement
from cms.services.menu_items import MenuItem
from cms.services.request_context import RequestContextResolver

HAS_PLACEMENT_IS_ACTIVE = any(
    field.name == "is_active" for field in WebPagePlacement._meta.get_fields()
)


class MenuPlacementBuilder:
    """Assemble menu placements for navigation, footer, and sidebar."""

    cache_timeout = 180
    cache_prefix = "website:menu"

    def __init__(
        self,
        request,
        *,
        menu_root: WebPage | None,
        current_page: WebPage | None = None,
        lang: str | None = None,
        sidebar_mode: str = "placements",
    ) -> None:
        """Store the request and menu scope for visibility checks."""
        self.request = request
        self.user = get_user(request)
        self._resolver = RequestContextResolver(request)
        self.lang = lang or self._resolver.resolve_lang()
        self.menu_root = menu_root
        self.menu_root_id = getattr(menu_root, "pk", None)
        self.current_page = current_page
        self.sidebar_mode = sidebar_mode
        self.access_profile = self._build_access_profile()

    def get_menu_items(self, *, area: Area) -> list[dict[str, str | None | bool]]:
        """Return menu items for the provided area."""
        if area == Area.SIDEBAR:
            return self._get_sidebar_menu_items()
        return self._get_area_menu_items(area)

    def _apply_active_filter(self, queryset):
        if not HAS_PLACEMENT_IS_ACTIVE:
            return queryset
        return queryset.filter(is_active=True)

    def _get_sidebar_menu_items(self) -> list[dict[str, str | None | bool]]:
        if self.sidebar_mode == "section":
            items = self._get_sidebar_section_items()
            if items:
                return items
            return self._get_sidebar_fallback_items()
        items = self._get_area_menu_items(Area.SIDEBAR)
        if items:
            return items
        return self._get_sidebar_fallback_items()

    def _get_sidebar_section_items(self) -> list[dict[str, str | None | bool]]:
        section_root = self._resolve_sidebar_section()
        if not section_root:
            return []
        children_queryset = (
            section_root.get_children_queryset()
            .filter(published=True)
            .prefetch_related("allowed_groups")
        )
        pages = self._filter_visible_pages(children_queryset)
        items = self._build_menu_items_from_pages(pages)
        return self._serialize_menu_items(self._apply_active_state(items))

    def _resolve_sidebar_section(self) -> WebPage | None:
        if not self.menu_root or not self.current_page:
            return None
        ancestors = self._get_current_page_ancestors()
        for ancestor in ancestors:
            if getattr(ancestor, "parent_id", None) == self.menu_root_id:
                return ancestor
        return None

    def _get_current_page_ancestors(self) -> list[WebPage]:
        if not self.current_page:
            return []
        queryset_method = getattr(self.current_page, "get_ancestors_queryset", None)
        if callable(queryset_method):
            return list(queryset_method(include_self=True))
        return list(self.current_page.get_ancestors(include_self=True))

    def _get_sidebar_fallback_items(self) -> list[dict[str, str | None | bool]]:
        fallback_pages = self._get_menu_root_children()
        fallback_items = self._build_menu_items_from_pages(fallback_pages)
        return self._serialize_menu_items(self._apply_active_state(fallback_items))

    def _get_area_menu_items(self, area: Area) -> list[dict[str, str | None | bool]]:
        cached_payload = self._get_cached_payload(area)
        if cached_payload is None:
            placements = self._fetch_area_placements(area)
            items = self._build_menu_items_from_placements(placements)
            self._set_cached_payload(area, [item.to_payload() for item in items])
        else:
            items = [MenuItem.from_payload(payload) for payload in cached_payload]
        return self._serialize_menu_items(self._apply_active_state(items))

    def _fetch_area_placements(self, area: Area) -> list[WebPagePlacement]:
        if not self.menu_root:
            return []
        menu_queryset = self._get_menu_tree_queryset()
        area_queryset = (
            WebPagePlacement.objects.select_related("page")
            .prefetch_related("page__allowed_groups")
            .filter(area=area, page__published=True, page__in=menu_queryset)
            .order_by("order")
        )
        area_queryset = self._apply_active_filter(area_queryset)
        return self._filter_visible_placements(area_queryset)

    def _filter_visible_placements(self, placements):
        visible_placements = []
        for placement in placements:
            page = placement.page
            if not page:
                continue

            if not self._can_include_page(page):
                continue

            visible_placements.append(placement)
        return visible_placements

    def _filter_visible_pages(self, pages: Iterable[WebPage]) -> list[WebPage]:
        visible_pages = []
        for page in pages:
            if not self._can_include_page(page):
                continue
            visible_pages.append(page)
        return visible_pages

    def _can_include_page(self, page) -> bool:
        """Return whether the current request may navigate to the page entry."""
        from cms.access import page_access_chain
        if self.menu_root_id and page_access_chain(page)[-1].pk != self.menu_root_id:
            return False
        is_allowed = can_view_page(self.request, page)
        if page.redirect_to and not is_allowed:
            return False
        return is_allowed

    def _build_menu_items_from_placements(self, placements: list[WebPagePlacement]) -> list[MenuItem]:
        items = []
        for placement in placements:
            page = placement.page
            if not page:
                continue
            title = placement.label or page.title
            url = self._build_page_url(page)
            items.append(MenuItem(title=title, url=url, icon=placement.icon))
        return items

    def _build_menu_items_from_pages(self, pages: list[WebPage]) -> list[MenuItem]:
        items = []
        for page in pages:
            url = self._build_page_url(page)
            items.append(MenuItem(title=page.title, url=url, icon=None))
        return items

    def _build_page_url(self, page: WebPage) -> str:
        if page.redirect_to:
            return self.build_redirect_url(page.redirect_to)
        from cms.access import page_access_chain
        from cms.services.site_context import public_url
        site = self._site_for_root(page_access_chain(page)[-1])
        if site.canonical_host:
            return public_url(page, self.lang, site=site)
        path = self._build_relative_slug_path(page)
        lang_prefix = f"/{self.lang}/"
        if not path:
            return lang_prefix
        return f"{lang_prefix}{path}/"

    def _build_relative_slug_path(self, page: WebPage) -> str:
        """Build a language-relative path scoped to the selected menu root."""
        slug_list = [slug for slug in page.get_breadcrumbs(attr="slug") if slug]
        if not slug_list:
            return ""
        menu_root_slug = getattr(self.menu_root, "slug", None)
        if self._should_strip_menu_root_slug(slug_list=slug_list, menu_root_slug=menu_root_slug):
            slug_list = slug_list[1:]
        return "/".join(slug_list)

    def _should_strip_menu_root_slug(self, *, slug_list: list[str], menu_root_slug: str | None) -> bool:
        """Return whether the first breadcrumb slug should be hidden from URL generation."""
        if not menu_root_slug or not slug_list:
            return False
        if str(menu_root_slug).lower() in private_roots():
            return False
        return slug_list[0] == menu_root_slug

    def build_redirect_url(self, redirect_to: str) -> str:
        """Return a redirect URL normalized with the current language."""
        if not redirect_to:
            return ""
        if redirect_to.startswith("//"):
            return redirect_to
        if redirect_to.startswith("/"):
            lang_prefix = f"/{self.lang}/"
            if redirect_to.startswith(lang_prefix):
                return redirect_to
            return f"/{self.lang}{redirect_to}"
        return redirect_to

    def _apply_active_state(self, items: list[MenuItem]) -> list[MenuItem]:
        updated_items = []
        for item in items:
            item.is_active = self._is_item_active(item)
            updated_items.append(item)
        return updated_items

    def _serialize_menu_items(self, items: list[MenuItem]) -> list[dict[str, str | None | bool]]:
        return [item.to_template_context() for item in items]

    def _is_item_active(self, item: MenuItem) -> bool:
        if not item.url.startswith("/"):
            return False
        request_path = self._normalize_path(self.request.path or "")
        item_path = self._normalize_path(item.url)
        if not request_path or not item_path:
            return False
        return request_path == item_path

    def _normalize_path(self, path: str) -> str:
        sanitized_path = path.split("?", maxsplit=1)[0].split("#", maxsplit=1)[0].strip()
        if not sanitized_path.startswith("/"):
            return ""
        sanitized_path = sanitized_path.rstrip("/")
        if not sanitized_path:
            return "/"
        return sanitized_path

    def _get_cached_payload(self, area: Area) -> list[dict[str, str | None]] | None:
        cache_key = self._build_cache_key(area)
        cached_payload = cache.get(cache_key)
        if cached_payload is None:
            return None
        return cached_payload

    def _set_cached_payload(self, area: Area, payload: list[dict[str, str | None]]) -> None:
        cache.set(self._build_cache_key(area), payload, timeout=self.cache_timeout)

    def _build_cache_key(self, area: Area) -> str:
        menu_root_id = self.menu_root_id or "none"
        menu_revision = MenuCacheKeyManager.get_revision()
        site_revision = self._site_for_root(self.menu_root).revision
        return (
            f"{self.cache_prefix}:{menu_revision}:{area}:{self.lang}:"
            f"{menu_root_id}:{site_revision}:{self.access_profile}"
        )

    def _site_for_root(self, root):
        """Reuse immutable root context within this request, including forced menus."""
        from cms.services.site_context import context_for_page
        root_id = getattr(root, "pk", None)
        current = getattr(self.request, "website_site_context", None)
        if current is not None and current.root_id == root_id:
            return current
        contexts = getattr(self.request, "_cms_menu_site_contexts", None)
        if contexts is None:
            contexts = self.request._cms_menu_site_contexts = {}
        if root_id not in contexts:
            contexts[root_id] = context_for_page(
                root, global_config=getattr(self.request, "_cms_global_config", None)
            )
        return contexts[root_id]

    def _build_access_profile(self) -> str:
        is_auth = bool(getattr(self.user, "is_authenticated", False))
        if not is_auth:
            return "anon"
        role = "staff" if getattr(self.user, "is_staff", False) else "auth"
        if hasattr(self.user, "groups"):
            group_ids = list(self.user.groups.values_list("id", flat=True))
        else:
            group_ids = []
        group_ids = ",".join(str(group_id) for group_id in sorted(group_ids))
        if group_ids:
            return f"{role}:{group_ids}"
        return role

    def _get_menu_tree_queryset(self):
        if not self.menu_root:
            return WebPage.objects.none()
        return self.menu_root.get_descendants_queryset(include_self=True)

    def _get_menu_root_children(self) -> list[WebPage]:
        if not self.menu_root:
            return []
        children_queryset = (
            self.menu_root.get_children_queryset()
            .filter(published=True)
            .prefetch_related("allowed_groups")
        )
        return self._filter_visible_pages(children_queryset)


#TheEnd
