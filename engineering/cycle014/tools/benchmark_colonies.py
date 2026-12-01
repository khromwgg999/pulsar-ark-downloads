"""Synthetic balance comparison. Run under each lab version; no live data."""
import json,tempfile
from pathlib import Path
from pulsarark_lab.economy import Economy
from pulsarark_lab.exploration import Exploration
from pulsarark_lab.frontier import Frontier
with tempfile.TemporaryDirectory() as td:
    e=Economy(Path(td)/'db');x=Exploration(e);x.register_world('g','demo-seed',300);f=Frontier(e);f.bootstrap('g',12,range(100));f.register_human('g','p');e.seed_account('p','credits',1000)
    with e.transaction() as db:
        body,i,j=db.execute("SELECT body,system_index,planet_index FROM frontier_sites WHERE galaxy='g' AND protected=1 ORDER BY body LIMIT 1").fetchone()
    x.record_scan('g','p',i,j);o=f.offer('g','p');f.choose('g','p',o['id'],'colonize')
    timeline=[]
    for t in range(361):
        if t in (0,10,20,30,40,50,60,120,240,360):
            with e.transaction() as db:
                rows=db.execute("SELECT a.style,a.actor,a.tech,a.fleet,a.ore,count(s.body) FROM frontier_actors a LEFT JOIN frontier_sites s ON a.galaxy=s.galaxy AND a.actor=s.owner WHERE a.galaxy='g' AND a.kind='android' GROUP BY a.actor ORDER BY a.actor").fetchall()
                upgraded=db.execute("SELECT count(*) FROM sqlite_master WHERE name='frontier_infrastructure'").fetchone()[0]
                levels=db.execute("SELECT count(*),coalesce(sum(i.level),0) FROM frontier_infrastructure i JOIN frontier_sites s ON i.galaxy=s.galaxy AND i.body=s.body JOIN frontier_actors a ON a.galaxy=s.galaxy AND a.actor=s.owner WHERE a.galaxy='g' AND a.kind='android'").fetchone() if upgraded else (0,0)
                protected=db.execute("SELECT count(*) FROM frontier_sites s JOIN frontier_actors a ON a.galaxy=s.galaxy AND a.actor=s.owner WHERE s.galaxy='g' AND s.protected=1 AND a.kind='android'").fetchone()[0]
                timeline.append(dict(turn=t,colonies=sum(r[5] for r in rows),technology=sum(r[2] for r in rows),fleet=sum(r[3] for r in rows),upgraded_colonies=levels[0],infrastructure_levels=levels[1],protected_claimed=protected,by_style={style:sorted(r[5] for r in rows if r[0]==style) for style in sorted({r[0] for r in rows})}))
        if t<360:f.advance_world('g',t)
    print(json.dumps(timeline,indent=2))
