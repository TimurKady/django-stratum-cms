# -*- coding: utf-8 -*-
"""
Created on Tue May 27 12:58:37 2025

Version: 0.1.0
Author: Timur Kady
Email: timurkady@yandex.com
"""

import logging

from django.conf import settings
from django.utils.deprecation import MiddlewareMixin

from .services import translate
from .utils import set_lang

logger = logging.getLogger(__name__)


class TranslationInterceptor(MiddlewareMixin):
    """Attach context-aware translate helper to each request."""

    def normalize_lang(self, lang: str | None) -> str:
        """Normalize language to a two-letter lower-case code."""
        if not lang:
            return "en"
        return lang.lower().split("-")[0]

    def get_request_lang(self, request) -> str:
        """Resolve target language from request.lang/request.LANGUAGE_CODE/settings."""
        request_lang = getattr(request, "lang", None) or getattr(request, "LANGUAGE_CODE", None)
        if request_lang:
            return self.normalize_lang(request_lang)
        return self.normalize_lang(getattr(settings, "LANGUAGE_CODE", "en"))

    def process_request(self, request):
        """Prepare request-level translation helper."""
        lang = self.get_request_lang(request)
        set_lang(lang)

        def translate_request_text(text: str, override: str | None = None) -> str:
            target_lang = self.normalize_lang(override or lang)
            return translate(text, target_lang)

        request.translate = translate_request_text
        request.lang = lang
        request.LANGUAGE_CODE = lang

    def process_response(self, request, response):
        """Return response unchanged."""
        return response


# The End
