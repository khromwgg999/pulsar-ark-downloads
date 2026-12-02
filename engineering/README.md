# PulsarArk — инженерные пакеты

Текущая рабочая ветка содержит [cycle022](cycle022/README.md): память разведконтактов,
приказ проверки района, применение памяти ИИ, сохранение и Godot HUD.
Основа — подтверждённый cycle020 / `3301d3fe9e9cdec3996f4ae4a23764b538b5624d`.

**Разрыв истории:** cycle021 / `6e62882` описан в предыдущем чате, но его исходники
и удалённая ветка при восстановлении 2 декабря 2026 не найдены. Cycle022 не включает
его заявленное исправление экономического пата. Новый ruleset 8 выбран отдельно;
недоступный ruleset 7 не декодируется как другая версия. Подробности и проверки —
в [CYCLE_022.md](cycle022/docs/CYCLE_022.md).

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
