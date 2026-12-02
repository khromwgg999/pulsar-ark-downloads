from pathlib import Path, PurePosixPath
import hashlib
import json
import stat
import subprocess
import zipfile

REPO = Path('/workspace/scratch/0d27d28ad7ad/pulsarark')
BASE = Path('/workspace/scratch/0d27d28ad7ad/build026')
FIRST = BASE / 'PulsarArk_ENGINEERING_026'
FIRST_ZIP = BASE / 'PulsarArk_ENGINEERING_026.zip'
EVIDENCE = Path('/workspace/scratch/0d27d28ad7ad/integration026-archive')
REF = '9c134bc0d792f94ee9b35560e6e55bfc3205273c'
PACKAGE = 'engineering/cycle026'
MASTER = 'engineering/MASTER_DEVELOPMENT_PROMPT.md'
ADDON = PACKAGE + '/godot_addon/pulsarark_visuals/'
BUILDER = REPO / 'engineering/tools/assemble_workspace.py'

def sha(data):
    return hashlib.sha256(data).hexdigest()

def git(*args):
    return subprocess.check_output(['git', *args], cwd=REPO)

def assemble(output, archive):
    return subprocess.run(['python3', str(BUILDER), '--source-ref', REF,
        '--output', str(output), '--archive', str(archive)], cwd=REPO,
        text=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE)

def main():
    manifest_bytes = (FIRST / 'MANIFEST.json').read_bytes()
    manifest = json.loads(manifest_bytes)
    assert manifest['source_commit'] == REF
    assert manifest['source_tree'] == git('rev-parse', REF + '^{tree}').decode().strip()
    assert manifest['source_package_tree'] == git('rev-parse', REF + ':' + PACKAGE).decode().strip()
    assert manifest['assembler_sha256'] == sha(BUILDER.read_bytes()), 'Assembler changed after original build'
    records = manifest['files']
    by_path = {r['path']: r for r in records}
    assert len(by_path) == len(records), 'Duplicate manifest paths'
    assert manifest['manifest_excludes_itself'] is True
    assert 'MANIFEST.json' not in by_path
    expected = {}
    for row in git('ls-tree', '-r', '-z', REF, '--', PACKAGE, MASTER).split(b'\0'):
        if not row:
            continue
        meta, path = row.split(b'\t', 1)
        mode, kind, blob = meta.decode().split()
        assert kind == 'blob' and mode in ('100644', '100755')
        path = path.decode()
        expected[path] = (mode, blob)
    assert {r['source_path'] for r in records if r['origin'] == 'git'} == set(expected)
    expected_copies = {p for p in expected if p.startswith(ADDON)}
    assert {r['source_path'] for r in records if r['origin'] == 'git_addon_copy'} == expected_copies
    assert {r['path'] for r in records if r['origin'] == 'generated'} == {'START_HERE.md', 'godot_project/project.godot'}

    extracted = EVIDENCE / 'extracted'
    extracted.mkdir()
    cached = {}
    with zipfile.ZipFile(FIRST_ZIP) as archive:
        infos = archive.infolist()
        assert len({i.filename for i in infos}) == len(infos), 'Duplicate ZIP entries'
        assert {i.filename for i in infos} == set(by_path) | {'MANIFEST.json'}
        assert archive.testzip() is None
        for info in infos:
            path = PurePosixPath(info.filename)
            assert not path.is_absolute() and '..' not in path.parts and '\\' not in info.filename
            assert stat.S_ISREG(info.external_attr >> 16)
            assert info.date_time == (1980, 1, 1, 0, 0, 0)
            data = archive.read(info)
            destination = extracted.joinpath(*path.parts)
            destination.parent.mkdir(parents=True, exist_ok=True)
            destination.write_bytes(data)
            if info.filename == 'MANIFEST.json':
                assert data == manifest_bytes
                continue
            record = by_path[info.filename]
            assert sha(data) == record['sha256'] and len(data) == record['size_bytes']
            assert (FIRST / info.filename).read_bytes() == data
            assert stat.S_IMODE(info.external_attr >> 16) == int(record['mode'], 8) & 0o777
            assert stat.S_IMODE((FIRST / info.filename).stat().st_mode) == int(record['mode'], 8) & 0o777
            assert sha(destination.read_bytes()) == record['sha256']
            if record['origin'] in ('git', 'git_addon_copy'):
                mode, blob = expected[record['source_path']]
                assert record['mode'] == mode and record['source_blob'] == blob
                if blob not in cached:
                    cached[blob] = git('cat-file', 'blob', blob)
                assert data == cached[blob]
                if record['origin'] == 'git_addon_copy':
                    assert info.filename == 'godot_project/addons/pulsarark_visuals/' + record['source_path'][len(ADDON):]

    repeat = BASE / 'PulsarArk_ENGINEERING_026_repeat'
    repeat_zip = BASE / 'PulsarArk_ENGINEERING_026_repeat.zip'
    built = assemble(repeat, repeat_zip)
    (EVIDENCE / 'repeat-build.stdout.json').write_text(built.stdout)
    (EVIDENCE / 'repeat-build.stderr.log').write_text(built.stderr)
    assert built.returncode == 0, built.stderr
    receipt = json.loads(built.stdout)
    first_hash = sha(FIRST_ZIP.read_bytes())
    assert sha(repeat_zip.read_bytes()) == first_hash == receipt['archive_sha256']
    assert (repeat / 'MANIFEST.json').read_bytes() == manifest_bytes

    refused_zip = EVIDENCE / 'must-not-create.zip'
    before = {p.relative_to(repeat).as_posix(): sha(p.read_bytes()) for p in repeat.rglob('*') if p.is_file()}
    collision_output = assemble(repeat, refused_zip)
    assert collision_output.returncode != 0 and not refused_zip.exists()
    after = {p.relative_to(repeat).as_posix(): sha(p.read_bytes()) for p in repeat.rglob('*') if p.is_file()}
    assert before == after
    (EVIDENCE / 'existing-output.stderr.log').write_text(collision_output.stderr)

    refused_output = EVIDENCE / 'must-not-create-directory'
    collision_zip = assemble(refused_output, repeat_zip)
    assert collision_zip.returncode != 0 and not refused_output.exists()
    assert sha(repeat_zip.read_bytes()) == first_hash
    (EVIDENCE / 'existing-zip.stderr.log').write_text(collision_zip.stderr)
    source_diff = subprocess.run(['git', 'diff', '--exit-code', REF, '--', PACKAGE, MASTER], cwd=REPO, capture_output=True)
    assert source_diff.returncode == 0
    report = {
        'status': 'passed', 'source_commit': REF, 'source_tree': manifest['source_tree'],
        'git_source_files': len(expected), 'addon_copies': len(expected_copies),
        'generated_payload_files': 2, 'manifest_files_excluding_itself': len(records),
        'archive_entries': len(infos), 'zip_sha256': first_hash,
        'zip_bytes': FIRST_ZIP.stat().st_size, 'manifest_sha256': sha(manifest_bytes),
        'manifest_vs_zip_vs_extracted_vs_git_match': True,
        'zip_modes_and_fixed_timestamps_match': True,
        'second_build_zip_identical': True, 'existing_output_preserved': True,
        'existing_zip_preserved': True, 'refused_output_not_created': True,
        'source_package_and_master_unchanged': True,
        'assembler_sha256': manifest['assembler_sha256'],
    }
    (EVIDENCE / 'archive-verification.json').write_text(json.dumps(report, indent=2) + '\n')
    print(json.dumps(report))

if __name__ == '__main__':
    main()
