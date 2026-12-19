# Changelog

Released versions, newest first. Dates are the publication dates (UTC) of the GitHub
releases. Versions before 1.2.0 were not tagged or published. Upgrade steps and rollback
for each version are in [docs/UPGRADE.md](docs/UPGRADE.md).

## 1.4.5 — 2026-12-19

* `robots.txt`, `sitemap.xml` and `llms.txt` no longer answer HTTP 500 when `WEBSITE_CRAWL_POLICY` or `WEBSITE_CANONICAL_HOST` is not set: both settings are optional now. Unset policy means `prelaunch` (robots.txt blocks all; sitemap.xml and llms.txt 404); a site opens only with `launch` and a known canonical host. The Site profile admin page reads the policy the same way.
* No migration, no template change.

## 1.4.4 — 2026-12-19

* Also published on PyPI as `django-stratum-cms`.
* Packaging and documentation only; no code, template or migration change besides the neutral footer default (`© Stratum CMS`).
* MIT License; the distribution is renamed from `cms` to `django-stratum-cms` (the `cms` import and Django app label are unchanged); license, classifiers and project URLs in the metadata; `LICENSE` and `docs/INSTALLATION.md` shipped in the wheel and sdist.

## 1.4.3 — 2026-12-18

* Feature Cards and Advantages: image or icon in the same themed circle; Image block geometry made symmetric.
* No migration.

## 1.4.2 — 2026-12-18

* Library images saved without the `cms/media/` prefix are read correctly; an icon class typed into an image field no longer renders as an image.
* No migration.

## 1.4.1 — 2026-12-18

* Public pages follow the saved content at once; the `rebuild_page_i18n` task chain ends.
* Block images are stored by storage name; `manage.py cms_normalize_media` converts older values.
* Card, Two Columns, Banner, Text with Image and Tabs templates reworked; `section_style` and `content_style` on blocks.
* Media upload accepts any number of files, in batches of 20.
* No migration.

## 1.4.0 — 2026-12-18

* Template library (**Templates**): names, categories, descriptions, previews, archive, where-used; visual template picker for new blocks.
* One theme catalogue for light and dark slots; Template Designer.
* Render tasks retry only transient errors. Requires django-fast-treenode ≥ 3.2.12.
* Migration `0012_template_library`.

## 1.3.2 — 2026-12-17

* Host-registered public themes (`CMS_PUBLIC_THEMES`).
* Base font size per site profile.
* Migration `0011_siteprofile_base_font_size`.

## 1.3.1 — 2026-12-17

* Per-site `robots.txt` and `llms.txt` texts, generated and checked `sitemap.xml`.
* SVG images in Media and for logos and favicons, sanitized on upload.
* Site profile images shown separately from the upload field; Blocks list filters and live search.
* Migration `0010_siteprofile_discovery`.

## 1.3.0 — 2026-12-16

* Site profiles own all public site values; Settings keep only CMS-wide configuration and Appearance only the administration interface.
* Automatic page titles, descriptions, canonical and Open Graph tags.
* Migrations `0008` and `0009_materialize_site_profiles`; `manage.py cms_site_profiles_report`.

## 1.2.1 — 2026-12-16

* Request-local menu context (performance). No migration.

## 1.2.0 — 2026-12-15

* Multisite: site profile per root page with its own themes and branding, and optional canonical-domain routing.
* Migration `0007_siteprofile`.
