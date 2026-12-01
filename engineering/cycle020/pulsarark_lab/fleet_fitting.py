"""Persistent ship fitting at an active shipyard. Trusted local server calls only.
One reference hull configuration per fleet, not the final multi-ship inventory.
"""
import json
from types import MappingProxyType
from .economy import Economy
from .fleet import SCHEMA as FLEET_SCHEMA
from .ship_systems import fit_ship, simulate
from .orbital_stations import shipyard_system
from . import fleet_condition as wear

HULL_COST=MappingProxyType({'ark-scout':50,'ark-industrial':90})
MODULE_COST=MappingProxyType({'core-I':25,'core-II':60,'drive-I':30,'drive-II':65,'radiator-I':15,'radiator-II':35,'scanner':20,'shield':40,'pulse':35,'disruptor':55,'salvage':25,'cargo':10})
SCHEMA='''
CREATE TABLE IF NOT EXISTS fleet_fittings (
 fleet TEXT PRIMARY KEY, hull TEXT NOT NULL, slots TEXT NOT NULL, revision INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS fleet_fitting_requests (
 galaxy TEXT NOT NULL, owner TEXT NOT NULL, request TEXT NOT NULL,
 payload TEXT NOT NULL, result TEXT NOT NULL, PRIMARY KEY(galaxy,owner,request));
'''


class FleetFitting:
    def __init__(self,economy):
        self.e=economy;self.e.install_schema(FLEET_SCHEMA+SCHEMA+wear.SCHEMA)

    @staticmethod
    def _fleet(db,fleet,owner,galaxy):
        row=db.execute('SELECT system FROM fleets WHERE id=? AND owner=? AND galaxy=?',(fleet,owner,galaxy)).fetchone()
        if not row:raise ValueError('unknown fleet in authenticated scope')
        return row[0]

    def refit(self,galaxy,owner,fleet,body,request,revision,hull,slots):
        Economy._ids(galaxy,owner,fleet,body,request,hull)
        if type(revision) is not int or revision<0:raise ValueError('invalid revision')
        if not isinstance(slots,(tuple,list)) or len(slots)>8 or any(x is not None and not isinstance(x,str) for x in slots):raise ValueError('invalid module slots')
        slots=tuple(slots);fit_ship(hull,slots)
        payload=json.dumps([fleet,body,revision,hull,slots],separators=(',',':'))
        with self.e.transaction() as db:
            location=self._fleet(db,fleet,owner,galaxy)
            old=db.execute('SELECT payload,result FROM fleet_fitting_requests WHERE galaxy=? AND owner=? AND request=?',(galaxy,owner,request)).fetchone()
            if old:
                if old[0]!=payload:raise ValueError('refit request conflict')
                return json.loads(old[1])
            if db.execute("SELECT 1 FROM journeys WHERE fleet=? AND state='travelling'",(fleet,)).fetchone():raise ValueError('fleet travelling')
            wear.assert_not_engaged(db,fleet)
            if location!=shipyard_system(db,galaxy,owner,body):raise ValueError('fleet not in shipyard system')
            before=db.execute('SELECT hull,slots,revision FROM fleet_fittings WHERE fleet=?',(fleet,)).fetchone()
            if revision!=(before[2] if before else 0):raise ValueError('stale fitting revision')
            if before and before[0]==hull and tuple(json.loads(before[1]))==slots:raise ValueError('fit unchanged')
            old_condition=wear.condition(db,fleet,before[0]) if before else None
            if old_condition and old_condition.hp<wear.HULL_HP[before[0]]:raise ValueError('repair damaged hull before refit')
            # No refund: this first economic model charges for a new complete fit.
            cost=HULL_COST[hull]+sum(MODULE_COST[x] for x in slots if x is not None)
            if self.e._balance(db,owner,'ore')<cost:raise ValueError('insufficient ore')
            db.execute("UPDATE balances SET amount=amount-? WHERE owner=? AND resource='ore'",(cost,owner))
            new=revision+1
            db.execute('INSERT INTO fleet_fittings VALUES(?,?,?,?) ON CONFLICT(fleet) DO UPDATE SET hull=excluded.hull,slots=excluded.slots,revision=excluded.revision',(fleet,hull,json.dumps(slots),new))
            wear.save(db,fleet,hull,wear.HULL_HP[hull],0,old_condition.revision+1 if old_condition else 0)
            result={'fleet':fleet,'hull':hull,'slots':list(slots),'revision':new,'cost':cost}
            db.execute('INSERT INTO fleet_fitting_requests VALUES(?,?,?,?,?)',(galaxy,owner,request,payload,json.dumps(result)))
            return result

    def view(self,galaxy,owner,fleet):
        Economy._ids(galaxy,owner,fleet)
        with self.e.transaction() as db:
            self._fleet(db,fleet,owner,galaxy)
            row=db.execute('SELECT hull,slots,revision FROM fleet_fittings WHERE fleet=?',(fleet,)).fetchone()
            if not row:return None
            slots=json.loads(row[1]);fit=fit_ship(row[0],tuple(slots));telemetry=simulate(fit,0)
            c=wear.condition(db,fleet,row[0])
            return {'condition':{'hp':c.hp,'max_hp':wear.HULL_HP[c.hull],'temperature':c.temperature,'revision':c.revision},'fleet':fleet,'hull':row[0],'slots':slots,'revision':row[2],
                    'power_generation':telemetry.generation,'power_consumption':telemetry.consumption,
                    'offline_slots':list(telemetry.offline),'heat_after_test_tick':telemetry.temperature}
