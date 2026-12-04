# -*- coding: utf-8 -*-
"""
Web Site Context Processor

Version: 1.0.0
Author: Timur Kady
email: kadyevtr@yandex.com
"""

from __future__ import annotations

from cms.services.site_globals import SiteGlobalsBuilder


# Example view usage:
# def my_view(request, *args, **kwargs):
#     request.website_context_overrides = {
#         "menu_sidebar": [{"title": "X", "url": "/xx/", "icon": None, "is_active": False}],
#     }
#     return render(request, "my.html", {...})


def main_menu(request):
    """Build footer context for templates."""
    return SiteGlobalsBuilder(request).build_footer_context()


def site_globals(request):
    """Build global site context for templates."""
    return SiteGlobalsBuilder(request).build()


# The End

