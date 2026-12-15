# Configuration

Use [Fieldnotes](../demo/README.md) for a local first run and the root README for embedding the reusable Django app. Install the `editor` extra and configure `unfold.apps.BasicAppConfig`, `unfold.contrib.import_export` and `cms.editor.apps.CmsAdminConfig` before the CMS applications to use the editor. Do not activate django-admin-interface on the same admin site as Unfold.

Settings → Website controls the site name, languages, availability and SEO defaults. Appearance separates Administration and Public Website branding. Settings → Translator is restricted to a superuser and controls the existing engine and sync/batch mode, automatic translation, model, prompt and provider parameters. API keys are stored encrypted and are not displayed after entry. Server settings remain initial defaults until explicitly overridden. Saving changes takes effect for subsequent operations without restarting.

For asynchronous processing configure the existing Celery broker and workers. Batch mode additionally needs periodic `cms.tasks.poll_waiting_translation_batches`; dictionary cleanup can use `cms.translator.tasks.cleanup_expired_cache`. The demo's eager execution is a local convenience: the translation workspace deliberately requires a background worker to start a job.

Permissions are ordinary Django Groups and Permissions. Grant content, media and template editing only as required. Translation corrections are restricted to a superuser because one dictionary entry can affect every page. Review actual uses before applying a correction.
## Multisite (1.2)

`SiteConfiguration` remains the singleton global defaults. A `SiteProfile` belongs
to one root **PK**, never a slug, and may have no domain. Effective precedence:
host defaults → singleton → root overrides → trusted host rendering overrides.
The latter cannot change the resolver's domain boundary. The effective context is
immutable, request-local and reconstructed from DB ancestry in background jobs.

`canonical_host` is optional, unique, lowercase/IDNA normalized and strips a final
dot. Schemes, ports, paths and wildcards are rejected. One profile has one canonical
host; use proxy redirects for aliases. Domain assignment in the admin requires a
superuser plus model permission. `CMS_RESERVED_HOSTS` must list admin/application
hosts. Private roots (`CMS_PRIVATE_ROOTS`) cannot bind public domains.

Without bindings all existing routes and settings retain legacy behavior. Once any
binding exists, set `CMS_LEGACY_HOST` explicitly to the sole host allowed to serve
unbound roots. Omitting it closes public legacy routes. Bound roots never enter
legacy fallback. Unknown hosts return 404 (or Django's 400 for disallowed Host).

```python
ALLOWED_HOSTS = ["www.example.test", "other.example.test", "admin.example.test"]
CMS_LEGACY_HOST = "www.example.test"  # unbound trees only; cannot itself be bound
CMS_RESERVED_HOSTS = ["admin.example.test"]
# CSRF_TRUSTED_ORIGINS only when cross-origin administration is actually required.
```

Strict URLs are `/<lang>/` and `/<lang>/<child-path>/`; internal root slugs never
appear. `WebPage.get_by_url(..., root_id=...)` has no fallback.
`page.get_public_url(lang, absolute=True)` uses the profile HTTPS origin;
`get_absolute_url()` retains its legacy contract for host consumers. Explicit
external links and authored HTML are preserved. Unsupported profile languages
return 404 in strict mode. Root redirect selects an enabled language. Public menu,
SEO and preview use the same site context. Do not bulk-update profiles or reparent
profiled roots with QuerySet.update: model validation is part of the write contract.

Empty themes/languages inherit; theme `b` explicitly selects Bootstrap default.
Nullable public text/images inherit at NULL and explicitly suppress at empty string.
Admin override checkboxes and inherit/hide/upload modes expose that distinction.
`site_up=None` inherits; True/False override global availability. Thus global
maintenance affects inheriting sites only. Maintenance gates public CMS routes,
returns 503 + Retry-After, and bypasses cached 200. Admin/API/health/static/media and
dedicated host URLconfs keep their existing ownership/security. Install
`SiteMaintenanceMiddleware` as before. Always configure `ALLOWED_HOSTS` and trusted
proxy headers in the host; database bindings never change Django trust settings.

The global `WEBSITE_CRAWL_POLICY=prelaunch` remains a block-all robots gate.
Launch robots and sitemaps advertise only their own canonical HTTPS tree, allowed
languages and published/public/unshadowed routes. No production crawl gate changes
are made by creating profiles.

HTML keys use public-v4 + root + effective configuration digest + menu generation + page revision.
Global fallback changes affect all dependent trees. Profile changes invalidate all
descendants by configuration identity; rollback does not publish cache state.
Keys are captured before render so stale concurrent results cannot enter a newer
configuration namespace. Expired keys age out by TTL; no cache.clear or key scan.
Menus retain root/language/access identity and add the configuration digest.
The existing CMS-wide menu generation also versions embedded menus in page HTML.
A page save/move/delete or access-group change publishes a new generation after
commit; this conservatively invalidates HTML in all CMS trees, including both
source and destination trees on moves. Host-owned cache entries are unaffected.
Generations are unique tokens so eviction cannot resurrect an old generation and
backends without atomic increment cannot lose an invalidation.

HTTP routing, global configuration and effective root context are resolved once
per request and reused by maintenance, PageView and cache policy. Root slug hints
come from the actual site context. Independent worker/preview operations still
read current DB configuration, and no context is shared as mutable process state.
`WEBSITE_REWARM_ON_SITE_CONFIGURATION_SAVE` still defaults to False; when enabled,
bounded public HTML rewarm is queued through Celery without translation. Profile
changes are lazy (first request rebuilds); `cms.tasks.rewarm_public_page` can queue
explicit affected pages. Workers resolve current profile languages before work;
disabled languages and existing translations are preserved, not deleted. Use the
existing translation job UI to materialize newly enabled languages. The source
language, shared dictionary, provider and approved corrections stay host-wide.

User light/dark preference is intentionally shared by trees on one origin and
isolated across origins by localStorage. Arbitrary root CSS is deferred because
there is no separate safe local-asset contract. Media/admin/dictionary/workers are
shared; profiles are not a security tenancy boundary.

Example proxy configuration (adapt offline; provisioning remains host-owned):

```nginx
server {
    listen 443 ssl;
    server_name other.example.test;
    # ssl_certificate / ssl_certificate_key: provision for this canonical domain.
    location / {
        proxy_set_header Host $host;
        proxy_set_header X-Forwarded-Proto https;
        proxy_pass http://127.0.0.1:8000;
    }
}
# Aliases get their own TLS server and return 301 https://other.example.test$request_uri;
```

Point canonical DNS to the owned proxy, provision TLS, explicitly allow the host,
then validate Host forwarding and route ownership before binding it in CMS. No DNS,
certificate, live Nginx or production settings are changed by this package.
