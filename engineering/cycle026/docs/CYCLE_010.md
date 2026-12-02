# Cycle 010 — diplomatic civilizations and planetary terrain

## Implementation
The cycle-009 expansion policy is unchanged. Android profiles are stable per galaxy and actor; scientists, merchants, expansionists and guardians request different supply contracts. The player transfers existing ore and receives trust, rather than minted currency. One active contract per player, 12-tick expiry, 18-tick per-contact cooldown. Pacts require trust >=40, last 24 logical ticks and cannot extend before expiry; new attacks through the frontier adapter are blocked while active. Existing active battles prevent signing and contract delivery. These are experimental parameters.

AI peer interactions use a bounded round-robin communication schedule every six logical ticks, not physical fleet movements. Rivalries depend on archetype compatibility. Cooperative actors can send ten existing ore units to a low-stock partner, subject to a reserve; no territorial mutation or new stock creation occurs. Relationships and contracts are persistent. Public relationship graphs exclude uncontacted actors. AI-vs-AI combat and full diplomatic politics remain unimplemented.

New surface operations use catalogue planet type and a stable body-ID terrain seed. Four candidate biomes: basalt plateau, dust highlands, ice ridges, frozen basin. Obstacles are rotationally mirrored, and all free cells are connected; this does not prove perfect gameplay symmetry because the legacy objective/base geometry is unchanged. The generator preserves protected construction areas and corridors. Gas worlds reject surface battles. Legacy battle checkpoints remain byte-compatible when no biome exists. Preview scripts use corresponding palettes without changing gameplay authority.

## Verification
275 local tests (19 new) pass. Includes simultaneous contract completion, invalid owner, expiry, storage cap, insufficient funds, stale offer pact enforcement, request binding, peer schedule coverage, no hidden-contact disclosure, conservation of resources, 48 distinct connected maps and old checkpoint preservation. `tools/diplomacy_demo.py` reproduces the solo scenario. `cycle010-diplomacy.json` records 360 logical ticks: 24 android colonies, 22 active peer pacts, 9 rival pairs, 22 relief events; zero protected systems claimed. No real network, device, Godot compilation or APK tests.

## Next
Integrate richer authored quest branches and colony specialization without increasing expansion. Add a dedicated diplomacy HUD and communications permissions. Consider Godot AStarGrid2D for a later native navigation implementation; its solid cells and weighted costs support obstacles and terrain types. The actual engine version must be verified before switching; current server lab remains authoritative and uses the existing grid search.
Reference: https://docs.godotengine.org/en/4.5/classes/class_astargrid2d.html
