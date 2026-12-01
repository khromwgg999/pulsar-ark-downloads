# Cycle 013 — Orbital Command

## Scope
Connect discovered anomaly systems to persistent, bounded PvE using the existing fleet fitting, travel, economy and owned shipyard services. The original game is not present. This is a Python/SQLite reference implementation, not a production server or a replacement for Godot.

## Decisions and provisional balance
- Encounters: signal (48 enemy HP, 9 incoming damage, 40 credits); relic (72, 12, 65); ion cloud (96, 15, 90). One outcome per player/system. Enemy and reward values are server catalog data. No player-selected enemy difficulty or reward. No PvP or territory ownership changes.
- Two fictional utility modules: pulse (16 damage, 12 power), disruptor (25 damage, 20 power). Standard slot/mass/power rules still apply. A fit without a powered combat module cannot start an encounter.
- Attack allocates power to weapons; guard disables weapons to free power for shields; vent also disables shield recharge to cool; withdraw ends the encounter without reward if the drive has power. Overheat shuts down weapons. Shield capacity 24, recharge 8 per powered turn. Turn budget 40. Turns are command-driven trusted lab actions, not real-time network ticks.
- Scout hull 100 HP, industrial hull 160 HP. A defeat leaves 1 HP for emergency travel; starting a new encounter requires at least half the hull HP. Current hull and temperature are persistent. Battle result is a separate immutable historical report once finished. No permanent ship destruction and no enemy territory capture. Repair at an active owned same-system shipyard costs 2 credits per missing HP; no double debit. Damaged hull cannot be refitted as a repair bypass.
- Battle state, reward credit, hull damage and request receipt commit atomically; one active battle per fleet. Travel, refit and repair reject active engagement. Stale revisions, mismatched request payloads and unauthorized identities reject. Legacy fittings lazily receive pristine condition. New structures are additive in the lab.

## Measured scenario
Run `python -m tools.space_combat_demo` and use the local Godot scene. The fixture establishes a colony, develops infrastructure, completes a shipyard and fits a scout through actual lab methods. Three attacks win the signal encounter: 82/100 HP, 40 reward credits, repair costs 36, final 100/100 HP. All 336 automated tests pass, including 21 new checks, concurrent commands/rewards and actual loopback HTTP. See `cycle013-combat.json` and `test-results.txt`.

## Integration / technology
Godot 4 HTTPRequest supports request completion signals, timeouts and body size limits. Reference: https://docs.godotengine.org/en/stable/classes/class_httprequest.html . The new scene uses those facilities, binds only to an explicitly launched local preview, preserves pending request identity and does not resolve simulation locally. No new plugin or paid dependency. Visuals are 2D reference HUD geometry, not finished cinematic space battles. Godot compilation, mobile controls/performance, secure production transport, actual fleet arrival authorization, membership adapter, world merge integration of new tables, and multi-ship inventories remain future work. Lab wallet keys are inherited global-owner keys; evaluate galaxy/account scoping before production.
