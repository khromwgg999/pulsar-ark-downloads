# PulsarArk isolated Godot 4 visual previews

## Current RTS preview and validation (cycle 019)

Run `python -m tools.operation_demo --ruleset 5 --tick-seconds 1.0` from the packet root. Open `operation_preview.tscn` in a separate Godot 4 project and connect using the printed local token. Complete generator → refinery → factory before producing units. A valid example uses anchors (0,1), (0,3), (3,0), respectively. The catalogue supplies prices, prerequisites, footprints and command capabilities.

Buildings use their actual 2D/3D footprint: HQ2×2, generator1×1, refinery2×2, factory3×2. Select or target any occupied building cell. A construction ghost shows the selected building's area; placement is validated when the command is submitted. Rotation is not implemented.

Select an owned completed factory and use **Точка сбора** followed by a destination, or **Сбросить точку**. New armed units receive Attack-move and new harvesters Move. Existing orders are preserved. The panel and 2D/3D marker show the current policy; a blocked production exit leaves the paid queue waiting at zero. Exits for a rally must have a known static route to its destination.

Select an owned refinery to see its single service slot, queue, head, progress and power. A loaded harvester shows its queue position. **Вернуть груз** accepts any cell of the refinery. Unloading pays once after two powered service ticks; a waiting carrier retains its cargo. Foreign queues, cargo and rally policies are not exposed.

Stop/Hold/Attack-move, groups, own-order display, manual/assist/auto and 2D/3D remain available. Assist preserves explicit orders and does not spend credits. Legacy v1–v4 responses keep single-cell rendering and hide the new base-service controls; their own tactical/logistics capabilities are retained.

Persistent preview: `python -m tools.frontier_demo --db frontier019.db --ruleset 5`. Stop before resuming with `--resume`; omit ruleset override to keep saved rules. No original game or production database is used.

Native validation: `python -m tools.validate_godot_preview --output /path/to/new-validation-directory`. It imports the addon, loads seven scripts/nine shader resources, instantiates six scenes and runs live orbital, RTSv2, cargov3, tacticalv4 and basev5 HTTP flows. The new base scenario pays for its buildings and two harvesters, mines real cargo and observes a real shared queue. Its final terminal-button gate is explicitly a presentation-only fixture. Evidence and exact source hashes are in `validation/cycle019/` at the packet root.

Headless checks do not establish rendered appearance, GPU shader compilation, frame rate, mobile layout or Android readiness. See `docs/CYCLE_019.md` and `docs/RTS_TARGET_016.md`; wider army, reconnaissance, traffic handling and client work remain open.

## Cycle 015 validation and squadron preview (historical)

Godot `4.7.2.stable.official.ed1daf0bf` successfully imported the whole addon (9 GLB, 1 PNG), loaded all 7 GDScript and 9 shader resources, instantiated all 6 scenes and ran their `_ready` callbacks. A live native HUD-to-Python HTTP check exercised a three-ship fleet, selected-ship attack, automatic/manual switching, victory and selected repair. The original orbital HUD had a type-inference error; it is corrected in this cycle. Logs and source hashes are in `validation/` at the packet root.

These were headless checks with a dummy renderer: shader resource loading is not GPU shader compilation. Rendered appearance, mobile layout, FPS, Android export and physical device testing are still pending. Statements about unavailable Godot in the historical sections below describe earlier cycles.

Run `python -m tools.space_combat_demo --ships 3 --port 8766`, copy this addon into a separate Godot test project's `addons/` directory, import it, and open `space_combat_preview.tscn`. Enter the printed token and connect. Ship cards show current hull, heat and combat shields. Select a ship to issue an individual Attack/Guard/Vent order; all other active ships guard that turn. “Entire fleet” applies the stance to all active ships. Autopilot and Withdraw always control the fleet; Take control stops further automatic requests after the in-flight turn. Select a damaged ship after combat for shipyard repair. `--ships 1` keeps the earlier single-ship fixture; `--ships 2` through `8` use an ion-cloud encounter. The local database is disposable.

This addon directory is an experimental supplement, not the original game. Copy `godot_addon/pulsarark_visuals` into the original project's `res://addons/pulsarark_visuals/` on an isolated branch; preserve existing visuals. Import the directory with the project's pinned Godot version. Open `visual_preview.tscn` and run the current scene; it assembles a planet, atmosphere, rings, rotating pulsar, 2.5D nebula, and an original procedural ARK-01 mesh. Mouse drag or first touch drag rotates the camera; mouse wheel zooms. Distance-based LOD switching is intentionally illustrative; adapt thresholds to the actual game's units. Open `galaxy_preview.tscn` for a 300-system synthetic MultiMesh preview. No gameplay or server connections are used.

Five shader candidates include the two cycle-002 shaders plus pulsar surface, rings, and texture-backed nebula layers. These are stylized approximations, not scientifically accurate optical simulations. Use actual mobile GPU profiling before integration. No Godot executable available here: no engine import, GDScript parse, shader compile, screenshot, FPS, or Android build test has been performed. Python static checks verify the included file references, catalog and binary geometry only.

Original generated ARK-01 proxy has two GLB levels of detail (2,224 and 520 triangles), five material groups, physically based material parameters, and a synthetic RGBA nebula mask. Assets are original procedural geometry/textures, no borrowed IP. No rig, detailed UV atlas, interior, animation clips, collision bodies or finalized art. See `assets/asset_manifest.json`. Generate using `python tools/build_ark_assets.py` from the package root (requires numpy, trimesh, Pillow). Preview catalog can be regenerated with `python -m tools.export_demo_catalog`. Keep these assets separate from existing ark designs until a real visual comparison is possible.

## Cycle 007
`celestial_gallery.tscn`: 12 profile examples, nine total shared shader files. `operation_preview.tscn`: real command HUD with 2D/3D toggle using local demo HTTP; the renderer never decides combat. Copy the whole folder into `res://addons/pulsarark_visuals/`. Run Python server manually from the engineering root. Four new original GLBs in assets/, including an observatory for future use; no native Godot import/render verification. No external assets.


Cycle 011: Toggle group selection, tap up to eight own mobile units in either view, then a free tile or visible hostile target. Group movement assigns separate destination cells; group attack requires combat-capable members. Clear selection or toggle back to single-unit mode for production/harvest. The persistent preview enforces shared tick budget, request IDs and revision. Both local adapters accept group commands. No native Godot execution has been verified here.

### Cycle 012
Open `station_gallery.tscn` in an isolated Godot 4 test project after importing the addon. Three new original GLB station reference meshes are displayed with rotating anchors and labels. For RTS repair, select a harvester, choose Repair, tap a damaged friendly mobile unit within two cells. The server validates price, range, power and cooldown. Godot scenes and script changes have not been run in the engine.

### Cycle 013
`space_combat_preview.tscn` is a desktop-only space combat HUD. Start `python -m tools.space_combat_demo --port 8766` in the package root; paste the printed token, connect and use Attack, Guard, Vent, Withdraw. After the battle, Shipyard repair updates current hull condition while keeping the result snapshot. Retry sends the same pending request ID after connection uncertainty. Server fixture is disposable, no production state. Scene references and HTTP backend tested; Godot compilation and rendering not verified.
