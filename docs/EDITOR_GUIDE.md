# CMS editor guide

The admin home links to Pages, Blocks, Translations, Menus, Media, Block Designer, Appearance and Settings. Available actions depend on Django permissions. Save a published page or block to apply its changes to the website; there is no draft or approval workflow. Preview shows saved page content. The page editor includes buttons and drag handles to reorder blocks and items.

## Media

Open Media to upload one or several files, including by dropping them onto the upload area. Search by filename, open a file, copy its URL, and expand its usage list. Images can be chosen from the same library when editing a block. An unused library file can be deleted after confirmation. CMS checks known literal references in its own content and configuration; it cannot discover arbitrary external or dynamically constructed links. Do not delete a file that an external application uses.

## Block Designer

Only explicitly trusted administrators should receive `cms.add/change/delete_blocktemplate`. Built-in definitions are read-only. Create a user definition or clone one, edit the HTML/Django template, CSS, fields and sample JSON, and use Validate and Preview before saving. The help alongside the editor lists permitted variables, tags, filters and CSS. The user template renderer accepts a restricted Django template profile and plain content values, with isolated CSS. Built-in code may need adaptation when cloned. A definition in use cannot be deleted; a change applies to all its blocks after confirmation.

Definitions live in the database, while media lives in Django storage. Both need persistence across upgrades. An overridden host layout must include the CMS block dispatcher described in [Upgrade](UPGRADE.md). JSON export contains the definition and its sample data only; use synthetic sample data.

## Translations

Translations lists block and item counts by page and language. **Missing** means no localized row, **unknown** means one exists without a verified source fingerprint, **stale** means its source has changed, and **current** means the stored source fingerprint matches. A completed job alone does not prove freshness. Page titles, SEO and menu labels use the shared dictionary separately. Mock mode is labelled as test mode.

Queue translation / retry creates a job for a page and language through the existing task dispatcher; an asynchronous worker must be configured and automatic translation enabled. Inspect recorded status in System. A superuser can open Correct a translation, enter the exact source phrase, language and correction, and review its known CMS uses before applying. This changes the dictionary for that phrase across the site. Existing materialized uses are updated; missing rows require a job. CMS advances all its page cache revisions because the same dictionary phrase can appear in shared menus or host templates; it does not clear the host cache. The review expires and must be repeated if source, usage or dictionary changes. Replacing an already approved value requires the explicit checkbox and a new review.

## Advanced JSON

JSON editing uses Ace with JSON highlighting, formatting and syntax feedback, including Site Configuration → Advanced → Additional data. Save still uses Django's server validation. Preserve configuration keys you do not own; Appearance and Settings retain unknown keys when saving their own values.
## Sites and root appearance (1.2)

Open **Sites**, choose a root page and save an optional profile. The root link opens
the existing page editor. You can set independent light/dark Bootswatch themes
without registering a domain. Empty theme inherits, `b` selects Bootstrap. The form
shows saved effective values. Public text override checkboxes distinguish inherit
from deliberately empty values; logo/favicon modes are inherit, hide or upload.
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
enabled target languages. Availability Unknown inherits, Yes/No override global
maintenance. This affects public routes only.
