# CMS 1.3.1 — editor, Media and site discovery: acceptance

Baseline: `v1.3.0` (merge commit 1747038). Scope: five remarks of the CMS 1.3.1 task and
the OWNER addendum to issue #8 (Crawling & discovery). One additive migration (`0010`), no
settings change. Website and Profpark are not touched.

## Implemented

| Remark | Change | Where |
|---|---|---|
| 1. Site Profile images | One component shows the current logo, favicon and Open Graph image (thumbnail, file name, “Open image”, how to replace or remove), separate from the **New … image** file field. Saving without a new file keeps the stored image; choosing a file selects “Uploaded image”. New uploads keep their original file name (`cms/branding/<id>/<name>`). | `cms/admin/siteprofile.py` (`current_image`), `cms/templates/admin/cms/current_image.html`, `cms/siteprofile_form.py` |
| 2. Blocks filters | **Site** and **Page** above the list (server-side list filters shown in Unfold's horizontal filter row). A site is its root and every page below it, built from `parent_id`. Root pages can be chosen. A page from another site is ignored. Filters, search, sorting and pagination combine. The last filters are kept in the session and restored by a bare Blocks URL; Django's preserved filters bring Save back to the same list. Columns are **Block title** and **Template**. | `cms/admin/pageblock.py`, `cms/templates/admin/cms/editor/block_change_list.html`, `block_filter.html` |
| 3. Live search | Typing (300 ms after the last key) or a site/page change fetches the same changelist URL and swaps the list, pagination, header counter and filters in place (no full reload, `history.replaceState`). Search covers title, subtitle, text, template file name and Block Designer template name. | `cms/static/cms/editor/blocks.js`, `PageBlockAdmin.get_search_results` |
| 4. SVG | `cms/services/svg.py` parses and re-serializes the SVG: element allowlist; removes scripts, foreign content, `on*` handlers, references outside the file (`href`, `xlink:href`, `url()` in attributes and CSS, `@import`) and animations of `href`, `style` or handlers. It refuses a DOCTYPE or entity declaration, broken XML, a root other than `<svg>` and files that are too complex. The file stays vector, and its size comes from `width`/`height`/`viewBox`. Media accepts SVG in single and multiple uploads (the file is its own thumbnail and appears in the block/item pickers). Logo and favicon accept SVG, both in Sites and in administration Appearance. Open Graph stays raster. `image/svg+xml` is registered with `mimetypes`, and an SVG favicon link carries `type`. The UI hints are updated. | `cms/services/svg.py`, `media_library.py`, `branding.py`, `cms/apps.py`, `media.html`, `base.html` |
| 5. Crawling & discovery (#8) | Sites → SEO: robots.txt and llms.txt texts, the effective robots.txt (lines added or removed by the CMS marked), the sitemap link with its URL count. robots.txt = profile text or the automatic file; required restrictions open every `User-agent` group and an `Allow` that could reopen them is removed; `User-agent: *` and the Sitemap line added once; validated on save. llms.txt = the text as written, empty = 404. The existing sitemap generator is kept and also drops paths the effective robots.txt disallows. Gate: launch policy, site available, canonical host; otherwise robots.txt 200 block-all, sitemap.xml/llms.txt 404 (503 + Retry-After in maintenance). | `cms/services/robots.py`, `cms/views/seo.py`, `cms/middleware.py`, `cms/admin/siteprofile.py`, `discovery.html`, migration `0010` |

## Results

| Check | Result |
|---|---|
| `runtests.py`, SQLite, plain admin | PASS: 156 passed, 35 skipped (editor-only) |
| `runtests.py`, SQLite, `tests.editor_settings` | PASS: 191 passed |
| Same two runs, PostgreSQL 17.12 | PASS: 156 + 35 skipped; 191 passed |
| `django check`, `makemigrations --check` | PASS (no changes) |
| Browser, real Chromium (Playwright 1.57), two sites | PASS: 50/50 checks, no page errors: [results.json](results.json), script [browser_acceptance.py](browser_acceptance.py) |
| Discovery: browser form + HTTP smoke, sites **Cortex Suite** and **Operanda** | PASS: 26/26 browser (save, invalid text refused, reopen, effective robots = served file, own llms.txt and sitemap per domain) and 19/19 HTTP (publish/unpublish in the sitemap, other host, maintenance, prelaunch): [discovery_results.txt](discovery_results.txt), script [discovery_check.py](discovery_check.py) |

Tests and the browser stand ran on vps-2 in disposable containers (`python:3.12.12-slim`,
`postgres:17.12`, `mcr.microsoft.com/playwright/python:v1.57.0-noble`). The stand ran the Fieldnotes demo with
`seed_multisite` (sites **Fieldnotes A** `a.cms.test` and **Fieldnotes B** `b.cms.test`),
extra pages and 130 extra blocks on site B for pagination. Like the Website host, the stand also had
`django.template.context_processors.media`.

New permanent contracts, `tests/test_cms_131.py`:
* SVG cleaning, a security boundary: hostile markup is cleaned while shapes and internal references are kept; declarations, broken XML and non-SVG documents are refused; size and namespace handling are covered.
* Media: SVG upload, its dimensions and the picker.
* Profile: SVG logo/favicon accepted, Open Graph raster only, images kept without a new upload, the current image shown after reopening.
* Blocks: server-side site and page scope, search fields, sorting and pagination with filters, remembered filters.

New permanent contracts, `tests/test_site_discovery.py` (public crawler policy of every
domain): robots priority for first- and longest-match crawlers, validation, per-domain
texts, sitemap isolation and publishing, closed sites, the editor form. Updated:
`test_discovery.py` and `test_maintenance_scope.py` (sitemap/llms gate, robots in
maintenance); `test_site_profiles.py` migration tests restore the latest migration.

`test_designer_contracts.py`: the former “SVG is refused” assertion now checks that the SVG is cleaned.

Screenshots: [profile A](profile-a-appearance.png), [profile A Open Graph](profile-a-open-graph.png),
[profile B](profile-b-appearance.png), [profile B Open Graph](profile-b-open-graph.png),
[Blocks site A](blocks-site-a.png), [Blocks site B](blocks-site-b.png),
[live search](blocks-live-search.png), [Media SVG](media-svg.png),
[public A](public-a.png), [public B](public-b.png), [SVG in a block](public-a-block-svg.png).

## Notes

* Pre-existing, not changed: the Fieldnotes demo settings lack `django.template.context_processors.media`, so block images (any format) render with a relative URL in the demo. The Website host has it.
* Pre-existing, not changed: the block edit form still labels the block fields “Page title/subtitle/text” (model verbose names; a rename would need a migration).
* The SVG MIME type at the media server and the optional CSP header for the media location are host settings: see Configuration → SVG images.
