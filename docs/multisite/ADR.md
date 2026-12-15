# CMS 1.2 multisite decisions (P0)

Base: `5e69d8d5ca4110d8093917c26bb3992f5bde20e0` (1.1.5), clean checkout.
Baseline SQLite legacy: 103 passed, 29 skipped. `P0-call-sites.txt` records local
rg results, including worker, preview, editor and public API consumers.

* SiteConfiguration remains the singleton. SiteProfile is optional, one per root
  PK, with at most one normalized canonical hostname. No aliases or tenant RBAC.
* Without domain bindings, legacy routing is unchanged. Once any binding exists,
  only the explicit `CMS_LEGACY_HOST` may serve unbound trees. It is never inferred
  from ALLOWED_HOSTS. Bound trees are excluded from legacy fallback. Unknown hosts
  fail closed on public CMS routes. Host-owned routes retain their own security.
* `CMS_RESERVED_HOSTS` prevents binding application/admin hosts; host URLconfs still
  own admin, health, API, static/media and dedicated application paths. A binding
  must not use a private/application root. Deployment owners must configure these
  settings and trusted proxy/ALLOWED_HOSTS; DB entries do not change Django settings.
* Strict resolver accepts root PK and never consumes the internal root slug.
  get_absolute_url stays legacy; get_public_url is the explicit site-aware API.
* Frozen effective context uses DB ancestry (not mutable TreeNode caches), global
  defaults then root overrides; trusted render overrides run last but cannot change
  the selected tree. Preview resolves context from its authorized page, without DNS.
* HTML keys include root identity, effective configuration digest and page revision.
  Render captures the key BEFORE rendering, so concurrent configuration changes
  cannot label stale HTML with a new revision. Global config is read from DB for
  effective context, avoiding cache writes from rolled-back transactions.
* Profile site_up=None inherits global; True/False explicitly override it. Global
  maintenance therefore affects inheriting profiles only. Crawl prelaunch remains
  a host-wide owner gate, regardless of profile overrides.
* Empty themes/languages inherit; theme b explicitly selects Bootstrap. Nullable
  public strings/images inherit; empty strings explicitly suppress a value. Root
  CSS is deferred: current assets permit authored executable content and do not
  provide a separate safe local stylesheet contract.
* User light/dark preference remains shared across trees on the same origin.
  Dictionary, source language, administration appearance and provider stay global.
* Migration is additive. Root deletion uses normal admin cascade confirmation;
  profiled roots cannot be reparented until their profile is explicitly removed.
  Rollback must remove bindings before downgrading code; no content is copied.

No production, DNS, host repository edits, package publication or main merge.
