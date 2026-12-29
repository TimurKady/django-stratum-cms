# Changelog

Released versions, newest first. Dates are the publication dates (UTC) of the GitHub
releases. Versions before 1.2.0 were not tagged or published. Upgrade steps and rollback
for each version are in [docs/UPGRADE.md](docs/UPGRADE.md).

## 1.5.5 — 2026-12-29

* New built-in block **Horizontal Card** (Cards): the Page title in the header, an image covering the left third (above the text on small screens), an optional icon beside the Page text, the Page subtitle and up to two links in the footer. The icon is Bootstrap Icons classes or inline `<svg>`, cleaned like an uploaded SVG (new `icon_markup` template filter). See the editor guide.
* Template and template filter only; no migration, model or Block Data key change.

## 1.5.4 — 2026-12-21

* **Promo** subtitle uses Bootstrap's adaptive `fs-2` (2rem on desktop, scaling down on small screens) with `lh-sm` instead of `display-6` (2.5rem), so it no longer competes with the title. Template only; no CSS, palette, model or Block Data change.

## 1.5.3 — 2026-12-21

* Completes 1.5.2: a Banner **Content style** surface (for example `bg-primary text-light` on the inner container) now gets readable title, subtitle, text and links like a Section style surface does, whether the section is light or dark; a light Content style inside the default dark Banner surface keeps dark text. Light surfaces (`bg-body*`, `bg-white`) take the page colours back when they sit inside a coloured one.
* CSS and templates only; no migration.

## 1.5.2 — 2026-12-21

* **Text on coloured surfaces.** Hero, Hero — Compact and Banner now follow the surface chosen in *Section style*: on Primary, Dark and the other `text-bg-*` / `bg-*` surfaces the title, subtitle, text, links (underlined), light/outline-light buttons, a solid button of the surface's own colour, and the keyboard focus ring take readable colours automatically; on Soft accent the heading may be themed. Before, Bootstrap's `text-bg-*` set only the section's `color`, so headings kept the theme's dark heading colour (2.9:1 on Primary, 1.2:1 on Dark).
* Theme contract (all optional): `--cms-<primary|secondary|success|info|danger|dark|warning|light>-heading|-subtitle|-text|-link|-focus|-on`, `--cms-soft-heading`, `--cms-banner-link`, `--cms-banner-focus`. Without them the colours derive from the surface (`contrast-color()` where the browser has it, Bootstrap's white/black pair otherwise), so any palette works. Rules have zero specificity: classes in Section style and Content style still win.
* CSS and templates only; no migration, no model, Block Data or content change.

## 1.5.1 — 2026-12-20

* **Text Cards** follows the general content rules of the other templates: the block title and subtitle are centred above the whole composition (no empty containers when missing); *Page text* is Markdown or HTML rendered by the same renderer as item text, with Media Library images resolved (new `page_text` filter in `website_extras`); the item graphic is the icon, else the image, else nothing (no empty circle); the Block Data *image* is the cover background of the left block only (`cover`, `center`, `no-repeat`); without text and background the cards use the full width.
* Page text written before this version as raw HTML with explicit `<br>` keeps its line breaks (a newline next to `<br>` is not doubled).
* No migration, no model or Block Data change.

## 1.5.0 — 2026-12-19

* **Contact form** per site: a Bootstrap modal with the former "Talk to our team" form (name, email, company, role, message), opened by any element with the class `.js-talk-to-team-modal-trigger` and by a link ending in `#contact`. The form is loaded on demand and sent by `fetch`; no separate contact page, no stored messages.
* New **Contact Form** tab in the site profile: enable, recipient email, email subject prefix, privacy notice. Off by default. The recipient stays on the server: it is never put into HTML, JavaScript or the form's JSON.
* Protection: CSRF, honeypot, an atomic `cache.add()` rate limit per site and visitor address (`request.client_ip`), a message length limit, single-line headers, no redirects. No CAPTCHA service. Technical logs carry the site id and an error class, never the message or personal data.
* Delivery is the host project's: `CMS_CONTACT_DELIVERY` names a callable that receives the message (SMTP, Celery and secrets are not part of the CMS). Without it the form is unavailable.
* Migration `0013` adds four columns with database defaults; existing sites are unchanged.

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
