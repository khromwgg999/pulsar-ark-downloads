"""Compare checkpoints and both observer views with a separate prior package.

The baseline is imported in its own process from the supplied directory. Both
processes receive the exact same deterministic ordinary-auto probe. This checks
existing rulesets 1..6, 8 and 9; missing ruleset 7 is never guessed or migrated.
It is a bounded regression check, not proof of all possible legacy states.
"""
import argparse
import json
import os
from pathlib import Path
import subprocess
import sys


PROBE = '''
import hashlib
import json
from pulsarark_lab.battle_state import encode
from pulsarark_lab.planetary_operations import Operation
from pulsarark_lab import planetary_autopilot
report = {}
for version in (1,2,3,4,5,6,8,9):
    op = Operation(ruleset=version)
    checkpoints = hashlib.sha256()
    views = hashlib.sha256()
    for index in range(201):
        checkpoints.update((encode(op) + "\\n").encode())
        for side in ('human','android'):
            views.update((json.dumps(op.view(side), sort_keys=True, separators=(',',':')) + "\\n").encode())
        if index < 200 and op.winner is None:
            planetary_autopilot.apply(op, 'auto')
            op.android_turn()
            op.step()
    report[str(version)] = {
        'checkpoint_count': 201, 'public_view_count': 402,
        'checkpoint_sha256': checkpoints.hexdigest(), 'views_sha256': views.hexdigest(),
        'final_tick': op.tick, 'winner': op.winner,
    }
print(json.dumps(report, sort_keys=True))
'''


def probe(directory):
    environment = dict(os.environ)
    environment.pop('PYTHONPATH', None)
    environment['PYTHONDONTWRITEBYTECODE'] = '1'
    completed = subprocess.run([sys.executable, '-c', PROBE], cwd=directory,
                               env=environment, text=True, capture_output=True)
    if completed.returncode:
        raise RuntimeError(f'Compatibility probe failed in {directory.name}:\n{completed.stderr[-3000:]}')
    return json.loads(completed.stdout)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--baseline', required=True, type=Path)
    parser.add_argument('--output', required=True, type=Path)
    args = parser.parse_args()
    baseline = args.baseline.resolve()
    current = Path(__file__).resolve().parents[1]
    if baseline == current or not (baseline / 'pulsarark_lab' / 'planetary_operations.py').is_file():
        parser.error('baseline must be a separate existing engineering package')
    if args.output.exists():
        parser.error('output already exists; choose a new evidence file')
    before = probe(baseline)
    after = probe(current)
    matches = {version: before[version] == after[version] for version in before}
    report = {
        'scope': 'Separate Python processes, ordinary auto play, 201 checkpoints and 402 observer views per version.',
        'baseline_package': baseline.name, 'current_package': current.name,
        'versions_match': matches, 'all_match': all(matches.values()),
        'baseline': before, 'current': after,
    }
    with args.output.open('x', encoding='utf-8') as destination:
        json.dump(report, destination, ensure_ascii=False, indent=2)
        destination.write('\n')
    print(json.dumps({'output': str(args.output), 'all_match': report['all_match'], 'versions_match': matches}))
    if not report['all_match']:
        raise SystemExit('Legacy checkpoint/public projection changed')


if __name__ == '__main__':
    main()
