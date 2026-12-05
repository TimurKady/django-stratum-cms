# Configuration

Use [Fieldnotes](../demo/README.md) for a local first run and the root README for embedding the reusable Django app. Install the `editor` extra and configure `unfold.apps.BasicAppConfig`, `unfold.contrib.import_export` and `cms.editor.apps.CmsAdminConfig` before the CMS applications to use the editor. Do not activate django-admin-interface on the same admin site as Unfold.

Settings → Website controls the site name, languages, availability and SEO defaults. Appearance separates Administration and Public Website branding. Settings → Translator is restricted to a superuser and controls the existing engine and sync/batch mode, automatic translation, model, prompt and provider parameters. API keys are stored encrypted and are not displayed after entry. Server settings remain initial defaults until explicitly overridden. Saving changes takes effect for subsequent operations without restarting.

For asynchronous processing configure the existing Celery broker and workers. Batch mode additionally needs periodic `cms.tasks.poll_waiting_translation_batches`; dictionary cleanup can use `cms.translator.tasks.cleanup_expired_cache`. The demo's eager execution is a local convenience: the translation workspace deliberately requires a background worker to start a job.

Permissions are ordinary Django Groups and Permissions. Grant content, media and template editing only as required. Translation corrections are restricted to a superuser because one dictionary entry can affect every page. Review actual uses before applying a correction.
