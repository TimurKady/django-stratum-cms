# -*- coding: utf-8 -*-
"""
Media references: store storage names, build URLs when rendering (#11 §6).

Image fields of blocks and items keep the stable storage name of a file of the project's own
storage (``cms/media/<id>/diagram.svg``), never the host of the editor that saved it
(``http://localhost:8443/media/...`` copied from Media through an SSH tunnel) nor ``MEDIA_URL``.
``normalize_media_reference`` turns known local forms into that name on save and import;
``media_url`` builds the public URL with ``default_storage.url`` at render time and still
reads every older form, including a library name saved without its upload folder
(``<id>/diagram.svg`` for ``cms/media/<id>/diagram.svg``). External URLs, other storages/CDNs
and ``data:`` URLs are kept as they are. A value with white space (an icon class typed into an
image field, ``bi bi-robot``) that names no stored file renders no image.

Version: 1.0.0
Author: Timur Kady
email: kadyevtr@yandex.com
"""

from __future__ import annotations

from urllib.parse import unquote, urlsplit

from django.conf import settings
from django.core.files.storage import default_storage

LOOPBACK_HOSTS = {"localhost", "127.0.0.1", "::1", "[::1]", "0.0.0.0"}
LIBRARY_FOLDER = "cms/media/"  # MediaFile.file upload_to


def _media_prefix() -> tuple[str, str]:
    """Return ``(host, path)`` of MEDIA_URL; host is empty for a site-relative MEDIA_URL."""
    media_url = str(getattr(settings, "MEDIA_URL", "") or "/media/")
    parts = urlsplit(media_url)
    path = parts.path if parts.path.endswith("/") else parts.path + "/"
    if not path.startswith("/"):
        path = "/" + path
    return (parts.hostname or "").lower(), path


def local_hosts() -> set[str]:
    """Hosts that serve this project: loopback, ALLOWED_HOSTS, site profiles, legacy/admin hosts."""
    hosts = set(LOOPBACK_HOSTS)
    for host in getattr(settings, "ALLOWED_HOSTS", []) or []:
        host = str(host or "").strip().lower().lstrip(".")
        if host and host != "*":
            hosts.add(host)
    for name in ("CMS_LEGACY_HOST", "WEBSITE_CANONICAL_HOST"):
        value = str(getattr(settings, name, "") or "").strip().lower()
        if value:
            hosts.add(value)
    hosts.update(str(host).strip().lower() for host in getattr(settings, "CMS_RESERVED_HOSTS", []) or [] if host)
    try:
        from cms.models import SiteProfile
        hosts.update(host.lower() for host in SiteProfile.objects.exclude(canonical_host="")
                     .values_list("canonical_host", flat=True) if host)
    except Exception:  # Before migrations: settings hosts are enough.
        pass
    return hosts


def _storage_name_from_url(value: str, *, hosts: set[str] | None = None) -> str | None:
    """Storage name of a URL that points into this project's MEDIA_URL, else ``None``."""
    parts = urlsplit(value)
    media_host, media_path = _media_prefix()
    if parts.scheme or parts.netloc:
        if parts.scheme.lower() not in {"http", "https", ""}:
            return None
        host = (parts.hostname or "").lower()
        if media_host:
            if host != media_host:
                return None
        elif host not in (hosts if hosts is not None else local_hosts()):
            return None
    if parts.query or parts.fragment:
        return None
    if not parts.path.startswith(media_path):
        return None
    name = unquote(parts.path[len(media_path):]).lstrip("/")
    if not name or ".." in name.split("/"):
        return None
    return name


def normalize_media_reference(value, *, hosts: set[str] | None = None, check_storage: bool = True):
    """Return the storage name for a local media reference; anything else is returned unchanged.

    ``http(s)://<local host>/media/x``, ``/media/x`` and, when the file exists, ``/x`` become ``x``;
    a missing ``<id>/name`` becomes ``cms/media/<id>/name`` when that library file exists.
    External hosts, CDN/other storage URLs, ``data:`` and every non-string value are untouched.
    """
    if not isinstance(value, str):
        return value
    text = value.strip()
    if not text or text.lower().startswith("data:"):
        return value
    if "://" in text or text.startswith(("//", "/")):
        name = _storage_name_from_url(text, hosts=hosts)
        if name is not None:
            return name
        if text.startswith("/") and not text.startswith("//") and check_storage:
            candidate = text.lstrip("/")
            if candidate and ".." not in candidate.split("/"):
                library = _library_name(candidate)
                if _exists(library):
                    return library  # A storage name saved with a leading slash.
        return value
    return _library_name(text) if check_storage else text


def media_url(value) -> str:
    """Public URL of an image reference, for rendering. Reads every stored form."""
    if not isinstance(value, str) or not value.strip():
        return ""
    text = value.strip()
    if any(char.isspace() for char in text) and "://" not in text and not _exists(_library_name(text.lstrip("/"))):
        return ""  # Not a file (for example an icon class in an image field); real names may have spaces.
    if text.lower().startswith("data:"):
        return text
    if "://" in text or text.startswith(("//", "/")):
        name = _storage_name_from_url(text)
        if name is not None:
            return default_storage.url(name)
        if text.startswith("/") and not text.startswith("//"):
            candidate = text.lstrip("/")
            if candidate and _exists(candidate):
                return default_storage.url(candidate)
            library = _library_name(candidate)
            if library != candidate:
                return default_storage.url(library)
        return text
    return default_storage.url(_library_name(text))


def _library_name(name: str) -> str:
    """``name``, or ``cms/media/<name>`` when only that library file exists (older saved form)."""
    if not name or name.startswith(LIBRARY_FOLDER) or ".." in name.split("/") or _exists(name):
        return name
    library = LIBRARY_FOLDER + name
    return library if _exists(library) else name


def _exists(name: str) -> bool:
    try:
        return default_storage.exists(name)
    except Exception:
        return False


def normalize_block_media(instance) -> list[str]:
    """Normalize the image references of a PageBlock or BlockItem in place; return changed fields."""
    from cms.models import BlockItem, PageBlock

    changed = []
    if isinstance(instance, BlockItem):
        normalized = normalize_media_reference(instance.image)
        if normalized != instance.image:
            instance.image = normalized
            changed.append("image")
    elif isinstance(instance, PageBlock) and isinstance(instance.data, dict):
        value = instance.data.get("image")
        normalized = normalize_media_reference(value)
        if normalized != value:
            instance.data = {**instance.data, "image": normalized}
            changed.append("data")
    return changed


# The End
