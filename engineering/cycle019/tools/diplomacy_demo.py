"""Reproducible solo diplomacy + territorial balance smoke test (temporary lab DB)."""
import json
from pathlib import Path
import tempfile
from pulsarark_lab.economy import Economy
from pulsarark_lab.exploration import Exploration
from pulsarark_lab.frontier import Frontier
from pulsarark_lab.diplomacy import CONTRACT_COOLDOWN


def run():
    with tempfile.TemporaryDirectory() as td:
        e=Economy(Path(td)/'db');x=Exploration(e);x.register_world('g','demo-seed',300)
        f=Frontier(e);f.bootstrap('g',12,range(100));f.register_human('g','p')
        e.seed_account('p','credits',1000);e.seed_account('p','ore',1000)
        with e.transaction() as db:
            site=db.execute("SELECT body,system_index,planet_index,owner FROM frontier_sites WHERE galaxy='g' AND owner IS NOT NULL ORDER BY body LIMIT 1").fetchone()
        x.record_scan('g','p',site[1],site[2]);contact=f.diplomatic_contact('g','p')[0]
        offer=f.offer_contract('g','p',contact['id']);first=f.complete_contract('g','p',offer['id'])
        for t in range(CONTRACT_COOLDOWN):f.advance_world('g',t)
        second=f.complete_contract('g','p',f.offer_contract('g','p',contact['id'])['id'])
        expiry=f.sign_pact('g','p',contact['id'],'demo-pact');options=f.offer('g','p')['options']
        assert 'operation' not in options
        timeline=[]
        for t in range(CONTRACT_COOLDOWN,361):
            if t in (60,120,240,360):
                with e.transaction() as db:
                    counts=db.execute("SELECT count(*) FROM frontier_sites s JOIN frontier_actors a ON a.galaxy=s.galaxy AND a.actor=s.owner WHERE s.galaxy='g' AND a.kind='android'").fetchone()[0]
                    events=dict(db.execute("SELECT kind,count(*) FROM frontier_ai_encounters WHERE galaxy='g' GROUP BY kind"))
                    agreements=db.execute("SELECT count(*) FROM frontier_ai_relations WHERE galaxy='g' AND pact_until>?",(t,)).fetchone()[0]
                    negative=db.execute("SELECT count(*) FROM frontier_ai_relations WHERE galaxy='g' AND score<0").fetchone()[0]
                    protected=db.execute("SELECT count(*) FROM frontier_sites s JOIN frontier_actors a ON a.galaxy=s.galaxy AND a.actor=s.owner WHERE s.galaxy='g' AND s.protected=1 AND a.kind='android'").fetchone()[0]
                    timeline.append({'turn':t,'ai_colonies':counts,'events':events,'active_ai_pacts':agreements,'rival_pairs':negative,'protected_claimed':protected})
            if t<360:f.advance_world('g',t)
        return {'scenario':'local SQLite simulation, logical ticks, not game days','contact':contact,
                'contracts':[first,second],'pact_expires':expiry,'options_after_pact':options,
                'player_ore_after_contracts':e.balance('p','ore'),'timeline':timeline}

if __name__=='__main__':print(json.dumps(run(),ensure_ascii=False,indent=2))
