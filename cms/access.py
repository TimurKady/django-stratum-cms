# -*- coding: utf-8 -*-
"""
Access Management.

Version: 1.0.0
Author: Timur Kady
email: kadyevtr@yandex.com
"""

from __future__ import annotations

from django.core.exceptions import PermissionDenied


def page_access_chain(page):
    """Read the current parent chain from the DB, without TreeNode's shared caches."""
    nodes = []
    seen = set()
    while page is not None:
        if page.pk in seen:
            raise PermissionDenied("Invalid page ancestry")
        seen.add(page.pk)
        nodes.append(page)
        if page.parent_id is None:
            break
        page = type(page).objects.get(pk=page.parent_id)
    return nodes


def is_public_page(page) -> bool:
    """Only published pages with an entirely public ancestry may share HTML."""
    return all(node.published and node.visibility == "public" for node in page_access_chain(page))


def can_view_page(request, page) -> bool:
    """Require publication and every ancestor's visibility constraint."""
    user = getattr(request, "user", None)
    return all(node.published and _can_view_node(user, node) for node in page_access_chain(page))


def _can_view_node(user, page) -> bool:
    is_auth = bool(getattr(user, "is_authenticated", False))
    is_staff = bool(getattr(user, "is_staff", False))

    if page.visibility == "public":
        return True
    if page.visibility == "auth":
        return is_auth
    if page.visibility == "staff":
        return is_auth and is_staff
    if page.visibility == "groups":
        if not is_auth or not hasattr(user, "groups"):
            return False
        return page.allowed_groups.filter(
            id__in=user.groups.values_list("id", flat=True)
        ).exists()
    return False

def enforce_page_access(request, page):
    if not can_view_page(request, page):
        raise PermissionDenied




# The End
