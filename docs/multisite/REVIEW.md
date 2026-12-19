# Review follow-up: hot cache, embedded menus, final qualification

Reviewed source: `c15ff92fa91ae2ae73e34a9ce6173db59e7cb738`.
Baseline 1.1.5: `5e69d8d5ca4110d8093917c26bb3992f5bde20e0`.
The final SHA and full PostgreSQL result are recorded in issue #3 after freezing
this commit. No source/documentation edits are made after that final test run.

## Hot HTML cache measurement

`tools/benchmark_hot_html.py` runs the same fixture against either an exported
baseline or the current source. PostgreSQL 17 on loopback, Python 3.12, Django
5.2.20, django-fast-treenode 3.2.10, DEBUG=False and LocMemCache are shared across
the comparison. Each scenario has a published three-node path, eleven navigation
placements, anonymous requests, no cookies, and the full configured middleware.
The strict scenario binds the same root to a.test; no external DNS is used.

Ten requests warm the cache. One complete request records SQL; 150 subsequent
requests record application latency without query-capture overhead. Rebuilds are
patched to fail during measurement, proving these are HTML hits. Three rounds
run serially per scenario; final baseline/legacy/strict rounds are interleaved.
No test suite runs alongside the timing loop. Query counts were stable in all
rounds. Values below are the median of the three round medians and the median of
their p95 values, not pooled percentiles.

| Source / mode | SQL per hot request | Median ms | p95 ms |
| --- | ---: | ---: | ---: |
| 1.1.5 legacy | 14 | 19.710 | 28.973 |
| c15ff92 legacy | 39 | 35.807 | 61.021 |
| c15ff92 strict | 39 | 36.106 | 63.709 |
| Final legacy | 15 | 17.774 | 29.223 |
| Final strict | 11 | 16.344 | 28.150 |

The original regression is confirmed and reduced: legacy now costs one more SQL
than 1.1.5; strict costs three fewer. One direct global configuration SELECT per
HTTP request remains deliberate so new requests observe committed changes without
a mutable shared configuration cache. Per-request Host binding, resolved page and
effective context are reused by maintenance and PageView. Cache policy and menu
hints reuse the actual root slug, removing repeated TreeNode root reads. ACL and
ancestor publication checks still use current DB ancestry. Standalone worker and
preview operations retain their current-DB behavior.

Timings include Django TestClient/middleware/database work, not TCP/TLS/proxy or
browser latency. This Windows workstation has substantial timing variance (baseline
round medians 13.041–26.263 ms; final legacy 14.881–27.125 ms). Treat the small timing
differences as local observations, not proof of a production SLA or a statistically
significant speedup. The deterministic SQL reduction is the stronger result.

Raw round metrics and captured SQL: [performance/summary.json](performance/summary.json)
and adjacent JSON files. The c15ff92 rounds were measured before optimization; the
delivery rounds compare the final code with a fresh repeat of 1.1.5.

Reproduce with exported trees and the same Python environment (set the existing
CMS_TEST_POSTGRES / POSTGRES_* test variables for a disposable PostgreSQL cluster):

```powershell
git archive -o .local/perf-base.zip 5e69d8d5ca4110d8093917c26bb3992f5bde20e0
Expand-Archive .local/perf-base.zip .local/perf-base -Force
python tools/benchmark_hot_html.py .local/perf-base base
python tools/benchmark_hot_html.py . current-legacy
python tools/benchmark_hot_html.py . current-strict --strict
```

The probe creates and drops only its named test database. Keep timing probes
serial; run regressions afterwards.

## Embedded menu invalidation

The new permanent test
`test_move_invalidates_other_pages_cached_menus_after_commit` failed on c15ff92:
a warm sibling page in the source tree still contained the moved page's menu link.
It now warms siblings in both trees, moves a placed page, and checks that the old
link disappears in A while its new path appears in B. It also covers rollback,
deletion, and eviction of the menu revision key.

Public-v4 HTML keys include the existing CMS-wide menu generation as well as
root/config/page revisions. Saves/moves already publish the menu generation after
commit; deletion and access-group changes now also publish after commit. Unique
generation tokens avoid resurrection after eviction and lost increments on cache
backends without atomic incr. This intentionally retires all CMS HTML generations
on a menu-affecting page mutation, including both affected trees, without adding
another revision model, DB migration, cache scan or host cache clear.

Targeted multisite + ACL verification: **60 passed**. The permanent test protects
a cross-page cache invalidation contract, not an implementation mirror.

## Final qualification gate

Commit all changes first, then run the entire PostgreSQL editor suite on that
exact SHA, followed by check/migration drift and private package validation. The
actual count, SHA, artifact hashes and result are posted in issue #3 and PR #4.
Full-suite results from the initial delivery remain historical evidence only.
STOP before merge, package publication and deployment remains in force.

## Website follow-up: 1.2.1 menu context reuse

The Website #76 local probe called the Wizard CSRF endpoint before its alleged
hot-cache measurements. The resulting cookie deliberately selects
`no_cache_namespace_bypass`, so forbidding `rebuild_cache` alone did not prove a
cache hit. Cookie-free requests must assert the actual `cache_hit` event and
forbid runtime/view-driven rendering as well as rebuilds. Cookie traffic must be
measured separately; do not weaken the cookie or ACL policy for better numbers.

SQL traces of the cookie runtime path also exposed repeated config/profile
reads in menu cache-key construction (nav/sidebar/footer and the footer context
processor) and per-link URL construction. Version 1.2.1 reuses an immutable site
context by actual root PK within the request, sharing the already resolved
request context only when its root matches. Forced menu roots get their own
context; page branding and domain boundaries remain tied to the actual site.
Live ancestry/ACL checks, menu generations and public-v4 HTML keys are unchanged.
No process-wide memoization or cross-request configuration cache is introduced.

Permanent regression contracts protect constant config/profile read counts as
menu size grows on cookie runtime requests, and forced-root context isolation.
Host-project fixture traces and corrected timings are recorded outside this repository; the older
CMS demo benchmark above has a different fixture and is not a Website baseline.
