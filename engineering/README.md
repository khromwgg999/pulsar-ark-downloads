# PulsarArk — инженерные пакеты

В `main` последовательно объединена подтверждённая инженерная история до
**[cycle026](cycle026/README.md)**. Этот пакет — актуальная точка продолжения;
предыдущие каталоги сохраняют исторические исходники, отчёты и доказательства.
Текущая последовательность объединения, коммиты и результат сборки записаны в
**[INTEGRATION_026.md](INTEGRATION_026.md)**.

Цикл 026 включает адаптивный боевой интерфейс, четыре раздела команд, Safe Area,
текст 100–130%, безопасную навигацию мини-карты и выбор своих машин во время
фонового чтения состояния. Сохранены выделение и составы 025, большие карты
64–192, пять фракций, ассеты, экономика и разведка. Нового ruleset в клиентском
цикле 026 нет.

| Этап | Опубликованный коммит | Назначение |
| --- | --- | --- |
| 024 | `5c08becdcd9f59876a85e90c87c99d3d037bb933` | Большие карты, пять фракций и материалы |
| 025 | `26835f8a53b73776edbb7b9ce1af0ae9b7b91689` | Выделение отрядов, жесты и принятые приказы |
| 026 | `9c134bc0d792f94ee9b35560e6e55bfc3205273c` | Адаптивный HUD, текст и мини-карта |

Опубликованные 025 и 026 имеют новые идентификаторы из-за передачи через
подключённую интеграцию GitHub. Их полные деревья файлов совпадают с проверенными локальными
`6249cd77` и `d3444708` соответственно. Записи о блокировке публикации в старых
отчётах относятся к состоянию до последующего разрешения владельца и успешной
отправки. Исторические отчёты и манифесты проверок сохранены без переписывания.

Основная директива владельца восстановлена в
[MASTER_DEVELOPMENT_PROMPT.md](MASTER_DEVELOPMENT_PROMPT.md) без изменения текста.
Последующие уточнения владельца и актуальный AGENTS.md дополняют её.

**Разрыв истории:** cycle021 / `6e62882` описан в предыдущем чате, но его исходники
и удалённая ветка при восстановлении 2 декабря 2026 не найдены. Cycle022 не включает
его заявленное исправление экономического пата. Новый ruleset 8 выбран отдельно;
недоступный ruleset 7 не декодируется как другая версия. Подробности и проверки —
в [CYCLE_022.md](cycle022/docs/CYCLE_022.md). В cycle023 окончание экономического пата
реализовано отдельно как ruleset 9 поверх опубликованного 022. Это новая реализация;
исходники 021 по-прежнему не объявляются восстановленными. Решение и доказательства —
в [CYCLE_023.md](cycle023/docs/CYCLE_023.md).

## Сборка и запуск актуального стенда

Из корня репозитория, Python 3.10+ и Git:

```bash
python3 engineering/tools/assemble_workspace.py \
  --output ../PulsarArk_ENGINEERING_026 \
  --archive ../PulsarArk_ENGINEERING_026.zip
```

Каталог назначения и ZIP должны иметь новые имена. Сборщик по умолчанию берёт
зафиксированный `HEAD`, сохраняет `engineering/cycle026` и мастер-промпт, добавляет
`godot_project` с Compatibility renderer и стартовой сценой наземного боя.
`--archive` можно опустить. Порядок запуска сервера и клиента — в
[основном README](../README.md#запустить-сервер-и-клиент).

Это Python/SQLite-пакет и отдельный Godot-стенд. Оригинальный редактируемый проект
выпущенной игры, действующий сервер и Android-проект не обнаружены; **PA-001**
остаётся открытым. Сборка стенда не является APK или публикацией игрового релиза.
Сохранённые проверки цикла 026: 883 Python-теста, 19 native-этапов и 11
HTTP-сценариев. Графическая и мобильная приёмка остаются отдельными задачами.

## Исторический раздел cycle002

Ниже сохранено описание ранней точки, включая тогдашние ограничения среды.

Experimental add-on code, **not the original Godot game source**. This branch is separate from the distribution main branch. Do not merge it into the download repository without a dedicated decision.

- `tools/apk_inspect.py`: read-only inventory of an authorized APK (SHA-256, scripts, packs, resource extensions, largest assets). Rejects unsafe paths, special ZIP entries, duplicate paths and size overruns. No decompilation or APK editing.
- `godot/planet_surface.gdshader`: candidate procedural ocean/land/ice shader.
- `godot/atmosphere_rim.gdshader`: candidate day-side additive atmosphere approximation.

Run `python engineering/tools/apk_inspect.py /path/to/pulsar-ark-1.6.3.apk` (Python 3.10+).
Inspect shader candidates in the original Godot project, on a separate integration branch; use a unit sphere and a slightly larger sphere for atmosphere. Godot is unavailable in the current environment: compilation, import, rendering and mobile performance are NOT verified.
Actual APK is unavailable to the runtime. No released APK or main-branch file is changed.

Release baseline: v1.6.3 / Android version code 51 / 228822976 bytes, from GitHub release metadata. No trusted SHA-256 supplied in its release notes. Do not infer checksum equality from file size.

## Asset extraction and tests
Run `python engineering/tools/apk_inspect.py /path/to/authorized.apk --extract-assets new-directory` to copy only the assets directory. A destination must not exist; failed extraction leaves an incomplete marker. Never use as a complete source recovery tool. Run tests from the engineering directory: `python -m unittest discover -s tests -v`. Fixtures are synthetic ZIPs; the published APK was not downloaded or tested. No CI or release job is introduced.
