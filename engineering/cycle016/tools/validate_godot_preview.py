"""Reproduce native addon import/load and Godot-to-Python preview checks.

Run from the packet root:
    python -m tools.validate_godot_preview --output /path/to/new-validation-dir

Godot 4 must already be installed; use --godot to select its executable.
The project, preview database and local token are disposable. No original game
project, saved game or production endpoint is edited.
Without --output, the final JSON goes to stdout and failure logs to stderr.
An output directory must be new so previous verification evidence is preserved.
Headless checks do not establish GPU rendering, shader compilation or Android
compatibility, and are not performance benchmarks.
"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import secrets
import shutil
import subprocess
import sys
import tempfile
import threading
from time import monotonic

ROOT = Path(__file__).resolve().parents[1]
if __package__ in (None, ''):
    sys.path.insert(0, str(ROOT))

from tools.operation_demo import PreviewServer, DemoSession
from tools.space_combat_demo import CombatDemoSession


PROJECT = '''config_version=5
[application]
config/name="PulsarArk disposable preview validation"
run/main_scene="res://addons/pulsarark_visuals/space_combat_preview.tscn"
[display]
window/size/viewport_width=1100
window/size/viewport_height=900
[rendering]
renderer/rendering_method="gl_compatibility"
'''
ERROR_PATTERN = re.compile(r'(^|\n)(?:SCRIPT |SHADER )?ERROR:|Parse Error|Assertion failed', re.I)


def _text(value):
    return value.decode('utf-8', errors='replace') if isinstance(value, bytes) else value or ''


def validate(godot, output=None):
    """Return evidence and status; persist logs only in an explicitly new folder."""
    logs = {}
    evidence = {'status': 'failed', 'godot_version': None, 'stages': [],
                'scope': 'Disposable addon project and local reference-lab database.',
                'not_verified': ['GPU shader compilation', 'Rendered visual appearance',
                                 'Android export/device', 'Performance or network load']}

    def run(name, arguments, *, env=None, marker=None, timeout=45):
        started = monotonic()
        try:
            completed = subprocess.run([godot, *arguments], capture_output=True, text=True,
                                       env=env, timeout=timeout)
            log = completed.stdout + completed.stderr
            code = completed.returncode
        except subprocess.TimeoutExpired as error:
            log = _text(error.stdout) + _text(error.stderr) + '\nValidation process timed out.\n'
            code = -1
        logs[name + '.log'] = log
        failed = code != 0 or ERROR_PATTERN.search(log) is not None
        match = next((line[len(marker):] for line in log.splitlines() if line.startswith(marker)), None) if marker else None
        if marker and match is None:
            failed = True
        evidence['stages'].append({'name': name, 'status': 'failed' if failed else 'passed',
                                   'exit_code': code, 'seconds': round(monotonic() - started, 3),
                                   'log': name + '.log'})
        if failed:
            raise RuntimeError(name + ' failed; inspect ' + name + '.log')
        return json.loads(match) if marker else log

    try:
        version = run('godot-version', ['--version'], timeout=10).strip()
        evidence['godot_version'] = version
        if not re.match(r'^4\.', version):
            raise RuntimeError('Godot 4 is required for this addon.')
        source = ROOT / 'godot_addon' / 'pulsarark_visuals'
        harness = ROOT / 'tools' / 'godot_validation'
        evidence['source_sha256'] = {
            str(path.relative_to(source)): hashlib.sha256(path.read_bytes()).hexdigest()
            for path in sorted(source.rglob('*'))
            if path.is_file() and path.suffix in ('.gd', '.tscn', '.gdshader', '.glb', '.png')}
        with tempfile.TemporaryDirectory(prefix='pulsarark-godot-validation-') as directory:
            project = Path(directory) / 'project'
            project.mkdir()
            shutil.copytree(source, project / 'addons' / 'pulsarark_visuals')
            for name in ('smoke.gd', 'rts_smoke.gd', 'validate_addon.gd'):
                shutil.copy2(harness / name, project / name)
            (project / 'project.godot').write_text(PROJECT, encoding='utf-8')
            base = ['--headless', '--path', str(project)]
            run('godot-addon-import', [*base, '--editor', '--quit'])
            evidence['native_load_and_instantiate'] = run(
                'godot-addon-load', [*base, '--script', 'res://validate_addon.gd'],
                marker='PULSAR_ALL_ADDON_LOAD_OK ', timeout=30)
            session = CombatDemoSession(Path(directory) / 'smoke.db', 3)
            token = secrets.token_urlsafe(24)
            with PreviewServer(0, token, session) as server:
                thread = threading.Thread(target=server.serve_forever, daemon=True)
                thread.start()
                try:
                    environment = {**os.environ, 'PULSAR_VALIDATION_PORT': str(server.server_port),
                                   'PULSAR_VALIDATION_TOKEN': token}
                    evidence['live_godot_to_python_http'] = run(
                        'godot-smoke', [*base, '--script', 'res://smoke.gd'], env=environment,
                        marker='PULSAR_GODOT_SMOKE_OK ', timeout=20)
                finally:
                    server.shutdown()
                    thread.join(3)
            # RTS commands and simulation ticks share one worker, as in the
            # real operation_demo. The client has no endpoint to advance time.
            rts_session = DemoSession(ruleset=2)
            token = secrets.token_urlsafe(24)
            with PreviewServer(0, token, rts_session) as server:
                stop = threading.Event()
                worker_errors = []
                def serve_rts():
                    last = monotonic()
                    started = False
                    try:
                        while not stop.is_set():
                            server.handle_request()
                            if not started:
                                started = getattr(server, 'connected', False)
                                last = monotonic()
                            now = monotonic()
                            if started and now - last >= .2:
                                rts_session.step()
                                last = now
                    except Exception as error:
                        worker_errors.append(str(error))
                thread = threading.Thread(target=serve_rts, daemon=True)
                thread.start()
                try:
                    environment = {**os.environ, 'PULSAR_VALIDATION_PORT': str(server.server_port),
                                   'PULSAR_VALIDATION_TOKEN': token}
                    evidence['live_rts_godot_to_python_http'] = run(
                        'godot-rts-smoke', [*base, '--script', 'res://rts_smoke.gd'],
                        env=environment, marker='PULSAR_RTS_SMOKE_OK ', timeout=25)
                    if worker_errors:
                        raise RuntimeError('RTS scheduler failed: ' + worker_errors[0])
                finally:
                    stop.set()
                    thread.join(3)
                    if thread.is_alive():
                        raise RuntimeError('RTS scheduler did not stop')
            evidence['status'] = 'passed'
    except (OSError, RuntimeError, ValueError) as error:
        evidence['error'] = str(error)
    if output is not None:
        for name, log in logs.items():
            (output / name).write_text(log, encoding='utf-8')
        (output / 'godot-validation016.json').write_text(
            json.dumps(evidence, indent=2) + '\n', encoding='utf-8')
    elif evidence['status'] != 'passed':
        for name, log in logs.items():
            print(name + '\n' + log, file=sys.stderr)
    return evidence


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--godot', help='Godot 4 executable; defaults to godot or godot4 on PATH')
    parser.add_argument('--output', type=Path, help='New directory for JSON and logs; must not exist')
    args = parser.parse_args()
    godot = shutil.which(args.godot) if args.godot else shutil.which('godot') or shutil.which('godot4')
    if godot is None:
        parser.error('Godot was not found. Install Godot 4 or pass --godot /path/to/godot.')
    output = args.output.resolve() if args.output is not None else None
    if output is not None:
        try:
            output.mkdir(parents=True, exist_ok=False)
        except OSError as error:
            parser.error('Cannot create new output directory: ' + str(error))
    result = validate(godot, output)
    print(json.dumps(result, indent=2))
    return 0 if result['status'] == 'passed' else 1


if __name__ == '__main__':
    raise SystemExit(main())
