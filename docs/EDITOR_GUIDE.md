# CMS editor guide

The admin home links to Sites, Pages, Blocks, Translations, Menus, Media, Block Designer, Appearance and Settings. **Sites** configures each public site, **Pages** its structure and content, **Appearance** only this administration interface and **Settings** CMS-wide system settings. Available actions depend on Django permissions. Save a published page or block to apply its changes to the website; there is no draft or approval workflow. Preview shows saved page content. The page editor includes buttons and drag handles to reorder blocks and items.

## Media

## Blocks

Above the list, **Site** and **Page** narrow the blocks to one site (its root page and every page below it) and, optionally, to one page; root pages can be chosen as pages. The Page list follows the selected site. The search box updates the list while you type (after a short pause, without pressing Enter): it looks in the block title, subtitle, text and template (file name or Block Designer name) within the selected site and page. Filters, search, sorting and pages are applied by the server and work together. Saving or leaving a block returns to the list with the same filters; **Blocks** in the navigation also reopens the last filters. Choose **All sites** to see every block again.

## Media

Open Media to upload one or several files, including by dropping them onto the upload area. Search by filename, open a file, copy its URL, and expand its usage list. Images can be chosen from the same library when editing a block.

SVG images (1.3.1) are uploaded like JPEG, PNG, GIF, WebP and AVIF, one or several at a time, up to 5 MB each. They stay vector: the file is the thumbnail and can be chosen for blocks and items. On upload the CMS removes everything that can run code or load another resource (scripts, event handler attributes, embedded HTML, links and `url()` references outside the file, CSS `@import`) and reports how many parts it removed; check the image afterwards. Files with a DOCTYPE or entity declarations, or that are not well-formed SVG, are refused. An unused library file can be deleted after confirmation. CMS checks known literal references in its own content and configuration; it cannot discover arbitrary external or dynamically constructed links. Do not delete a file that an external application uses.

## Block Designer

Only explicitly trusted administrators should receive `cms.add/change/delete_blocktemplate`. Built-in definitions are read-only. Create a user definition or clone one, edit the HTML/Django template, CSS, fields and sample JSON, and use Validate and Preview before saving. The help alongside the editor lists permitted variables, tags, filters and CSS. The user template renderer accepts a restricted Django template profile and plain content values, with isolated CSS. Built-in code may need adaptation when cloned. A definition in use cannot be deleted; a change applies to all its blocks after confirmation.

Definitions live in the database, while media lives in Django storage. Both need persistence across upgrades. An overridden host layout must include the CMS block dispatcher described in [Upgrade](UPGRADE.md). JSON export contains the definition and its sample data only; use synthetic sample data.

## Translations

Translations lists block and item counts by page and language. **Missing** means no localized row, **unknown** means one exists without a verified source fingerprint, **stale** means its source has changed, and **current** means the stored source fingerprint matches. A completed job alone does not prove freshness. Page titles and menu labels use the shared dictionary separately; page descriptions come from translated block content. Mock mode is labelled as test mode.

Queue translation / retry creates a job for a page and language through the existing task dispatcher; an asynchronous worker must be configured and automatic translation enabled. Inspect recorded status in System. A superuser can open Correct a translation, enter the exact source phrase, language and correction, and review its known CMS uses before applying. This changes the dictionary for that phrase across the site. Existing materialized uses are updated; missing rows require a job. CMS advances all its page cache revisions because the same dictionary phrase can appear in shared menus or host templates; it does not clear the host cache. The review expires and must be repeated if source, usage or dictionary changes. Replacing an already approved value requires the explicit checkbox and a new review.

## Advanced JSON

JSON editing uses Ace with JSON highlighting, formatting and syntax feedback, including Site Configuration → Advanced → Additional data. Save still uses Django's server validation. Preserve configuration keys you do not own; Appearance and Settings retain unknown keys when saving their own values. Former public site keys (`branding.public_website`, `seo`, `maintenance_message`) cannot be changed here: configure sites in Sites.
## Sites (1.3)

Open **Sites** and choose **Add site profile**: select a root page without a site, or
enter a title for a new root page; the root and its profile are created together.
Title and brand name start from the site name when left empty and are independent
afterwards. Tabs: **General** (root, site name, canonical host, languages, default
language, availability with confirmation, maintenance message), **Appearance** (site
title, light/dark themes, logo, favicon), **SEO** (brand name, default description),
**Open Graph** (image used when pages are shared). Every value belongs to this site.
For the logo, favicon and Open Graph image the editor shows the **current image**
(thumbnail, file name and a link to open it) separately from the **New … image** file
field. Saving without choosing a new file keeps the current image; choosing a file
replaces it (and selects “Uploaded image”); choosing “No logo”, “No icon” or “No image”
removes it. Logo and favicon accept PNG, JPEG, WebP, GIF, ICO or SVG (cleaned as in
Media, kept vector); the Open Graph image must be PNG, JPEG, WebP or GIF because
social networks do not show SVG.
A profile with incomplete or invalid values (shown by the upgrade report) cannot be
saved until it is corrected. Theme `b` selects Bootstrap.

The page editor shows **Content | Access | Site Profile | Advanced** for a root page
and **Content | Access | Advanced** for other pages. The Site Profile tab shows the
site of that root with a link to edit it, or a link to create it. Page SEO and Open
Graph are generated automatically from the page title, its content, its URL and the
site profile; there are no per-page SEO fields.

Uploads reuse Pillow, storage paths and the 5 MB limit; shared file references
prevent deletion while another profile/global config/content still uses an asset.

Only a superuser may assign/change canonical domains. Configure DNS, TLS and the
host's allowed/reserved hosts first; aliases redirect at the proxy. Profile CRUD
uses normal model permissions in both Unfold and legacy Django admin. Deleting a
root uses the normal admin cascade confirmation and also deletes its profile;
reparenting a profiled root is rejected until the profile is explicitly removed.

Preview stays on the admin origin and uses the selected page's actual root,
including canonical SEO and themes, without public DNS. Preview keeps existing
editor permissions, sandbox and private/no-store responses. Menu root overrides do
not select branding. Administration Appearance and Translator remain global.
Profile language changes preserve translations; use **Translations** to queue newly
enabled target languages. Availability affects this site's public routes only.
