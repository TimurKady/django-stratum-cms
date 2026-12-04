# -*- coding: utf-8 -*-
"""
Utility translation functions for use as replacement for gettext.
Can be used as:
    from cms.translator.utils import translate as _

This avoids relying on gettext or Django i18n system,
and transparently handles translation lookup and caching.

Version: 0.1.0
Author: Timur Kady
Email: timurkady@yandex.com
"""

from threading import local

from django.utils.translation import get_language

from .services import translate as service_translate


_lang_context = local()


def translate(text: str, lang: str = None, context: dict | None = None) -> str:
    """Translate text using explicit language or current thread language."""
    current_lang = lang or get_lang() or get_language() or "en"
    return service_translate(text, current_lang, context=context)


# Optional alias for consistency with gettext-like usage
_ = translate


def set_lang(lang: str):
    """Store current request language in thread-local context."""
    _lang_context.value = lang


def get_lang() -> str:
    """Read current request language from thread-local context."""
    return getattr(_lang_context, "value", "en")


# The End
