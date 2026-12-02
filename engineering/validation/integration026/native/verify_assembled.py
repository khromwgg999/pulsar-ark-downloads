"""Validate the delivered engineering workspace, never a copied replacement project."""
import hashlib
import json
import os
from pathlib import Path
import re
import secrets
import subprocess
import sys
import threading
from time import monotonic

sys.dont_write_bytecode = True
WORKSPACE = Path('/workspace/scratch/0d27d28ad7ad/build026/PulsarArk_ENGINEERING_026')
OUTPUT = Path(__file__).resolve().parent
PACKAGE = WORKSPACE / 'engineering' / 'cycle026'
PROJECT = WORKSPACE / 'godot_project'
GODOT = '/usr/local/bin/godot'
MANIFEST_PATH = WORKSPACE / 'MANIFEST.json'
manifest = json.loads(MANIFEST_PATH.read_text(encoding='utf-8'))
expected_manifest_hash = hashlib.sha256(MANIFEST_PATH.read_bytes()).hexdigest()
ERROR_PATTERN = re.compile(r'(^|\n)(?:SCRIPT |SHADER )?ERROR:|Parse Error|Assertion failed', re.I)
evidence = {
    'status': 'failed',
    'source_commit': manifest['source_commit'],
    'source_tree': manifest['source_tree'],
    'workspace_manifest_sha256': expected_manifest_hash,
    'actual_project': str(PROJECT),
    'actual_server_package': str(PACKAGE),
    'scope': 'Three headless stages against the assembled delivered workspace.',
    'stages': [],
    'not_verified': ['Rendered pixels', 'GPU rendering', 'Android export or physical device',
                     'Performance or network load', 'Automatic polling and retry lifecycle'],
}


def verify_manifest():
    failures = []
    for entry in manifest['files']:
        path = WORKSPACE / entry['path']
        if path.is_symlink() or not path.is_file():
            failures.append({'path': entry['path'], 'reason': 'missing_or_nonregular'})
            continue
        data = path.read_bytes()
        if len(data) != entry['size_bytes']:
            failures.append({'path': entry['path'], 'reason': 'size_mismatch'})
        if hashlib.sha256(data).hexdigest() != entry['sha256']:
            failures.append({'path': entry['path'], 'reason': 'sha256_mismatch'})
        expected_executable = entry['mode'] == '100755'
        if bool(path.stat().st_mode & 0o111) != expected_executable:
            failures.append({'path': entry['path'], 'reason': 'executable_mode_mismatch'})
    unchanged_manifest = hashlib.sha256(MANIFEST_PATH.read_bytes()).hexdigest() == expected_manifest_hash
    return {'files_checked': len(manifest['files']), 'manifest_unchanged': unchanged_manifest,
            'failures': failures, 'passed': not failures and unchanged_manifest,
            'generated_import_caches_outside_manifest_ignored': True}


def run_stage(name, arguments, *, environment=None, marker=None, timeout=45, redact=None):
    start = monotonic()
    command = [GODOT, *arguments]
    try:
        result = subprocess.run(command, text=True, capture_output=True,
                                env=environment, timeout=timeout)
        log = result.stdout + result.stderr
        code = result.returncode
    except subprocess.TimeoutExpired as exc:
        def text(value):
            return value.decode('utf-8', 'replace') if isinstance(value, bytes) else value or ''
        log = text(exc.stdout) + text(exc.stderr) + '\nValidation process timed out.\n'
        code = -1
    if redact:
        log = log.replace(redact, '<redacted-local-token>')
    path = OUTPUT / (name + '.log')
    path.write_text(log, encoding='utf-8')
    matched = next((line[len(marker):] for line in log.splitlines()
                    if line.startswith(marker)), None) if marker else None
    passed = code == 0 and not ERROR_PATTERN.search(log) and (not marker or matched is not None)
    stage = {'name': name, 'status': 'passed' if passed else 'failed',
             'exit_code': code, 'seconds': round(monotonic() - start, 3),
             'command': command, 'log': path.name, 'error_scan_passed': not bool(ERROR_PATTERN.search(log))}
    if marker:
        stage['required_marker'] = marker.rstrip()
    evidence['stages'].append(stage)
    print(json.dumps({'stage': name, 'status': stage['status'], 'exit_code': code}), flush=True)
    if not passed:
        raise RuntimeError(name + ' failed; inspect ' + path.name)
    return json.loads(matched) if marker else log


try:
    assert manifest['source_commit'] == '9c134bc0d792f94ee9b35560e6e55bfc3205273c'
    evidence['manifest_verification_before'] = verify_manifest()
    if not evidence['manifest_verification_before']['passed']:
        raise RuntimeError('Delivered source manifest does not match before native validation')
    version = subprocess.run([GODOT, '--version'], text=True, capture_output=True,
                             timeout=10, check=True).stdout.strip()
    if not version.startswith('4.'):
        raise RuntimeError('Godot 4 required')
    evidence['godot_version'] = version
    base = ['--headless', '--path', str(PROJECT)]
    run_stage('assembled-import', [*base, '--editor', '--quit'], timeout=90)
    run_stage('assembled-main-scene', [*base, '--quit-after', '6'], timeout=40)

    sys.path.insert(0, str(PACKAGE))
    from tools import validate_godot_preview as validation
    if not Path(validation.__file__).resolve().is_relative_to(PACKAGE):
        raise RuntimeError('HTTP session implementation did not come from assembled package')
    evidence['server_validation_module'] = str(Path(validation.__file__).resolve())
    script = PACKAGE / 'tools' / 'godot_validation' / 'hud_http_smoke.gd'
    evidence['hud_harness_sha256'] = hashlib.sha256(script.read_bytes()).hexdigest()
    session = validation.ControlsValidationSession()
    token = secrets.token_urlsafe(24)
    with validation.PreviewServer(0, token, session) as server:
        stop = threading.Event()
        worker_errors = []

        def serve():
            last = monotonic()
            started = False
            try:
                while not stop.is_set():
                    server.handle_request()
                    if not started:
                        started = getattr(server, 'connected', False)
                        last = monotonic()
                    now = monotonic()
                    if started and now - last >= 0.6:
                        session.step()
                        last = now
            except Exception as error:
                worker_errors.append(str(error).replace(token, '<redacted-local-token>'))

        thread = threading.Thread(target=serve, daemon=True)
        thread.start()
        try:
            environment = {**os.environ, 'PULSAR_VALIDATION_PORT': str(server.server_port),
                           'PULSAR_VALIDATION_TOKEN': token, 'PYTHONDONTWRITEBYTECODE': '1'}
            evidence['hud_http'] = run_stage('assembled-hud-http', [*base, '--script', str(script)],
                environment=environment, marker='PULSAR_HUD_HTTP_OK ', timeout=40, redact=token)
            if worker_errors:
                raise RuntimeError('RTS scheduler failed: ' + worker_errors[0])
            evidence['hud_http']['server_verification'] = session.validation_evidence()
        finally:
            stop.set()
            thread.join(3)
            if thread.is_alive():
                raise RuntimeError('RTS scheduler did not stop')
    evidence['status'] = 'passed'
except Exception as exc:
    evidence['error'] = str(exc)
finally:
    evidence['manifest_verification_after'] = verify_manifest()
    if not evidence['manifest_verification_after']['passed']:
        evidence['status'] = 'failed'
        evidence['error'] = 'Delivered source manifest changed during native validation'
    (OUTPUT / 'assembled-native.json').write_text(json.dumps(evidence, indent=2) + '\n', encoding='utf-8')
    print(json.dumps({'status': evidence['status'], 'evidence': str(OUTPUT / 'assembled-native.json'),
                      'stages': len(evidence['stages']), 'source_manifest_matches':
                          evidence['manifest_verification_after']['passed']}), flush=True)
sys.exit(0 if evidence['status'] == 'passed' else 1)
