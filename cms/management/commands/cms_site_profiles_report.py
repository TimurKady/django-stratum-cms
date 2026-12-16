"""Upgrade report for CMS 1.3.0 (#5): sites, transitional roots, invalid values, page metadata changes.

Read-only. Run before and after the upgrade; ``--json`` for machine comparison.
"""
import json

from django.core.management.base import BaseCommand

from cms.conf import private_roots
from cms.models import SiteProfile, WebPage
from cms.services.legacy_site import problems
from cms.services.page_meta import LEGACY_PAGE_FIELDS, build_page_meta, extract_description
from cms.services.site_context import context_for_page

COMPARED = ("title", "description", "og_title", "og_description")


def legacy_page_meta(page, site):
    """What the 1.2.1 template rendered from the page's own SEO/OG columns."""
    site_title = site.config.title
    default = site.config.default_description
    if page.seo_title:
        title = page.seo_title
    elif page.title:
        title = f"{page.title} | {site_title}" if site_title else page.title
    else:
        title = site_title or "Site"
    description = page.meta_description or default or ""
    return {"title": title, "description": description,
            "og_title": page.og_title or page.seo_title or page.title or site_title or "Site",
            "og_description": page.og_description or page.meta_description or default or ""}


def build_report(lang=None):
    from cms.services.cache_builder import WebPageCacheBuilder
    builder = WebPageCacheBuilder()
    private = private_roots()
    sites = []
    for root in WebPage.objects.filter(parent__isnull=True).order_by("pk"):
        profile = SiteProfile.objects.filter(root=root).first()
        site = context_for_page(root)
        values = {name: getattr(site.config, name) for name in ("site_name", "title", "brand_name", "languages", "x_default_language", "site_up")}
        sites.append({
            "root_id": root.pk, "root": root.title, "slug": root.slug, "application_root": (root.slug or "").lower() in private,
            "profile_id": profile.pk if profile else None, "canonical_host": profile.canonical_host if profile else None,
            "status": "profile" if profile else "transitional (no profile)", "values": values,
            "problems": problems({**values, "languages": site.config.languages}) if profile else [],
        })
    pages = []
    for page in WebPage.objects.order_by("pk"):
        legacy_values = {name: str(getattr(page, name) or "") for name in LEGACY_PAGE_FIELDS}
        if not any(legacy_values.values()):
            continue
        site = context_for_page(page)
        page_lang = lang or site.config.x_default_language
        new = build_page_meta(page=page, site=site, lang=page_lang,
                              description=extract_description(builder.load_localized_blocks(page, page_lang)))
        old = legacy_page_meta(page, site)
        changes = {name: {"before": old[name], "after": new[name]} for name in COMPARED if old[name] != new[name]}
        pages.append({"page_id": page.pk, "title": page.title, "root_id": site.root_id, "lang": page_lang,
                      "legacy_values": {k: v for k, v in legacy_values.items() if v}, "changes": changes})
    return {"sites": sites, "pages_with_legacy_seo": pages}


class Command(BaseCommand):
    help = "Report site profiles, transitional roots, invalid values and page metadata changes (CMS 1.3.0)."

    def add_arguments(self, parser):
        parser.add_argument("--json", action="store_true", help="Print JSON.")
        parser.add_argument("--lang", help="Language for page metadata (default: each site's default language).")

    def handle(self, *args, **options):
        report = build_report(options.get("lang"))
        if options["json"]:
            self.stdout.write(json.dumps(report, ensure_ascii=False, indent=2, default=str))
            return
        self.stdout.write("Sites")
        for site in report["sites"]:
            flag = " [application root]" if site["application_root"] else ""
            self.stdout.write(f"- root #{site['root_id']} {site['root']!r}{flag}: {site['status']}, host={site['canonical_host'] or '-'}, "
                              f"name={site['values']['site_name']!r}, languages={site['values']['languages']}, available={site['values']['site_up']}")
            for problem in site["problems"]:
                self.stdout.write(f"    ! {problem} (fix before the profile can be saved again)")
        self.stdout.write("Pages with legacy SEO/Open Graph values (kept in the database, no longer rendered)")
        if not report["pages_with_legacy_seo"]:
            self.stdout.write("- none")
        for page in report["pages_with_legacy_seo"]:
            self.stdout.write(f"- page #{page['page_id']} {page['title']!r} ({page['lang']}): legacy {', '.join(page['legacy_values'])}")
            for name, change in page["changes"].items():
                self.stdout.write(f"    {name}: {change['before']!r} -> {change['after']!r}")
