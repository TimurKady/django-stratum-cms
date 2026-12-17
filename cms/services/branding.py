"""Branding values in the existing site metadata and Django storage."""
from copy import deepcopy
from collections.abc import Mapping
from pathlib import PurePosixPath
from uuid import uuid4

from django.core.exceptions import ValidationError
from django.core.files.base import ContentFile
from django.core.files.storage import default_storage
from django.utils.text import get_valid_filename

WEIGHTS = ("50", "100", "200", "300", "400", "500", "600", "700", "800", "900", "950")
PALETTES = {
    "graphite-blue": dict(zip(WEIGHTS, (
        "#f2f6fa", "#e3ebf3", "#c9d9e8", "#a4bdd4", "#7f9fbf", "#5f819f",
        "#476781", "#395369", "#304658", "#293b4b", "#182530",
    ))),
    "graphite-slate": dict(zip(WEIGHTS, (
        "#f8fafc", "#f1f5f9", "#e2e8f0", "#cbd5e1", "#94a3b8", "#64748b",
        "#475569", "#334155", "#1e293b", "#0f172a", "#020617",
    ))),
}
PALETTE_CHOICES = (("graphite-blue", "Graphite blue"), ("graphite-slate", "Graphite slate"))


def branding(config, section):
    metadata = config.metadata if isinstance(config.metadata, Mapping) else {}
    values = metadata.get("branding", {})
    values = values.get(section, {}) if isinstance(values, Mapping) else {}
    return values if isinstance(values, Mapping) else {}


RASTER_SUFFIXES = {".png", ".jpg", ".jpeg", ".webp", ".gif", ".ico"}
VECTOR_SUFFIXES = {".svg"}
MAX_IMAGE_SIZE = 5 * 1024 * 1024
RASTER_ACCEPT = "image/png,image/jpeg,image/webp,image/gif,image/x-icon,.ico"
VECTOR_ACCEPT = RASTER_ACCEPT + ",image/svg+xml,.svg"


def image_url(name):
    return default_storage.url(name) if name else ""


def image_type(name):
    """MIME type for markup that declares it (an SVG favicon link)."""
    return "image/svg+xml" if str(name or "").lower().endswith(".svg") else ""


def check_image(upload, *, vector=True):
    """Validate an uploaded logo, favicon or Open Graph image; return the content to store.

    Raster images are checked with Pillow and stored as uploaded. SVG (only where
    ``vector`` is allowed) is cleaned and stored as SVG, never rasterized.
    """
    suffix = PurePosixPath(upload.name.replace("\\", "/")).suffix.lower()
    allowed = RASTER_SUFFIXES | (VECTOR_SUFFIXES if vector else set())
    if suffix not in allowed:
        kinds = "PNG, JPEG, WebP, GIF, ICO or SVG" if vector else "PNG, JPEG, WebP, GIF or ICO"
        raise ValidationError(f"Upload a {kinds} image." + ("" if vector else " SVG is not supported here."))
    if not upload.size or upload.size > MAX_IMAGE_SIZE:
        raise ValidationError("Upload an image no larger than 5 MB.")
    if suffix in VECTOR_SUFFIXES:
        from cms.services.svg import clean_svg
        upload.seek(0)
        data, *_ = clean_svg(upload.read())
        return ContentFile(data)
    from PIL import Image, UnidentifiedImageError
    try:
        upload.seek(0)
        with Image.open(upload) as image:
            image.verify()
    except (UnidentifiedImageError, OSError, SyntaxError, Image.DecompressionBombError) as exc:
        raise ValidationError("Upload a valid image. The file is not an image or is corrupted.") from exc
    finally:
        upload.seek(0)
    return upload


def store_image(upload, content):
    """Save under a unique folder and keep the original file name for editors."""
    name = get_valid_filename(PurePosixPath(upload.name.replace("\\", "/")).name) or "image"
    stem, suffix = PurePosixPath(name).stem[:80], PurePosixPath(name).suffix.lower()
    return default_storage.save(f"cms/branding/{uuid4().hex}/{stem}{suffix}", content)


def remove_unused_branding(paths):
    """Delete only owned branding assets after checking all CMS references."""
    from types import SimpleNamespace
    from cms.services.media_library import file_usages
    for path in set(paths):
        if path and path.startswith("cms/branding/") and "\\" not in path and ".." not in PurePosixPath(path).parts:
            media = SimpleNamespace(file=SimpleNamespace(name=path, url=default_storage.url(path)), thumbnail=None)
            if not file_usages(media):
                default_storage.delete(path)


def unfold_colors(existing, palette):
    colors = deepcopy(existing)
    colors["primary"] = deepcopy(PALETTES[palette])
    colors["base"] = deepcopy(PALETTES["graphite-slate"])
    return colors
