# Website upgrade to CMS 1.2.0

Superseded for CMS 1.3.0 by [cms-1.3/WEBSITE_UPGRADE_PLAN.md](cms-1.3/WEBSITE_UPGRADE_PLAN.md).

Status: plan only, 2026-12-16. Production, DNS, proxy configuration and the
Website checkout have not been changed. Deployment requires a separate OWNER GO.

## Verified source baseline

CMS release tag `v1.2.0` targets merge commit
`fa9854b3ddb843cb0e7ed64993e6b8e022d6ab56`. Its entire Git tree equals
`daaa4ad46f6cd9839a5e364b85d4a2de17673717`, qualified with 147 PostgreSQL tests
(zero skips, one existing deprecation warning). Release assets carry SHA256SUMS.

Website source inspected at vps-1 commit
`b499115c8c37524702877733039576bdb35c91a2`:

- `deployment/nodes/website/node.json` pins CMS 1.1.5, source `5e69d8d`,
  installed as a pure supplier wheel alongside the Website wheel.
- `source/website/pyproject.toml` still declares `cms==1.1.1`; reconcile this
  stale dependency with the supplier pin when implementing the upgrade.
- `source/website/website/site_config/settings.py` enables the CMS editor,
  preserves Website-specific maintenance scope (including its wizard), and uses
  `WEBSITE_CANONICAL_HOST=cortexsuite.app`. No explicit CMS legacy host is set.
- `site_config/urls.py` mounts Website routes before the CMS catch-all and
  exposes CMS robots/sitemap views. Preserve that ordering.
- Website has its own PostgreSQL, Redis, media and web/worker services in
  `infrastructure/website/compose.yaml`. The worker also runs beat.
- The source proxy passes the original Host on the apex and
  `operanda.cortexsuite.app`; the latter redirects only `/` to `/operanda`.
  It currently behaves as an additional Host, not a canonical-host redirect.

These are SOURCE facts. The deployed release, database, effective environment,
proxy, DNS and TLS have not been inspected or qualified by this task. Older
Website documents mentioning Control Plane placement must not override the
current host architecture (Website remains TR-1; CP is TR-2).

## 1. Prepare the consumer change

Work in the owning Website repository on main under its current AGENTS rules.
Download the private release wheel; verify tag/source SHA, hash and size against
release assets before recording them in `node.json`. Update its version, filename,
hash, size, source SHA and provenance together; align Website package metadata.
Use the existing supplier directory and node build mechanism. Do not install CMS
into a shared runtime image or change unrelated nodes/dependency pins.

The first upgrade keeps legacy routing: create no domain bindings or profiles
automatically. Keep existing content, paths, global appearance, maintenance,
crawl policy and application ACL unchanged. Profiles without domains may be
introduced later as an editorial decision. Additional root CSS remains deferred.

Review Website template overrides against the new CMS layout/context contract;
check URL helpers, menu rendering, SEO, preview, custom blocks, media references
and translation tasks. Add explicit `CMS_LEGACY_HOST`/reserved-host settings
before any later domain activation, based on verified ingress and admin paths.

## 2. Qualify an isolated Website package

Use an independent disposable runner, never production as a test host. Follow
the existing qualification guard and trusted builder workflow. A GitHub Actions
run needs the separate repo/SHA/workflow-specific authorization required by the
Website repository; this plan does not dispatch one.

Build once from the approved consumer SHA with the verified supplier wheel.
Record package checksum, size, source/supplier SHAs and runtime identity in the
existing node manifest. Keep the previous release available. Test a sanitized
database/media copy using Website settings and the real PostgreSQL/Redis/worker
stack:

1. Run Django checks, migration drift and host compatibility checks. Apply
   `cms.0007_siteprofile`; verify no profiles are created and page IDs, hierarchy,
   translations, media paths/hashes and existing settings remain intact.
2. Exercise published languages, legacy URLs, menus, ACL/private content,
   login/editor/preview, branding/static assets, robots/sitemap/llms, wizard and
   CP fragments. Preserve prelaunch/launch policy and private admin ingress.
3. Check maintenance behavior, including the Website wizard namespace. Validate
   translation/materialization through the actual worker and broker with no
   unintended provider requests; preserve translator encryption keys.
4. Compare cold/hot HTML correctness, SQL counts and response times against the
   same Website baseline. CMS demo numbers in `multisite/REVIEW.md` are evidence
   for CMS only, not a Website SLA. Exercise cached menus after page moves.
5. Rehearse backup/restore and rollback. Retain the resulting qualification
   report with exact consumer/package/supplier identities.

Do not export/import the existing Website content for this in-place upgrade.
Keep media storage and encryption keys persistent. If legacy images are absent
from the library, assess the existing allowlisted adoption operation separately;
it indexes existing files without copying or changing their URLs.

## 3. Future production window — separate GO

Before activation, verify the actual running release and effective configuration
against the qualified baseline, available resources, backup/restore evidence,
previous package and media ownership. Back up the Website database and media
consistently with writers controlled; protect keys and backup access.

Stage the exact qualified artifact through `deployment/nodes/node-release.sh`.
Use its existing explicit migration/activation procedure for Website only.
Migration 0007 is additive. Coordinate web and worker replacement so old workers
do not serve the new site context. Collect static assets via the existing assets
step. Public-v4 HTML keys retire old entries naturally; do not flush shared Redis
or broker queues. No unrelated service restart is required.

Verify health/live, health/ready, Celery ping, representative pages/languages,
editor/preview, maintenance, SEO, media and wizard/CP links. Compare error logs,
SQL and latency with the recorded baseline. Record exact deployed manifest and
obtain OWNER acceptance before closing the Website upgrade task.

## 4. Rollback and later multisite activation

For the initial upgrade with no bindings, use the existing Website previous-release
rollback without reverse migrations. The unused additive profile table can
remain; retain backup and persistent media. Verify the same smoke checks after
rollback. Restore a database backup only when necessary, explicitly accounting
for writes since backup; never blindly discard new content.

Domain activation is a later, separately qualified change: one canonical domain
per root; aliases handled by the reverse proxy. Resolve the current Operanda
alias, canonical redirects, DNS/TLS, ALLOWED_HOSTS, legacy/reserved hosts, private
roots and application routes before creating the first binding. Validate both
hosts, unknown/reserved hosts, workers, SEO, preview and cache isolation.

After domain bindings exist, remove bindings and deliberately restore legacy
routing before reverting to 1.1.5; old code cannot enforce multisite boundaries.
Never run old workers alongside bound sites. Reversing migration 0007 drops
profile settings and is not part of the normal rollback procedure.
