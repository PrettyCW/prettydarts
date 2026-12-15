# PrettyDarts — Implementation Plan

Baseline: Design Canon v0.1 draft · Repository initialized; production not deployed.

## Operating rules
KISS. Preserve raw score granularity and rule versions. Never invent dart observations. Server-authoritative scoring. Commit implementation + regression tests + plan updates for each Honk in `PrettyCW/prettydarts` (default branch `main`). No production deployment without explicit approval. Never report unexecuted tests as passed. Use disposable QA before production; do not touch other PrettyUWU projects.

| Honk | Milestone | Acceptance criteria | Status |
|---|---|---|---|
| 1 | Foundation | Repo, app skeleton, SQLite migrations, accounts, session security, navigation, health endpoint; auth and ownership tests | Implemented; 7/7 automated tests passed; mounted startup verified |
| 2 | X01 engine | Pure deterministic rules, legal score enumeration, straight/double in and out, master out, busts, sets/legs, score validation; comprehensive unit tests | Implemented; 85/85 combined automated tests passed |
| 3 | Live scoring | Mobile dual-mode input, multiplier preference, three dart slots, keypad, checkout prompts, undo, save/resume, local players and keyboard controls; integration tests | Implemented; 93/93 combined automated tests passed |
| 4 | History and corrections | Paginated history, manual summaries, detailed review, audited corrections, revision/idempotency, CSV/JSON export | Implemented; 99/99 combined automated tests passed |
| 5 | Statistics | Weighted metrics, coverage and N/A, last 10/20/50 and other filters, dashboard, comparisons, records, correct bust/checkout handling | Implemented; 106/106 combined automated tests passed |
| 6 | Practice engine | Versioned drill definitions, shared scoring input, core drill catalog, per-drill records and trends; deterministic target seeds | Planned |
| 7 | Additional modes | Cricket, cutthroat, Count Up, Around the Clock; rule-specific stats, remaining non-deferred practice drills | Planned |
| 8 | Community | Opt-in profiles, friends, source-separated leaderboards, achievements, provisional divisions, moderation controls | Planned |
| 9 | QA and release | Disposable Railway service, mobile/desktop flows, concurrency and auth tests, migration/backup restore, owner release review | Planned |
| Later | Expansion | External import/sync feasibility, remote live multiplayer, bots, ELO, leagues/tournaments, advanced analytics | Deferred |

## Critical regression matrix
- X01: 180 valid; 179, 178, 176 impossible for three darts; 0 via three misses; outer bull vs inner bull; double-in and restoration after bust; remainder 1 in double-out vs straight-out; overscore; illegal zero; early bust; one/two/three-dart checkout; master-out legal triple; cannot throw after finish.
- Mixed input: legal aggregate visits preserve null segment details; mode switch never fabricates dart data; actual finish count changes denominator; unknown count remains unknown; repeat request cannot double-score; stale revision rejected; undo/correction replays affected state and invalidates stats.
- Stats: 501 in 15 darts and 501 in 30 darts yields combined 66.8 3DA, not mean of 100.2 and 50.1; known early-bust counts included; unknown excluded with coverage; first-nine prefix; zero denominator N/A; separate modes and practice; chronological window boundaries; confirmed checkout intent not inferred from miss.
- Accounts: cross-account edit/read denied unless explicit public permission; guest identity not silently linked; session expiry/logout; CSRF and rate limiting; concurrent submit and resume.
- Practice: target sequence, exact dart limits, deterministic random targets, Bob's 27 deductions and elimination, checkout range excludes impossible finishes, abandoned sessions not ranked, version/config-specific leaderboards.
- QA: restart persistence, migration on existing data, export round-trip, restore from backup, mobile tap targets, desktop shortcuts, duplicate click, reconnect and resume.

## First Honk boundary
Create the new project only after repo access/visibility is established. Implement foundation and auth; no production hosting, no external sync, no other-project changes. Deliver commit reference, files changed, actual test results, blockers and updated plan.

## Confirmed hosting route

Canonical public URL: `https://prettyuwu.com/prettydarts`. Honk 1 must support a configurable application base path; QA must verify prefixed navigation, static assets, API URLs, auth redirects and cookie isolation before any explicitly approved production routing change. Do not modify unrelated PrettyUWU applications.

## Honk 1 implementation
Foundation code and seven regression tests committed at aadc47b65945282fb69717c6d0d5a6d6685d43a0. Railway build deployment 4e001e3b-d3d9-4e21-bf0c-ef91cb029f9b reported 7 passed, 1 deprecation warning in 1.78s; deployment SUCCESS and application startup complete. QA project c965038f-ee7f-414c-b02a-a4eb94a006f1, environment a5584d3f-bc73-4d03-8053-1183e9424d64, service c18626e2-cd2e-44c6-8c6e-f0795b8b8755. A disposable 500 MB /data volume was provisioned; mounted-volume redeployment 88f83740-b8fb-43f6-9c0b-bcd14bd4015a was still building at last check. Confirm mounted deployment and live health before marking QA closed. No public domain configured or production routing changed. Play/practice/history/stats are placeholders only. Next: Honk 2, X01 rules engine, after confirming remaining foundation QA.

## Honk 2 implementation
Prior QA deployment fc7c977f-6f40-49e1-980d-a44353d6a5ef SUCCESS; runtime logs confirm /data volume mount and successful startup. Live HTTP and explicit restart persistence remain release-QA checks. Added pure versioned X01 rules, exact and aggregate visits, legal score and route validation, optional checkout attempt counts, explicit unknown bust counts, immutable match/leg/set transitions and checkout suggestions. Aggregate feasibility is not recorded as a dart observation. Custom starts 2–10001; first-to supports up to 16 players; best-of solo/two-player only to avoid ambiguous multiplayer termination. Web scoring/persistence integration remains Honk 3. Build includes all regression tests. No production changes.

### Honk 2 validation
Implementation b3e33caa43c17aeff7b8b5e36b4174fe09c8d08d: first Railway build had 84 passed, 1 failed due to an incorrect test expectation (D19 + D11 + MISS is a legal double-in 60). Regression corrected in e2bbd9a6d927f9745d31a86333d51d92827eaa53; deployment b298ea98-500c-467f-b8d5-94ee277af7d9 build logs confirm 85 passed, 1 dependency deprecation warning in 2.56s. Runtime at observation: SUCCESS. Runtime startup not yet confirmed for this build. No production changes. Next: Honk 3, persistent match/visit API and responsive dual-entry interface, resume/undo and local multiplayer.

## Honk 3 implementation
Owner requested PrettyGolf visual identity; inspected actual PrettyGolf styles.css and masthead. Ported exact palette, typography and navigation conventions to PrettyDarts only. Schema v2 migrates existing accounts and match ownership, stores visit facts, active match state, revisions, idempotent creation/actions and undo audit records. Responsive scoring screen includes local guests, X01 setup, dual entry, checkout details, persistent confirmed visits, session-local drafts, resume, abandon and undo for active matches; completed matches remain immutable until audited correction work. Live averages display known-count coverage. Browser layout/keyboard and deployment checks remain required; no production changes.

### Honk 3 validation
Implementation HEAD d384000938bcf104d1c8a40a9f068d7049025862; disposable QA deployment e3c9dcd2-dd1c-48aa-ac57-00b9bf0d8961 SUCCESS, /data mounted and application startup complete. Build: 93 passed, 1 existing dependency deprecation warning in 3.54s (85 prior plus 8 integration tests). JavaScript parsed successfully (syntax only). Integration coverage includes mixed input, resume with same database after app restart, idempotency/stale revisions, undo of leg transition, checkout and completed match immutability, explicit unknown bust counts, abandon, ownership/CSRF, prefixed static assets and palette, migration from schema v1. Browser interaction, visual layout and live HTTP/volume restart validation remain outstanding. Drafts are session-local, lobby shows up to 100 recent matches (not a storage cap); full paginated history and audited completed-match corrections are Honk 4. Optional auto-confirm only applies when a dart-mode visit ends without checkout opportunity. No public domain or production deployment. Next: Honk 4 history, correction audit, manual submissions and export.

## Honk 4 implementation
Schema v3: chronological history, source labels, manual summary and completed detailed replay, external identity deduplication, completed-match correction audit preserving visit IDs and transactional replay, per-match JSON full audit and CSV current-record exports. UI inherits PrettyGolf palette; filters by player/status/source/game, paginated match list, detailed visit review and manual submission. Detailed entry/correction uses explicit JSON for now; date-range filters available in UI (device-local input) and API (UTC seconds). Historical corrections are single visit or summary replacements; corrections that invalidate later visits or completion are rejected. No production deployment.

### Honk 4 validation
Initial implementation ba28a93d4c9f4f3df66aac583466c0c15b00188c: QA deployment 1e7f0a5f-a576-45ae-b23f-5d8e2c48e049 SUCCESS, volume mounted and application startup complete; 99 tests passed. Follow-up 3f94cbadd1e745dbde13aad249976b12253997c2: summary state explicitly null, rule metadata retained, date range UI and CSV safety; deployment a4eef3d1-39ab-429c-9cba-f762d4653b51 reported 99 passed, 1 existing deprecation warning in 4.70s; status SUCCESS. Application startup complete. JavaScript syntax verified, not browser execution. Exports are per match; full detailed history currently renders all visits within a selected match. Detailed historical entry and visit correction use JSON inputs; no production changes. Next: Honk 5 statistics engine, weighted historical metrics and rolling dashboard.

## Honk 5 implementation
Account-owned detailed X01 analytics, separate summary-only aggregates, 5/10/20/50/100/250 rolling match or leg windows, calendar/custom account-timezone filters, preceding nonoverlap comparison, lifetime comparison, weighted averages and prefix coverage, checkout/bust/scoring distributions, known segment and positional stats, competitive rates, lifetime records, trend dashboard in PrettyGolf theme. Leg windows include completed legs within completed matches only and omit match/set-level results. Guest opponent name filter is not linked identity. Intended-target analytics remain unavailable until target observations are recorded. Trends show latest 100 selected records, no data storage cap. No schema migration or production changes.

### Honk 5 validation
Implementation 2a79d7d6be513cced8edd9d3fb2f534d205021f0. Disposable QA deployment b9712e3c-1067-46e8-91c7-69d1796be3e8 SUCCESS, persistent volume mounted, application startup complete. Build: 106 passed, 1 existing dependency deprecation warning in 5.40s (99 prior plus 7 analytics tests). Committed stats.js parsed successfully (syntax only). Coverage includes weighted denominators, prefix boundaries, unknown counts and checkout attempts, summary isolation, rolling windows, timezone DST, owner/rule filters and correction recomputation. Browser interaction, larger-history load tests, and live HTTP checks remain outstanding. Head-to-head is exact local guest name, not verified identity; intended-target accuracy unavailable, match/set results and summary windows not shown for leg-only selections. Competitive results have limited dedicated test coverage; expand in release QA. Next: Honk 6, practice engine and core drills. No production deployment.
