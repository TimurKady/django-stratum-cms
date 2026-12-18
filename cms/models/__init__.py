# -*- coding: utf-8 -*-
"""
Web Site Pages Models

Version: 1.0.0
Author: Timur Kady
email: kadyevtr@yandex.com
"""

from __future__ import annotations

from .blockitem import BlockItem
from .config import SiteConfiguration
from .siteprofile import SiteProfile
from .mediafile import MediaFile
from .blocktemplate import BlockTemplate
from .templatelibrary import TemplateCategory, TemplateMeta
from .i18n import BlockItemI18n, PageBlockI18n
from .materialization_job import MaterializationJob
from .pageblock import PageBlock
from .webpage import Area, WebPage, WebPagePlacement, default_assets

__all__ = [
    "WebPage",
    "PageBlock",
    "BlockItem",
    "Area",
    "WebPagePlacement",
    "default_assets",
    "SiteConfiguration",
    "SiteProfile",
    "PageBlockI18n",
    "BlockItemI18n",
    "MaterializationJob",
    "MediaFile",
    "BlockTemplate",
    "TemplateCategory",
    "TemplateMeta",
]


# The End

