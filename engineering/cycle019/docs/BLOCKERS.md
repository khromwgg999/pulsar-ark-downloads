# Блокеры и ближайшие работы

| ID | Приоритет | Статус | Задача / критерий снятия |
|---|---|---|---|
| PA-001 | P0 | Блокер | Исходники не доступны. Найти фактическую папку с project.godot и Git, получить архив или доступ к source-репозиторию. Исторический локальный путь сохранён у владельца; не публиковать его. Не публиковать секреты и ключи. |
| PA-002 | P0 | Частично снят в 015–019 | Godot 4.7.2 CLI доступен; аддон импортирован, 7 скриптов загружены, 6 сцен созданы, orbital и RTS v2/v3/v4/v5 HUD проверены с Python по HTTP, включая груз, тактические приказы, размеры зданий, точки сбора и общую очередь разгрузки. Версия оригинального проекта, GPU-рендеринг, Android и реальные устройства пока не проверены. |
| PA-003 | P0 | Эксперимент | Перенести лимит 100 и транзакционные проверки в существующий сервер и БД; подтвердить безопасность на действующем стеке. |
| PA-004 | P0 | Частично | Разработать полный миграционный dry-run, идентификаторы, экономические инварианты, восстановление и блокировку устаревшего авторитета. Текущий preflight проверяет только известные ограничения. |
| PA-005 | P1 | Эксперимент | Сверить координаты игры, провести тесты Godot float32 и переполнения int64, затем профилировать floating origin. |
| PA-006 | P1 | Запланировано | Вертикальный срез визуализации: планета, атмосфера, звёздное поле, камера; подготовить профили Mobile/Compatibility после проверки текущего renderer. |
| PA-007 | P1 | Запланировано | Серверные нагрузочные сценарии 1/10/25/50/75/100 активных клиентов; отдельно измерить tick time, CPU/RAM, RTT, сохранения. |
| PA-008 | P1 | Запланировано | Исследовать существующие игровой цикл, экспедиции, экономику, колонии и флот; выбрать один вертикальный срез вместо параллельной переработки всех систем. |
| PA-009 | P0 | Текущий продуктовый приоритет | Полноценная наземная RTS по направлению Dune 2000 и целевой планке C&C 3/StarCraft II. Закрыть экономику с доставкой, базу, состав армии, управление, ИИ и клиентскую приёмку; критерии в RTS_TARGET_016.md. В v3 добавлены груз, доставка, сохранение рейса и план производства; размеры зданий, основные приказы и клиентская приёмка ещё открыты. |
| PA-010 | Отложен | После основной игры | Тёмная галактика как большой опасный регион исследования. Сейчас только выбранные сюжетные следы; карта, генератор, фарм-экономика и полная кампания не разрабатываются. |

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

## Cycle 015 — историческая запись

- Закрыта лабораторная часть многокорабельного состава: до 8 оплаченных корпусов, независимое оснащение и повреждения, бой v2, общий расход топлива и ремонт выбранного корабля. Старые записи сохранены. Ещё нет разделения/объединения эскадр, очереди постройки кораблей, пространственного боя и PvP.
- Тактический ИИ использует ограниченный поиск приказов для эскадры и видимые маршруты для наземных войск. Это воспроизводимая эвристика, не гарантия оптимального боя. Экспансия андроидов и человеческие места не менялись.
- PA-002 частично снят фактическим native headless запуском. Полные логи и точные hashes в `validation/`. Dummy renderer не проверяет GPU-шейдеры, картинку или FPS. Старые записи выше о недоступном Godot — история прежней среды.
- PA-001 и интеграция с действующей игрой остаются блокерами: оригинальные `project.godot`, сервер, авторизация, сохранения и целевая версия движка не предоставлены. Этот пакет не является обновлением APK.

## Цикл 016 — историческая очередность

- Наземная RTS имеет приоритет перед продолжением разделения флотов и очередей кораблей. Введены явно выбираемые правила v2 с ролями, уроном по защите, зависимостями и готовностью строительства; прежние checkpoints сохраняют старые правила. Это не завершает этап экономики и базы.
- Следующая практическая работа — груз добытчика, физическая доставка и разгрузка, восстановление сорванной добычи, размеры зданий и проходимые выходы. Затем приказы и расширение состава армии. Состояния должны быть понятны в Godot и доступны ручному/автоматическому управлению.
- Художественное направление закреплено в WORLD_DIRECTION_016.md. Империя, элита, генерал и мегаструктура — рабочие предложения. Независимые андроиды не отождествляются с вирусным киберразумом; редкие следы Тёмной галактики не означают разработку её региона.
- PA-001, реальный сервер, GPU и Android-приёмка остаются открытыми. Проверка аддона без графического вывода подтверждает только загружаемость и проверенный поток команд; точные результаты 016 находятся в CYCLE_016.md и validation/cycle016/.


## Цикл 017 — историческая очередность

- Реализована лабораторная перевозка ресурса: груз, доставка, разгрузка при питании, ручной возврат, прерывание, потери и сохранение в пути. Новая экономика включается явно как v3; прежние v1/v2 сохранены.
- Общий планировщик обеих сторон копит на выбранную роль, учитывает очереди, сохраняет рейсы и экономический резерв. Assist не расходует деньги и не заменяет приказы. Восемь текущих контрольных карт всё ещё заканчиваются поражением human auto; качество стратегии остаётся открытым.
- Следующие практические работы: удержание цели и независимое от имени стороны разрешение одновременно готовых атак; затем размеры зданий, гарантированные выходы, общий разгрузочный слот/очередь; затем точка сбора и Stop/Hold/движение с атакой. Нужны более содержательные сценарии контроля центра и восстановления армии, без подгонки урона ради win rate.
- Исправлена v3 остановка пути из-за невидимого противника в дальней конечной клетке: известная карта для планирования плюс фактическая проверка первого шага. V1/v2 сохранены.
- 536 Python-проверок и native cargo HUD → HTTP прошли. Детали, отдельная усиленная проверка stale receiver и воспроизводимый эксперимент 240/120 доставленных единиц — в CYCLE_017.md. Загрузка сцен без графического вывода не заменяет визуальную приёмку.
- PA-001 и интеграция остаются блокерами. Оригинальный проект, сервер, целевой renderer, Android и сетевые нагрузки не проверены; пакет не является новой сборкой игры. Направление собственного мира и отсрочка Тёмной галактики не менялись.


## Цикл 018 — историческая очередность

- В явно выбираемых правилах v4 устранено преимущество порядка ID при одновременно готовых выстрелах. Подготовленный огонь применяется до удаления погибших. Взаимная гибель штабов фиксируется как draw без захвата планеты; движения по-прежнему последовательны.
- Добавлены Stop/Hold/Attack-move для одиночных единиц и групп, сохранение собственных приказов и HUD. Full auto удерживает цель и оспаривает видимого защитника; assist сохраняет приказы. V1/v2/v3 и экономика с грузом сохранены.
- 600/600 Python-проверок и полный native headless HTTP-поток прошли. Внешний вид, GPU, Android, сеть и оригинальная интеграция не проверены; PA-001 остаётся блокером внедрения.
- Следующий инженерный срез: размеры зданий, гарантированные выходы и общая очередь разгрузки, затем точки сбора. Дальше — расширение армии, обзор с учётом препятствий, управление камерой/миникартой и графическая приёмка. Модель пока клеточная, без пространственных снарядов и полноценного коллективного движения.
- Точные ограничения, контрольные исходы и доказательства — в CYCLE_018.md. Цены, урон и результаты не подгоняются ради процента побед. Тёмная галактика и дальнейшее расширение космоса не опережают основную RTS.


## Цикл 019 — текущая очередность

- Реализованы v5 площади зданий, дальность до ближайшей клетки, выпуск с ожиданием выхода, FIFO одного разгрузочного слота и точки сбора. При заданной точке завод не выпускает в изолированный карман. Очередь, груз и политика завода сохраняются.
- AI учитывает размеры и известную связность базы с ресурсом и целью. Серверное строительство защищает локальный статический выход, не гарантируя удачную ручную планировку всей базы. Дальние невидимые блокировки не используются для планирования.
- Godot показывает площади, выделяет любую клетку здания, управляет точкой сбора и показывает собственный сервис/место в очереди. Повороты, полноценное движение групп, полосы разгрузки, разведка с учётом стен, расширенная армия и технологии ещё не реализованы.
- 678/678 Python-проверок и полный Godot 4.7.2 headless прогон пяти HTTP-потоков прошли. Новый native-сценарий использует оплаченные машины, реальную добычу и очередь; терминальная блокировка кнопок обозначена отдельно как presentation fixture. Внешний вид, GPU, мобильная компоновка и FPS ещё не проверены.
- Контрольный набор выявляет необходимость исследовать пространственную асимметрию баз и маршрутов. Его исходы не являются процентом баланса; цены и урон не подгоняются ради побед. Точные результаты — в CYCLE_019.md.
- PA-001 и исходная интеграция остаются открытыми: оригинальные проект/сервер, GPU, Android и сетевые нагрузки реальных клиентов отсутствуют. Тёмная галактика и дальнейшее расширение космоса не опережают основную RTS.
