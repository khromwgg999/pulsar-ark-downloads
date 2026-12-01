# Cycle 004 — verified engineering

## Results
106 baseline tests re-run before changes, all passed. 52 new tests; 158 total.
- Fleet launch validates owner and galaxy, allowed nodes, positive route cost, one active trip per fleet, and fuel. Same request repeats the saved result, different request IDs cannot start a second active trip. Arrival uses saved route and time after restarts, and both debit and fleet relocation rollback under injected database faults.
- Research validates a DAG and prerequisites, prevents duplicate starts/completion, persists server time and resource charges; scopes completed technologies by galaxy and owner. No direct unlock of actual game abilities is wired.
- Seat merge rehearsal checks plan fingerprint and monotonic revisions against a consistent backup. A 43 + 57 seat merge conserves 49 reserved / 51 occupied seats and retires the source in scratch only. 101 places, duplicate memberships, changed or ABA-reverted plans and injected failures are rejected. Test verifies source bytes unchanged. No live merge or actual server fencing.
- Fixed schema installation atomicity and closed test fixture connections. Python SQLite documentation: https://docs.python.org/3/library/sqlite3.html (executescript implicit transaction commit).

## Integration blockers
Original editable Godot project and real server/database remain unavailable; source release main untouched. Supabase available projects do not identify PulsarArk. No writes to any live database. Keep Python/SQLite lab as a reference, not a replacement backend. Define server-side session/membership validation, actual authoritative migration epoch, persistent asset identity and per-world wallet rules before exposing endpoints. Validate wall-clock policy under server restart/clock adjustments; travel/research cancellation, refunds and balance values require product policy. Existing art is prototype material, no new visual claims.

## Next
P0: authenticated transport and reconnect/resync, compare actual Supabase schema or other backend when identified, migration of all game data in isolated copy, restore tests. P1: bind travel and tech progression to existing UI/abilities, verify Godot version and compile/import preview. P1: fleet composition, modules, mission/exploration and resource economy balance.
