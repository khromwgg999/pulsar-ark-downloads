# Исследовательский журнал — цикл 001

## Godot: сетевой контур
Источник: https://docs.godotengine.org/en/stable/tutorials/networking/high_level_multiplayer.html

Решение-кандидат: клиент передаёт намерение, сервер проверяет полномочия, параметры, частоту и состояние. Godot MultiplayerAPI/ENet не заменяет авторизацию приложения. Выбор транспорта и версия движка зависят от найденного исходного кода. Не считать сервер отдельным человеческим игроком. Отдельно проверять 100 мест и 100 активных подключений.

## SQLite: экспериментальная проверка инвариантов
Источник: https://www.sqlite.org/lang_transaction.html

BEGIN IMMEDIATE получает возможность записи до чтения счётчика; второй писатель ожидает или получает SQLITE_BUSY. Для лабораторного single-database сценария это позволяет сериализовать резервирование. Триггеры ограничивают обычные INSERT/UPDATE. Для production нужны фактическая БД, границы прав доступа, отказоустойчивость, повтор операций, мониторинг блокировок и тесты конкуренции. Не переносить SQLite вслепую.

## Godot: масштаб пространства
Источники:
- https://docs.godotengine.org/en/stable/tutorials/physics/large_world_coordinates.html
- https://docs.godotengine.org/en/stable/tutorials/performance/optimizing_3d_performance.html

Кандидат: глобальная координата как сектор плюс локальное смещение; вычислять локальную разность до преобразования в вектор визуальной сцены. Double-precision сборки требуют дополнительной памяти и CPU, а совместимость расширений отличается. Для Android сначала проверить обычную точность и локальную систему координат. Выбранные в лаборатории масштаб и границы не являются дизайном реальной игровой вселенной. Нужен замер кадра и стабильности физики на реальном устройстве.

## Графические исследования: следующая проверка
Сравнить атмосферы и силуэты кораблей по Mass Effect и Halo; для галактической композиции Homeworld, для научной визуализации SpaceEngine. Не копировать конкретные ассеты. В этом цикле исследование этих игр и научная база ещё не проведены.

## Cycle 002 — Android export and graphics
- https://docs.godotengine.org/en/stable/tutorials/platform/android/android_library.html — Godot Android export stores project files in assets; APK is not guaranteed to include editor source or server code.
- https://docs.godotengine.org/en/stable/tutorials/export/exporting_pcks.html — pack/patch data export requires compatible project and runtime.
- https://docs.godotengine.org/en/latest/tutorials/shaders/shader_reference/spatial_shader.html — Godot spatial shader built-ins and render modes; actual project version still unverified.

## Cycle 003 research (2026-12-01)
- Godot stable Large world coordinates: https://docs.godotengine.org/en/stable/tutorials/physics/large_world_coordinates.html — precision deteriorates with distance; avoid unverified double-precision rebuild by keeping local frame and versioned global world state. No engine switch.
- Godot stable high-level multiplayer: https://docs.godotengine.org/en/stable/tutorials/networking/high_level_multiplayer.html — existing multiplayer API offers multiple transports and dedicated-server considerations; do not bind prototype directly to untrusted clients.
- Godot stable MultiMesh: https://docs.godotengine.org/en/stable/classes/class_multimesh.html — color/format flags must be set before allocating instances; preview uses per-instance color and transform with unshaded material.
- Godot stable 3D import: https://docs.godotengine.org/en/stable/tutorials/assets_pipeline/importing_3d_scenes/available_formats.html — glTF/GLB supported; chose original generated GLBs instead of image-only models. Native import remains unverified.
- Godot spatial shaders: https://docs.godotengine.org/en/latest/tutorials/shaders/shader_reference/spatial_shader.html — documented render modes inform shader candidates; actual installed Godot version must be established before use.
- Godot 3D performance: https://docs.godotengine.org/en/stable/tutorials/performance/optimizing_3d_performance.html — mobile geometry/shader costs and scene complexity require profiling. Test small independent assets before replacement.

## Cycle 011
- Godot stable touch input: https://docs.godotengine.org/en/stable/classes/class_inputeventscreentouch.html . Chose explicit tap selection rather than depending on long-press APIs. The actual engine version and Android gesture behavior still need native verification.
- Existing research and fleet reference modules: integrated science `data` and logistics `fuel` through trusted resource balances and actual research/launch methods. No new external dependency or license burden.

## Cycle 013
- Godot stable HTTPRequest reference: https://docs.godotengine.org/en/stable/classes/class_httprequest.html — request_completed signal, timeout, redirect and body size settings; reuse local loopback preview infrastructure. No external plugin installed. Actual Godot engine unavailable.
