# PulsarArk — инженерные пакеты

Текущая рабочая ветка содержит [cycle026](cycle026/README.md): адаптивный боевой
интерфейс, четыре раздела команд, Safe Area, текст 100–130%, безопасную навигацию
мини-карты и выбор своих машин во время фонового чтения состояния.
Основа — локальный проверенный cycle025 / `6249cd7`; последняя опубликованная
основа — cycle024 / `5c08becdcd9f59876a85e90c87c99d3d037bb933`.
Выделение и составы 025, большие карты 64–192, пять фракций, ассеты, экономика,
разведка и правила сохранены. Нового ruleset в клиентском цикле 026 нет.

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

Это изолированный Python/SQLite-пакет и Godot-аддон. Оригинальный проект игры,
действующий сервер и APK здесь не представлены. Исторические пакеты сохранены.
Публикация исходников в публичный репозиторий и публикация игрового релиза —
отдельные операции; этот индекс сам по себе не подтверждает ни одну из них.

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
