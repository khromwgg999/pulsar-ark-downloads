# Cycle 011 — Specialized colonies, authored solo campaign and mobile RTS groups

## Scope
The original game, production database and APK are unavailable in this lab. All changes build on the cycle-010 SQLite/Python reference implementation and the existing Godot preview addon. No new standalone replacement game.

## Colony roles
At infrastructure level 1, an owner can specialize a human colony for 90 ore. The first role is permanent for this experimental cycle; changing roles requires a future explicit reconfiguration policy. Industry produces +2 ore per level/tick, science +1 data per level/tick, logistics +1 fuel per level/tick. Base colony income stays intact; all outputs are capacity-bounded and part of the idempotent world tick. The role and level remain attached to the planet after conquest. An active battle blocks human reconfiguration; AI role assignment also skips locked sites.

Androids receive role profiles at infrastructure level 2 or above: scientist→science, merchant→industry, expansionist/guardian→logistics. Old developed AI colonies receive the profile on a subsequent eligible tick without changing prior ownership, revisions or infrastructure. The simplified AI stock remains ore-only: a matching profile discounts research, development or fleet purchases by 5 ore (one discount, never stacks); no reduction in colonization price. This is a simplified AI model, not yet identical to the human multi-resource economy. Existing limits (2 or 3 per actor, shared 2×AI count, 12-tick cooldown, one expansion per tick) remain unchanged.

## Campaign — За горизонтом ковчега
Five authored chapters: develop the owned colony to level 2, specialize it, choose a diplomatic or planetary-operation route, complete a new trusted contract or victory respectively, then claim 120 credits. One campaign per player/galaxy, bound to its first selected colony. State, branch, request history and completion survive reopening the DB. Event cursor prevents a previously completed contract/battle from satisfying a newly chosen route; duplicate contract completion does not log twice. No client-supplied event, reward or price. Ownership rechecked on progression. Branch selection is currently permanent; fallback for unavailable branch targets is a future task. Campaign rewards will require global deduplication policies when live galaxy merges are integrated. Current resource wallets inherit the preexisting global-owner lab scope.

## RTS
Group selection up to 8 units, distinct nearby reachable destination cells, coordinated attack against visible opponents, whole-request validation before assignment. Group cost is one order per unit within the existing 16-command tick budget. Existing checkpoint format retained. Hidden enemy positions do not affect formation planning; actual movement uses existing collision-aware pathfinding, so dynamic congestion may still occur. Godot desktop preview gets toggle selection, clear selection, scrollable command panel and 2D/3D highlighting. Existing local HTTP routes accept group intents; stale revision and mixed-ownership orders rejected. Engine not installed, so UI import, render, touch and Android performance are unverified.

## Research and rationale
Godot stable InputEventScreenTouch supports touch press/release and touch indices: https://docs.godotengine.org/en/stable/classes/class_inputeventscreentouch.html . Use explicit tap controls rather than assuming a long-press gesture or unstable API. Colony roles are original provisional gameplay rules designed to connect earlier research and travel systems, not a copied implementation of another game.

## Verification
297 tests passed (22 new), including the existing 275 regression tests. `python -m tools.story_demo` produces `cycle011-story.json`: a complete peaceful solo campaign through actual trusted methods, +120 credits, a science colony produces 2 data consumed by the configured research job, which completes on the trusted test clock. Separate integration test verifies consumption of logistics fuel by FleetTravel. At 360 logical ticks, 24 android colonies, 22 specialized (6 industry, 6 science, 10 logistics), zero protected sites colonized by androids. Real HTTP group requests and retry behavior tested locally. Tests include synthetic fixtures near combat victory; no claim that every route was fully playtested through Godot.

## Next
Integrate actual project adapters and native Godot build when original sources become available. Add campaign content authoring data/editor, mission variety, safe branch recovery, fleet/colony interface, tactical path congestion and production performance profiling. Do not publish APK or perform live DB migrations without approval.
