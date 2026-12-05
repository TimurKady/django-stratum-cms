# Upgrade and host integration

Install the intended CMS version and its configured extras, run `python manage.py migrate`, collect static files as usual, then restart the host services. Keep the database, Django media storage and encryption keys persistent. CMS 1.1 migrations 0003/0004 add library and user block template records; 0005 adds nullable translation source fingerprints. Existing translations start as unknown and are not rewritten or sent to a provider by migration.

The standard CMS layout invokes `{% load block_render %}` and `{% cms_render_block block page lang %}`. Host projects that override the layout and want user-defined block templates must include that dispatcher at the existing block-rendering point. Built-in filesystem blocks continue using the established renderer. Do not install a global database template loader: the restricted renderer must receive only the projected content context.

Media uses Django `default_storage`; check that the selected storage, serving and permissions suit the host deployment. The library detects known literal CMS references, not arbitrary external consumers. Translator configuration uses the existing host settings as initial defaults; live administrator overrides and its encrypted key remain in SiteConfiguration. Preserve `SECRET_KEY` or the configured `CMS_TRANSLATOR_ENCRYPTION_KEY` when moving the database.

Run Django checks and the host's own compatibility tests before deployment, including overridden templates, URL resolution, access rules, cache namespace, static assets, worker/broker, and real provider access if used. A local demo does not qualify a production host.
