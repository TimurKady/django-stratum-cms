# -*- coding: utf-8 -*-
"""
Web Site Menu Items Service

Version: 1.0.0
Author: Timur Kady
email: kadyevtr@yandex.com
"""

from __future__ import annotations


class MenuItem:
    """Represent a rendered menu entry for templates."""

    def __init__(self, title: str, url: str, icon: str | None = None, is_active: bool = False) -> None:
        """Initialize a menu item."""
        self.title = title
        self.url = url
        self.icon = icon
        self.is_active = is_active

    def to_payload(self) -> dict[str, str | None]:
        """Serialize a menu item for caching."""
        return {"title": self.title, "url": self.url, "icon": self.icon}

    def to_template_context(self) -> dict[str, str | None | bool]:
        """Serialize a menu item for template context."""
        return {
            "title": self.title,
            "url": self.url,
            "icon": self.icon,
            "is_active": self.is_active,
        }

    @classmethod
    def from_template_context(cls, payload: dict[str, str | None | bool]) -> "MenuItem":
        """Create a menu item from a template context payload."""
        return cls(
            title=payload.get("title") or "",
            url=payload.get("url") or "",
            icon=payload.get("icon"),
            is_active=bool(payload.get("is_active", False)),
        )

    @classmethod
    def from_payload(cls, payload: dict[str, str | None]) -> "MenuItem":
        """Create a menu item from a cached payload."""
        return cls(
            title=payload.get("title") or "",
            url=payload.get("url") or "",
            icon=payload.get("icon"),
        )


# The End
