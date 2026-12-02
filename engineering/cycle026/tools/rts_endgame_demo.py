"""Compare ordinary paid v8/v9 matches and record actual endgame decisions.

No units, credits, terrain or checkpoints are injected into these matches.
Both sides use the ordinary auto controller and the same public rules. The old
version is allowed to run to the diagnostic limit; that limit is not a draw.
The evidence in this diagnostic contains private synthetic state and must not
be used as a client API. Existing output files are never replaced.
"""
import argparse
from collections import Counter
import hashlib
import json
from pathlib import Path

from pulsarark_lab.battle_state import encode
from pulsarark_lab.planetary_operations import SIDES, UNITS
from pulsarark_lab.planetary_terrain import operation_for
from pulsarark_lab import planetary_autopilot
from tools.rts_tactics_demo import _economy, _require


def evidence(op):
    """Independent optimistic upper bound, kept out of public views."""
    ore = sum(op.deposits.values())
    cheapest = min(spec[0] for spec in UNITS.values() if spec[3] > 0)
    return {
        'minimum_armed_unit_cost': cheapest,
        'remaining_world_ore': ore,
        'sides': {
            side: {
                'credits': op.credits[side],
                'cargo': sum(e.cargo for e in op.entities.values() if e.side == side),
                'optimistic_future_credits': op.credits[side] + ore + sum(
                    e.cargo for e in op.entities.values() if e.side == side),
                'armed_entities': sum(e.kind in UNITS and UNITS[e.kind][3] > 0
                                      for e in op.entities.values() if e.side == side),
                'paid_armed_units': sum(
                    UNITS[kind][3] > 0
                    for factory, queue in op.queues.items()
                    if factory in op.entities and op.entities[factory].side == side
                    for kind, _ in queue),
            }
            for side in SIDES
        },
    }


def comparable_checkpoint(op):
    result = json.loads(encode(op))
    for key in ('version', 'ruleset', 'outcome_reason', 'finished_tick'):
        result.pop(key, None)
    return result


def advance(op):
    planetary_autopilot.apply(op, 'auto')
    if op.winner is None:
        op.android_turn()
    op.step()


def match(kind, seed, limit=400):
    body = f'auto014-{kind}-{seed}'
    old = operation_for(body, kind, ruleset=8)
    current = operation_for(body, kind, ruleset=9)
    initial_ore = sum(current.deposits.values())
    _require(initial_ore == sum(old.deposits.values()) == 460, 'unexpected initial resource total')
    _require(comparable_checkpoint(old) == comparable_checkpoint(current), 'starting states differ')
    matched = 1
    decision = None
    for _ in range(limit):
        if current.winner is not None:
            break
        advance(old)
        advance(current)
        _economy(old, initial_ore)
        _economy(current, initial_ore)
        previous_state = comparable_checkpoint(old)
        new_state = comparable_checkpoint(current)
        if current.outcome_reason == 'economic_stalemate':
            _require(old.winner is None and current.winner == 'draw', 'economic outcome changed winner')
            new_state['winner'] = None
            decision = evidence(current)
            _require(all(side['armed_entities'] == side['paid_armed_units'] == 0
                         and side['optimistic_future_credits'] < decision['minimum_armed_unit_cost']
                         for side in decision['sides'].values()), 'economic draw lacks sufficient proof')
        _require(previous_state == new_state, 'ruleset 9 changed gameplay before the outcome decision')
        matched += 1
    final_checkpoint = encode(current)
    final_views = [current.view(side) for side in SIDES]
    if current.winner is not None:
        advance(current)
        _require(encode(current) == final_checkpoint
                 and [current.view(side) for side in SIDES] == final_views,
                 'terminal operation changed on an additional ordinary auto tick')
    while old.winner is None and old.tick < limit:
        advance(old)
        _economy(old, initial_ore)
    return {
        'map_id': body, 'kind': kind, 'seed': seed,
        'setup': 'Ordinary paid auto play; no state injection or free entities.',
        'ruleset_9': {
            'tick': current.tick, 'winner': current.winner,
            'result': current.view('human')['result'],
            'diagnostic_status': 'finished' if current.winner is not None else 'tick_limit_reached',
            'checkpoint_sha256': hashlib.sha256(final_checkpoint.encode()).hexdigest(),
            'terminal_frozen': current.winner is not None,
            'economy': _economy(current, initial_ore),
        },
        'ruleset_8': {
            'tick': old.tick, 'winner': old.winner,
            'diagnostic_status': 'finished' if old.winner is not None else 'tick_limit_reached',
            'economy': _economy(old, initial_ore),
        },
        'identical_gameplay_checkpoints_through_decision': matched,
        'server_only_decision_evidence': decision,
    }


def run():
    matches = [match(kind, seed) for kind in ('rocky', 'ice') for seed in range(4)]
    return {
        'scope': 'Eight fixed synthetic maps; regression evidence, not player balance or network load.',
        'diagnostic_tick_limit': 400,
        'ruleset_9_outcomes': dict(Counter(
            m['ruleset_9']['result']['reason'] if m['ruleset_9']['result'] else 'tick_limit_reached'
            for m in matches)),
        'ruleset_8_outcomes': dict(Counter(m['ruleset_8']['diagnostic_status'] for m in matches)),
        'matches': matches,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path)
    args = parser.parse_args()
    if args.output and args.output.exists():
        parser.error('output already exists; choose a new evidence file')
    report = run()
    text = json.dumps(report, ensure_ascii=False, indent=2) + '\n'
    if args.output:
        with args.output.open('x', encoding='utf-8') as destination:
            destination.write(text)
        print(json.dumps({
            'output': str(args.output), 'ruleset_9_outcomes': report['ruleset_9_outcomes'],
            'ruleset_8_outcomes': report['ruleset_8_outcomes'],
            'decision_ticks': [m['ruleset_9']['tick'] for m in report['matches']],
        }, ensure_ascii=False))
    else:
        print(text, end='')


if __name__ == '__main__':
    main()
