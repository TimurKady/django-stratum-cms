# CMS editor guide

The admin home links to Pages, Blocks, Translations, Menus, Media, Block Designer, Appearance and Settings. Available actions depend on Django permissions. Save a published page or block to apply its changes to the website; there is no draft or approval workflow. Preview shows saved page content. The page editor includes buttons and drag handles to reorder blocks and items.

## Media

Open Media to upload one or several files, including by dropping them onto the upload area. Search by filename, open a file, copy its URL, and expand its usage list. Images can be chosen from the same library when editing a block. An unused library file can be deleted after confirmation. CMS checks known literal references in its own content and configuration; it cannot discover arbitrary external or dynamically constructed links. Do not delete a file that an external application uses.

## Block Designer

Only explicitly trusted administrators should receive `cms.add/change/delete_blocktemplate`. Built-in definitions are read-only. Create a user definition or clone one, edit the HTML/Django template, CSS, fields and sample JSON, and use Validate and Preview before saving. The help alongside the editor lists permitted variables, tags, filters and CSS. The user template renderer accepts a restricted Django template profile and plain content values, with isolated CSS. Cloning a built-in converts it automatically (inline `<style>` moves to the CSS tab, `block.items.all` becomes `block.items`, `{% load %}` is dropped) and fills the test data with formatted text and four Markdown cards. `|safe` renders formatted HTML after sanitizing it; CSS supports Grid/Flexbox, `repeat()`, `minmax()`, `fr`, `calc()`/`min()`/`max()`/`clamp()`, `@media` and safe pseudo-classes, always scoped to the block. Built-ins that read host data (site menu, request) cannot be cloned unchanged. Validate, Preview and public pages use the same renderer and the same data contract. A definition in use cannot be deleted; a change applies to all its blocks after confirmation.

Definitions live in the database, while media lives in Django storage. Both need persistence across upgrades. An overridden host layout must include the CMS block dispatcher described in [Upgrade](UPGRADE.md). JSON export contains the definition and its sample data only; use synthetic sample data.

## Translations

Translations lists block and item counts by page and language. **Missing** means no localized row, **unknown** means one exists without a verified source fingerprint, **stale** means its source has changed, and **current** means the stored source fingerprint matches. A completed job alone does not prove freshness. Page titles, SEO and menu labels use the shared dictionary separately. Mock mode is labelled as test mode.

Queue translation / retry creates a job for a page and language through the existing task dispatcher; an asynchronous worker must be configured and automatic translation enabled. Inspect recorded status in System. A superuser can open Correct a translation, enter the exact source phrase, language and correction, and review its known CMS uses before applying. This changes the dictionary for that phrase across the site. Existing materialized uses are updated; missing rows require a job. CMS advances all its page cache revisions because the same dictionary phrase can appear in shared menus or host templates; it does not clear the host cache. The review expires and must be repeated if source, usage or dictionary changes. Replacing an already approved value requires the explicit checkbox and a new review.

## Advanced JSON

JSON editing uses Ace with JSON highlighting, formatting and syntax feedback, including Site Configuration → Advanced → Additional data. Save still uses Django's server validation. Preserve configuration keys you do not own; Appearance and Settings retain unknown keys when saving their own values.
