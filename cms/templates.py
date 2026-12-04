# -*- coding: utf-8 -*-
"""
Web Site Forms Helpers.

Version: 1.0.0
Author: Timur Kady
email: kadyevtr@yandex.com
"""

from __future__ import annotations

# from functools import lru_cache
from pathlib import Path

from django.conf import settings
from django.template.utils import get_app_template_dirs


def list_templates_in(subdir: str, ext: str = ".html") -> list[str]:
    """

    """
    subdir = subdir.strip("/").replace("\\", "/")

    roots: list[Path] = []
    # TEMPLATES DIRS
    for cfg in settings.TEMPLATES:
        for d in cfg.get("DIRS", []):
            roots.append(Path(d))

    # app templates (APP_DIRS)
    roots.extend(Path(p) for p in get_app_template_dirs("templates"))

    found: set[str] = set()
    for root in roots:
        root = root.resolve()
        base = root / subdir
        if not base.exists():
            continue
        for p in base.rglob(f"*{ext}"):
            found.add(p.relative_to(root).as_posix())

    return sorted(found)
