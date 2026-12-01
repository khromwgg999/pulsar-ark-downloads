"""Reproducible RTS-016 fixtures; no production data or graphical benchmark.

Run: python -m tools.rts_foundation_demo
The eight maps reuse prior map IDs, but ruleset 2 changes the combat/economy
rules. Their outcomes are a new fixture baseline, not an AI improvement score.
"""
from collections import Counter
import hashlib
import json
from pathlib import Path
import tempfile

from pulsarark_lab.battle_state import encode, decode
from pulsarark_lab.planetary_operations import Operation
from pulsarark_lab.planetary_terrain import operation_for
from pulsarark_lab import planetary_autopilot, rts_rules
from tools.frontier_demo import FrontierDemoSession, PLAYER


def run():
    op=Operation(ruleset=2)
    trace=[]
    def record(event):
        trace.append({'event':event,'tick':op.tick,'credits':op.credits['human'],
                      'energy':op.energy('human'),
                      'completed':op.catalogue('human')['completed_buildings']})
    record('initial')
    op.build('human','generator',(1,2));record('generator_started')
    op.step()
    saved=encode(op);op=decode(saved)
    assert op.ruleset==2 and encode(op)==saved and op.energy('human')==(10,0)
    op.step();record('generator_completed_after_restore')
    op.build('human','refinery',(2,1));record('refinery_started')
    for _ in range(3):op.step()
    record('refinery_completed')
    factory=op.build('human','factory',(2,2));record('factory_started')
    for _ in range(4):op.step()
    record('factory_completed')
    op.train('human',factory,'harvester');record('harvester_ordered')
    for _ in range(2):op.step()
    miner=next(e.id for e in op.entities.values() if e.side=='human' and e.kind=='harvester')
    op.command('human',miner,'harvest',(3,3))
    for _ in range(4):op.step()
    record('legacy_style_mining_started')

    shots={}
    for attacker in ('scout','rover','warden'):
        shots[attacker]={}
        for target,armor in (('scout','light'),('rover','armored'),('generator','structure')):
            battle=Operation(ruleset=2)
            shooter=battle._add('human',attacker,(4,4))
            victim=battle._add('android',target,(5,4))
            hp=battle.entities[victim].hp
            battle.command('human',shooter,'attack',victim);battle.step()
            value=hp-battle.entities[victim].hp
            assert value==rts_rules.damage_table(attacker)[armor]
            shots[attacker][armor]=value

    matches=[]
    for kind in ('rocky','ice'):
        for seed in range(4):
            battle=operation_for(f'auto014-{kind}-{seed}',kind,ruleset=2)
            for _ in range(400):
                if battle.winner:break
                planetary_autopilot.apply(battle,'auto')
                battle.android_turn();battle.step()
            matches.append({'kind':kind,'seed':seed,'biome':battle.biome,
                            'ruleset':2,'winner':battle.winner or 'timeout','ticks':battle.tick,
                            'player_credits':battle.credits['human'],
                            'android_credits':battle.credits['android']})

    with tempfile.TemporaryDirectory(prefix='pulsarark-rts016-') as directory:
        path=Path(directory)/'preview.db'
        session=FrontierDemoSession(path,ruleset=2)
        transitions=[]
        def mode(value,request):
            before=session.state()
            session.action({'action':'control','mode':value,'request_id':request,
                            'revision':before['revision']})
            after=session.state()
            assert before['tick']==after['tick'] and before['credits']==after['credits']
            assert before['entities']==after['entities']
            transitions.append({'from':before['control_mode'],'to':value,'tick':after['tick']})
        session.action({'action':'build','kind':'generator','pos':[1,2],
                        'request_id':'manual-generator','revision':0})
        session.step()
        before=session.state()
        session=FrontierDemoSession(path,resume=True)
        restored_exactly=session.state()==before
        assert restored_exactly
        mode('assist','assist')
        session.step();session.step()
        assert session.state()['credits']==220
        mode('auto','auto')
        while session.state()['tick']<15 and session.state()['state']=='active':session.step()
        mode('manual','take-manual')
        mode('auto','resume-auto')
        for _ in range(400):
            if session.state()['state']!='active':break
            session.step()
        final=session.state()
        session.step()
        assert session.state()==final
        restored=FrontierDemoSession(path,resume=True).state()
        assert restored==final
        persistent={'ruleset':2,'restored_mid_build_exactly':restored_exactly,
                    'mode_transitions':transitions,'biome':final['biome'],
                    'ticks':final['tick'],'outcome':final['state'],
                    'new_owner_is_player':final['frontier']['owner']==PLAYER,
                    'credits':final['credits'],'result_frozen_after_restart':restored==final}

    return {'cycle':16,'ruleset':2,'construction_trace':trace,
            'mid_build_checkpoint_sha256':hashlib.sha256(saved.encode()).hexdigest(),
            'actual_shot_damage_by_armor':shots,'persistent_manual_assist_auto':persistent,
            'rts_matches':matches,'outcomes':dict(Counter(m['winner'] for m in matches)),
            'scope':'Deterministic reference-lab fixtures; new ruleset, not measured player balance or graphical acceptance.',
            'next_economy_gap':'Mining still credits resources at the deposit; cargo, return and unloading are not implemented.',
            'world_scope':'World direction documented; empire roster and Dark Galaxy generation are not implemented.'}


if __name__=='__main__':
    print(json.dumps(run(),ensure_ascii=False,indent=2))
