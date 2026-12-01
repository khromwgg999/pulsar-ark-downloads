# Cycle 012 — orbital development and tactical support

Goal: more depth without expanding android territory or requiring additional worlds. The approved 300+ star systems, 100 human places, 30–60 day merge window and previous android limits remain intact.

## Provisional balance
| Station | Ore | Credits | Build ticks | Benefit |
|---|---:|---:|---:|---|
| Observatory | 140 | 80 | 6 | 3 scientific data per world tick |
| Logistics hub | 160 | 100 | 8 | 3 fuel per world tick |
| Shipyard | 220 | 120 | 10 | Own same-system stationary fleet refits |

Minimum infrastructure level 2, one orbital slot per colony. The original owner pays; the installation remains tied to the planet. An active battle suspends activation, output and shipyard access; the absolute deadline continues to elapse, so a pending installation can activate after settlement. No backfill of missed output. Retries return recorded command receipts; read current state separately. Shipyard refit uses the existing versioned catalogue and economy transaction. Current fitting model charges the entire replacement configuration and has no refunds, physical docking, individual ship inventory or actual travel modifiers. Only human stations are built by the current API; androids' existing progression remains unchanged.

Field repair: harvester, two cells Manhattan radius, 24 HP capped by class maximum, 12 tactical credits, six tactical ticks cooldown, valid friendly mobile target and power required. No real-world weapon modeling. Separate cooldown from action timer; ability is included in the existing command/revision budget. Old checkpoint with no cooldown field remains valid. Human can use repair via local preview; AI repair and additional abilities are future work.

## Research and integration
- X4 manual: https://wiki.egosoft.com/X4%20Foundations%20Wiki/Manual%20and%20Guides/X4%3A%20Foundations%20Manual/Purchasing%20And%20Upgrading%20Ships/ — functional ship service infrastructure inspires our station role. No assets, UI or code copied. Our laboratory checks system location, not actual docking.
- Godot stable 3D import: https://docs.godotengine.org/en/stable/tutorials/assets_pipeline/importing_3d_scenes/available_formats.html — glTF/GLB is recommended for import. New models are original geometry with four PBR surfaces, no authored UV atlas. Godot editor and real game source not available; native scene, shader, mobile profile and APK unverified.

Verification: previous 297 tests passed after implementation; 17 targeted tests passed before asset validation. Final combined test output recorded in test-results.txt. See station_assets.json for measured GLB triangle counts. SQLite is the local reference lab, not a decision to replace the production backend. No live migration, external service, published APK or main-branch change.
