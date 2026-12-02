"""Capture the real Godot HUD on a graphical host, using public prepared fixtures.

Run from the packet root with a NEW output directory:
    python -m tools.capture_hud --output /path/to/hud-captures

--validate-only imports the disposable project and verifies that the capture
script refuses headless rendering. It produces no screenshots and does not
establish visual quality. No HTTP server, token or production endpoint is used.
"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import struct
import subprocess
import sys
import tempfile
from time import monotonic

ROOT = Path(__file__).resolve().parents[1]
if __package__ in (None, ''):
    sys.path.insert(0, str(ROOT))

from tools.validate_godot_preview import ControlsValidationSession

ERROR = re.compile(r'(^|\n)(?:SCRIPT |SHADER )?ERROR:|Parse Error|Assertion failed', re.I)
PROJECT = '''config_version=5
[application]
config/name="PulsarArk disposable HUD capture"
[display]
window/size/viewport_width=1280
window/size/viewport_height=720
window/stretch/mode="disabled"
[rendering]
renderer/rendering_method="gl_compatibility"
'''


def make_fixtures():
    active_session = ControlsValidationSession()
    active = active_session.state()
    if active_session.hidden_enemy in {unit['id'] for unit in active['entities']}:
        raise RuntimeError('Capture fixture unexpectedly exposes its hidden enemy')
    # Explicit exhausted-economy preparation, followed by an ordinary real tick.
    # This is a visual fixture, not a played or paid match.
    terminal_session = ControlsValidationSession()
    operation = terminal_session.op
    for uid in list(operation.entities):
        if operation.entities[uid].kind != 'hq':
            del operation.entities[uid]
    operation.credits = {side: 20 for side in ('human', 'android')}
    operation.deposits = {point: 0 for point in operation.deposits}
    operation.step()
    terminal = terminal_session.state()
    if terminal.get('winner') != 'draw' or terminal.get('result', {}).get('reason') != 'economic_stalemate':
        raise RuntimeError('Trusted tick did not produce the prepared terminal fixture')
    return {
        'scope': 'Public human-view snapshots of explicitly prepared unpaid fixtures. '
                 'The active army is three placed scouts; terminal outcome follows a real tick '
                 'after preparing an exhausted economy. No gameplay session or Android claim.',
        'active': active,
        'terminal': terminal,
        'selected_ids': active_session.prepared_units,
        'captures': [
            {'name': 'desktop_orders', 'size': [1280, 720], 'tab': 'orders', 'text_scale': 1.0},
            {'name': 'portrait_army', 'size': [390, 844], 'tab': 'army', 'text_scale': 1.0},
            {'name': 'landscape_base', 'size': [844, 390], 'tab': 'base', 'text_scale': 1.0},
            {'name': 'portrait_settings_large', 'size': [390, 844], 'tab': 'connection',
             'text_scale': 1.3, 'safe_area': [0, 40, 390, 780]},
            {'name': 'landscape_safe_large', 'size': [844, 390], 'tab': 'base',
             'text_scale': 1.3, 'safe_area': [44, 20, 756, 350]},
            {'name': 'landscape_terminal', 'size': [844, 390], 'tab': 'overview',
             'text_scale': 1.3, 'safe_area': [44, 20, 756, 350], 'terminal': True},
        ],
    }


def copy_project(target):
    source = ROOT / 'godot_addon/pulsarark_visuals'
    shutil.copytree(source, target / 'addons/pulsarark_visuals',
                    ignore=shutil.ignore_patterns('.godot', '*.import', '__pycache__'))
    shutil.copy2(ROOT / 'tools/godot_validation/capture_hud.gd', target / 'capture_hud.gd')
    (target / 'project.godot').write_text(PROJECT, encoding='utf-8')
    return {
        str(path.relative_to(target)): hashlib.sha256(path.read_bytes()).hexdigest()
        for path in sorted(target.rglob('*')) if path.is_file()
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', required=True, type=Path)
    parser.add_argument('--godot', default='godot')
    parser.add_argument('--validate-only', action='store_true',
                        help='Native import and negative headless guard only; no rendered images.')
    args = parser.parse_args()
    output = args.output.resolve()
    if output.exists():
        parser.error('Output must be a new directory; existing evidence is never overwritten.')
    output.mkdir(parents=True)
    report = {
        'status': 'failed', 'mode': 'validate_only' if args.validate_only else 'graphical_capture',
        'rendered_images': False, 'stages': [],
        'not_verified': ['Rendered visual appearance', 'Android export/device and real cutouts',
                         'Physical touch input', 'Performance or network load', 'Original game integration'],
        'tool_sha256': hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
    }

    def run(name, command, *, environment=None, marker=None, expected_code=0, timeout=120):
        start = monotonic()
        try:
            completed = subprocess.run(command, capture_output=True, text=True,
                                       env=environment, timeout=timeout)
            code = completed.returncode
            log = completed.stdout + completed.stderr
        except subprocess.TimeoutExpired as error:
            code = -1
            log = ''.join(value.decode('utf-8', errors='replace') if isinstance(value, bytes) else value or ''
                          for value in (error.stdout, error.stderr)) + '\nCapture process timed out.\n'
        (output / (name + '.log')).write_text(log, encoding='utf-8')
        match = next((line[len(marker):] for line in log.splitlines() if line.startswith(marker)), None) if marker else None
        ok = code == expected_code and not ERROR.search(log) and (marker is None or match is not None)
        report['stages'].append({'name': name, 'status': 'passed' if ok else 'failed',
                                 'exit_code': code, 'seconds': round(monotonic() - start, 3),
                                 'log': name + '.log'})
        if not ok:
            raise RuntimeError(name + ' failed; inspect its log')
        return json.loads(match) if marker else log.strip()

    try:
        godot = shutil.which(args.godot)
        if not godot:
            raise RuntimeError('Godot executable is unavailable')
        version = run('godot-version', [godot, '--version'], timeout=10)
        if not re.match(r'^4\.', version):
            raise RuntimeError('Godot 4 is required')
        report['godot_version'] = version
        if not args.validate_only and sys.platform.startswith('linux') and not (
                os.environ.get('DISPLAY') or os.environ.get('WAYLAND_DISPLAY')):
            raise RuntimeError('A working graphical DISPLAY or WAYLAND_DISPLAY is required; '
                               'use --validate-only solely to verify native import and headless refusal.')
        fixtures = make_fixtures()
        fixture_path = output / 'public-hud-fixtures.json'
        fixture_path.write_text(json.dumps(fixtures, ensure_ascii=False, separators=(',', ':')) + '\n',
                                encoding='utf-8')
        report['fixture_scope'] = fixtures['scope']
        report['fixture_sha256'] = hashlib.sha256(fixture_path.read_bytes()).hexdigest()
        report['fixture_source_sha256'] = {
            str(path.relative_to(ROOT)): hashlib.sha256(path.read_bytes()).hexdigest()
            for path in sorted([*(ROOT / 'pulsarark_lab').glob('*.py'),
                                ROOT / 'tools/operation_demo.py', ROOT / 'tools/validate_godot_preview.py'])
        }
        with tempfile.TemporaryDirectory(prefix='pulsarark-hud-capture-') as directory:
            project = Path(directory)
            report['copied_project_sha256'] = copy_project(project)
            run('godot-import', [godot, '--headless', '--path', str(project), '--editor', '--quit'])
            environment = {**os.environ, 'PULSAR_HUD_FIXTURE': str(fixture_path),
                           'PULSAR_HUD_OUTPUT': str(output)}
            if args.validate_only:
                report['headless_guard'] = run('godot-headless-refusal',
                    [godot, '--headless', '--path', str(project), '--script', 'res://capture_hud.gd'],
                    environment=environment, marker='PULSAR_HUD_CAPTURE_REFUSED ', expected_code=2, timeout=20)
                if list(output.glob('*.png')):
                    raise RuntimeError('Headless validation unexpectedly produced image files')
                report['status'] = 'validation_passed_capture_not_run'
            else:
                report['capture'] = run('godot-hud-capture',
                    [godot, '--rendering-method', 'gl_compatibility', '--audio-driver', 'Dummy',
                     '--path', str(project), '--script', 'res://capture_hud.gd'],
                    environment=environment, marker='PULSAR_HUD_CAPTURE_OK ', timeout=240)
                expected = {item['name']: item for item in fixtures['captures']}
                files = report['capture'].get('files', [])
                if len(files) != len(expected) or {item.get('name') for item in files} != set(expected):
                    raise RuntimeError('Capture matrix is incomplete or contains duplicate names')
                for item in files:
                    filename = item.get('file', '')
                    if filename != item['name'] + '.png':
                        raise RuntimeError('Unexpected capture path')
                    path = output / filename
                    data = path.read_bytes()
                    if data[:8] != b'\x89PNG\r\n\x1a\n' or data[12:16] != b'IHDR':
                        raise RuntimeError('Invalid PNG capture')
                    dimensions = list(struct.unpack('>II', data[16:24]))
                    if dimensions != expected[item['name']]['size']:
                        raise RuntimeError('Window manager changed requested capture dimensions')
                    item['sha256'] = hashlib.sha256(data).hexdigest()
                    item['size_bytes'] = len(data)
                report['rendered_images'] = True
                # A produced frame is review evidence, not a visual-quality approval.
                report['not_verified'][0] = 'Human visual acceptance of the captured frames'
                report['status'] = 'captured_for_visual_review'
    except (OSError, RuntimeError, ValueError) as error:
        report['error'] = str(error)
    destination = output / 'hud-capture026.json'
    destination.write_text(json.dumps(report, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    print(json.dumps({'status': report['status'], 'rendered_images': report['rendered_images'],
                      'report': str(destination), 'error': report.get('error')}, ensure_ascii=False))
    return 0 if report['status'] != 'failed' else 1


if __name__ == '__main__':
    raise SystemExit(main())
