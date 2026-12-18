"""Report (and with --apply fix) block/item image references stored with a local host or MEDIA_URL (#11).

Only ``PageBlock.data["image"]`` and ``BlockItem.image`` are considered; text, HTML, external URLs,
other storages and ``data:`` URLs are never rewritten, and no media file is changed or removed.
"""
from django.core.management.base import BaseCommand
from django.db import transaction

from cms.cache import PageCacheKeyManager
from cms.models import BlockItem, PageBlock
from cms.services.media_refs import local_hosts, normalize_media_reference


class Command(BaseCommand):
    help = "Normalize local media references in block and item images to storage names (dry run by default)."

    def add_arguments(self, parser):
        parser.add_argument("--apply", action="store_true", help="Write the normalized values (default: report only).")

    def handle(self, *args, **options):
        hosts = local_hosts()
        changes = []
        for block in PageBlock.objects.all().only("pk", "page_id", "data").iterator():
            value = block.data.get("image") if isinstance(block.data, dict) else None
            normalized = normalize_media_reference(value, hosts=hosts)
            if normalized != value:
                changes.append(("block", block.pk, block.page_id, value, normalized))
        for item in BlockItem.objects.all().only("pk", "image", "block__page_id").select_related("block").iterator():
            normalized = normalize_media_reference(item.image, hosts=hosts)
            if normalized != item.image:
                changes.append(("item", item.pk, item.block.page_id, item.image, normalized))
        for kind, pk, page_id, old, new in changes:
            self.stdout.write(f"{kind} {pk} (page {page_id}): {old!r} -> {new!r}")
        if not options["apply"]:
            self.stdout.write(f"{len(changes)} reference(s) would change. Run with --apply to write them.")
            return
        pages = set()
        with transaction.atomic():
            for kind, pk, page_id, old, new in changes:
                if kind == "block":
                    block = PageBlock.objects.select_for_update().get(pk=pk)
                    if isinstance(block.data, dict) and block.data.get("image") == old:
                        PageBlock.objects.filter(pk=pk).update(data={**block.data, "image": new})
                        pages.add(page_id)
                elif BlockItem.objects.filter(pk=pk, image=old).update(image=new):
                    pages.add(page_id)
            for page_id in pages:
                transaction.on_commit(lambda page_id=page_id: PageCacheKeyManager.bump_render_revision_by_id(page_id))
        self.stdout.write(f"{len(changes)} reference(s) normalized on {len(pages)} page(s).")
