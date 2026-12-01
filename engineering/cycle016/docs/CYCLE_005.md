# Cycle 005 — Galaxy size and lifecycle

Owner requirements (2026-12-01): a galaxy contains at least 300 star systems; galaxies merge after 1–2 months of play. A star system is one catalog entry, not a planet, station, or individual ship. Previous 100 human-seat limit remains unchanged.

## Working interpretation
- Use elapsed UTC server time: 30×86400 seconds minimum and 60×86400 seconds target after the later of two launch timestamps. This is a working approximation to months, not calendar-month arithmetic. A future repeated-merge cooldown/reset is not defined by the owner; do not silently add one.
- Both worlds must be old enough and satisfy capacity (occupied + reserved ≤100), same rules, open state, unique player membership, known immutable launch metadata, current generation version, valid sizes, and distinct generator seed namespaces.
- 60 days is a target, not a forced unsafe migration. Compatible candidates are ranked by earliest target, fewer remaining seats, then stable IDs. Proposals can overlap and are not executable batches; the policy-aware scratch rehearsal rechecks the full metadata and revisions in the same scratch transaction as the seat move.
- No automatic job or live migration is scheduled. Candidate enumeration is an on-demand reference algorithm; profile/partition it before use at large scale.

## World generation
- `MIN_GALAXY_SYSTEMS=300` applies to new world registration, provisioning, and catalog export. The maximum procedural index budget remains 1,000,000; the separate offline export budget remains 10,000. These are engineering budgets, not a decision to cap gameplay at 300.
- Launch creates the lab registry, revision, immutable server launch timestamp and generation config in one atomic transaction. Different new galaxy IDs derive different seeds; retries preserve launch time.
- Explicit trusted append-only expansion preserves the seed, generation version and all pre-existing IDs and discovery history. It does not silently alter legacy saves. Old catalogs smaller than 300 remain readable but are blocked from policy-aware merge until expanded; real map positions, ownership, economy and fleet references need a compatibility review before deployment.
- Offline Godot preview increased from 256 to 300 systems using the same seed. The first 256 IDs remain unchanged. No Godot run or mobile render test occurred.
- If two worlds with distinct generator namespaces have 300 and 300 systems, a preservation-first combined catalog would contain an expected 600 systems. This is a count forecast, not an actual merged map. Coordinate conflicts, system ownership, inventories, routes, discoveries and other gameplay data need a complete migration design. Shared seeds block the plan rather than silently dropping overlapping IDs.

## Verification
184 local unittest cases passed, including 26 new lifecycle cases. Tests include 299 rejection, 300/360 distinct catalogs, immutable launch time, atomic provisioning rollback, concurrent retries, 30/60-day boundaries, younger-world age, 100 vs 101 seats, stale plans, clock rollback, duplicate seeds, legacy launch metadata, append-only expansion, and unchanged old preview IDs.

This remains an isolated Python/SQLite reference implementation and Godot preview data, not a production server or original game build. Low-level prior `MergePlanner`/`rehearse_merge` remain seat-only laboratory helpers; `GalaxyLifecycle.plan`, `.candidate_pairs` and `.rehearse` are the policy-aware entry points. No original project, release APK, Supabase database or actual server has been modified.
