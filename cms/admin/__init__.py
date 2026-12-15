# -*- coding: utf-8 -*-
"""
Web Site Pages Admin Models

Version: 1.0.0
Author: Timur Kady
email: kadyevtr@yandex.com
"""

from __future__ import annotations

from .config import SiteConfigurationAdmin
from .siteprofile import SiteProfileAdmin
from .materialization_job import MaterializationJobAdmin
from .pageblock import BlockItemAdmin, BlockItemInline, PageBlockAdmin
from .webpage import WebPageAdmin, PageBlockInline, WebPagePlacementInline


# The End
