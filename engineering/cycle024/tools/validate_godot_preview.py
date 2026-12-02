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
from tools.frontier_demo import FrontierDemoSession
from pulsarark_lab.battle_state import decode, encode
from pulsarark_lab import planetary_autopilot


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


class ReconValidationSession(DemoSession):
    """Prepared observation fixture, not a paid match or a balance scenario.

    Initial mobile units are placed by the harness. All later movement, vision,
    remembered observations and commands use the real simulation and HTTP path.
    The hostile sentry retains its explicit Stop order; no android AI is run.
    """
    def __init__(self):
        super().__init__(ruleset=8)
        for side, kind, point in (
            ('human', 'scout', (10, 6)),
            ('human', 'scout', (10, 8)),
            ('human', 'harvester', (1, 5)),
            ('android', 'scout', (14, 6)),
        ):
            uid = self.op._add(side, kind, point)
            self.op.entities[uid].ready = 0
            self.op.command(side, uid, 'stop', None)
        self.op.step()

    def step(self):
        if self.op.winner is None:
            planetary_autopilot.apply(self.op, self.control_mode)
            self.op.step()


class EndgameValidationSession:
    """Prepared exhausted economy -> real scheduler -> SQLite reopen.

    The initial private checkpoint has two living headquarters, 20 credits per
    side, no army, paid queues, cargo or remaining ore. Only the setup is edited;
    terminal state, frozen report and ownership are produced by Frontier's
    ordinary trusted tick. No outcome is injected into an HTTP response.
    """
    def __init__(self, path):
        self.path = Path(path)
        self.session = FrontierDemoSession(self.path, ruleset=9)
        self.reopened = False
        self.before_resume = None
        self.after_resume = None
        self.action_count = 0
        self.terminal_action_attempts = 0
        with self.session.e.transaction() as db:
            blob = db.execute('SELECT snapshot FROM frontier_battles WHERE id=?',
                              (self.session.battle,)).fetchone()[0]
            op = decode(blob)
            op.credits = {side: 20 for side in ('human', 'android')}
            op.deposits = {position: 0 for position in op.deposits}
            db.execute('UPDATE frontier_battles SET snapshot=? WHERE id=?',
                       (encode(op), self.session.battle))
        self.initial = self.session.state()
        if self.initial['state'] != 'active' or self.initial.get('result') is not None:
            raise ValueError('Endgame fixture must start as a nonterminal operation')

    def state(self):
        return self.session.state()

    def action(self, data):
        self.action_count += 1
        if self.session.state()['state'] != 'active':
            self.terminal_action_attempts += 1
        return self.session.action(data)

    def step(self):
        self.session.step()
        current = self.session.state()
        if current['state'] != 'active' and not self.reopened:
            if current['state'] != 'draw' or current['result']['reason'] != 'economic_stalemate':
                raise ValueError('The real scheduler did not resolve the prepared economic stalemate')
            self.before_resume = current
            self.session = FrontierDemoSession(self.path, resume=True)
            self.after_resume = self.session.state()
            if self.before_resume != self.after_resume:
                raise ValueError('SQLite reopen changed the final public state')
            self.reopened = True

    def validation_evidence(self):
        if not self.reopened or self.before_resume != self.after_resume:
            raise ValueError('Endgame SQLite resume was not verified')
        if self.action_count != 1 or self.terminal_action_attempts:
            raise ValueError('Expected one active control command and no terminal POST requests')
        return {'prepared_start': {'headquarters': 2, 'armed_units': 0,
                                  'credits_each': 20, 'ore': 0, 'cargo': 0,
                                  'paid_queues': 0},
                'trusted_scheduler_resolved_draw': True,
                'sqlite_reopened': True,
                'complete_public_state_identical_after_resume': True,
                'terminal_post_requests': self.terminal_action_attempts,
                'final_result': self.after_resume['result'],
                'fabricated_terminal_response': False}


def validate(godot, output=None, *, scenario='all'):
    """Return evidence and status; persist logs only in an explicitly new folder."""
    logs = {}
    evidence = {'status': 'failed', 'godot_version': None, 'stages': [],
                'scenario_selection': scenario,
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

    def run_rts_session(base, ruleset, script, name, marker, key, tick_seconds, timeout, *, session_factory=None):
        # Commands and ticks share a worker, matching the actual local preview.
        # The client has no special endpoint to advance simulation time.
        session=session_factory() if session_factory else DemoSession(ruleset=ruleset)
        token=secrets.token_urlsafe(24)
        with PreviewServer(0,token,session) as server:
            stop=threading.Event()
            worker_errors=[]
            def serve_rts():
                last=monotonic();started=False
                try:
                    while not stop.is_set():
                        server.handle_request()
                        if not started:
                            started=getattr(server,'connected',False)
                            last=monotonic()
                        now=monotonic()
                        if started and now-last>=tick_seconds:
                            session.step();last=now
                except Exception as error:
                    worker_errors.append(str(error))
            thread=threading.Thread(target=serve_rts,daemon=True)
            thread.start()
            try:
                environment={**os.environ,'PULSAR_VALIDATION_PORT':str(server.server_port),
                             'PULSAR_VALIDATION_TOKEN':token}
                evidence[key]=run(name,[*base,'--script','res://'+script],env=environment,
                                  marker=marker,timeout=timeout)
                if worker_errors:
                    raise RuntimeError('RTS scheduler failed: '+worker_errors[0])
                if hasattr(session, 'validation_evidence'):
                    evidence[key]['server_verification'] = session.validation_evidence()
            finally:
                stop.set();thread.join(3)
                if thread.is_alive():raise RuntimeError('RTS scheduler did not stop')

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
        evidence['harness_sha256']={
            str(path.relative_to(ROOT)):hashlib.sha256(path.read_bytes()).hexdigest()
            for path in sorted([*harness.glob('*.gd'),Path(__file__).resolve()])}
        evidence['python_sha256']={
            str(path.relative_to(ROOT)):hashlib.sha256(path.read_bytes()).hexdigest()
            for path in sorted([*(ROOT/'pulsarark_lab').glob('*.py'),
                                ROOT/'tools/operation_demo.py',ROOT/'tools/space_combat_demo.py'])}
        with tempfile.TemporaryDirectory(prefix='pulsarark-godot-validation-') as directory:
            project = Path(directory) / 'project'
            project.mkdir()
            shutil.copytree(source, project / 'addons' / 'pulsarark_visuals')
            for name in ('smoke.gd', 'rts_smoke.gd', 'logistics_smoke.gd', 'orders_smoke.gd', 'base_smoke.gd', 'traffic_smoke.gd', 'recon_smoke.gd', 'endgame_smoke.gd', 'worlds_http_smoke.gd', 'validate_addon.gd'):
                shutil.copy2(harness / name, project / name)
            (project / 'project.godot').write_text(PROJECT, encoding='utf-8')
            base = ['--headless', '--path', str(project)]
            run('godot-addon-import', [*base, '--editor', '--quit'])
            evidence['native_load_and_instantiate'] = run(
                'godot-addon-load', [*base, '--script', 'res://validate_addon.gd'],
                marker='PULSAR_ALL_ADDON_LOAD_OK ', timeout=30)
            if scenario == 'all':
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
                run_rts_session(base,2,'rts_smoke.gd','godot-rts-smoke','PULSAR_RTS_SMOKE_OK ',
                                'live_rts_godot_to_python_http',.2,25)
                run_rts_session(base,3,'logistics_smoke.gd','godot-logistics-smoke','PULSAR_LOGISTICS_SMOKE_OK ',
                                'live_logistics_godot_to_python_http',.4,35)
                run_rts_session(base,4,'orders_smoke.gd','godot-orders-smoke','PULSAR_ORDERS_SMOKE_OK ',
                                'live_tactical_orders_godot_to_python_http',.3,45)
                run_rts_session(base,5,'base_smoke.gd','godot-base-smoke','PULSAR_BASE_SMOKE_OK ',
                                'live_base_service_godot_to_python_http',.4,50)
                run_rts_session(base,6,'traffic_smoke.gd','godot-traffic-smoke','PULSAR_TRAFFIC_SMOKE_OK ',
                                'live_traffic_godot_to_python_http',.4,50)
            if scenario in ('all', 'recon'):
                run_rts_session(base,8,'recon_smoke.gd','godot-recon-smoke','PULSAR_RECON_SMOKE_OK ',
                                'live_recon_godot_to_python_http',.4,45,session_factory=ReconValidationSession)
            if scenario in ('all', 'endgame'):
                run_rts_session(base,9,'endgame_smoke.gd','godot-endgame-smoke','PULSAR_ENDGAME_SMOKE_OK ',
                                'live_endgame_godot_to_python_http',1.0,25,
                                session_factory=lambda: EndgameValidationSession(Path(directory) / 'endgame.db'))
            if scenario in ('all', 'worlds'):
                run_rts_session(base,10,'worlds_http_smoke.gd','godot-worlds-http','PULSAR_WORLDS_HTTP_OK ',
                                'live_worlds_godot_to_python_http',.45,60,
                                session_factory=lambda: DemoSession(10,profile='earthlike_valley',size=128,
                                                                    faction='frontier',enemy_faction='mycel'))
            evidence['status'] = 'passed'
    except (OSError, RuntimeError, ValueError) as error:
        evidence['error'] = str(error)
    if output is not None:
        for name, log in logs.items():
            (output / name).write_text(log, encoding='utf-8')
        (output / 'godot-validation024.json').write_text(
            json.dumps(evidence, indent=2) + '\n', encoding='utf-8')
    elif evidence['status'] != 'passed':
        for name, log in logs.items():
            print(name + '\n' + log, file=sys.stderr)
    return evidence


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--godot', help='Godot 4 executable; defaults to godot or godot4 on PATH')
    parser.add_argument('--output', type=Path, help='New directory for JSON and logs; must not exist')
    parser.add_argument('--scenario', choices=('all', 'recon', 'endgame', 'worlds'), default='all',
                        help='all: old scenarios plus paid worlds; others: import/load and the selected live scenario')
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
    result = validate(godot, output, scenario=args.scenario)
    print(json.dumps(result, indent=2))
    return 0 if result['status'] == 'passed' else 1


if __name__ == '__main__':
    raise SystemExit(main())
