# CMS editor guide

The admin home links to Sites, Pages, Blocks, Translations, Menus, Media, Templates, Appearance and Settings. **Sites** configures each public site, **Pages** its structure and content, **Appearance** only this administration interface and **Settings** CMS-wide system settings. Available actions depend on Django permissions. Save a published page or block to apply its changes to the website; there is no draft or approval workflow. Preview shows saved page content. The page editor includes buttons and drag handles to reorder blocks and items.

## Pages, blocks and items

**Pages** shows the page tree on the left (search with *Find page*; the root pages are the
sites). Choose a page to edit it:

* **Content** holds the title, slug, layout (template) and the page's **blocks**. A block is one
  section of the page, drawn by a block template; many templates give a block **items** (cards,
  slides, list entries) that you add with **Add item**. Use **Add block** to pick a template from
  the visual library, **Duplicate block** / **Duplicate item** to copy, and the arrows or drag
  handles to reorder. Clear a block's active checkbox to hide it without deleting it.
* **Access** sets who may see the page (everyone, signed-in users, staff only, or selected groups).
* **Site Profile** (root pages only) links to the site's settings; **Advanced** holds additional settings and
  JSON data (see Advanced JSON below).
* **Published** controls whether the page is public. To move a page, change its parent.

**Publishing.** There is no draft or approval step: saving a published page or block changes the
public site (cached HTML is rebuilt as needed). Unpublish a page to take it offline.

**Preview.** *Preview* in the page editor renders the **saved** page with its site's theme and
languages on the admin origin, without a public domain. Save first, then preview; unsaved edits
are not shown. A template can also be previewed from the library (see Templates).

## Blocks

Above the list, **Site** and **Page** narrow the blocks to one site (its root page and every page below it) and, optionally, to one page; root pages can be chosen as pages. The Page list follows the selected site. The search box updates the list while you type (after a short pause, without pressing Enter): it looks in the block title, subtitle, text and template (its name in Templates, such as *Text with Image*, or its identifier) within the selected site and page. The Template column shows the name from Templates (1.4.1). Filters, search, sorting and pages are applied by the server and work together. Saving or leaving a block returns to the list with the same filters; **Blocks** in the navigation also reopens the last filters. Choose **All sites** to see every block again.

### Block appearance (1.4.1)

**Appearance** in the block form holds two lists of CSS classes (letters, digits and `_ : . / -`, separated by spaces). **Section style** styles the whole section, for example `bg-body-tertiary py-5`; on a Banner it replaces the default dark surface. **Content style** styles the inner container of Text with Image, Tabs and Banner, for example `border rounded-3 p-4`, independently of the section. Leave a field empty to use the template's default.

* **Feature Cards** and **Advantages** show the item image in place of the icon when both are set; an item with neither shows no empty circle.
* **Two Columns** and **Two Columns — Reversed** show an item image after the subtitle: title, subtitle, image, text, links.
* **Text with Image** puts the image and the items side by side (stacked on mobile) only when at least one item has visible content; otherwise the image spans the content width. **Tabs** use the full width for a tab without an image. Images keep their own proportions and are never cropped.
* **Banner** is compact; its colours come from the site theme (for example a theme that sets a dark petrol background, white title and accent subtitle) and text is not forced to upper case.

### Horizontal Card

Choose **Horizontal Card** in the Cards category. It fills the page content container and
uses **Page title**, **Page subtitle** and **Page text** (Markdown or HTML) for its body.
It does not use block items. The image and Bootstrap icon are independent: either, both,
or neither can be displayed. The optional header and footer span the whole card.

Set the following optional keys in **Block Data**:

| Key | Value |
| --- | --- |
| `image` | Media Library storage name or image URL |
| `image_alt_text` | Accessible description of the image (leave empty for decorative images) |
| `image_position` | `left` (default) or `right` on desktop |
| `image_width` | String `25`, `33` (default) or `50`, as a percentage of the card width |
| `icon` | Bootstrap Icons classes, e.g. `bi bi-phone` |
| `card_header_text`, `card_footer_text` | Plain text above or below the body |
| `button1_text`, `button1_link`, `button1_style`, `button1_icon` | First footer action |
| `button2_text`, `button2_link`, `button2_style`, `button2_icon` | Second footer action |

An action needs both its text and its link. By default it looks like a link (`btn-link`);
choose a Bootstrap button class such as `btn-primary` for a filled button. The existing
Section style and Content style fields style the outer section and the card body.
An absent image leaves the entire width for text; below the Bootstrap `md` breakpoint
(768 px) the image appears above the text, regardless of its desktop position.
Header, footer and alternative image text are translatable; layout choices are not.

## Media

Open Media to upload one or several files, including by dropping them onto the upload area. Any number of files can be chosen or dropped at once: the page sends them 20 at a time and then shows how many were uploaded and which files were refused (without JavaScript, choose at most 20 per upload). Search by filename, open a file, copy its URL, and expand its usage list. Images can be chosen from the same library when editing a block.

Blocks store a library image by its storage name (for example `cms/media/<id>/photo.png`), and the public address is built when the page is rendered, so the same block works on every site and after a domain change. A pasted address of this CMS (including `http://localhost:…/media/…` copied through a tunnel, or `/media/…`) is converted to the storage name on save; external, CDN and `data:` addresses are kept as entered. `manage.py cms_normalize_media` reports older blocks that still hold such addresses; `--apply` converts them (1.4.1).

SVG images (1.3.1) are uploaded like JPEG, PNG, GIF, WebP and AVIF, one or several at a time, up to 5 MB each. They stay vector: the file is the thumbnail and can be chosen for blocks and items. On upload the CMS removes everything that can run code or load another resource (scripts, event handler attributes, embedded HTML, links and `url()` references outside the file, CSS `@import`) and reports how many parts it removed; check the image afterwards. Files with a DOCTYPE or entity declarations, or that are not well-formed SVG, are refused. An unused library file can be deleted after confirmation. CMS checks known literal references in its own content and configuration; it cannot discover arbitrary external or dynamically constructed links. Do not delete a file that an external application uses.

## Templates (1.4.0)

**Templates** (formerly Block Designer; old links still work; the editor itself is now the **Template Designer**) is the library of everything a page is built from. Choose by purpose, readable name and appearance rather than by file name.

* **Block templates** — CMS templates, templates of the host project and **Custom** templates made in the Template Designer. **Page layouts** — the frame around the blocks of a page (for example *Public Page*); their code belongs to the CMS or the host project and is read-only.
* Each card shows a preview, the name, category and description, the **source** (CMS, Host project, Custom; *overrides CMS file* when the host project replaces a CMS file of the same path), the **status** (Active, Archived; *Missing* when content still refers to a template that no longer exists) and how many blocks or pages use it. The technical identifier (`hero.html`, `user:<id>`, `public.html`) is shown in small type; it never changes.
* Search finds names, descriptions and identifiers while you type. Filter by category, source, status, or by **site** and **page** to see only the templates used there (the counts then refer to that site or page). Returning from the Designer restores the last filters.
* **Edit details** changes the display name, description, category and the thumbnail (an image from Media, or the automatic preview). It needs `cms.change_templatemeta` and does not allow editing HTML/CSS; renaming changes neither the identifier nor any block, page or the public website. The name of a Custom template is its Designer name.
* **Archive** stops offering a template for new blocks or pages; every page that uses it keeps rendering it, and its editor still shows it as the current template. **Restore** offers it again. CMS and host templates cannot be deleted here; a Custom template can be deleted in the Designer only while no block uses it.
* **Where used** lists the site, page and block (with links) of each use you are allowed to see, and how many are hidden by your permissions.
* **Preview** renders the template with the selected site's base template, theme, logo and assets, in light or dark, in one of the site's languages, at desktop (1280 px) or mobile (390 px) width. It uses the template's sample data, or — read-only and with your permissions — the content of an existing block that uses it. A page layout is previewed around the saved content of a page you choose. Errors are shown as errors. Nothing is saved, translated or published.
* **Categories** (Hero, Content, Layout, Cards, Data, Process, CTA, Forms, Navigation, Custom to start with) can be added, renamed and deleted; the templates of a deleted category move to the category you choose or become *Uncategorized*. Each template has one category.

**Add block** in the page editor opens a visual choice of active templates with search, category filter and preview, for the current page's site and languages. **Change template visually** on a block keeps every content field, item, translation and the block's position. If the new Custom template requires a value that is missing or not allowed, the change is refused with the field named; if the new template does not display some filled fields, they are listed and the change needs your confirmation — their values stay stored and appear again with a template that uses them. Pages choose their layout by name; system layouts such as *Maintenance* are not offered.

### Template Designer

Only explicitly trusted administrators should receive `cms.add/change/delete_blocktemplate`. Built-in definitions are read-only. Create a user definition or clone one, edit the HTML/Django template, CSS, fields and sample JSON, and use Validate and Preview before saving; the preview can use any site and the light or dark theme. The help alongside the editor lists permitted variables, tags, filters and CSS. The user template renderer accepts a restricted Django template profile and plain content values, with isolated CSS. Built-in code may need adaptation when cloned. A definition in use cannot be deleted; a change applies to all its blocks after confirmation. A clone is an independent template with a new identifier; it starts with the description and category of its source.

Definitions and catalogue details live in the database, while media lives in Django storage. Both need persistence across upgrades. An overridden host layout must include the CMS block dispatcher described in [Upgrade](UPGRADE.md). JSON export contains the definition and its sample data only; use synthetic sample data. A template with a description or category is exported as version 2 (with a `metadata` part); without them, as version 1, which CMS 1.1–1.3 can import. Both versions can be imported, as a new template or with **Replace from JSON**: the description and category of a version 2 file are applied in both cases; values the file does not carry (an empty description, an unknown category, a version 1 file) leave the current catalogue details as they are, and the display name, archive state and thumbnail are never changed by an import.

## Translations

Translations lists block and item counts by page and language. **Missing** means no localized row, **unknown** means one exists without a verified source fingerprint, **stale** means its source has changed, and **current** means the stored source fingerprint matches. A completed job alone does not prove freshness. Page titles and menu labels use the shared dictionary separately; page descriptions come from translated block content. Mock mode is labelled as test mode.

The website always follows the saved content, without waiting for a translation. The site's source language shows the saved fields. Another language shows, per field: nothing when the saved field is empty — clearing a field removes it in every language at once; the translated row while it still belongs to the current text; otherwise the dictionary translation of the current text, or the current text itself until its translation arrives. Images, icons, styles, links and other non-text settings always come from the saved block. A translation finished for an older version of the text never replaces newer content. Editing a translated row directly shows the edit at once; it applies until the source text changes.

Queue translation / retry creates a job for a page and language through the existing task dispatcher; an asynchronous worker must be configured and automatic translation enabled. Inspect recorded status in System. A superuser can open Correct a translation, enter the exact source phrase, language and correction, and review its known CMS uses before applying. This changes the dictionary for that phrase across the site. Existing materialized uses are updated; missing rows require a job. CMS advances all its page cache revisions because the same dictionary phrase can appear in shared menus or host templates; it does not clear the host cache. The review expires and must be repeated if source, usage or dictionary changes. Replacing an already approved value requires the explicit checkbox and a new review.

## Advanced JSON

JSON editing uses Ace with JSON highlighting, formatting and syntax feedback, including Site Configuration → Advanced → Additional data. Save still uses Django's server validation. Preserve configuration keys you do not own; Appearance and Settings retain unknown keys when saving their own values. Former public site keys (`branding.public_website`, `seo`, `maintenance_message`) cannot be changed here: configure sites in Sites.
## Sites (1.3)

Open **Sites** and choose **Add site profile**: select a root page without a site, or
enter a title for a new root page; the root and its profile are created together.
Title and brand name start from the site name when left empty and are independent
afterwards. Tabs: **General** (root, site name, canonical host, languages, default
language, availability with confirmation, maintenance message), **Appearance** (site
title, light/dark themes, logo, favicon), **SEO** (brand name, default description, crawling & discovery),
**Open Graph** (image used when pages are shared). Every value belongs to this site.
Both theme selectors offer the same themes: the light theme is what visitors see in light mode,
the dark theme what they see in dark mode, and any theme may be used for either or both.
For the logo, favicon and Open Graph image the editor shows the **current image**
(thumbnail, file name and a link to open it) separately from the **New … image** file
field. Saving without choosing a new file keeps the current image; choosing a file
replaces it (and selects “Uploaded image”); choosing “No logo”, “No icon” or “No image”
removes it. Logo and favicon accept PNG, JPEG, WebP, GIF, ICO or SVG (cleaned as in
Media, kept vector); the Open Graph image must be PNG, JPEG, WebP or GIF because
social networks do not show SVG.
**Crawling & discovery** (SEO tab) controls what search engines and AI agents find on
this site's domain:

* **robots.txt** — rules for crawlers. Leave it empty for the automatic file. Below
  the field, **Effective robots.txt** shows what the domain serves after launch: your
  lines, the lines the CMS adds (required restrictions such as `/admin/`, the Sitemap
  line) and, struck through, an `Allow` the CMS removed because it would reopen a
  required restriction. These cannot be overridden here. robots.txt only asks crawlers
  to stay away; it does not protect pages — use page access for that.
* **llms.txt** — a short Markdown or plain-text description of the site for AI agents
  (what it is, key pages). It is published exactly as written, in one language; empty
  means the domain has no llms.txt.
* **Sitemap** — generated automatically from the public, published pages of this site
  in all its languages; the link opens it and the number shows its URLs. Draft,
  restricted and redirect pages and pages disallowed in robots.txt are left out.
  There is nothing to edit; a newly published page appears on the next request.

The status line says whether the files are served now. Before launch, during
maintenance or without a canonical host, robots.txt blocks all crawlers and llms.txt
and the sitemap are not published; your texts take effect when the site opens.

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
