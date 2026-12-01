"""Reproducible solo story and specialization demo; uses a temporary lab database."""
import json
from pathlib import Path
import tempfile
from pulsarark_lab.economy import Economy
from pulsarark_lab.exploration import Exploration
from pulsarark_lab.frontier import Frontier
from pulsarark_lab.research import Research, Technology
from pulsarark_lab.universe import generate_system


def run():
    with tempfile.TemporaryDirectory() as td:
        e=Economy(Path(td)/'db');x=Exploration(e);x.register_world('g','demo-seed',300)
        f=Frontier(e);f.bootstrap('g',12,range(100));f.register_human('g','p')
        e.seed_account('p','credits',1000);e.seed_account('p','ore',1000)
        with e.transaction() as db:
            body,i,j=db.execute("SELECT body,system_index,planet_index FROM frontier_sites WHERE galaxy='g' AND protected=1 AND owner IS NULL ORDER BY body LIMIT 1").fetchone()
            enemy,ei,ej,aid=db.execute("SELECT body,system_index,planet_index,owner FROM frontier_sites WHERE galaxy='g' AND owner IS NOT NULL ORDER BY body LIMIT 1").fetchone()
        x.record_scan('g','p',i,j);o=f.offer('g','p');f.choose('g','p',o['id'],'colonize')
        chapters=[f.begin_campaign('g','p',body)]
        f.upgrade_colony('g','p',body,'upgrade1');f.upgrade_colony('g','p',body,'upgrade2')
        f.advance_campaign('g','p','chapter1','continue');chapters.append(f.campaign_view('g','p'))
        f.specialize_colony('g','p',body,'science','specialization');f.advance_campaign('g','p','chapter2','continue');chapters.append(f.campaign_view('g','p'))
        f.advance_campaign('g','p','chapter3','diplomacy');chapters.append(f.campaign_view('g','p'))
        x.record_scan('g','p',ei,ej);contact=f.diplomatic_contact('g','p')[0]
        f.complete_contract('g','p',f.offer_contract('g','p',aid)['id'])
        f.advance_campaign('g','p','chapter4','continue');chapters.append(f.campaign_view('g','p'))
        credits_before=e.balance('p','credits');f.advance_campaign('g','p','claim','claim');credits_after=e.balance('p','credits')
        f=Frontier(e);chapters.append(f.campaign_view('g','p'))
        f.advance_world('g',0)
        data_before=e.balance('p','data');now=[1000]
        research=Research(e,[Technology('spectral-lab-v1',100,(('data',2),))],clock=lambda:now[0]);research.start('research1','p','g','spectral-lab-v1');now[0]=1100;research.complete('research1','p','g')
        data_after=e.balance('p','data')
        timeline=[]
        for turn in range(1,361):
            if turn in (60,120,240,360):
                with e.transaction() as db:
                    counts=db.execute("SELECT count(*) FROM frontier_sites s JOIN frontier_actors a ON a.galaxy=s.galaxy AND a.actor=s.owner WHERE s.galaxy='g' AND a.kind='android'").fetchone()[0]
                    roles=dict(db.execute("SELECT p.role,count(*) FROM frontier_specializations p JOIN frontier_sites s ON s.galaxy=p.galaxy AND s.body=p.body JOIN frontier_actors a ON a.galaxy=s.galaxy AND a.actor=s.owner WHERE s.galaxy='g' AND a.kind='android' GROUP BY p.role"))
                    protected=db.execute("SELECT count(*) FROM frontier_sites s JOIN frontier_actors a ON a.galaxy=s.galaxy AND a.actor=s.owner WHERE s.galaxy='g' AND s.protected=1 AND a.kind='android'").fetchone()[0]
                    assert counts<=24 and protected==0
                    timeline.append({'turn':turn,'ai_colonies':counts,'specializations':roles,'protected_claimed':protected})
            if turn<360:f.advance_world('g',turn)
        return {'scenario':'local SQLite; 300 systems, 12 androids, 1 human; logical ticks',
                'campaign':[{'chapter':c['chapter'],'stage':c['stage'],'objective':c['objective']} for c in chapters],
                'peaceful_contact':contact['name'],'reward':credits_after-credits_before,
                'scientific_data_before_research':data_before,'scientific_data_after_research':data_after,
                'research':list(research.status('p','g')),'timeline':timeline}

if __name__=='__main__':print(json.dumps(run(),ensure_ascii=False,indent=2))
