# CMS 1.2.0 SOURCE acceptance

Issue: https://github.com/TimurKady/django-stratum-cms/issues/3
Post-review performance/menu changes: [REVIEW.md](REVIEW.md). The full PostgreSQL
result on the frozen final PR SHA is published in the issue after committing;
the table below records the original delivery and its targeted checks.
Base: `5e69d8d5ca4110d8093917c26bb3992f5bde20e0` (1.1.5).
Work branch: `issue-3-multisite`. No main merge, tag, package upload or deployment.
Final commit and artifact SHA256 are recorded in the issue delivery report (not
embedded here, so the package does not contain its own checksum).

## Implementation

P0 inventory and decisions: [ADR](ADR.md), [local call sites](P0-call-sites.txt).
P1: optional SiteProfile, additive 0007 migration, immutable effective context,
root validation, existing-admin Sites forms, inheritance and shared image cleanup.
P2: strict root-PK routing, explicit legacy host, public URL API, HTTP/worker context,
root-scoped menus, public-v3 revision cache; removed global cache clearing/scanning.
P3: domain-specific robots/sitemap/canonical/hreflang, maintenance, page languages,
worker/batch rechecks, preview and media references. Configuration rewarm does not
translate; newly enabled languages use the existing explicit jobs.
P4: permanent domain/ACL/cache regression contracts, docs, local demo, browser and
worker acceptance, upgrade/reverse migration and private wheel installation.

Permanent tests in `tests/test_multisite.py` protect public domain boundaries,
cache identity/concurrent render/rollback, ACL, canonical SEO, maintenance, shared
file ownership and root invariants. These are significant public/regression risks,
not copies of individual implementation methods.

## Verified results

| Check | Result |
| --- | --- |
| Baseline `python runtests.py` (SQLite, legacy) | PASS: 103 passed, 29 editor-only skipped |
| Implemented `python runtests.py` (SQLite, legacy) | PASS: 117 passed, 29 editor-only skipped |
| Editor full suite (SQLite, intermediate implementation) | PASS: 140 passed, before six additional multisite contracts |
| `CMS_TEST_POSTGRES=1 DJANGO_SETTINGS_MODULE=tests.editor_settings python runtests.py` | PASS: 146 passed |
| Final editor focused: multisite, editor security/content, designer | PASS: 76 passed |
| Final PostgreSQL focused: multisite, ACL, maintenance, discovery | PASS: 76 passed |
| Final media ownership hardening: `python runtests.py tests/test_multisite.py` | PASS: 14 passed |
| Final duplicate-root-slug menu boundary + ACL: multisite/page_access | PASS: 59 passed |
| Django check, legacy and editor settings | PASS |
| `python -m django makemigrations --check --dry-run --settings=tests.settings` | PASS: no changes |
| Historical 0006 (1.1.5) → 0007 → 0006 on disposable SQLite | PASS: IDs, parent links, paths, revisions and global metadata preserved; no automatic profiles |
| Fresh SQLite / PostgreSQL migrations | PASS via test DB creation and wheel install |
| Real Chromium two-host UI | PASS: light/dark plus actual toggle, canonical, menus, Sites/profile forms, logo upload, save, editor preview, Block Designer validate/preview |
| Console / network errors in final browser run | PASS: none; see `browser-results.json` |
| Separate Celery solo worker → shared file cache → actual HTTP A/B | PASS: `worker-results.json`; filesystem broker is local test infrastructure only |
| Wheel built from sdist, installed into new isolated venv | PASS: installed package path, version, migrate/check, A/B renders, admin, static/templates/docs/demo included |
| `git diff --check` | PASS |

The focused runs were repeated after the affected fixes; the complete PostgreSQL
run preceded the final UI widget and media path hardening. One existing
CheckConstraint.check deprecation warning remains. No live OpenAI calls were used.
The PostgreSQL run used a dedicated loopback test cluster on port 55439 and a trust
role created solely for these local checks. Existing PostgreSQL/services were not
reconfigured. Local stand/worker/build scripts and raw logs remain under ignored
`.local/`; no credentials are committed.

## Visual evidence

* [A light](a-light.png), [A dark](a-dark.png)
* [B light](b-light.png), [B dark](b-dark.png)
* [Sites](sites.png), [profile](profile.png), [appearance/upload](profile-appearance.png)
* [page preview](preview.png), [designer preview](designer-preview.png)

Hostnames were resolved inside Chromium to loopback. No system hosts/DNS changes.

## Migration, operation and boundaries

See [upgrade and rollback](../UPGRADE.md#upgrading-to-120). Remove bindings before
rolling back code: 1.1.5 cannot enforce multisite routing. Migration reversal drops
profiles only, so back up profile settings before reversing. Media and content
tables are retained. Web and workers should run the same package.

`CMS_LEGACY_HOST` is explicit once bindings exist; omitting it closes unbound public
routes. Configure reserved hosts, ALLOWED_HOSTS and trusted proxy headers in the
host project. Profile save/delete changes the context digest for descendants;
lazy rendering and bounded optional rewarm avoid synchronous mass translation.
Use validated model/admin writes; cross-table root-only checks cannot be expressed
as a portable DB CHECK. SQL/bulk writes must not bypass this model contract.

Shared administration, media, translation provider/dictionary and source language
are intentional. One domain per profile; aliases remain proxy-owned. Root CSS is
explicitly deferred. Same-origin theme preference remains shared. This is not
security tenancy.

Production DNS/TLS/proxy, host integration/deployment, live provider acceptance and
OWNER acceptance: **NOT VERIFIED / awaiting separate GO**. No merge, live config
change, public release or production readiness claim is made by these SOURCE gates.
