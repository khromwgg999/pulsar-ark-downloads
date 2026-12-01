# PulsarArk ENGINEERING 018

Накопительный инженерный пакет циклов 001–018: Python/SQLite-лаборатория и Godot-аддон. Оригинальные проект игры и сервер пока не предоставлены; интеграция и новая APK остаются отдельной работой.

## Текущий цикл 018 — выстрелы одного такта и тактические приказы

**Dune 2000 — основной ориентир наземной RTS; C&C 3: Tiberium Wars и StarCraft II — минимальная целевая планка.** Этот цикл продолжает боевое ядро и управление после реализованной перевозки ресурсов. Измеренного процента готовности игры нет.

Явно выбираемые правила `ruleset=4` собирают законные выстрелы по одному снимку позиций, готовности и видимости, затем применяют суммарный урон и удаляют погибших. Подготовленный ответный выстрел больше не пропадает из-за порядка ID. Одновременная гибель штабов даёт сохранённую ничью без передачи планеты; движение остаётся последовательным и проверяет столкновения.

Новые приказы для одиночного выбора и групп до восьми единиц:

| Приказ | Поведение |
|---|---|
| **Стоп** | Прекращает движение и огонь до другого приказа; помощь сохраняет остановку |
| **Удерживать** | Остаётся на текущей позиции и стреляет по видимым целям в дальности оружия, без преследования |
| **Двигаться с атакой** | Движется к выбранной точке, стреляет по встреченным целям в дальности оружия, продолжает путь и в конце удерживает позицию |

Стоп/удержание добытчика прерывают рейс, сохраняя груз. Движение с атакой доступно вооружённым единицам. Группы получают разные конечные клетки и проходят общую проверку до изменения приказов; сохраняется бюджет 16 команд-юнитов за такт. Повтор запроса не расходует бюджет снова.

Полное авто удерживает зону цели, а для оспаривания видимого защитника может сначала войти на неё обычным движением. Дополнительные бойцы занимают доступные позиции поддержки. Помощь сохраняет все явные приказы и не расходует деньги. Экономика с доставкой, производственные планы, цены и урон сохранены. HUD показывает собственные приказы; чужие приказы не передаются.

**Проверено: 600/600 Python-тестов, 64 новые проверки; Godot 4.7.2 прошёл native headless импорт, загрузку сцен и реальные HTTP-сценарии orbital/RTS v2/cargo v3/tactical orders v4.** Это не подтверждает GPU-рендеринг, внешний вид, FPS или Android.

Основные документы: [изменения и доказательства 018](docs/CYCLE_018.md), [экономика и движение 017](docs/CYCLE_017.md), [целевая RTS](docs/RTS_TARGET_016.md), [собственный мир](docs/WORLD_DIRECTION_016.md).

### Запуск

```bash
python -m tools.operation_demo --ruleset 4 --tick-seconds 1.0
```

В отдельном Godot 4 проекте разместить `godot_addon/pulsarark_visuals` в `addons/`, открыть `operation_preview.tscn` и ввести напечатанный локальный token. Построить генератор → переработку → завод, дожидаясь готовности каждого, затем произвести технику. Выделить единицу или группу: «Стоп» и «Удерживать» действуют сразу, «Двигаться с атакой» требует выбора клетки.

Груз добытчика, ручной возврат к переработке, производственные планы, manual/assist/auto и переключение 2D/3D сохранены. Добыча приносит деньги после фактической разгрузки при питании.

Постоянный бой:

```bash
python -m tools.frontier_demo --db frontier018.db --ruleset 4
python -m tools.frontier_demo --db frontier018.db --resume
```

Первый запуск создаёт только новый файл. Возобновление выполняется после остановки первой сессии и читает версию из сохранения; несовместимый override отклоняется до записи. Правила v1/v2/v3 сохраняются; без явного параметра новый лабораторный бой по-прежнему использует v1.

### Проверка и сценарии

```bash
python -m unittest discover -s tests -v
python -m tools.rts_tactics_demo --output /path/to/new-cycle018-tactics.json
python -m tools.validate_godot_preview --output /path/to/new-validation-directory
```

Выходные пути должны быть новыми. Для native-проверки нужен Godot 4 в PATH или `--godot /path/to/godot`. Сервер двигает время; клиентские команды не задают номер такта, урон или результат.

Доказательства: [полный Python-журнал](test-results.txt), [сценарии и контрольные бои](cycle018-tactics.json), [native-протокол](validation/cycle018/godot-validation018.json). Старые журналы 016/017 сохранены в своих каталогах `validation/`. Синтетические контрольные карты не являются оценкой баланса игры против человека.

Два запуска сценариев дали побайтово одинаковый JSON. В v4 равные разведчики взаимно погибают на такте 9 независимо от ID и порядка добавления; в v3 переименование меняет выжившую сторону. Восемь штатных автоматических матчей закончились без таймаута: 6 побед human на такте 179 и 2 победы android на такте 104, с сохранением ресурса после каждого такта. Оплаченный постоянный бой с ручными приказами точно продолжился после перезапуска и естественно завершился поражением на такте 89; результат и владение зафиксированы однократно.

### Следующая очередь

Размеры зданий, проходимые выходы, общая очередь разгрузки и точки сбора. Затем развитие состава армии, разведки, технологий и клиентского управления. Пока поле остаётся 24×24, имеется четыре типа юнитов и четыре здания; нет полноценной системы видимости с перекрытием стенами, пространственных снарядов, развитых построений и графической приёмки целевой игры.

Направление авторского мира сохраняется. Империя, элита, генерал и мегаструктура — рабочие предложения; вирусный киберразум не отождествляется с независимыми андроидами. **Тёмная галактика отложена до основной игры.**

## Цикл 015 — историческая запись

Paid fleets of 1–8 individually fitted ships, versioned squadron combat with manual orders and tactical autopilot, individual shipyard repair, fuel accounting for the whole fleet and path-aware planetary assistance. Existing one-hull saves, battle receipts and completed reports are retained. See `docs/CYCLE_015.md` for mechanics, compatibility, provisional costs and measured results; `cycle015-squadron.json` is the reproducible scenario output.

Final verification: **433/433 Python tests passed (63 new)**, including actual loopback HTTP requests. The unchanged eight-map RTS comparison improved from five human-side wins to six, retaining all five previous wins; this is a small synthetic fixture set, not a player balance estimate. The persistent conquest fixture still finishes at tick 81. Full log: `test-results.txt`.

Start the squadron preview: `python -m tools.space_combat_demo --ships 3 --port 8766`, then open `space_combat_preview.tscn` in an isolated Godot test project and enter the printed token. Select a ship for an individual order (other ships guard); select Entire fleet for a shared stance. Autopilot and Withdraw act on the whole fleet. `--ships 1` remains the legacy fixture. Reproduce the engineering scenarios with `python -m tools.squadron_demo`.

Godot 4.7.2 native **headless** import, all seven scripts, six scenes and the live orbital HUD-to-Python command flow passed. GPU shader compilation, rendered visuals, Android export/device performance and production integration remain unverified. Evidence: `validation/godot-validation015.json` and accompanying logs. Earlier cycle sections below are historical records; their old “Godot unavailable” statements describe those earlier cycles.

Reproduce native validation: `python -m tools.validate_godot_preview --output /path/to/new-validation-directory` (Godot 4 on PATH, or pass `--godot /path/to/godot`). It creates a disposable test project, imports the addon, loads scenes and exercises the real HTTP workflow.

## Run verification

Python 3.10+ standard library for all automated tests: `python -m unittest discover -s tests -v`. AOI benchmark: `python -m tools.benchmark_aoi`. Regenerate the offline map catalog: `python -m tools.export_demo_catalog`. Optional asset regeneration requires numpy, trimesh, and Pillow (`python tools/build_ark_assets.py`). APK inventory: `python tools/apk_inspect.py path/to/pulsar-ark-1.6.3.apk`; optional `--extract-assets new-directory`, `--expected-sha256` when a trusted hash exists. No actual APK was available for local inspection.

## Cycle 003 modules

- `universe`: versioned, stable, synthetic systems/planets and discoveries, independent of generator call order. Map coordinates and star/planet distributions are provisional gameplay parameters, not astronomical catalog data. Radial bands do not overlap in the test sample, but long-term N-body stability is not modeled.
- `orbits`: bounded two-body Kepler solver (metres/seconds/kg), analytical period, ellipse-plane positions. Not a complete relativistic physics or N-body engine.
- `navigation`: directed, positive-cost shortest paths with optional server-known authorized nodes; travel validation and route consumption remain integration work.
- `replication`: same-player/galaxy delta scopes, authorization filtering, spatial grid, removal on lost visibility, bounded snapshot count. No actual transport, session token binding, packet loss handling, client interpolation, or per-peer acknowledgment. Use only on trusted server side.
- `economy`: integer bounded balances, atomic resource transfers, request identity binding, concurrent retry protection. Trusted internal API; not a public mint or authentication endpoint.
- `revision`: additive SQLite triggers and monotonic registry revisions detect ABA changes in seats/rules. Advisory preflight only. No actual galaxy merge; production requires fenced transaction, migration policy, data maps and restore validation.
- `production`: server-owned recipes, input debit, persisted output snapshot, completion time, queue cap, exactly-once claim. Cancellation/refund and final balance policy not selected.
- `exploration`: immutable world generation version, first discovery uniqueness, personal journals and repeat protection. Sensor/ownership/travel validation must occur in the actual game before these internal calls.

## Visuals

See `godot_addon/pulsarark_visuals/README.md`. Nine shader resources, six isolated Godot scenes, nine original GLB proxy models, a texture and deterministic preview catalog. Cycle 015 adds native headless validation; GPU rendering, production graphics and performance remain unverified.

## Results and limitations

See `test-results.txt`, `aoi-benchmark.json`, `asset-validation.json`, `docs/CYCLE_003.md`, `docs/RESEARCH_LOG.md` and `docs/BLOCKERS.md`. All experimental algorithms use the existing lab interfaces; they are not an approved replacement backend. No paid services, release publishing, automation scheduling or production data access. Original game integration requires the editable `project.godot` tree and existing server code.

## Cycle 004
- `fleet`: transactional launch/arrival, directed authorized routes, server-clock completion, idempotent retries, persistent travel and atomic fuel accounting. Fuel = ceil(route milliseconds / 1000) is a provisional gameplay rule.
- `research`: bounded DAG, prerequisite validation, scoped progression, resource debits and server-clock research completion. Technologies use versioned IDs, sample costs are provisional.
- `merge_rehearsal`: copies the local lab registry read-only into an in-memory backup, checks fingerprint/revisions and compatibility within one scratch transaction, moves seat records, checks integrity, and rolls back. Never changes the source. It does not merge fleets, research, wallets, or other game data.
- Atomic schema installation fixes the implicit-commit behavior of SQLite executescript. Previous connection-leak warnings in the direct-SQL test fixtures were corrected.

Run all 158 tests using the command above. The full ZIP includes the existing visual assets. No Godot compilation, Android APK build, live migration, actual network load test or PulsarArk Supabase deployment was performed. Both fleet and research accept server-resolved identity and world scope; they are internal reference implementations, not public endpoints. Global resource wallets inherit the prior lab data model and require alignment with the actual game before deployment.

## Cycle 005
- New owner rules: at least 300 distinct star systems per galaxy; merge window at 30–60 elapsed days, with compatibility/capacity checks. See `docs/CYCLE_005.md` for interpretation and limitations.
- `lifecycle`: atomic provisioning, server launch timestamps, ranked merge candidates, policy-aware scratch rehearsal. `exploration`: minimum size and explicit append-only expansion without changing existing IDs.
- Preview now contains 300 systems instead of 256, retaining old IDs.
- 184 local tests passed. No live merge or Godot compilation.

## Cycles 006–007
- Four first cycle-006 prototypes (AI, materials, quests, micro-RTS) are retained. The failing AI progression check was fixed in cycle 007.
- New modules: `ship_systems`, `celestial_profiles`, `expeditions`, `planetary_operations`. See `docs/CYCLE_007.md` for design, source links, integration and limitations.
- Local command preview: `python -m tools.operation_demo --tick-seconds 1.0`. In a separate Godot 4 test project, copy `godot_addon/pulsarark_visuals` into `addons/`, import and open `operation_preview.tscn`; copy printed token, Connect, build and train. Toggle 2D/3D view. Requires desktop loopback; not an Android deployment. `celestial_gallery.tscn` displays the 12 example profiles. Godot not available in the lab, so native UI/scene/shader compilation remains unverified.
- Original procedural geometry generator: `python -m tools.build_operation_assets` (optional NumPy/trimesh).
- Full suite: `python -m unittest discover -s tests -v`. 221 tests passed, including a real localhost HTTP round-trip; no live server/production Supabase/Godot runtime tests.

## Cycle 008 — connected frontier simulation
- `frontier`, `battle_state`: persistent android territories, director offers, diplomacy/trade, founding colonies, validated persistent battles with atomic conquest settlement and ongoing colony income. See `docs/CYCLE_008.md` and `cycle008-simulation.json`. This lab handles known sites in the initial 300 systems only; additional regions, live identity/seat/fleet authority and merges require integration.
- Start a fresh persistent desktop demo: `python -m tools.frontier_demo --db frontier-preview.db`. It creates a local fixture, begins one operation and prints the token. Use the same `operation_preview.tscn` in a separate Godot 4 test project as before. Resume manually with `python -m tools.frontier_demo --db frontier-preview.db --resume`. Never use a production DB. Existing in-memory `tools.operation_demo` remains compatible. UI not compiled in Godot; HTTP commands, retry and restore tested.
- No production source, APK, Supabase database or release changed.

## Cycle 009 — controlled android expansion and colony infrastructure
- `android_policy`: per-style totals (2 colonies, or 3 for expansionists), shared world budget of twice the android population, 12-tick cooldown, at most one new AI colony per world tick. Starting colonies count toward the limit. No confiscation/deletion of existing above-cap territories; existing saves stop further expansion until eligible. Logical ticks are not days. Limits are experimental balance choices in response to owner request, not final production values.
- `frontier`: persistent infrastructure levels 0–3, resource costs and income bonuses, preserved on conquest. The trusted human upgrade method is idempotent and owner-checked. AI does not colonize protected systems or targets of unexpired player colonization offers; cannot upgrade a site during an active battle. No UI command for human upgrades yet. Androids continue research and fleet growth with a smaller territorial footprint.
- `living_world`: old standalone AI prototype uses the same per-style cap and expansion interval; world-wide coordination belongs to `frontier` only.
- `tools/benchmark_colonies.py` / `cycle009-balance.json`: reproducible synthetic comparison, fixed inputs, 300 systems, 12 AI and one human. New/old total AI colonies at tick 60: 16/53; tick 360: 24/96. Earlier cycle-008 report used a different deterministic galaxy identifier and recorded 55 at tick 60. All 256 tests passed. No live server, APK or production data changed.

## Cycle 010 — diplomatic civilizations and planetary terrain
- `diplomacy`: stable android names/traits, four archetype-specific supply contracts, atomic delivery and trust rewards, bounded repeat cooldown, persistent nonaggression agreements, rotating android peer meetings, limited relief transfers and rivalries. Player overview includes only discovered contacts and their public relationship graph. Active pacts block new planetary operations, even from a previously issued offer. No AI-initiated human attacks or AI-vs-AI wars implemented.
- `planetary_terrain`: four terrain variants for rocky and icy bodies, stable planet-based generation, mirrored obstacles and connectivity validation. Existing checkpoint layouts are unchanged. Godot 2D and 3D preview code displays matching biome palettes; native execution remains unverified.
- `python -m tools.diplomacy_demo` runs a reproducible 360-tick isolated scenario. `cycle010-diplomacy.json` records results. 24 AI colonies, 22 active peer pacts, nine rival pairs, 22 resource relief events at turn 360; no protected systems colonized by androids. Logical ticks are not real days.
- 275 automated tests passed (19 new). Original game and real server unchanged.


## Cycle 011 — specialized colonies, story and tactical groups
- `colony_specialization`: industry, science and logistics outputs, ownership and level gating, persistent roles after conquest, idempotent costs, capped income; AI receives roles at level 2 and a small non-expansion cost incentive. No increase of colony limits.
- `story`: five authored chapters of «За горизонтом ковчега», peaceful or RTS branch, persistent authoritative progression and one-time reward. `python -m tools.story_demo` runs the full peaceful route and 360-tick colony simulation in a temporary DB.
- `tactical_groups`: atomic commands for up to 8 owned units, distinct formation cells and visible-target attacks; shared 16-unit tick budget, old checkpoint format. Both local preview adapters accept groups; desktop Godot preview adds tap selection, clear, scroll and 2D/3D markers.
- 297 local tests passed, including 22 new ones. `docs/CYCLE_011.md` / `cycle011-story.json` describe decisions, measured results and blockers. Original Godot project, real server, production database and released APK unchanged. Godot UI not compiled or profiled.

## Cycle 012 — orbital stations, fleet fitting and field repair
- `orbital_stations`: one station slot per developed colony, observation/logistics/shipyard variants, atomic ore and credit charges, persisted construction and bounded production. A station follows its planet, activation/output are suspended during active battles. No automatic AI station building or additional territorial expansion.
- `fleet_fitting`: server catalogue, fit validation, active owned shipyard and same-system fleet, no refit during travel, revision fencing, persisted configuration and test telemetry. Construct `Frontier` before using this service. One reference fit per fleet; not individual ships, physical docking or full inventory. Entire new fit is charged, no resale/refund yet.
- RTS repair: harvesters can restore up to 24 HP to a friendly mobile unit within two cells for 12 battle credits with a six-tick cooldown. Requires power; persisted cooldown, old checkpoints remain readable. Human preview supports selection and repair, with 2D health bars and selection status. AI does not use this new ability yet.
- Three new original GLB reference assets and `station_gallery.tscn` in the Godot addon. Regenerate with `python -m tools.build_station_assets` (numpy/trimesh). Import/compile and mobile performance unverified.
- Tests: `python -m unittest discover -s tests -v`. See `docs/CYCLE_012.md` for provisional balance, limitations and research. No production changes.

## Cycle 013 — persistent orbital PvE
- `fleet_condition` / `space_combat`: one bounded encounter per player and discovered anomaly system, persisted hull damage, shields and thermal state, server-catalog attack modules and stances (attack, guard, vent, withdraw). Power-starved fittings cannot start combat. Overheat disables weapons until cooldown; damage persists and defeat preserves a minimal hull for travel. Rewards, damage, request receipts and battle history commit in one transaction.
- `fleet` / `fleet_fitting`: active combat locks travel and refitting; damaged hulls must be repaired first. Server-owned local shipyard validates repair and charges 2 credits per missing HP. Legacy fittings without condition records default to intact hulls; no rewrite of earlier saves. Completed battle reports stay frozen after repair/refit.
- Local disposable preview: `python -m tools.space_combat_demo --port 8766`. Import the addon into a separate Godot 4 test project, open `space_combat_preview.tscn` and enter the printed token. The scene sends only commands, maintains revision and request ID on retries, and displays real server-returned hull, shields and heat. No production DB argument or external network binding. Godot not installed; HUD script is not compiled/rendered here.
- `python -m unittest discover -s tests -v`: 336 local tests passed, including 21 new tests and actual loopback HTTP exchanges. See `docs/CYCLE_013.md` and `cycle013-combat.json` for decisions and results. Three experimental encounter profiles; no fleet inventory, PvP, spatial combat simulation, real-time combat clock or Android build.

## Cycle 014 — manual, automatic and assisted combat
- `space_combat`: single pure turn projection shared by player and AI; `auto` applies 1–8 ordinary turns atomically, records selected stances and stops on victory/defeat/withdrawal. Manual can resume at the next revision. Three configurable prototype policies; no second damage formula, offline automation or reward multiplier. Older manual receipts still work. Loopback preview adds strategy, one-step, eight-step and continuous one-step playback with Take control. The latter is a foreground client timer, not a background server job; stop takes effect after the in-flight turn.
- `planetary_autopilot` and `Frontier.set_battle_control`: manual, idle-unit assistance (no spending or replacing existing orders), or full automatic construction, production, repair and tactical orders. Persistent control state; old saves default manual. No client-controlled tick; human order budget shared. Existing 400-tick operation limit and ownership settlement remain unchanged. Both RTS preview servers expose controls. Full auto is not guaranteed to win; manual control resumes with the existing units, orders and resources. Existing orders can be replaced manually.
- Local examples: `python -m tools.space_combat_demo --port 8766`; `python -m tools.frontier_demo --db frontier-preview.db`; `python -m tools.combat_control_demo`. See `docs/CYCLE_014.md` / `cycle014-control.json`. Tests: `python -m unittest discover -s tests -v`. Godot desktop preview scripts modified but not compiled or profiled; actual game, production server and APK remain unchanged.
