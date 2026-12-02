"""Reproducible, disposable cycle-014 comparisons; no production DB access."""
from collections import Counter
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from tools.space_combat_demo import CombatDemoSession
from tools.frontier_demo import FrontierDemoSession, GALAXY, PLAYER
from pulsarark_lab.planetary_terrain import operation_for
from pulsarark_lab import planetary_autopilot


def run():
    with TemporaryDirectory() as d:
        s=CombatDemoSession(Path(d)/'space.db')
        args=(s.galaxy,s.player,s.encounter)
        before=s.state();a=s.combat.act(*args,'manual-1',0,'attack')
        b=s.combat.auto(*args,'auto-1',1,1,'balanced')
        c=s.combat.act(*args,'manual-2',2,'attack')
        space={'initial':before['battle'],'manual':a,'auto':b,'manual_finish':c,
               'balance_change':s.e.balance(s.player,'credits')-before['credits']}
        p=FrontierDemoSession(Path(d)/'planet.db');initial=p.state()
        p.f.set_battle_control(GALAXY,PLAYER,p.battle,'auto',initial['revision'],'auto')
        for _ in range(400):
            if p.state()['state']!='active':break
            p.step()
        final=p.state()
        persistent={'biome':final['biome'],'ticks':final['tick'],'outcome':final['state'],
                    'new_owner_is_player':final['frontier']['owner']==PLAYER,'credits':final['credits']}
    matches=[]
    for kind in ('rocky','ice'):
        for seed in range(4):
            op=operation_for(f'auto014-{kind}-{seed}',kind)
            for _ in range(400):
                if op.winner:break
                planetary_autopilot.apply(op,'auto');op.android_turn();op.step()
            matches.append({'kind':kind,'seed':seed,'biome':op.biome,'winner':op.winner or 'timeout',
                            'ticks':op.tick,'player_credits':op.credits['human']})
    return {'space_switch':space,'persistent_rts':persistent,'rts_matches':matches,
            'outcomes':dict(Counter(m['winner'] for m in matches)),
            'scope':'synthetic local fixtures, not a balance sample of real users, no Godot runtime'}

if __name__=='__main__':print(json.dumps(run(),indent=2,ensure_ascii=False))
