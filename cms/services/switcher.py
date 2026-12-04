# -*- coding: utf-8 -*-
"""
Website language switcher services.

Version: 1.0.0
Author: Timur Kady
email: kadyevtr@yandex.com
"""

from __future__ import annotations

from urllib.parse import urlencode, urlsplit, urlunsplit, parse_qsl


class LanguageSwitcherService:
    """Build language-switcher payloads for website navigation."""

    # Paths that should not appear in a language-switcher dropdown.
    restricted_root_segments = {
        "admin",
        "api",
        "static",
        "media",
        "i18n",
        "treenode",
        "geo",
    }

    def __init__(self, request, languages: list[str] | tuple[str, ...]) -> None:
        """Store request and configured language codes."""
        self.request = request
        self.languages = self._normalize_languages(languages)

    def build(self) -> dict[str, object]:
        """Return a template-ready dropdown payload for language switching."""
        current_lang = self._resolve_current_lang()
        if not current_lang:
            return {"enabled": False, "items": [], "current": ""}
        items = [
            {
                "code": code.upper(),
                "url": self._build_language_url(code),
                "is_active": code == current_lang,
            }
            for code in self.languages
        ]
        return {
            "enabled": len(items) > 1,
            "items": items,
            "current": current_lang.upper(),
        }

    def _normalize_languages(self, languages: list[str] | tuple[str, ...]) -> list[str]:
        normalized = []
        for code in languages:
            normalized_code = (code or "").strip().lower()
            if len(normalized_code) != 2 or not normalized_code.isalpha():
                continue
            if normalized_code not in normalized:
                normalized.append(normalized_code)
        if not normalized:
            normalized.append("en")
        return normalized

    def _resolve_current_lang(self) -> str | None:
        path = getattr(self.request, "path", "") or "/"
        segments = [segment for segment in path.split("/") if segment]
        if not segments:
            return None
        lang = segments[0].lower()
        if len(lang) != 2 or not lang.isalpha():
            return None
        if len(segments) > 1 and segments[1].lower() in self.restricted_root_segments:
            return None
        return lang

    def _build_language_url(self, target_lang: str) -> str:
        full_path = getattr(self.request, "get_full_path", lambda: getattr(self.request, "path", "/"))()
        parts = urlsplit(full_path)
        segments = [segment for segment in parts.path.split("/") if segment]
        if not segments:
            return f"/{target_lang}/"
        segments[0] = target_lang
        target_path = "/" + "/".join(segments)
        if parts.path.endswith("/") and not target_path.endswith("/"):
            target_path = f"{target_path}/"
        query_pairs = parse_qsl(parts.query, keep_blank_values=True)
        query = urlencode(query_pairs)
        return urlunsplit(("", "", target_path, query, ""))


# The End

