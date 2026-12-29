# Upgrade and host integration

## Upgrading to 1.5.5

* Adds the Horizontal Card block template: no `migrate`, no setting. Install and restart; existing pages do not change. The card uses Bootstrap 5.3 utilities (`object-fit-cover`). Rollback: reinstall 1.5.4 (first remove or deactivate Horizontal Card blocks created meanwhile).

## Upgrading to 1.5.4

* Template-only: no `migrate`, no setting. Install, restart, `collectstatic`, `MenuCacheKeyManager.bump_revision()` (cached pages carry the old class). Hosts overriding `website/blocks/promo.html` change the subtitle classes themselves (`display-6` → `fs-2 lh-sm`). Rollback: reinstall 1.5.3.

## Upgrading to 1.5.3

* Same as 1.5.2: no `migrate`, no setting; install, restart, `collectstatic`, `MenuCacheKeyManager.bump_revision()`. Hosts overriding `website/blocks/banner.html` also add the class `cms-surface` to the `cms-banner-content` container. Rollback: reinstall 1.5.2.

## Upgrading to 1.5.2

* Stylesheet and template release: no `migrate`, no setting. Install the wheel, restart, run `collectstatic`, and invalidate cached pages (`MenuCacheKeyManager.bump_revision()`), because the section markup of Hero, Hero — Compact and Banner gains the class `cms-surface`.
* Hosts that override `website/css/theme.css` or `website/blocks/hero.html`, `hero-small.html` or `banner.html` do not receive the fix: copy the "surface contexts" section of the CMS `theme.css` and the `cms-surface` class on the section.
* A theme can set the colours for a surface with `--cms-<surface>-heading|subtitle|text|link|focus` (see CHANGELOG); the Banner keeps `--cms-banner-*`. Rollback: reinstall 1.5.1.

## Upgrading to 1.5.1

* Template-only release: no `migrate`, no setting. Install the wheel, restart, and invalidate cached pages (saving content or `MenuCacheKeyManager.bump_revision()`), because the public HTML of Text Cards blocks changes.
* A host that overrides `website/blocks/text_cards.html` (and its own Page text filter) can drop the override; the CMS template now renders Page text as Markdown/HTML. Rollback: reinstall 1.5.0.

## Upgrading to 1.5.0

* Run `migrate`: `0013` adds four columns to the site profile with database defaults (the contact form is off). A code-only rollback to 1.4.x works with the columns present.
* Nothing changes for a site until its profile enables the contact form. To use it set `CMS_CONTACT_DELIVERY` and see "Contact form" in [CONFIGURATION.md](CONFIGURATION.md).
* A host layout that does not extend `website/base.html` includes `website/includes/contact_modal.html` itself. A host that already handles `.js-talk-to-team-modal-trigger` must remove its handler for sites that enable the form.

## Upgrading to 1.4.4 (distribution renamed)

1.4.4 changes packaging only: the distribution is now **`django-stratum-cms`** (wheel
`django_stratum_cms-1.4.4-py3-none-any.whl`). The Python package `cms`, the Django app labels,
migrations, templates and static paths are unchanged, so no `migrate` is needed and settings keep
working. Both distributions provide the same `cms` package: **uninstall the old one first**,
then install the new one, never both:

```sh
python -m pip uninstall cms
python -m pip install "https://github.com/TimurKady/django-stratum-cms/releases/download/v1.4.4/django_stratum_cms-1.4.4-py3-none-any.whl"
```

Update requirements files, lock files and build scripts that name `cms` or `cms-1.x` wheel files.
The footer block's default text changed from `© Cortex Team, 2026` to `© Stratum CMS`; blocks
with their own title are unaffected. Rollback: reinstall the previous wheel.

## General procedure

1. **Read** the section of each version between yours and the target ([Changelog](../CHANGELOG.md)
   lists them). Upgrade one minor line at a time if you are unsure (1.3 → 1.4), applying every
   section in between.
2. **Back up** the database and the media storage together, and keep `SECRET_KEY` (or
   `CMS_TRANSLATOR_ENCRYPTION_KEY`) unchanged.
3. **Install** the new release in the same way as the old one ([Installation](INSTALLATION.md)),
   including your extras. Dependencies are re-resolved; django-fast-treenode must be ≥ 3.2.12 since 1.4.0.
4. `python manage.py migrate`, then `python manage.py collectstatic`.
5. **Restart web processes and Celery workers together.** Do not flush the cache or the broker.
6. `python manage.py check`, open the public site and the editor; run the commands the version's
   section mentions (for example `cms_normalize_media`, `cms_site_profiles_report`).

**Migrations** add tables and columns. Reversing one drops only what it added (profile
settings columns, the template catalogue), never pages, blocks, translations or media; each
version's section says what is lost and how to roll back. The safest complete rollback is always
the pre-upgrade backup.

| Version | Last migration | Rollback (details in the version's section) |
|---|---|---|
| 1.4.1 – 1.4.3 | `0012_template_library` (no new migration) | code-only to the previous 1.4.x |
| 1.4.0 | `0012_template_library` | code-only to 1.3.x leaves the two new tables unused and intact |
| 1.3.2 | `0011_siteprofile_base_font_size` | not qualified separately; restore the pre-upgrade backup |
| 1.3.1 | `0010_siteprofile_discovery` | `migrate cms 0009_materialize_site_profiles`, then reinstall 1.3.0 (drops robots.txt/llms.txt texts) |
| 1.3.0 | `0009_materialize_site_profiles` | reinstall 1.2.1 without reversing migrations, or restore the backup |
| 1.2.x | `0007_siteprofile` | see "Upgrading to 1.2.0" |

**Media compatibility (1.4.1, 1.4.2).** Blocks store library images by storage name
(`cms/media/<id>/photo.png`); the public address is built at render time with the `media_url`
filter. Templates you override should use `{{ value|media_url }}` instead of
`{{ MEDIA_URL }}{{ value }}`. Older values keep rendering; `manage.py cms_normalize_media`
(dry run) lists them and `--apply` converts them. Rolling back to 1.4.0 keeps converted values valid.

**Page tree compatibility (1.4.0).** The page tree uses django-fast-treenode ≥ 3.2.12, which
keeps its tree cache in `CACHES["default"]` (`TREENODE_SHARED_CACHE`). With several processes that
cache must be shared; a per-process local-memory cache can show different trees to different workers.

## Upgrading to 1.4.3

No migration; run `collectstatic`. Feature Cards and Advantages put an image or an icon in the same
44 px circle on the theme's `bg-body-secondary` surface. Text with Image: a rounded (`rounded-2`)
wrapper that carries `content_style` (default `bg-body`), a gutterless row and symmetric `p-3`
columns; the top margin appears only after an intro. `theme.css` maps the non-Bootstrap class
`bg-tertiary` to the theme's tertiary surface. Hosts overriding `cards.html`, `why.html` or
`image.html` should compare.

## Upgrading to 1.4.2

No migration. Image references saved as `<id>/name` (without `cms/media/`) are read as the library
file `cms/media/<id>/name` and normalized on save; a value with white space that names no stored file
(an icon class typed into an image field) renders no image, so the icon is shown. Content is unchanged.

## Upgrading to 1.4.1

CMS 1.4.1 has no migration and no new setting. Install the package, run `collectstatic`, restart
web and workers.

* **Current content:** public pages follow the saved block at once. An emptied field disappears in
  every language; a translation made for older text is no longer shown, and the current text (or
  its dictionary translation) is shown until a new translation arrives. Images, icons, styles and
  links always come from the saved block. Late translation tasks cannot restore older content.
* **Render tasks:** writes of translation rows no longer start new rebuilds; a finished rebuild
  leaves a small marker per page and language set (`rebuild-done:*`, no expiry, so that it survives
  `volatile-*` eviction) and repeats of the same task return at once. A backlog of identical
  `rebuild_page_i18n` tasks queued by 1.4.0 therefore drains without rendering again. Do not flush
  the cache or the broker for the upgrade.
* **Media references:** blocks store library images by storage name and templates build the
  address with the `media_url` filter of `website_extras` (in place of `{{ MEDIA_URL }}{{ … }}`).
  Absolute addresses of the CMS itself are converted on save. `manage.py cms_normalize_media`
  lists older values (dry run); `--apply` converts them and refreshes the affected pages.
  External, CDN and `data:` addresses are never changed.
* **Templates:** `cards.html`, `why.html`, `two_cols.html`, `two_cols_inverce.html`, `banner.html`,
  `image.html` and `tabs.html` changed (see the editor guide, Block appearance). Hosts overriding
  them should compare. Blocks may carry `data.content_style` for the inner container. The Banner
  surface reads `--cms-banner-bg`, `--cms-banner-title`, `--cms-banner-subtitle` and
  `--cms-banner-text`; a host theme sets them, otherwise Bootstrap colours are used.
* **Rollback:** code-only to 1.4.0. Normalized media values stay valid there; `content_style`
  is kept in the data and ignored.

## Upgrading to 1.4.0

CMS 1.4.0 adds the template library (**Templates**, replacing the Block Designer menu entry; the
editor of Custom templates is now titled **Template Designer**). It
also requires django-fast-treenode ≥ 3.2.12 and retries render tasks only on transient errors
(see Configuration). Coming from 1.3.1, apply the 1.3.2 notes below too. One additive migration,
`0012_template_library`: two new tables
(`TemplateCategory`, `TemplateMeta`) and the ten initial categories. No existing column or row
changes: `PageBlock.template`, `WebPage.template`, Custom template identifiers, HTML/CSS, block
content, translations, access rules and published pages stay exactly as they are; the page
content in the rendered HTML is unchanged (only the theme script in `website/base.html` changes, see
Themes). Install the package, run `migrate`, restart web and workers.

* **URLs:** the library is at `templates/` of the CMS admin. `block-designer/` redirects there
  (its import form still works); `block-designer/new/` and `block-designer/<id>/` are unchanged.
* **Permissions:** grant `cms.view/change_templatemeta` (catalogue details, archive) and
  `cms.view/add/change/delete_templatecategory` to the groups that maintain the catalogue. Users
  with Block Designer rights can open Templates as before. Block editors can use the visual
  picker without catalogue rights.
* **Forms:** a block's template and a page's layout are now chosen from named, grouped lists of
  active templates. A value that is archived, a system layout or missing stays assigned and is shown
  as the current template, but cannot be chosen anew. Hosts that set `WebPage.template` to a value
  outside `website/pages/` keep it; it appears in Templates → Page layouts.
* **Themes:** one catalogue for both Appearance selectors (see Configuration → Host-provided
  public themes). Any theme can be used for light, dark or both; `"mode"` is no longer part of
  `CMS_PUBLIC_THEMES` and is ignored where it is still present (remove it at your convenience). No
  migration; saved site choices are kept. The public theme script now keeps the visitor's choice in
  `data-public-theme` and, when both slots use the same stylesheet, sets `data-bs-theme="light"` in
  dark mode so the theme's own palette is used. Hosts overriding `website/base.html` should copy
  the new script; host CSS or scripts that read the light/dark choice should use
  `data-public-theme`.
* **Host metadata:** optional `CMS_TEMPLATE_METADATA` (see [Configuration](CONFIGURATION.md)).
* **JSON:** exports with catalogue details use `format_version` 2; definitions without details are
  still exported as version 1. Version 1 files import unchanged.
* **Rollback:** a code-only rollback to 1.3.x leaves the two tables unused and intact (names,
  categories and archive flags are kept for a later upgrade). Do not migrate back to `0011`
  unless you want to drop them: that deletes the catalogue details. Version 2 JSON files cannot
  be imported by 1.3.x; export without details or remove the `metadata` part.

## Upgrading to 1.3.2

CMS 1.3.2 adds host-registered public themes and migration `0011_siteprofile_base_font_size`.
Apply migrations before starting this version. Existing site profiles receive a 16 px base font
size; the value can be changed in Sites → Appearance. Hosts overriding `website/base.html` must
render `site_config.base_font_size` on the HTML root. See [CONFIGURATION.md](CONFIGURATION.md)
for the `CMS_PUBLIC_THEMES` contract. Deliver a qualified 1.3.2 supplier before a Website release
that uses it; do not replace the published 1.3.1 artifacts.

## Upgrading to 1.3.1

Editor, Media and site discovery changes. One additive migration,
`cms.0010_siteprofile_discovery`: two empty text fields on site profiles (`robots_txt`,
`llms_txt`); existing sites keep the automatic robots.txt and have no llms.txt. No
settings change; public pages change only by the `type="image/svg+xml"` attribute on
an SVG favicon link. Install the package, run `migrate`, restart web and workers.

* **Sites:** the logo, favicon and Open Graph image show the current image (thumbnail,
  file name, open link) apart from the new-file field; saving without a new file keeps
  it. New uploads are stored as `cms/branding/<id>/<original name>`; existing paths
  are unchanged.
* **Blocks:** Site and Page filters above the list, search as you type (title,
  subtitle, text, template), the last filters restored when returning to Blocks; the
  title column is named “Block title”. Host projects that override
  `admin/change_list.html` keep working; the Blocks list uses
  `admin/cms/editor/block_change_list.html` (editor only).
* **SVG:** accepted in Media and for logos/favicons after cleaning (see Configuration →
  SVG images). Check that the media server sends `image/svg+xml` for `.svg`.
* **Crawling & discovery** (Sites → SEO; see Configuration → Crawling & discovery):
  per-site robots.txt and llms.txt texts, the effective robots.txt and the sitemap.
  Register `path("llms.txt", LlmsView.as_view(), name="llms_txt")` next to robots.txt
  and sitemap.xml, before the CMS catch-all; a host with its own llms.txt route removes
  it and enters that text in the site profile.
* **Closed sites** (prelaunch, maintenance, another host): robots.txt answers 200
  block-all also during maintenance (it is no longer in the default
  `CMS_MAINTENANCE_VIEW_NAMES`); sitemap.xml answers 404 in prelaunch and on
  non-canonical hosts (it used to list pages) and 503 + Retry-After in maintenance, like
  llms.txt. A host that overrides `CMS_MAINTENANCE_VIEW_NAMES` should replace
  `robots_txt` by `llms_txt`; robots.txt is never gated. `WEBSITE_CRAWL_POLICY`, DNS,
  TLS and the proxy are unchanged; nothing opens indexing.

Rollback: `migrate cms 0009_materialize_site_profiles` (drops the robots.txt and
llms.txt texts; copy them first if needed), then reinstall 1.3.0. SVG files uploaded
with 1.3.1 stay in storage and keep rendering where they are referenced, but 1.3.0
cannot upload new ones.

## Upgrading to 1.3.0

1.3.0 separates the CMS-wide configuration from each site's own profile
(issue #5). Back up the database and media, install the package, run
`manage.py migrate`, restart web and workers together. Run
`manage.py cms_site_profiles_report` before and after (`--json` for comparison).

* `0008_siteprofile_own_values` adds `maintenance_message` and `og_image` to
  `SiteProfile` (with database defaults).
* `0009_materialize_site_profiles` writes into every existing profile the values
  1.2.1 actually rendered for it (formerly inherited values become its own). A
  legacy installation without profiles gets a profile (no domain) only when there is
  exactly one root outside `CMS_PRIVATE_ROOTS`; a root's legacy meta description
  becomes the site default description if the site had none. Domains are never
  assigned and availability is copied, never opened.
* Other roots without a profile (several public roots, application roots) keep
  rendering with the 1.2 values until an administrator creates their profiles in
  Sites; Sites and Overview list them.
* Nothing is deleted: singleton fields and metadata, page SEO/OG columns, files and
  media references remain. Page IDs, tree, blocks, translations, menus, ACL and URLs
  are unchanged.

Behavior changes: Settings and Appearance no longer edit public site values;
Advanced JSON refuses changes to `branding.public_website`, `seo` and
`maintenance_message`; the page editor has no SEO/Open Graph fields and page
metadata is generated (see Configuration → Sites). The report lists every page whose
title or description changes. Hosts that override `website/base.html` keep working:
`page.seo_title` and similar now carry the generated values; prefer `page_meta`.

### Rollback

Preferred: reinstall 1.2.1 **without** reversing migrations. Verified on SQLite
copies (single legacy root adopted; two roots with one domain profile): 1.2.1 renders
byte-identical HTML after the 1.3.0 migration. Values changed in 1.3.0 in columns
1.2.1 knows (names, title, themes, languages, availability, logo, favicon, SEO texts)
remain in effect under 1.2.1. Not used by 1.2.1: `maintenance_message` edited in 1.3.0
(1.2.1 shows the singleton message), the profile Open Graph image, generated page
metadata (1.2.1 renders the stored page SEO columns again) and the favicon choice
"built-in icon", which 1.2.1 resolves through the frozen singleton. Profiles created
in 1.3.0 keep working in 1.2.1.

`migrate cms 0007` is only needed to remove the 1.3.0 schema. It drops
`maintenance_message` and `og_image` values (export them first); all other profile
values stay. Restoring the pre-upgrade backup is the complete rollback.

CMS 1.2.1 is a request-local menu context performance correction over 1.2.0.
It adds no migration, setting or routing change. Upgrade web and workers together
using the usual host package procedure; cookie-bearing requests continue to
bypass shared HTML caching.

CMS 1.1.1 corrects the WebPage path index state: migration 0006 replaces the
plain B-tree with PostgreSQL's `text_pattern_ops` prefix-search index. The
model now declares the same index on every backend; SQLite ignores the
PostgreSQL operator class. No content or translations are changed.

An importer replacing django-admin-interface can preserve the former public
title in `metadata.branding.public_website.title`; saving the Public Website
name through Appearance selects `site_name` as usual. Administrative title,
logo and favicon use `metadata.branding.administration`. Legacy admin CSS is
not applied to Unfold.

Install the intended CMS version and its configured extras, run `python manage.py migrate`, collect static files as usual, then restart the host services. Keep the database, Django media storage and encryption keys persistent. CMS 1.1 migrations 0003/0004 add library and user block template records; 0005 adds nullable translation source fingerprints. Existing translations start as unknown and are not rewritten or sent to a provider by migration.

The standard CMS layout invokes `{% load block_render %}` and `{% cms_render_block block page lang %}`. Host projects that override the layout and want user-defined block templates must include that dispatcher at the existing block-rendering point. Built-in filesystem blocks continue using the established renderer. Do not install a global database template loader: the restricted renderer must receive only the projected content context.

Media uses Django `default_storage`; check that the selected storage, serving and permissions suit the host deployment. The library detects known literal CMS references, not arbitrary external consumers. Translator configuration uses the existing host settings as initial defaults; live administrator overrides and its encrypted key remain in SiteConfiguration. Preserve `SECRET_KEY` or the configured `CMS_TRANSLATOR_ENCRYPTION_KEY` when moving the database.

Run Django checks and the host's own compatibility tests before deployment, including overridden templates, URL resolution, access rules, cache namespace, static assets, worker/broker, and real provider access if used. A local demo does not qualify a production host.
## Upgrading to 1.2.0

Back up the database and media, install the wheel and run `manage.py migrate`.
Migration `0007_siteprofile` adds one table/constraints and creates no profiles or
content. Existing page IDs, hierarchy and translations are unchanged. A fresh
installation runs the same migrations. No host-repository or live configuration
updates are performed by this release.

Before the first domain binding, explicitly configure `CMS_LEGACY_HOST` and
`CMS_RESERVED_HOSTS`, canonical DNS/TLS and `ALLOWED_HOSTS`. Review dedicated routes
and `CMS_PRIVATE_ROOTS`; one canonical domain belongs to one root. Test both host
names with cold/hot cache, preview, maintenance and the host's own application ACL.
Without bindings, profiles can change appearance independently under legacy URLs.

Restart web and workers together for the new site context and public-v4 cache
namespace. Old HTML entries expire naturally; no host cache flush is needed.
Before rolling code back to 1.1.5, remove domain bindings and restore previous
host routing deliberately: legacy code cannot enforce multisite boundaries. Keep a
DB/media backup. After removing profiles, migration can be reversed to `0006`;
this drops profile settings, never page/content/translation rows. Restore the
backup to recover those settings. Do not run old workers alongside bound sites.
No PyPI upload, release tag or deployment is included in this change.

## Adopting tables of a former `website` app

An earlier, project-internal version of this CMS used the app label `website` and `website_*`
tables; the tables here are `cms_*`. Data moves with Django serialization: dump the source
models, rewrite the model labels `website.*` → `cms.*`, `loaddata` into a database migrated with
`cms.0001`, then `sqlsequencereset cms translator`. A project that keeps its existing tables renames
them `website_*` → `cms_*` and records `cms.0001` with `migrate cms 0001 --fake`. Templates keep the
`website/` namespace (`website/base.html`, `website/blocks/*.html`), so stored `PageBlock.template`
values resolve unchanged.
