# -*- coding: utf-8 -*-
"""
Custom template filter to translate strings dynamically in templates.
Usage:
    {% load translator_filters %}
    {{ some_text|translate:"ru" }}

This filter uses the translate() function from the CMS translator services,
which automatically fetches or generates translations.

Version: 0.1.0
Author: Timur Kady
Email: timurkady@yandex.com
"""

from django import template

from ..services import translate

register = template.Library()


@register.filter(name="translate")
def translate_filter(text, lang):
    """Translate a given string into the specified language."""
    return translate(text, lang)


# The End
