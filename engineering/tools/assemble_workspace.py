#!/usr/bin/env python3
"""Assemble committed ENGINEERING 026 sources and a standalone Godot preview.

Only Python's standard library and the local Git executable are required.
This does not export an APK or recover the original released game's project.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import shutil
import stat
import subprocess
import sys
import tempfile
import zipfile


PACKAGE = "engineering/cycle026"
MASTER = "engineering/MASTER_DEVELOPMENT_PROMPT.md"
ADDON = PACKAGE + "/godot_addon/pulsarark_visuals/"
MANIFEST = "MANIFEST.json"
REGULAR_MODES = {"100644": 0o644, "100755": 0o755}
PROJECT = '''config_version=5

[application]
config/name="PulsarArk Engineering preview"
run/main_scene="res://addons/pulsarark_visuals/operation_preview.tscn"

[display]
window/size/viewport_width=1100
window/size/viewport_height=900

[rendering]
renderer/rendering_method="gl_compatibility"
renderer/rendering_method.mobile="gl_compatibility"
'''
START_HERE = '''# PulsarArk — собранный инженерный стенд 026

В комплекте находятся зафиксированные исходники текущего Python/SQLite-пакета,
главный Markdown-промпт и отдельный Godot-проект для запуска существующего аддона.
Это инженерный стенд. Оригинальный клиент выпущенной игры и Android-проект
не восстановлены; этот комплект не является APK или production-сервером.

## Запуск

Нужны Python 3.10+ и Godot 4 с Compatibility renderer. Проверочный движок проекта
— Godot 4.7.2. Сторонние Python-библиотеки для обычного запуска не требуются.

В первом терминале перейдите из корня распакованного комплекта в пакет:

```bash
cd engineering/cycle026
python3 -m tools.operation_demo --ruleset 10 --profile earthlike_valley --map-size 128 --faction ark --enemy-faction meridian
```

Сервер работает на 127.0.0.1, по умолчанию на порту 8765. Он напечатает локальный
токен текущего запуска. Оставьте этот терминал работающим.

Во втором терминале из корня распакованного комплекта сначала один раз
импортируйте ресурсы нового проекта, затем запустите клиент:

```bash
godot --headless --editor --path godot_project --quit
godot --path godot_project
```

Если исполняемый файл Godot называется иначе, используйте его имя или полный
путь. В разделе «Связь» клиента введите порт и токен из первого терминала,
затем подключитесь. Токен не встроен в комплект и заново создаётся сервером.
Стенд предназначен для запуска клиента и сервера на одном компьютере.

Для открытия в редакторе импортируйте `godot_project/project.godot` либо выполните:

```bash
godot --editor --path godot_project
```

Для операции с сохранением вместо `operation_demo` используйте команду из
`engineering/cycle026/README.md`. Подробности HUD, управления, тестов и ограничений
находятся в документации этого же пакета. Старые инженерные циклы в комплект
не включены; они сохранены в истории основного репозитория.

## Происхождение и целостность

`MANIFEST.json` содержит точный исходный Git-коммит, дерево и SHA-256 файлов.
Исходные пути `engineering/cycle026/` и `engineering/MASTER_DEVELOPMENT_PROMPT.md`
сохранены. Аддон в `godot_project/addons/pulsarark_visuals/` побайтово совпадает
с аддоном исходного пакета. Сгенерированы только проект стенда, эта инструкция
и manifest. Папка `.godot`, создаваемая самим редактором, в сборку не входит.

Графическая приёмка, Android, производительность телефона и нагрузка ста
сетевых клиентов остаются отдельными проверками.
'''


class AssemblyError(RuntimeError):
    """An assembly precondition failed without modifying source files."""


def sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def git(repository: Path, *arguments: str) -> bytes:
    result = subprocess.run(
        ["git", "-C", str(repository), *arguments],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        check=False,
    )
    if result.returncode:
        detail = result.stderr.decode("utf-8", errors="replace").strip()
        raise AssemblyError("Git operation failed: " + detail)
    return result.stdout


def safe_relative_path(value: str) -> PurePosixPath:
    path = PurePosixPath(value)
    if (
        not value
        or "\\" in value
        or "\x00" in value
        or path.is_absolute()
        or any(part in ("", ".", "..") for part in value.split("/"))
        or any(":" in part for part in path.parts)
    ):
        raise AssemblyError("Unsafe source path: " + repr(value))
    if any(part in (".git", ".godot", "__pycache__") for part in path.parts):
        raise AssemblyError("Transient directory in committed source: " + value)
    if value.lower().endswith((".pyc", ".pyo", ".db", ".db-shm", ".db-wal", ".keystore", ".jks")):
        raise AssemblyError("Transient or signing file in committed source: " + value)
    return path


def has_path(path: Path) -> bool:
    """Also detect dangling symlinks, unlike Path.exists()."""
    return os.path.lexists(path)


def check_target(path: Path, repository: Path) -> None:
    if path == repository or repository in path.parents:
        raise AssemblyError("Output must be outside the source checkout: " + str(path))
    for component in reversed((path, *path.parents)):
        if component.is_symlink():
            raise AssemblyError("Symlink in output path: " + str(component))
    if has_path(path):
        raise AssemblyError("Output path already exists: " + str(path))
    if not path.parent.is_dir():
        raise AssemblyError("Output parent must already be a directory: " + str(path.parent))


def source_entries(repository: Path, commit: str) -> list[dict[str, str]]:
    raw = git(repository, "ls-tree", "-r", "-z", commit, "--", PACKAGE, MASTER)
    entries = []
    folded_paths = set()
    for record in raw.split(b"\0"):
        if not record:
            continue
        metadata, encoded_path = record.split(b"\t", 1)
        mode, kind, blob = metadata.decode("ascii").split()
        name = encoded_path.decode("utf-8")
        safe_relative_path(name)
        if name != MASTER and not name.startswith(PACKAGE + "/"):
            raise AssemblyError("Source path escaped the selected package: " + name)
        if mode not in REGULAR_MODES or kind != "blob":
            raise AssemblyError("Source is not a regular Git file: " + name)
        # The assembled project is also intended for case-insensitive desktop filesystems.
        folded = name.casefold()
        if folded in folded_paths:
            raise AssemblyError("Case-colliding source paths: " + name)
        folded_paths.add(folded)
        entries.append({"path": name, "mode": mode, "blob": blob})
    names = {entry["path"] for entry in entries}
    required = {
        MASTER,
        PACKAGE + "/README.md",
        PACKAGE + "/tools/operation_demo.py",
        ADDON + "operation_preview.tscn",
        ADDON + "operation_preview.gd",
    }
    missing = sorted(required - names)
    if missing:
        raise AssemblyError("Selected commit lacks required files: " + ", ".join(missing))
    return sorted(entries, key=lambda entry: entry["path"])


def write_file(root: Path, relative: str, data: bytes, mode: str) -> dict[str, object]:
    safe_relative_path(relative)
    destination = root.joinpath(*PurePosixPath(relative).parts)
    destination.parent.mkdir(parents=True, exist_ok=True)
    with destination.open("xb") as stream:
        stream.write(data)
    destination.chmod(REGULAR_MODES[mode])
    return {"path": relative, "size_bytes": len(data), "sha256": sha256(data), "mode": mode}


def make_zip(root: Path, destination: Path, records: list[dict[str, object]]) -> None:
    with zipfile.ZipFile(destination, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=9) as archive:
        for record in sorted(records, key=lambda item: str(item["path"])):
            relative = str(record["path"])
            data = root.joinpath(*PurePosixPath(relative).parts).read_bytes()
            if sha256(data) != record["sha256"]:
                raise AssemblyError("Staged file changed before archiving: " + relative)
            info = zipfile.ZipInfo(relative, date_time=(1980, 1, 1, 0, 0, 0))
            info.create_system = 3
            info.external_attr = (stat.S_IFREG | REGULAR_MODES[str(record["mode"])]) << 16
            info.compress_type = zipfile.ZIP_DEFLATED
            archive.writestr(info, data, compress_type=zipfile.ZIP_DEFLATED, compresslevel=9)


def assemble(repository: Path, source_ref: str, output: Path, archive: Path | None) -> dict[str, object]:
    check_target(output, repository)
    if archive is not None:
        check_target(archive, repository)
        if archive == output or output in archive.parents or archive in output.parents:
            raise AssemblyError("Output directory and archive paths must not overlap")

    commit = git(repository, "rev-parse", "--verify", "--end-of-options", source_ref + "^{commit}").decode("ascii").strip()
    tree = git(repository, "rev-parse", commit + "^{tree}").decode("ascii").strip()
    package_tree = git(repository, "rev-parse", commit + ":" + PACKAGE).decode("ascii").strip()
    entries = source_entries(repository, commit)

    staging = Path(tempfile.mkdtemp(prefix="." + output.name + ".staging-", dir=output.parent))
    archive_staging: Path | None = None
    output_created = False
    archive_created = False
    try:
        records = []
        cache: dict[str, bytes] = {}
        for entry in entries:
            blob = entry["blob"]
            if blob not in cache:
                cache[blob] = git(repository, "cat-file", "blob", blob)
            data = cache[blob]
            record = write_file(staging, entry["path"], data, entry["mode"])
            record.update({"origin": "git", "source_path": entry["path"], "source_blob": blob})
            records.append(record)
            if entry["path"].startswith(ADDON):
                relative = "godot_project/addons/pulsarark_visuals/" + entry["path"][len(ADDON):]
                copy = write_file(staging, relative, data, entry["mode"])
                copy.update({"origin": "git_addon_copy", "source_path": entry["path"], "source_blob": blob})
                records.append(copy)
        for relative, text in (("godot_project/project.godot", PROJECT), ("START_HERE.md", START_HERE)):
            record = write_file(staging, relative, text.encode("utf-8"), "100644")
            record["origin"] = "generated"
            records.append(record)
        records.sort(key=lambda record: str(record["path"]))
        manifest = {
            "schema_version": 1,
            "kind": "pulsarark_engineering_workspace",
            "cycle": "026",
            "source_commit": commit,
            "source_tree": tree,
            "source_package": PACKAGE,
            "source_package_tree": package_tree,
            "assembler_sha256": sha256(Path(__file__).read_bytes()),
            "godot_project": "godot_project/project.godot",
            "archive_layout": "paths_relative_to_workspace_root",
            "manifest_file": MANIFEST,
            "manifest_excludes_itself": True,
            "files": records,
        }
        manifest_data = (json.dumps(manifest, ensure_ascii=False, sort_keys=True, indent=2) + "\n").encode("utf-8")
        manifest_record = write_file(staging, MANIFEST, manifest_data, "100644")
        all_records = records + [manifest_record]
        archive_digest = None
        archive_bytes = None
        if archive is not None:
            fd, name = tempfile.mkstemp(prefix="." + archive.name + ".staging-", dir=archive.parent)
            os.close(fd)
            archive_staging = Path(name)
            make_zip(staging, archive_staging, all_records)
            archive_digest = sha256(archive_staging.read_bytes())
            archive_bytes = archive_staging.stat().st_size

        # Reserve destinations exclusively only after every file and the ZIP are ready.
        # Directory finalization uses rename moves within the same parent filesystem.
        check_target(output, repository)
        if archive is not None:
            check_target(archive, repository)
        output.mkdir(mode=0o755)
        output_created = True
        marker = output / "ASSEMBLY_INCOMPLETE"
        marker.write_text("Assembly finalization has not completed.\n", encoding="utf-8")
        for child in staging.iterdir():
            child.rename(output / child.name)
        staging.rmdir()
        if archive is not None and archive_staging is not None:
            # Hard linking a complete staged file rejects an existing destination atomically.
            os.link(archive_staging, archive)
            archive_created = True
            archive.chmod(0o644)
            archive_staging.unlink()
            archive_staging = None
        marker.unlink()
        return {
            "status": "assembled",
            "source_commit": commit,
            "source_tree": tree,
            "output": str(output),
            "file_count": len(all_records),
            "manifest": str(output / MANIFEST),
            "manifest_sha256": sha256(manifest_data),
            "godot_project": str(output / "godot_project/project.godot"),
            "archive": str(archive) if archive else None,
            "archive_sha256": archive_digest,
            "archive_bytes": archive_bytes,
        }
    except BaseException:
        # Retain a clearly marked output if finalization had begun; never remove user data.
        if output_created:
            print("Assembly incomplete; inspect retained directory: " + str(output), file=sys.stderr)
        if archive_created:
            print("Archive was finalized at: " + str(archive), file=sys.stderr)
        raise
    finally:
        if staging.exists():
            shutil.rmtree(staging)
        if archive_staging is not None and archive_staging.exists():
            archive_staging.unlink()


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", required=True, type=Path, help="New workspace directory outside the checkout; parent must exist")
    parser.add_argument("--archive", type=Path, help="Optional new ZIP outside the checkout and workspace; parent must exist")
    parser.add_argument("--source-ref", default="HEAD", help="Committed Git source to assemble (default: HEAD)")
    args = parser.parse_args()
    repository = Path(__file__).resolve().parents[2]
    output = Path(os.path.abspath(args.output.expanduser()))
    archive = Path(os.path.abspath(args.archive.expanduser())) if args.archive else None
    try:
        actual_root = Path(git(repository, "rev-parse", "--show-toplevel").decode("utf-8").strip()).resolve()
        if actual_root != repository:
            raise AssemblyError("Run the assembler from its original repository location")
        receipt = assemble(repository, args.source_ref, output, archive)
    except (AssemblyError, OSError, UnicodeError, ValueError) as error:
        print(json.dumps({"status": "failed", "error": str(error)}, ensure_ascii=False), file=sys.stderr)
        return 1
    print(json.dumps(receipt, ensure_ascii=False, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
