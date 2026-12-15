# PrettyDarts — Implementation Plan

Baseline: Design Canon v0.1 draft · Repository initialized; production not deployed.

## Operating rules
KISS. Preserve raw score granularity and rule versions. Never invent dart observations. Server-authoritative scoring. Commit implementation + regression tests + plan updates for each Honk in `PrettyCW/prettydarts` (default branch `main`). No production deployment without explicit approval. Never report unexecuted tests as passed. Use disposable QA before production; do not touch other PrettyUWU projects.

| Honk | Milestone | Acceptance criteria | Status |
|---|---|---|---|
| 1 | Foundation | Repo, app skeleton, SQLite migrations, accounts, session security, navigation, health endpoint; auth and ownership tests | Implemented; validation pending |
| 2 | X01 engine | Pure deterministic rules, legal score enumeration, straight/double in and out, master out, busts, sets/legs, score validation; comprehensive unit tests | Planned |
| 3 | Live scoring | Mobile dual-mode input, multiplier preference, three dart slots, keypad, checkout prompts, undo, save/resume, local players and keyboard controls; integration tests | Planned |
| 4 | History and corrections | Paginated history, manual summaries, detailed review, audited corrections, revision/idempotency, CSV/JSON export | Planned |
| 5 | Statistics | Weighted metrics, coverage and N/A, last 10/20/50 and other filters, dashboard, comparisons, records, correct bust/checkout handling | Planned |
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
Foundation code and seven regression tests committed. Tests must be executed and verified before closing Honk 1. Play/practice/history/stats are placeholders only; no production routing changed.
