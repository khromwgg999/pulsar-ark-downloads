"""Persistent local-only RTS campaign preview, using the cycle-008 Frontier service.
Create a fresh SQLite fixture, or explicitly resume a previously created preview.
Never pass a production database. The old in-memory preview remains available.
"""
import argparse
import secrets
import sqlite3
from pathlib import Path
from time import monotonic
from pulsarark_lab.economy import Economy
from pulsarark_lab.exploration import Exploration
from pulsarark_lab.frontier import Frontier
from pulsarark_lab.battle_state import decode
from pulsarark_lab.rts_rules import validate_version, SUPPORTED, WORLD_VERSION
from pulsarark_lab.planetary_battlefield import COMPATIBLE
from pulsarark_lab.universe import generate_system
from .operation_demo import PreviewServer, world_options, add_world_arguments

GALAXY, PLAYER, MARKER = 'frontier-preview', 'local-commander', 'pulsarark-frontier-preview-v1'


class FrontierDemoSession:
    def __init__(self,path,resume=False,*,ruleset=None,profile=None,size=None,faction=None,enemy_faction=None):
        if ruleset is not None:validate_version(ruleset)
        path=Path(path).resolve()
        if resume:
            # Fail before any schema change if this is not our own demo fixture.
            if not path.is_file():raise ValueError('preview database not found')
            try:
                with sqlite3.connect(path.as_uri()+'?mode=ro',uri=True) as db:
                    row=db.execute('SELECT marker,battle FROM frontier_demo_session').fetchone()
                    snapshot=db.execute('SELECT snapshot FROM frontier_battles WHERE id=?',(row[1],)).fetchone() if row and row[0]==MARKER else None
            except sqlite3.Error as exc:raise ValueError('not a frontier preview database') from exc
            finally:
                if 'db' in locals():db.close()
            if not row or row[0]!=MARKER:raise ValueError('not a frontier preview database')
            if not snapshot:raise ValueError('preview battle not found')
            saved=decode(snapshot[0]);saved_ruleset=saved.ruleset
            if ruleset is not None and ruleset!=saved_ruleset:
                raise ValueError('cannot change saved battle ruleset')
            world_options(saved_ruleset,profile,size,faction,enemy_faction)
            if (size is not None and size!=saved.size
                    or profile is not None and profile!=getattr(saved,'surface',{}).get('profile_id')
                    or faction is not None and faction!=getattr(saved,'factions',{}).get('human')
                    or enemy_faction is not None and enemy_faction!=getattr(saved,'factions',{}).get('android')):
                raise ValueError('cannot change saved battlefield or factions')
            self.e=Economy(path);self.f=Frontier(self.e,operation_ruleset=saved_ruleset);self.battle=row[1];self.state();return
        factions=world_options(ruleset or 1,profile,size,faction,enemy_faction)
        # The saved galaxy catalogue currently contains rocky/ice/gas only.
        if profile is not None and not any(profile in COMPATIBLE.get(kind,()) for kind in ('rocky','ice')):
            raise ValueError('this surface family is not present in the preview galaxy; use operation_demo')
        # Exclusive create: never overwrite an existing DB, even without --resume.
        with path.open('xb'):pass
        self.e=Economy(path);x=Exploration(self.e);x.register_world(GALAXY,'frontier-preview-seed',300)
        self.f=Frontier(self.e,operation_ruleset=ruleset or 1,operation_profile=profile,
                        operation_size=size,operation_factions=factions)
        self.f.bootstrap(GALAXY,12,range(100));self.f.register_human(GALAXY,PLAYER)
        self.e.seed_account(PLAYER,'credits',1000)
        with self.e.transaction() as db:
            peaceful=db.execute('SELECT system_index,planet_index FROM frontier_sites WHERE galaxy=? AND owner IS NULL AND protected=1 ORDER BY body LIMIT 1',(GALAXY,)).fetchone()
            contact=db.execute('SELECT system_index,planet_index FROM frontier_sites WHERE galaxy=? AND owner IS NOT NULL ORDER BY body LIMIT 1',(GALAXY,)).fetchone()
            if profile is not None:
                candidates=db.execute('SELECT system_index,planet_index FROM frontier_sites WHERE galaxy=? AND owner IS NOT NULL ORDER BY body',(GALAXY,)).fetchall()
                contact=next((site for site in candidates if profile in COMPATIBLE.get(
                    generate_system('frontier-preview-seed',site[0]).planets[site[1]].kind,())),None)
                if contact is None:raise ValueError('no compatible contact for requested surface profile')
        for site in (peaceful,contact):x.record_scan(GALAXY,PLAYER,*site)
        a=self.f.offer(GALAXY,PLAYER);self.f.choose(GALAXY,PLAYER,a['id'],'colonize')
        self.f.advance_world(GALAXY,0);self.f.advance_world(GALAXY,1)
        b=self.f.offer(GALAXY,PLAYER);self.battle=self.f.choose(GALAXY,PLAYER,b['id'],'operation')['battle']
        self.e.install_schema('CREATE TABLE frontier_demo_session (marker TEXT NOT NULL,battle TEXT NOT NULL);')
        with self.e.transaction() as db:db.execute('INSERT INTO frontier_demo_session VALUES(?,?)',(MARKER,self.battle))

    def state(self):
        return self.f.battle_view(GALAXY,PLAYER,self.battle)

    def action(self,data):
        if not isinstance(data,dict):raise ValueError('object expected')
        action=data.get('action');required={'action','request_id','revision'}
        if action=='control' and set(data)==required|{'mode'}:
            self.f.set_battle_control(GALAXY,PLAYER,self.battle,data['request_id'],data['revision'],data['mode'])
            return self.state()
        if action=='group' and set(data)==required|{'units','kind','target'}:
            self.f.command_group(GALAXY,PLAYER,self.battle,data['request_id'],data['revision'],data['units'],data['kind'],data['target'])
            return self.state()
        if action=='build' and set(data)==required|{'kind','pos'}:args=('build',data['kind'],data['pos'])
        elif action=='train' and set(data)==required|{'factory','kind'}:args=('train',data['factory'],data['kind'])
        elif action=='command' and set(data)==required|{'unit','kind','target'}:args=(data['kind'],data['unit'],data['target'])
        else:raise ValueError('invalid action')
        self.f.command(GALAXY,PLAYER,self.battle,data['request_id'],data['revision'],*args)
        return self.state()

    def step(self):
        v=self.state()
        if v['state']=='active':self.f.advance_battle(self.battle,v['tick'])


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--db',type=Path,default=Path('frontier-preview.db'));p.add_argument('--resume',action='store_true')
    p.add_argument('--port',type=int,default=8765);p.add_argument('--tick-seconds',type=float,default=2.0)
    p.add_argument('--ruleset',type=int,choices=SUPPORTED,default=None,help='10: large worlds/factions; omit on resume to retain saved rules; version 7 unavailable')
    add_world_arguments(p)
    a=p.parse_args()
    if not 1024<=a.port<=65535 or not .2<=a.tick_seconds<=10:p.error('invalid port/tick')
    try:session=FrontierDemoSession(a.db,a.resume,ruleset=a.ruleset,profile=a.profile,size=a.map_size,faction=a.faction,enemy_faction=a.enemy_faction)
    except (ValueError,OSError) as exc:p.error(str(exc))
    token=secrets.token_urlsafe(24)
    with PreviewServer(a.port,token,session) as server:
        print(f'Persistent local frontier: http://127.0.0.1:{a.port}\nToken: {token}\nBattle: {session.battle}\nCtrl+C to stop; use --resume to restore.',flush=True)
        started=False;last=monotonic()
        try:
            while True:
                server.handle_request()
                if not started:started=getattr(server,'connected',False);last=monotonic()
                now=monotonic()
                if started and now-last>=a.tick_seconds:session.step();last=now
        except KeyboardInterrupt:pass

if __name__=='__main__':main()
