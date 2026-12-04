# -*- coding: utf-8 -*-
"""
Created on Tue May 27 14:18:08 2025

Version: 0.1.0
Author: Timur Kady
Email: timurkady@yandex.com
"""

from django.apps import AppConfig
from . import state


class TranslatorConfig(AppConfig):
    name = "cms.translator"
    label = "translator"
    default_auto_field = "django.db.models.BigAutoField"

    def ready(self):
        # Устанавливаем флаг готовности
        state.TRANSLATOR_READY = True
