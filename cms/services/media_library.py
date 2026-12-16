"""Uploads and known CMS references, without a separate file storage subsystem."""
from io import BytesIO
import json
from pathlib import PurePosixPath
from uuid import uuid4
from urllib.parse import urlsplit

from django.core.exceptions import ValidationError
from django.core.files.base import ContentFile
from django.core.files.storage import default_storage
from django.db import transaction
from django.utils.text import get_valid_filename
from PIL import Image, ImageOps, UnidentifiedImageError

from cms.conf import media_adopt_prefixes
from cms.models import BlockItem, BlockItemI18n, MediaFile, PageBlock, PageBlockI18n, SiteConfiguration, SiteProfile, WebPage

IMAGE_EXTENSIONS = {".jpg", ".jpeg", ".png", ".gif", ".webp", ".avif"}
FILE_EXTENSIONS = IMAGE_EXTENSIONS | {".pdf", ".txt", ".csv", ".docx", ".xlsx", ".pptx", ".zip"}
MAX_FILE_SIZE = 20 * 1024 * 1024


def upload_file(upload):
    name = PurePosixPath(upload.name.replace("\\", "/")).name
    suffix = PurePosixPath(name).suffix.lower()
    if suffix not in FILE_EXTENSIONS:
        raise ValidationError(f"Unsupported file type: {suffix or '(none)'}. HTML, SVG and executable files are not accepted.")
    if not upload.size or upload.size > MAX_FILE_SIZE:
        raise ValidationError("File must be between 1 byte and 20 MB.")
    image = None
    width = height = None
    if suffix in IMAGE_EXTENSIONS:
        try:
            image = Image.open(upload)
            image.verify()
            upload.seek(0)
            image = Image.open(upload)
            width, height = image.size
            if width * height > 40_000_000:
                raise ValidationError("Image exceeds 40 megapixels.")
            image.load()
            image = ImageOps.exif_transpose(image)
            width, height = image.size
        except (UnidentifiedImageError, OSError, Image.DecompressionBombError) as exc:
            raise ValidationError("Invalid or excessively large image.") from exc
        finally:
            upload.seek(0)
    directory = f"cms/media/{uuid4().hex}"
    stored = thumb = None
    try:
        stored = default_storage.save(f"{directory}/{get_valid_filename(name)}", upload)
        if image:
            image.thumbnail((360, 240))
            output = BytesIO()
            image.convert("RGBA").save(output, "WEBP", quality=80)
            thumb = default_storage.save(f"{directory}/thumbnail.webp", ContentFile(output.getvalue()))
        return MediaFile.objects.create(name=name[:255], file=stored, thumbnail=thumb or "", size=upload.size, width=width, height=height)
    except Exception:
        for path in (stored, thumb):
            if path:
                default_storage.delete(path)
        raise


def reference_records():
    fields = {WebPage: ("og_image", "assets", "title", "redirect_to", "og_description"), PageBlock: ("data", "title", "subtitle", "text"),
              BlockItem: ("image", "title", "subtitle", "text", "text_html", "link", "link_text"), SiteConfiguration: ("metadata",),
              PageBlockI18n: ("title", "subtitle", "text", "data_json"), BlockItemI18n: ("title", "subtitle", "text", "text_html", "link_text")}
    from cms.models import BlockTemplate
    fields[SiteProfile] = ("logo", "favicon", "og_image")
    fields[BlockTemplate] = ("html_source", "css_source", "sample_data", "field_schema")
    records = []
    for model, names in fields.items():
        for obj in model.objects.all().iterator():
            records.append((obj, "\n".join(str(getattr(obj, field, "")) for field in names)))
    return records


def file_usages(media, records=None):
    """Conservative reference checks: never delete a file referenced in CMS JSON/HTML."""
    url = media.file.url
    needles = [media.file.name, url, urlsplit(url).path, json.dumps(url)[1:-1]]
    if media.thumbnail:
        needles.extend([media.thumbnail.name, media.thumbnail.url, urlsplit(media.thumbnail.url).path])
    return [obj for obj, value in (reference_records() if records is None else records) if any(needle in value for needle in needles)]


def adopt_earlier_uploads():
    """Register CMS-referenced images and images under ``CMS_MEDIA_ADOPT_PREFIXES`` in place."""
    prefixes = media_adopt_prefixes()
    paths = set()
    for block in PageBlock.objects.all():
        value = block.data.get("image") if isinstance(block.data, dict) else None
        if isinstance(value, str) and value:
            paths.add(value)
    paths.update(BlockItem.objects.exclude(image="").values_list("image", flat=True))
    paths.update(WebPage.objects.exclude(og_image="").values_list("og_image", flat=True))
    # The CMS media tree contains uploads plus generated thumbnails. Enumerate only the
    # explicitly allowed public roots; never walk unrelated or private storage paths.
    def collect(prefix):
        directories, files = default_storage.listdir(prefix.rstrip("/"))
        for name in files:
            path = f"{prefix}{name}"
            if PurePosixPath(name).suffix.lower() in IMAGE_EXTENSIONS and name != "thumbnail.webp":
                paths.add(path)
        for name in directories:
            collect(f"{prefix}{name}/")

    for prefix in prefixes:
        if default_storage.exists(prefix.rstrip("/")):
            collect(prefix)
    count = 0
    for path in paths:
        parts = PurePosixPath(path).parts
        if "\\" in path or ".." in parts or not path.startswith(prefixes) or PurePosixPath(path).suffix.lower() not in IMAGE_EXTENSIONS:
            continue
        if MediaFile.objects.filter(file=path).exists():
            continue
        if not default_storage.exists(path):
            raise ValidationError("An earlier CMS image is missing from storage. Restore or remove its reference first.")
        try:
            with default_storage.open(path, "rb") as file:
                image = Image.open(file)
                image.verify()
                file.seek(0)
                image = Image.open(file)
                width, height = image.size
        except (UnidentifiedImageError, OSError, Image.DecompressionBombError) as exc:
            raise ValidationError(f"An earlier CMS image is invalid: {path}") from exc
        _, created = MediaFile.objects.get_or_create(file=path, defaults={"name": PurePosixPath(path).name, "size": default_storage.size(path), "width": width, "height": height})
        count += int(created)
    return count


def delete_unused(media_id):
    with transaction.atomic():
        media = MediaFile.objects.select_for_update().get(pk=media_id)
        if file_usages(media):
            raise ValidationError("This file is in use. Remove its references before deleting it.")
        # Storage failures leave the library record available for diagnosis/retry.
        media.file.storage.delete(media.file.name)
        if media.thumbnail:
            media.thumbnail.storage.delete(media.thumbnail.name)
        name = media.name
        media.delete()
    return name
