# Upgrade and host integration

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

Back up the database and media, install the private wheel and run `manage.py migrate`.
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
