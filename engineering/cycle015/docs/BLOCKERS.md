# Блокеры и ближайшие работы

| ID | Приоритет | Статус | Задача / критерий снятия |
|---|---|---|---|
| PA-001 | P0 | Блокер | Исходники не доступны. Найти фактическую папку с project.godot и Git, получить архив или доступ к source-репозиторию. Исторический локальный путь сохранён у владельца; не публиковать его. Не публиковать секреты и ключи. |
| PA-002 | P0 | Частично снят в 015 | Godot 4.7.2 CLI доступен; аддон импортирован, 7 скриптов загружены, 6 сцен созданы, orbital HUD проверен с Python по HTTP. Версия оригинального проекта, GPU-рендеринг, Android и реальные устройства пока не проверены. |
| PA-003 | P0 | Эксперимент | Перенести лимит 100 и транзакционные проверки в существующий сервер и БД; подтвердить безопасность на действующем стеке. |
| PA-004 | P0 | Частично | Разработать полный миграционный dry-run, идентификаторы, экономические инварианты, восстановление и блокировку устаревшего авторитета. Текущий preflight проверяет только известные ограничения. |
| PA-005 | P1 | Эксперимент | Сверить координаты игры, провести тесты Godot float32 и переполнения int64, затем профилировать floating origin. |
| PA-006 | P1 | Запланировано | Вертикальный срез визуализации: планета, атмосфера, звёздное поле, камера; подготовить профили Mobile/Compatibility после проверки текущего renderer. |
| PA-007 | P1 | Запланировано | Серверные нагрузочные сценарии 1/10/25/50/75/100 активных клиентов; отдельно измерить tick time, CPU/RAM, RTT, сохранения. |
| PA-008 | P1 | Запланировано | Исследовать существующие игровой цикл, экспедиции, экономику, колонии и флот; выбрать один вертикальный срез вместо параллельной переработки всех систем. |

## Проверка GitHub
Доступен `khromwgg999/pulsar-ark-downloads`, ветка main, b59bfa12df0eb40a66ce51de06a09deab7aa9d0b — Initialize binary release repository. API contents вернул пустой список. Исходный репозиторий не найден среди проверенных результатов. Не изменён. Версия 1.6.3 APK — исторический ориентир, не актуальная проверенная сборка.

## Cycle 002
- Source repository remains unavailable; the public downloads repo has only binary releases in its default branch. The APK download failed (network/URL access). Inspect tool tested using synthetic ZIPs only.
- Godot executable and physical Android test device are unavailable: shader compilation, import, rendering, FPS and thermals unverified.
- Merge fingerprint catches state mismatch but not ABA; use a monotonic revision + server fencing in production. No live merge performed.

## Cycle 003 additions
- P0: original editable Godot and server source still unavailable. Need repository tree, version and baseline builds. Download repository's main branch remains unchanged. Experimental code not yet integrated.
- P0: registry revision lab detects ABA, but real merge needs approved inactivity/return policy, actual data mappings, epoch fencing, transactional execution and tested restore. No production migration is run.
- P0: real auth/ownership/transport validation and 100-client network load tests unavailable. AOI benchmark is synthetic computation only.
- P1: Godot preview GDScript and five shaders require engine import/compilation and Android performance/device screenshots. New GLB proxies require authored art, UV/rig/animation/physical setup, and LOD integration decisions.
- P1: generated worlds and recipe economics need design/balance review and compatibility testing with existing saves; no live rules changed.

## Cycle 004
- Seat-only merge rehearsal completed on a read-only backup and rolled back. Full game-data migration and live server authority switching remain blocked.
- Fleet and technology reference modules pass local tests, but authoritative session binding, world membership, actual game ability integration and resource wallet scope require the original backend. No changes to unrelated Supabase projects.

## Cycle 005
- PA-004: age/size/capacity-aware preflight and scratch seat rehearsal implemented. Full map preservation, coordinate conflicts, economic migration, persistent authority fencing and repeated-merge scheduling still require the real backend. Do not execute live migration.
- PA-001/002: original sources and Godot still unavailable. Need verified launch timestamps and real catalog metadata before importing legacy worlds.

## Cycle 010
- Diplomacy and planetary terrain are implemented in the isolated lab. Real identity/communications/fleet authorization, production save migrations, a dedicated diplomacy UI, AI-vs-AI warfare, and native Godot compilation are not complete. The original source and actual server are still required.

Cycle 013 adds persistent space PvE tables and a desktop scene. Production integration requires the original project and backend, existing authoritative account/seat and arrival checks, complete world migration rules for encounters/fleet condition/request receipts, and actual Godot compilation/Android/network tests. No production changes.

## Cycle 015 — текущий статус

- Закрыта лабораторная часть многокорабельного состава: до 8 оплаченных корпусов, независимое оснащение и повреждения, бой v2, общий расход топлива и ремонт выбранного корабля. Старые записи сохранены. Ещё нет разделения/объединения эскадр, очереди постройки кораблей, пространственного боя и PvP.
- Тактический ИИ использует ограниченный поиск приказов для эскадры и видимые маршруты для наземных войск. Это воспроизводимая эвристика, не гарантия оптимального боя. Экспансия андроидов и человеческие места не менялись.
- PA-002 частично снят фактическим native headless запуском. Полные логи и точные hashes в `validation/`. Dummy renderer не проверяет GPU-шейдеры, картинку или FPS. Старые записи выше о недоступном Godot — история прежней среды.
- PA-001 и интеграция с действующей игрой остаются блокерами: оригинальные `project.godot`, сервер, авторизация, сохранения и целевая версия движка не предоставлены. Этот пакет не является обновлением APK.
