# -*- coding: utf-8 -*-
"""
Web Site Pages Models

Version: 2.0.0
Author: Timur Kady
email: kadyevtr@yandex.com
"""

from __future__ import annotations

import logging

from django.core.exceptions import ValidationError
from django.db import models, transaction
from django.contrib.auth.models import Group
from cms.translator.utils import translate as _
from treenode.models import TreeNodeModel

logger = logging.getLogger(__name__)


def default_assets() -> dict[str, str]:
    """Set default assets for WebPage model."""
    return {"css": "", "js": ""}


class Visibility(models.TextChoices):
    """Visibility modes for page access."""

    PUBLIC = "public", "Public"
    AUTH = "auth", "Authorized users only"
    STAFF = "staff", "Staff users only"
    GROUP = "groups", "Registred groups only"


class WebPage(TreeNodeModel):
    """Model representing a web page."""

    title = models.CharField(max_length=200, verbose_name=_("Page title"))
    slug = models.SlugField(blank=True, null=True, verbose_name=_("Slug"))
    redirect_to = models.CharField(max_length=255, blank=True, verbose_name=_("Redirect to"))

    visibility = models.CharField(max_length=16, choices=Visibility.choices, default=Visibility.PUBLIC, verbose_name=_("Visibility"))
    allowed_groups = models.ManyToManyField(Group, blank=True, verbose_name=_("Allowed Groups"))

    template = models.CharField(max_length=255, default="public.html", verbose_name=_("Base Template"))
    assets = models.JSONField(default=default_assets, blank=True, verbose_name=_("Assets"))
    published = models.BooleanField(default=True)

    seo_title = models.CharField(max_length=255, blank=True, null=True, verbose_name=_("SEO title"))
    meta_description = models.TextField(blank=True, null=True, verbose_name=_("Meta description"))
    meta_keywords = models.CharField(max_length=255, blank=True, null=True, verbose_name=_("Meta keywords"))

    og_title = models.CharField(max_length=255, blank=True, null=True, verbose_name=_("OG Title"))
    og_description = models.TextField(blank=True, null=True, verbose_name=_("OG Description"))
    og_image = models.ImageField(upload_to="opengraph/", blank=True, null=True, verbose_name=_("OG Image"))

    render_rev = models.IntegerField(default=1, db_index=True)
    created_at = models.DateTimeField(auto_now_add=True, editable=False, verbose_name=_("Created At"))
    updated_at = models.DateTimeField(auto_now=True, editable=False, verbose_name=_("Updated At"))

    display_field = "title"

    class Meta(TreeNodeModel.Meta):
        """Docstring for Meta."""

        constraints = [
            models.UniqueConstraint(
                fields=["parent", "slug"],
                name="unique_slug_within_parent",
                condition=~models.Q(slug=None),
            ),
            models.CheckConstraint(
                check=(models.Q(parent=None) | ~models.Q(slug=None)),
                name="slug_required_for_non_root",
            ),
        ]

        verbose_name = _("page")
        verbose_name_plural = _("pages")

    def __str__(self) -> str:
        """String representation of the WebPage model."""
        return self.title

    def get_breadcrumbs(self, attr: str = "title") -> list:
        """Return a list of attribute values for ancestors including self."""
        breadcrumbs = []
        for ancestor in self.get_ancestors(include_self=True):
            breadcrumbs.append(getattr(ancestor, attr, None))
        return breadcrumbs

    @classmethod
    def get_by_url(cls, url: str, root_slug: str | None = None, *, root_id=None, unbound_only=False) -> WebPage | None:
        """Return a published page by URL, optionally constrained to a root slug."""
        return WebPagePathResolver(model=cls, url=url, root_slug=root_slug, root_id=root_id, unbound_only=unbound_only).resolve()

    def clean(self) -> None:
        """Custom model validation for assets field."""
        self._validate_profile_root()
        keys = self.assets.keys()
        allowed_keys = {"js", "css"}
        for key in keys:
            if key not in allowed_keys:
                raise ValidationError(
                    f"Invalid key '{key}' in data field. Allowed keys are: {allowed_keys}"
                )

        return super().clean()

    def get_absolute_url(self) -> str:
        """Return absolute URL for the web page."""
        slug_list = self.get_breadcrumbs(attr="slug")
        path = "/".join(slug for slug in slug_list if slug)
        return f"/{path}/" if path else "/"

    def get_template(self) -> str:
        """Ensure template path is namespaced under the ``cms`` directory."""
        return f"website/pages/{self.template}"

    def get_public_url(self, lang, *, absolute=False):
        from cms.services.site_context import public_url
        return public_url(self, lang, absolute=absolute)

    def _validate_profile_root(self):
        from cms.conf import private_roots
        from cms.models import SiteProfile
        if self.pk and (self.slug or "").lower() in private_roots() and SiteProfile.objects.filter(root_id=self.pk, canonical_host__isnull=False).exists():
            raise ValidationError({"slug": "A domain-bound root cannot become an application/private root."})
        if self.pk and self.parent_id is not None:
            if SiteProfile.objects.filter(root_id=self.pk).exists():
                raise ValidationError({"parent": "Remove the site profile before reparenting this root."})

    def save(self, *args, **kwargs):
        """Save page and clear cached renders."""
        self._validate_profile_root()
        super().save(*args, **kwargs)


class Area(models.TextChoices):
    """Allowed placement areas for web pages."""

    NAV = "nav", _("Main navigation")
    FOOTER = "footer", _("Footer")
    SIDEBAR = "sidebar", _("Sidebar")


class PlacementQuerySet(models.QuerySet):
    """Custom queryset for placement ordering."""

    def reorder(self) -> int:
        """Recalculates the order for all records in the current queryset."""
        queryset = self.order_by("order", "-updated_at")
        updates = []
        for index, instance in enumerate(queryset):
            if instance.order != index:
                instance.order = index
                updates.append(instance)

        if updates:
            self.model.objects.bulk_update(updates, ["order"])
        return len(updates)


class PlacementManager(models.Manager):
    """Manager for placement ordering helpers."""

    def get_queryset(self) -> PlacementQuerySet:
        """Return a queryset with custom ordering helpers."""
        return PlacementQuerySet(self.model, using=self._db)

    def reorder(self, area: str) -> int:
        """Reorder placements for a specific area."""
        return self.filter(area=area).reorder() # pyright: ignore[reportCallIssue]


# TreeNodeModel's metaclass appends a backend-dependent path index after Meta
# has been processed. Freeze its state so migrations do not change with the
# database used to import the model. Django ignores opclasses on SQLite.
WebPage._meta.indexes = [index for index in WebPage._meta.indexes
                         if not index.name.startswith("idx_webpage_path")] + [models.Index(
    fields=["_path"], name="idx_webpage_path_ops", opclasses=["text_pattern_ops"],
)]


class WebPagePlacement(models.Model):
    """Ordering for rendering web pages in navigation, footer, and sidebar."""

    page = models.ForeignKey(WebPage, related_name="placements", on_delete=models.CASCADE, verbose_name=_("Page"))
    area = models.CharField(max_length=16, choices=Area.choices, db_index=True, verbose_name=_("Area"))
    order = models.PositiveIntegerField(default=0, verbose_name=_("Order"))
    label = models.CharField(max_length=200, blank=True, verbose_name=_("Label"))
    icon = models.CharField(max_length=20, null=True, blank=True, verbose_name=_("Icon class"))
    updated_at = models.DateTimeField(auto_now=True, editable=False)
    objects = PlacementManager()

    class Meta:
        """Meta data for WebPagePlacement model."""

        unique_together = (("page", "area"),)
        ordering = ["area", "order", "pk"]
        verbose_name = _("Web Page Placement")
        verbose_name_plural = _("Web Page Placements")

    def save(self, *args, **kwargs):
        """Persist placement while maintaining consistent ordering."""
        model = self._meta.model
        old_area = None
        if self.pk:
            old_area = model.objects.filter(pk=self.pk).values_list("area", flat=True).first()

        with transaction.atomic():
            super().save(*args, **kwargs)

            model.objects.reorder(self.area)

            if old_area and old_area != self.area:
                model.objects.reorder(old_area)

    def delete(self, *args, **kwargs) -> None:
        """Delete placement and normalize ordering for its area."""
        model = self._meta.model
        area = self.area
        super().delete(*args, **kwargs)
        model.objects.reorder(area)  # pyright: ignore[reportAttributeAccessIssue]


class WebPagePathResolver:
    """Resolve page objects from URL paths with deterministic fallback strategy."""

    def __init__(self, model: type[WebPage], url: str, root_slug: str | None, *, root_id=None, unbound_only=False) -> None:
        """Capture resolver inputs and normalize URL path tokens."""
        self.model = model
        self.url = url
        self.root_slug = root_slug
        self.slugs = [slug for slug in url.strip("/").split("/") if slug]
        self.root_id = root_id
        roots = self.model.objects.filter(parent=None, published=True).order_by("pk")
        if root_id is not None:
            roots = roots.filter(pk=root_id)
        elif unbound_only:
            roots = roots.exclude(site_profile__canonical_host__isnull=False)
        self.roots = list(roots)

    def resolve(self) -> WebPage | None:
        """Resolve and return the best-matching published page for the URL path."""
        logger.info("slugs: %s", self.slugs)
        if not self.roots:
            return None

        if self.root_id is not None:
            return self._walk_from_root(root=self.roots[0], consume_first_slug=False)

        candidate_roots = self._build_candidate_roots()
        for root, consume_first_slug in candidate_roots:
            resolved_page = self._walk_from_root(root=root, consume_first_slug=consume_first_slug)
            if resolved_page is not None:
                return resolved_page
        return None

    def _build_candidate_roots(self) -> list[tuple[WebPage, bool]]:
        """Build ordered root candidates to maximize route resolution reliability."""
        candidates: list[tuple[WebPage, bool]] = []
        seen: set[tuple[int, bool]] = set()

        def add_candidate(root: WebPage | None, consume_first_slug: bool) -> None:
            if root is None:
                return
            key = (root.pk, consume_first_slug)
            if key in seen:
                return
            seen.add(key)
            candidates.append((root, consume_first_slug))

        if self.root_slug is not None:
            add_candidate(self._find_root_by_slug(self.root_slug), False)
            if self.root_slug == "":
                add_candidate(self._find_default_root(), False)

        default_root = self._find_default_root()
        add_candidate(default_root, False)

        if self.slugs:
            add_candidate(self._find_root_by_slug(self.slugs[0]), True)
            if default_root is not None:
                add_candidate(default_root, False)

        if not self.slugs:
            if len(self.roots) == 1:
                add_candidate(self.roots[0], False)
            for root in self.roots:
                add_candidate(root, False)
        else:
            for root in self.roots:
                add_candidate(root, False)

        return candidates

    def _find_default_root(self) -> WebPage | None:
        """Return the root page with an empty or null slug, if available."""
        for root in self.roots:
            if root.slug in ("", None):
                return root
        return None

    def _find_root_by_slug(self, slug: str | None) -> WebPage | None:
        """Return root page by exact slug match."""
        for root in self.roots:
            if root.slug == slug:
                return root
        return None

    def _walk_from_root(self, *, root: WebPage, consume_first_slug: bool) -> WebPage | None:
        """Walk URL segments below the selected root and return matching published page."""
        working_slugs = self.slugs[1:] if consume_first_slug and self.slugs else self.slugs
        page: WebPage | None = root
        for slug in working_slugs:
            page = self.model.objects.filter(parent=page, slug=slug, published=True).first()
            if page is None:
                return None
        return page



#TheEnd
