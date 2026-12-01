"""Reproducible cycle-015 fixtures in temporary databases; no user saves opened."""
from collections import Counter
import json
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory
from tools.space_combat_demo import CombatDemoSession
from tools.frontier_demo import FrontierDemoSession, GALAXY, PLAYER
from pulsarark_lab.economy import Economy
from pulsarark_lab.fleet_roster import FleetRoster
from pulsarark_lab.space_combat import SpaceCombat
from pulsarark_lab.planetary_terrain import operation_for
from pulsarark_lab import planetary_autopilot


def clone(source, destination):
    source_db = sqlite3.connect(source)
    target_db = sqlite3.connect(destination)
    try:
        source_db.backup(target_db)
    finally:
        target_db.close()
        source_db.close()


def run():
    with TemporaryDirectory(prefix='pulsarark-cycle015-') as directory:
        directory = Path(directory)
        session = CombatDemoSession(directory / 'manual-auto.db', ships=3)
        initial = session.state()
        selected = initial['roster']['ships'][1]['id']
        first = session.action({'action': 'stance', 'request_id': 'selected-manual',
                                'revision': 0, 'stance': 'guard', 'orders': {selected: 'attack'}})
        automatic = session.action({'action': 'auto', 'request_id': 'automatic', 'revision': 1,
                                    'steps': 1, 'policy': 'balanced'})
        final = session.action({'action': 'stance', 'request_id': 'fleet-manual',
                                'revision': 2, 'stance': 'attack'})
        assert final['battle']['state'] == 'won'
        frozen = final['battle']
        hurt = next(s for s in final['roster']['ships'] if s['condition']['hp'] < s['condition']['max_hp'])
        repair = session.action({'action': 'repair_ship', 'request_id': 'selected-repair',
                                 'ship_id': hurt['id'], 'revision': hurt['condition']['revision']})
        assert repair['battle'] == frozen
        session.combat.auto(session.galaxy, session.player, session.encounter, 'automatic', 1, 1, 'balanced')
        assert session.state() == {k: v for k, v in repair.items() if k != 'receipt'}
        switching = {'initial': initial, 'manual_selected': first['battle'],
                     'automatic': automatic['receipt'], 'manual_finish': frozen,
                     'reward_credits': final['credits'] - initial['credits'],
                     'repair': repair['receipt'], 'frozen_history_preserved': True}

        automatic_session = CombatDemoSession(directory / 'auto.db', ships=3)
        clone(directory / 'auto.db', directory / 'manual-clone.db')
        args = (automatic_session.galaxy, automatic_session.player, automatic_session.encounter)
        output = automatic_session.combat.auto(*args, 'autopilot', 0, 8, 'balanced')
        manual = SpaceCombat(Economy(directory / 'manual-clone.db'))
        for step in output['steps']:
            replay = manual.act(*args, 'manual-' + str(step['revision']), step['revision'] - 1,
                                step['stance'], step['orders'])
        same_roster = (FleetRoster(manual.e).view(*args[:2], automatic_session.fleet)
                       == automatic_session.roster.view(*args[:2], automatic_session.fleet))
        same_wallet = manual.e.balance(args[1], 'credits') == automatic_session.e.balance(args[1], 'credits')
        assert replay == output['battle'] and same_roster and same_wallet
        replay_check = {'battle_equal': True, 'roster_equal': same_roster, 'credits_equal': same_wallet,
                        'trace': output['steps'], 'result': output['battle']}

        planet = FrontierDemoSession(directory / 'planet.db')
        planet.f.set_battle_control(GALAXY, PLAYER, planet.battle, 'auto', planet.state()['revision'], 'auto')
        for _ in range(400):
            if planet.state()['state'] != 'active':
                break
            planet.step()
        settled = planet.state()
        persistent = {'biome': settled['biome'], 'ticks': settled['tick'], 'outcome': settled['state'],
                      'new_owner_is_player': settled['frontier']['owner'] == PLAYER,
                      'credits': settled['credits']}

    baseline = json.loads((Path(__file__).resolve().parents[1] / 'cycle014-control.json').read_text())
    old = {(m['kind'], m['seed']): m for m in baseline['rts_matches']}
    matches = []
    for kind in ('rocky', 'ice'):
        for seed in range(4):
            op = operation_for(f'auto014-{kind}-{seed}', kind)
            for _ in range(400):
                if op.winner:
                    break
                planetary_autopilot.apply(op, 'auto')
                op.android_turn()
                op.step()
            previous = old[kind, seed]
            matches.append({'kind': kind, 'seed': seed, 'biome': op.biome,
                            'winner': op.winner or 'timeout', 'ticks': op.tick,
                            'player_credits': op.credits['human'],
                            'cycle014_winner': previous['winner'], 'cycle014_ticks': previous['ticks']})
    return {'cycle': 15, 'squadron_switch': switching, 'manual_auto_equivalence': replay_check,
            'persistent_rts': persistent, 'rts_matches': matches,
            'outcomes': dict(Counter(m['winner'] for m in matches)),
            'scope': 'Deterministic laboratory fixtures, same eight RTS map IDs/opponent as cycle014; not a player win-rate study.'}


if __name__ == '__main__':
    print(json.dumps(run(), ensure_ascii=False, indent=2))
