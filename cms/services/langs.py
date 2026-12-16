# -*- coding: utf-8 -*-
"""
Website language resolver services.

Version: 1.0.0
Author: Timur Kady
email: kadyevtr@yandex.com
"""

from __future__ import annotations

import re



class LanguageResolver:
    """Resolve configured language codes with a single fallback policy."""

    def __init__(self, fallback_languages: list[str] | tuple[str, ...] = ("en",)) -> None:
        """Store the normalized fallback language list."""
        self.language_pattern = re.compile(r"^[a-z]{2}$")
        self.fallback_languages = self._normalize_fallback_languages(fallback_languages)

    def parse_language_csv(self, language_csv: str | None) -> list[str]:
        """Parse CSV into sorted unique two-letter lowercase language codes."""
        unique_languages = self._extract_languages(language_csv)
        if unique_languages:
            return unique_languages
        return list(self.fallback_languages)

    def get_active_languages(self, page=None) -> list[str]:
        """Languages of the page's site, or CMS-wide languages without a page."""
        from cms.models import SiteConfiguration

        if page is not None:
            from cms.services.site_context import context_for_page
            return list(context_for_page(page).languages)

        return self.get_cms_languages()

    def get_cms_languages(self) -> list[str]:
        """CMS-wide languages: the union of all site profiles' languages (#5).

        No separate global setting exists. Roots without a profile (legacy, until
        their transition is completed) contribute the languages they still use.
        """
        from cms.models import SiteConfiguration, SiteProfile, WebPage
        codes = set()
        for csv in SiteProfile.objects.values_list("languages", flat=True):
            codes.update(self.parse_language_csv(csv))
        if not codes or WebPage.objects.filter(parent__isnull=True, site_profile__isnull=True).exists():
            codes.update(self.parse_language_csv(SiteConfiguration.get_solo().languages))
        return sorted(codes)

    def _normalize_fallback_languages(self, fallback_languages: list[str] | tuple[str, ...]) -> tuple[str, ...]:
        normalized_languages = self._extract_languages(",".join(fallback_languages))
        return tuple(normalized_languages) or ("en",)

    def _extract_languages(self, language_csv: str | None) -> list[str]:
        tokens = []
        for language_code in (language_csv or "").split(","):
            normalized_code = language_code.strip().lower()
            if not normalized_code:
                continue
            if not self.language_pattern.match(normalized_code):
                continue
            tokens.append(normalized_code)
        return sorted(set(tokens))


#TheEnd
