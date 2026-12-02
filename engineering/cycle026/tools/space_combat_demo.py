"""Isolated interactive space PvE demo, bound to loopback only.
Creates a disposable database; never opens production or user save files.
"""
import argparse
import secrets
import tempfile
from pathlib import Path
from pulsarark_lab.economy import Economy
from pulsarark_lab.exploration import Exploration
from pulsarark_lab.frontier import Frontier
from pulsarark_lab.fleet import FleetTravel
from pulsarark_lab.fleet_fitting import FleetFitting
from pulsarark_lab.fleet_roster import FleetRoster
from pulsarark_lab.navigation import Lane
from pulsarark_lab.space_combat import SpaceCombat
from pulsarark_lab.universe import generate_system
from tools.operation_demo import PreviewServer


class CombatDemoSession:
    def __init__(self, path, ships=1):
        if type(ships) is not int or not 1<=ships<=8:raise ValueError('ships must be an integer from 1 to 8')
        path=Path(path)
        if path.exists():raise ValueError('demo requires a fresh database')
        self.e=Economy(path);self.galaxy='demo';self.player='commander';self.fleet='ark-demo'
        self.seed='combat-fixture'
        x=Exploration(self.e);x.register_world(self.galaxy,self.seed,300)
        self.frontier=Frontier(self.e);self.frontier.bootstrap(self.galaxy,4,range(100));self.frontier.register_human(self.galaxy,self.player)
        for resource,amount in (('ore',1000+200*(ships-1)),('credits',1000),('fuel',100)):
            self.e.seed_account(self.player,resource,amount)
        kind='signal' if ships==1 else 'ion_cloud'
        self.index=next(i for i in range(100) if generate_system(self.seed,i).anomaly==kind)
        self.system=generate_system(self.seed,self.index).id
        with self.e.transaction() as db:
            self.body,planet=db.execute('SELECT body,planet_index FROM frontier_sites WHERE galaxy=? AND system_index=? AND owner IS NULL ORDER BY body LIMIT 1',(self.galaxy,self.index)).fetchone()
        x.record_scan(self.galaxy,self.player,self.index,planet);x.record_scan(self.galaxy,self.player,self.index)
        offer=self.frontier.offer(self.galaxy,self.player)
        self.frontier.choose(self.galaxy,self.player,offer['id'],'colonize')
        for level in (1,2):self.frontier.upgrade_colony(self.galaxy,self.player,self.body,'upgrade-'+str(level))
        station=self.frontier.build_station(self.galaxy,self.player,self.body,'shipyard','build-yard')
        for tick in range(station['ready_turn']):self.frontier.advance_world(self.galaxy,tick)
        neighbor=generate_system(self.seed,(self.index+1)%300).id
        travel=FleetTravel(self.e,{self.galaxy:(Lane(self.system,neighbor,1000),Lane(neighbor,self.system,1000))})
        travel.register_fleet(self.fleet,self.player,self.galaxy,self.system)
        self.fit=FleetFitting(self.e)
        slots=('core-I','drive-I','radiator-I','pulse','shield')
        self.fit.refit(self.galaxy,self.player,self.fleet,self.body,'initial-fit',0,'ark-scout',slots)
        self.roster=FleetRoster(self.e)
        for index in range(ships-1):
            revision=self.roster.view(self.galaxy,self.player,self.fleet)['revision']
            self.roster.commission(self.galaxy,self.player,self.fleet,self.body,
                                  f'initial-escort-{index}',revision,'ark-scout',slots)
        self.combat=SpaceCombat(self.e)
        self.encounter=self.combat.begin(self.galaxy,self.player,self.fleet,self.index)['id']
    def state(self):
        return {'battle':self.combat.view(self.galaxy,self.player,self.encounter),
                'ship':self.fit.view(self.galaxy,self.player,self.fleet),
                'roster':self.roster.view(self.galaxy,self.player,self.fleet),
                'credits':self.e.balance(self.player,'credits')}
    def action(self,data):
        if not isinstance(data,dict):raise ValueError('object expected')
        if data.get('action')=='stance' and set(data)=={'action','request_id','revision','stance'}:
            receipt=self.combat.act(self.galaxy,self.player,self.encounter,data['request_id'],data['revision'],data['stance'])
        elif (data.get('action')=='stance' and set(data)=={'action','request_id','revision','stance','orders'}
              and isinstance(data['orders'],dict)):
            receipt=self.combat.act(self.galaxy,self.player,self.encounter,data['request_id'],data['revision'],data['stance'],data['orders'])
        elif data.get('action')=='auto' and set(data)=={'action','request_id','revision','steps','policy'}:
            receipt=self.combat.auto(self.galaxy,self.player,self.encounter,data['request_id'],data['revision'],data['steps'],data['policy'])
        elif data.get('action')=='repair' and set(data)=={'action','request_id','revision'}:
            receipt=self.combat.repair(self.galaxy,self.player,self.fleet,self.body,data['request_id'],data['revision'])
        elif data.get('action')=='repair_ship' and set(data)=={'action','request_id','revision','ship_id'}:
            receipt=self.roster.repair_ship(self.galaxy,self.player,self.fleet,data['ship_id'],self.body,
                                           data['request_id'],data['revision'])
        else:raise ValueError('invalid combat demo action')
        return {**self.state(),'receipt':receipt}


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--port',type=int,default=8766)
    p.add_argument('--ships',type=int,default=1,help='1 legacy flagship, or a squadron of 2–8 ships')
    a=p.parse_args()
    if not 1024<=a.port<=65535:p.error('invalid port')
    if not 1<=a.ships<=8:p.error('ships must be from 1 to 8')
    token=secrets.token_urlsafe(24)
    with tempfile.TemporaryDirectory(prefix='pulsarark-space-preview-') as tmp:
        session=CombatDemoSession(Path(tmp)/'demo.db',a.ships)
        with PreviewServer(a.port,token,session) as server:
            print(f'PulsarArk disposable space preview: http://127.0.0.1:{a.port}\nToken: {token}\nCtrl+C to stop.',flush=True)
            try:server.serve_forever()
            except KeyboardInterrupt:pass
if __name__=='__main__':main()
