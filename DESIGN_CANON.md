# PrettyDarts — Design Canon

Version: 0.1 · Draft for owner review · 2026-12-14

## 1. Product identity

PrettyDarts is an account-based, hardware-independent darts scoring, practice and career-statistics website. Every recorded dart, visit, leg, match and drill contributes to a player's history. The player must be able to use the site alone or with friends, without buying hardware or joining a league.

Confirmed repository: `PrettyCW/prettydarts` (default branch `main`). Canonical public URL: `https://prettyuwu.com/prettydarts`. The repository exists; public routing and application deployment are not yet provisioned. The application must support the `/prettydarts` URL prefix, including static assets, API calls, authentication redirects and session-cookie isolation. Hosting and reverse-proxy configuration must be verified without disrupting other PrettyUWU projects.

### Visual identity (owner-approved)
PrettyDarts follows PrettyGolf's dark plum and blush-pink palette, serif headings, sticky masthead with PD mark, muted silver text, mint positive and rose/red negative states, rounded panels and pink primary actions. Adapt layout for darts; no golf data or golf logic is copied. Source: PrettyGolf styles.css blob 604322cfe7e4d0c93f7cdf7a21d140a3b2fe132a.

### Principles
- KISS: one responsive scoring interface, shared components, minimal navigation.
- Mobile-first; equally usable with a desktop keyboard.
- Two interchangeable X01 entry modes: individual darts and visit total. No mandatory camera, diagram or target-entry workflow for routine play.
- Preserve raw observations, never reconstruct unknown dart segments or intended targets.
- Derive statistics from recorded facts; corrections must propagate.
- No artificial cap on historical records. Privacy and export are first-class.
- Match, leg, visit and dart are distinct units; practice and competitive results are independently filterable.

## 2. Navigation and accounts

Primary tabs: Home, Play, Practice, History, Stats, More. More contains Players, Leaderboards, Friends, Settings and (later) Competitions. Home shows recent form, resume-game action, personal records and quick play/practice. Registration/login/logout, unique account name, display name, timezone, preferred scoring mode and public-profile visibility. Private by default proposed; public profile and leaderboard participation opt-in. Guests may participate locally but are not linked to another account without consent. Guest data stays in the recording account's history; claiming guest results is a later feature.

## 3. Play and scoring

### X01 rules
Starting scores 101, 170, 201, 301, 501, 701, 901; default 501 straight-in/double-out. Support solo, local multiplayer and first-to/best-of legs; optional sets and configurable starters. First-to N requires N wins; best-of N uses odd N and requires floor(N/2)+1 wins. Alternating leg starter is default. Straight-in, double-in, straight-out, double-out and master-out supported as rules; master-out accepts doubles or triples, including inner bull as a double. Outer bull = 25, inner bull = 50, miss = 0. Double-in requires the opening double to count; earlier throws in that leg are uncredited. For double/master-out, remainder 1 is bust; any negative remainder or zero with illegal finishing segment is bust. Straight-out may leave 1. A bust restores the visit's starting remainder and ends the visit. No throws after bust or checkout. If double-in was first achieved in a bust visit, restore the visit's starting opened state. Record actual thrown darts and credited points separately. A completed match is immutable except explicit audited correction; no silent edits.

### Individual dart input (reference layout)
Large remaining score and active player; leg/match averages, darts thrown and legs won. Three visible dart slots and visit total. Buttons 25, BULL, MISS above a 5-column x 4-row grid of numbers 1–20. Single/Double/Triple segmented toggle updates labels. Default multiplier behavior: reset to Single after each dart; optional persistent multiplier setting. Each tap records segment and multiplier. Show tentative remainder after each dart, checkout suggestions if legal, bust/checkout immediately. Undo removes last unconfirmed dart or reopens last confirmed visit. Next confirms a complete visit; optional auto-confirm after third dart, bust or checkout, off by default. Confirmed scores persist server-side; unconfirmed drafts may be saved locally. Explicit reset/abandon requires confirmation.

### Visit-total input
Numeric keypad, clear/backspace, Enter/Next, optional shortcuts (26, 41, 45, 60, 81, 85, 100, 140, 180). Validate against achievable scores from up to three legal darts, not merely 0–180. Normal visits use three darts. Checkout prompts for actual darts used (1–3), finishing segment where required, and optional number of intentional finishing attempts. Validate that a route consistent with start state, total, dart count and finishing segment exists. For double-in, prompt for opening double/credited total as necessary or use individual input. A legal checkout is confirmed, not presumed from the total. Explicit bust button accepts actual darts thrown; if unknown, retain unknown and flag statistical coverage. If the entry could represent more than one state (e.g. scored zero vs bust), require the user to distinguish them when needed. No inferred dart-level data is persisted from a total.

Switch mode between visits freely. If a draft exists, require confirmation to discard or convert individual darts to a total; totals cannot be converted to known segments. Keep each visit's source and granularity. Exact dart entry is required for segment-specific drills and Cricket.

### Checkout tracking
A checkout attempt is an intentional attempt at a legal finishing segment from the current remainder. Ask for attempts at the end of relevant visits (including unsuccessful visits), with optional skip; never assume every double thrown was an attempt. A successful checkout is one successful attempt. Explicit zero attempts is distinct from unknown. Prompt only when a legal finish was possible during the visit; segment input can identify eligible states but cannot infer intent on a miss. For target accuracy, record declared intended segment per dart or use a drill's fixed target. Checkout route suggestions must never fabricate actual targets. Provide legal alternatives, favor fewer darts then conventional doubles; route ranking is configurable later.

### Additional game modes
Launch proposal: standard Cricket (15–20 + bull, 3 marks to close; singles/doubles/triples count 1/2/3; bull 1/2; extra marks score only against open opponents; win when closed and not behind), cutthroat Cricket (extra marks added to opponents still open; win when closed and not ahead in points; multiplayer), Count Up (fixed visits; highest points wins), Around the Clock (1–20 sequential, single/double/triple configurable). Specify Cricket ties as shared result unless match rules require tiebreak. Future: Shanghai, Killer, Halve-It, bot opponents, remote live matches. Cricket marks and X01 points are distinct statistics; do not combine them in scoring averages.

## 4. Statistics contract

Filters: lifetime, year, month, week, custom dates, last 5/10/20/50/100/250 completed matches or legs; optionally last N visits/darts and practice sessions. Default view: last 20 completed 501 double-out matches, with lifetime comparison. Sort by played-at UTC and stable ID; date windows use player timezone. Display sample count, rule/mode filters and coverage. Compare equal preceding nonoverlapping windows. Separate practice, competition, imported and self-entered sources by filter. Do not combine incompatible rule sets by default.

| Metric | Definition |
|---|---|
| Points per dart (PPD) | sum credited points / sum actual darts thrown, over eligible records with known counts |
| Three-dart average (3DA) | 3 × PPD; never mean of leg or match averages |
| First 3/9/12 average | 3 × credited points within first N darts / actual darts within first N; only include legs with at least N known throws and complete coverage for prefix; count bust points as zero |
| Scoring-phase average | 3 × credited points / actual darts for visits starting above maximum legal checkout for selected out rule; label as visit-based scoring phase |
| Visit distribution | Count credited visit totals in 0, 1–59, 60–79, 80–99, 100–119, 120–139, 140–179, 180; busts separately flagged |
| 100+/140+/180 | Counts and per 100 visits; cumulative thresholds explicitly labeled |
| Bust rate | bust visits / confirmed visits |
| Consistency | population standard deviation of credited full-visit scores; report sample size; exclude short finishes by default |
| Darts per winning leg | actual darts thrown in completed winning legs with complete count |
| Checkout % | successful checkouts / intentional legal finishing attempts for visits with complete attempt data |
| Checkout visit % | successful checkout visits / visits beginning with a legal checkout under rules; label start-of-visit denominator |
| Highest / average checkout | max / mean starting remainder of successful finishing visits |
| 100+ checkout | successful finishing visits starting at 100 or more |
| 1/2/3 dart finishes | successful visits by actual darts thrown in visit |
| Segment frequency | known hits of segment / known individual darts, including known misses |
| Target accuracy | hits on declared intended target / throws with that declared target and known hit |
| First/second/third dart | per-position hit and points statistics, known dart positions only |
| Match/leg/set win rate | wins / completed eligible results; draws shown separately |
| Leg differential | won legs minus lost legs |
| Head-to-head | competitive results against selected opponent |
| Starter advantage | win rate when player starts vs does not start |
| Streaks | consecutive eligible wins/losses in played order |
| Improvement | recent weighted metric minus comparable preceding window |

Bust handling: all darts physically thrown are counted when known; credited points for a bust visit are zero. For first-N boundaries crossing a bust visit, credited points are zero for that visit. Missing counts exclude affected records from averages, not the player's entire history; label coverage and avoid showing unknown as zero. Aggregate denominators must match numerator coverage. Show N/A for zero denominators. Match-summary imports may contribute to an explicitly labeled summary-only metric if counts and credited points are supplied; never invent legs or visits. Partial records may contribute only to metrics their data supports. Keep individual segment percentages distinct from intended-target accuracy. Segment heatmaps use discrete sectors; physical scatter/coordinate heatmaps only when actual coordinates exist.

Personal records: highest checkout, best 3DA with sample threshold, best winning leg, most 180s per match, longest streak and practice-specific records. Show source and date for each. Proposed threshold for best match average: at least 3 completed legs; display single-leg best separately.

## 5. Practice catalog

Each attempt stores drill ID/version, configuration, score, target(s), actual throws, completion status and duration. Leaderboards compare identical rule versions/configurations. All drills support history, personal best and recent trend. Misses advance attempts unless a rule explicitly requires a hit. Abandoned sessions remain in history but are excluded from completion rankings.

| ID | Drill | Default rules / metric |
|---|---|---|
| P01 | 100 Darts | Exactly 100 darts; total points and PPD |
| P02 | Count Up | 10 visits / 30 darts; total points |
| P03 | Triple 20 | 100 darts at T20; target hit % |
| P04 | Triple 19 | 100 darts at T19; target hit % |
| P05 | Triple 18 | 100 darts at T18; target hit % |
| P06 | Power Scoring | 20 visits; points, 100+/140+/180 |
| P07 | Bob's 27 | Start 27; three darts at each double D1–D20 then bull; add double value per hit; subtract value once if none hit; below zero ends attempt; score and progress |
| P08 | Around the Doubles | D1–D20 then bull, advance on hit; darts to complete |
| P09 | 100 Doubles | Select double or cycle targets; 100 darts; hit % |
| P10 | Favorite Double | Chosen double; 30 darts; hit % |
| P11 | Random Doubles | Seeded random double each visit, three darts per target; 20 visits; hit % |
| P12 | Checkout 170 | Start 170; finish double-out; darts/visits to finish; repeat configurable |
| P13 | Checkout 121 | Start 121; finish in 9 darts or fewer; success raises start by 1, failure lowers by 1 (floor 2, ceiling 170); 20 attempts; progression and success %; house variant |
| P14 | Random Checkouts | Seeded legal double-out starts 2–170; 3 darts per attempt; 20 attempts; success % |
| P15 | Low Checkouts | Same as P14, range 2–40 |
| P16 | Medium Checkouts | Same as P14, range 41–80 |
| P17 | High Checkouts | Same as P14, range 81–170, excluding impossible three-dart finishes |
| P18 | Around the Clock | 1–20 sequential; any ring by default; darts to finish |
| P19 | Random Singles | Seeded S1–S20; one target per dart; 60 darts; hit % |
| P20 | Random Triples | Seeded T1–T20; one target per dart; 60 darts; hit % |
| P21 | Bull Challenge | 60 darts; outer and inner bull rates, bull points |
| P22 | 20–19–18 Switching | Target T20/T19/T18 in order, repeat for 30 visits; exact hit % and points |
| P23 | Random Targets | Seeded singles/doubles/triples/bulls; one target per dart; 60 darts; hit % |
| P24 | 500 Darts | 500 darts; scoring average and rolling 50-dart consistency |
| P25 | Solo 501 | Standard X01 with no opponent; leg efficiency, checkout and scoring |
| P26 | Computer 501 | Later; normal X01 versus seeded skill-configurable bot |
| P27 | Match Pressure | Later; configurable deciding-leg state versus bot or opponent |
| P28 | JDC Challenge | Later; verify exact published rules and naming before implementing |

Practice categories: Scoring, Doubles, Triples, Finishing, Accuracy, Switching, Endurance, Simulation. Launch core: P01, P02, P03–P05, P07–P12, P14–P18, P21, P25. Remaining non-later drills follow within practice milestone. Custom drills choose target sequence, dart limit, repeats and scoring rule; no arbitrary user code. House variants are labeled and never mixed with official-format leaderboards. No claims that provisional drill rules are official rules.

## 6. History, social and competition

History: searchable/paginated matches, legs, visits, darts and drill attempts; show raw and credited points, source, granularity, rules, timestamps, opponents and correction history. Export CSV and JSON with schema version. Manual historical submission supports aggregate match summary or detailed visits. Store external source and ID; deduplicate imports by unique source/account/external ID and payload hash where appropriate. User can correct own records; multi-account competitive results require agreed correction or administrative resolution. Archived/abandoned games clearly labeled.

Public profiles, friends, head-to-head, personal records, achievements and leaderboards after core scoring/stats. Proposed leaderboard minimum: 50 complete eligible 501 legs in selected window, known counts for all included legs, 100 known attempts for target/checkout rankings. Separate scoring sources and practice from competitive results. Self-reported scores are not automatically verified. Public display opt-in. Proposed 3DA divisions: Bronze <30; Silver 30–<40; Gold 40–<50; Platinum 50–<60; Diamond 60–<70; Master 70–<80; Grandmaster 80–<90; Elite 90–<100; Legend >=100. Based on recent 50 eligible legs with 50 minimum; provisional/unranked below that. Separate ELO from scoring divisions; defer ELO formula, seasons, handicap and tournament formats until owner review. Achievements: first 180, 100 180s, 9-dart 501 leg, 170 checkout, 1,000 100+ visits, career 100 matches/100k darts, average milestones 50–100 over 50 legs. Recalculate revocable achievements after corrections.

## 7. Architecture and integrity

Proposed stack: FastAPI, SQLite (WAL, foreign keys, migrations, persistent Railway volume), responsive HTML/CSS/vanilla JavaScript, optional Chart.js. Begin with single application service, no microservices. PostgreSQL only if measured concurrency or operations require it. Local multiplayer first; remote live play later with authenticated WebSockets and server-authoritative state. Passwords Argon2id, opaque sessions in secure HttpOnly SameSite cookies, CSRF protection for mutations, rate limits, server-side authorization, parameterized SQL, UTC storage, backups and restore tests. No production deployment without explicit approval.

Logical entities: account, session, match, participant, set (optional), leg, visit, dart (optional per visit), drill definition/version, practice attempt, correction event, import record, achievement. Practice visits attach to practice attempt or match leg, never both. A visit has stable ID, participant, sequence, starting/ending remainder (if X01), raw score, credited score, actual dart count or null, bust, checkout, opened state, optional attempt count, source, granularity, timestamp, revision. Dart has sequence, observed segment/multiplier, points, optional intended target, optional coordinates, optional bounce-out/miss reason. Unknown fields nullable. Constraints prevent duplicate sequence and unauthorized ownership. Use transaction + expected revision/idempotency key to prevent double submits and stale corrections. Server recalculates state and validates all scores. Raw observations + audited revisions are source of truth; rebuild aggregates from them. Cache only if necessary and invalidate after correction. Store rule version with records. No fake individual darts for aggregate visits.

## 8. Release gates and unresolved decisions

Launch gate: account auth; X01 with both input modes; local solo/multiplayer; safe save/resume/undo; history, export, rolling and lifetime stats; core practice; mobile and keyboard tests; backed-up disposable QA. Cricket and other launch proposals may be staged after X01 but before full public release. Verify game and drill edge cases, scoring denominators, imports, security and backup restore. Automatic Autodarts sync is not a dependency; supported data access and terms remain unverified. No camera integration promises. Open decisions: exact public privacy defaults, ranking thresholds/divisions, bot difficulty, online match model, drill variant preferences, domain/repo visibility and deployment approval. Treat this canon as a draft until owner approves; two-mode scoring and historical analytics are established requirements, other defaults are proposed.

## Equipment categories (owner-approved addition)
Bar Darts and Metal Darts are equipment categories, not alternate scoring rules. The account owner's equipment is stored per match or practice attempt. Existing and omitted equipment is Unspecified; no inferred classification. History, X01 and other game statistics and practice history can filter by equipment; personal practice records use identical equipment/configuration/rule version. Combined statistics remain available. No extra scoring requests or per-dart equipment records.

## v0.2 — KISS interface and unified analytics (owner approved)
Primary navigation: Home, Play, Practice, Stats, More. Stats is the single location for Overview, Graphs, and History, with a unified owner-scoped activity feed of saved matches and practice attempts. Count Up includes both 10-visit practice and match records in history but displays separate performance aggregates. Never average unlike rules/drills/configurations. Recent activity first, manual entry and advanced filters collapsed, common choices quick controls, account-local equipment and statistics preferences. Legacy history and game-stats links lead to Stats. Play and Practice focus on starting and resuming sessions; results link back to Stats. Preserve all scoring rules, history audit, exports, owner data, permissions, and existing performance constraints. Mobile native date controls and other inputs must fit their containers; verify Chromium and WebKit. No production deployment without Prod Honk.


## v0.3 — Advanced analytics and competition
Owner approved the development direction; detailed competitive policies remain unapproved. Extend the existing Stats hub, not new primary navigation. Improvement uses comparable selected/preceding windows with weighted metrics and visible counts. Report descriptive improvement/decline only for metrics with a meaningful direction, neutral consistency changes, unknown denominators as N/A. No arbitrary composite grades. Compare last 100 known individual X01 darts against preceding 100 under compatible filters; partial samples labeled, independent of match/leg window and bounded by selected end date. Frequency is not intended-target accuracy. Preserve score/correction authority and privacy. Future account-linked competition requires consent and approved eligibility, ratings and correction rules; no inferred identity, ELO parameters, or tournament rules. No production until explicit Prod Honk.


### v0.3 checkout analysis
Stats > Graphs > Finishing reports confirmed finish segments (including explicitly entered total-mode finishing segment) divided by finishes with known segment, not double accuracy. Include inner bull and distinguish non-double finishes under other out rules. For each legal starting remainder, visit efficiency is successful finishes / eligible starting visits; separately, declared-attempt efficiency is successful finishes in visits with known attempt count / declared attempts. Display denominators and declared-visit coverage, selected and preceding compatible windows. X01 currently stores no declared per-dart intended segment: target accuracy remains N/A until authoritative observations exist; never substitute successful hits, legal routes, aggregate totals or practice targets. Recent history is bounded to 20 selected finishes with actual recorded facts; filtered lifetime records include highest checkout and fewest darts in a finishing visit, ties favor earliest record. Preserve rule version, equipment and owner/source filters and existing history/correction authority.

### v0.3 practice intelligence
Suggestions use the player's measured X01 results and compatible preceding window, not universal skill thresholds. Use existing drills and explicit observed denominators; absence of intended-target data suggests measuring doubles rather than diagnosing a specific double. Consistency is descriptive, not a composite skill grade. Match and practice statistics remain separate. Personal practice goals are player-entered thresholds for the existing primary drill metric, scoped by account, drill configuration/version, equipment and rolling/career selection; browser-local storage is explicitly labeled. Goal completion is evaluated against the current authoritative completed-session aggregate, not irreversible achievement state. Preserve dated PBs and sample coverage; no additional gameplay requests.

### v0.3 account-linked competition
New two-player live X01 matches may explicitly invite another visible public account before scoring. No historical guest name linking. Invitee must consent before host records both players' throws in the single original ledger; invitation acceptance includes separate equipment and private shared result review. Both participants confirm the same completed revision; pending, declined, disputed and abandoned results are not mutually confirmed competition. Existing owner correction replay invalidates both confirmations; dispute adjudication/rating eligibility remain gated. Participants only may review shared observations; blocks suppress linked access and consent. Head-to-head uses stable account IDs and current confirmed revisions, with start/in/out/version and equipment filters, match-format visibility, no ELO or hardware-verification claim. Do not duplicate matches or visits into the opponent's local scoring history.


### v0.3 season/rating foundation
Stable seasons require explicit identity, date bounds and complete versioned policy contract; no automatic membership or inferred eligibility. Rating policy remains owner-gated, with no registered live formula or active season by default. Only explicitly enrolled, mutually confirmed current linked revisions may be evaluated by a reviewed code-registered policy. Persist generation-scoped deterministic replay, source/contract digests and unique match settlements; never expose stale ratings following correction or dispute. Existing scoring divisions remain separate. Personal progression private by default; public standings require separate season opt-in and public profile, honor blocks, and expose aggregate rating results only. Internal draft preparation is not a competition activation. No default rating, K-factor, duration, tie policy, reset or dispute adjudication.


### v0.3 tournament/league preparation
Stable competition identity and kind require an explicit complete versioned policy contract. Invite-only account membership requires explicit consent; no inferred entries. Prepare explicit fixture slots and predecessor references, bind exactly one original linked match per fixture and never duplicate it within a competition. No automatic bracket generation, advancement, seeds, points, placements, tiebreakers or schedules without owner-reviewed code policy. Only current mutually confirmed results may settle; validate receipt uniqueness and predecessor settlement. Atomic replay generation and source digests suppress stale results after corrections/disputes. Participants see own fixtures; standings require accepted membership, individual opt-in and public profile, honor blocks. Draft consent is not competition activation. No public organizer or settlement endpoint until policy approval.


### v0.3 performance/backup hardening
Use bounded streaming lifetime and recent-window sufficient facts, exact weighted metrics, indexed owner/rule scopes and SQL pagination. Global ranking retains exact rational order and ties, evaluates only potentially eligible accounts and returns bounded pages; no arbitrary caps or stale caches. Backup remains verified off-volume checksum and SQLite integrity round trip, fresh startup snapshot, UTC daily schedule and bounded retries on failure. Health exposes nonsecret backup status/staleness separately from HTTP liveness. Only explicitly verified new backup objects eligible for retention deletion; legacy and unverified objects require separate audit. No mandatory timed soak or invented performance measurements.


### v0.3 KISS interface refinement
Common actions stay visible, detailed filters/tables remain expandable. Equipment quick selection and advanced X01 filter share one authoritative selection and account-local preference. Overview prioritizes lifetime personal records, graph shortcuts preserve scope and chart selection. Named registered-player invitation is selected from Players and verified by minimal authenticated lookup; local guest entry is optional and collapsed. Review links open exact linked match, no polling. Profile, Players and Linked matches are the common community choices; secondary options and inactive seasons/competitions stay discoverable under expandable controls. Keep five primary destinations, scoring controls and complete analytics intact.


### v0.3 final release readiness
Public production traffic and readiness must remain unavailable until the newly started supervisor has verified a fresh off-volume backup; separate liveness probe permits startup orchestration. Daily backup degradation after startup remains visible without interrupting scoring. Ignore stale navigation responses. Validate schema-6 snapshot upgrade on disposable copy and retain the original snapshot; rollback across incompatible schema requires compatible restoration and explicit handling of post-backup writes. No production changes without verified acceptance and explicit Prod Honk.

## Dec 2026 — Account, board and data-safety rules (owner decisions)
- **One dartboard.** `static/board.js` is the only board graphic. It is the dart-input pad and every heatmap, with the original ring sizes (doubles 122–140, triples 70–88, outer single 88–122, inner single 30–70, outer bull 30, bull 14 in a 320 viewBox). Ring sizes do not change without owner approval. A single recorded by side (`SI`/`SO`) still scores as that single.
- **Account data.** Settings offers change-password (current password required, other sessions signed out) and a whole-account JSON export of the owner's own matches, visits, corrections and practice records. Per-match JSON/CSV export remains. Exports never include password hashes or other accounts' data.
- **No account deletion.** Deleting an account is intentionally not offered. This is a decision, not a gap.
- **Start-up never deletes data.** No migration or start-up step may remove play history. The one-time 2026-12-16 production history clear was owner-approved, ran once, and its code has been removed. Any future data removal needs explicit owner approval for that specific action.
- **Sign-in limits.** Failed-login limits per username are scoped to the caller's address, plus a higher account-wide cap, so a stranger cannot lock an owner out. Behind Railway's proxy, `FORWARDED_ALLOW_IPS` must be set so limits see the real client address. HSTS is sent whenever secure cookies are on.
