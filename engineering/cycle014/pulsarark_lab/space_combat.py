"""Persistent fictional PvE encounters, using the existing fleet and shipyard lab.

This is a bounded command-driven simulation; only a trusted server adapter may
resolve actor identity or advance a combat turn. No PvP, territory capture or
real-time transport. The server catalog owns all costs, damage and rewards.
"""
import json
from hashlib import sha256
from types import MappingProxyType
from .economy import Economy, MAX_AMOUNT
from .fleet import SCHEMA as FLEET_SCHEMA
from .fleet_fitting import SCHEMA as FIT_SCHEMA
from .exploration import SCHEMA as EXPLORATION_SCHEMA
from .ship_systems import fit_ship, simulate
from .orbital_stations import shipyard_system
from .universe import VERSION, generate_system
from . import fleet_condition as wear

# enemy hull, incoming damage, victory reward (credits)
ENEMIES = MappingProxyType({'signal': (48, 9, 40), 'relic': (72, 12, 65), 'ion_cloud': (96, 15, 90)})
WEAPON_DAMAGE = MappingProxyType({'pulse': 16, 'disruptor': 25})
SHIELD_CAPACITY = 24
SHIELD_RECHARGE = 8
TURN_LIMIT = 40
REPAIR_CREDITS_PER_HP = 2
RULESET = 1
MAX_AUTO_STEPS = 8
# Provisional automatic retreat thresholds, % of maximum hull.
AUTO_POLICIES = MappingProxyType({'balanced': 25, 'aggressive': 0, 'cautious': 40})


def _json(value):
    return json.dumps(value, separators=(',', ':'), sort_keys=True)


class SpaceCombat:
    def __init__(self, economy: Economy):
        self.e = economy
        self.e.install_schema(FLEET_SCHEMA+FIT_SCHEMA+EXPLORATION_SCHEMA+wear.SCHEMA)

    @staticmethod
    def _fleet(db, galaxy, owner, fleet):
        row=db.execute('SELECT system FROM fleets WHERE id=? AND galaxy=? AND owner=?',(fleet,galaxy,owner)).fetchone()
        if not row:
            raise ValueError('unknown fleet in authenticated scope')
        return row[0]

    @staticmethod
    def _fit(db,fleet):
        row=db.execute('SELECT hull,slots FROM fleet_fittings WHERE fleet=?',(fleet,)).fetchone()
        if not row:
            raise ValueError('ship fitting required')
        return fit_ship(row[0],tuple(json.loads(row[1])))

    @staticmethod
    def _idle(db,fleet):
        wear.assert_not_engaged(db,fleet)
        if db.execute("SELECT 1 FROM journeys WHERE fleet=? AND state='travelling'",(fleet,)).fetchone():
            raise ValueError('fleet travelling')

    @staticmethod
    def _encounter(db,galaxy,owner,encounter):
        row=db.execute('''SELECT id,fleet,system,rules,enemy_hp,shield,revision,state,report FROM space_encounters
            WHERE id=? AND galaxy=? AND owner=?''',(encounter,galaxy,owner)).fetchone()
        if not row:
            raise ValueError('unknown encounter in authenticated scope')
        return row

    @staticmethod
    def _view(db, row):
        # Frozen report; later repairs and refits must not rewrite battle history.
        return json.loads(row[8])

    @staticmethod
    def _report(eid,fleet,system,spec,enemy,shield,revision,state,hp,temperature,fit):
        return {'id':eid,'fleet':fleet,'system':system,'kind':spec['kind'], 'state':state,'revision':revision,
                'enemy_hp':enemy,'enemy_max_hp':spec['hp'],'hull_hp':hp,'hull_max_hp':wear.HULL_HP[fit.hull.id],
                'shield':shield,'temperature':temperature,'heat_limit':fit.hull.heat_limit,
                'reward':spec['reward'] if state=='won' else 0}

    def begin(self, galaxy, owner, fleet, system_index):
        """One encounter per actor/system; cannot reroll by changing ships or retrying."""
        Economy._ids(galaxy,owner,fleet)
        with self.e.transaction() as db:
            world=db.execute('SELECT seed,count,generator_version FROM discovery_worlds WHERE galaxy=?',(galaxy,)).fetchone()
            if not world or world[2]!=VERSION or type(system_index) is not int or not 0<=system_index<world[1]:
                raise ValueError('unknown system')
            system=generate_system(world[0],system_index)
            if self._fleet(db,galaxy,owner,fleet)!=system.id or not db.execute('SELECT 1 FROM player_discoveries WHERE galaxy=? AND player=? AND object_id=?',(galaxy,owner,system.id)).fetchone():
                raise ValueError('fleet must be in discovered system')
            old=db.execute('SELECT id,fleet FROM space_encounters WHERE galaxy=? AND owner=? AND system=?',(galaxy,owner,system.id)).fetchone()
            if old:
                if old[1]!=fleet:
                    raise ValueError('encounter already assigned')
                return self._view(db,self._encounter(db,galaxy,owner,old[0]))
            self._idle(db,fleet)
            fit=self._fit(db,fleet);c=wear.condition(db,fleet,fit.hull.id)
            if c.hp*2<wear.HULL_HP[c.hull]:
                raise ValueError('repair hull before new encounter')
            if system.anomaly not in ENEMIES:
                raise ValueError('no combat anomaly in this system')
            if not any(fit.modules[i].id in WEAPON_DAMAGE for i in simulate(fit,0).powered):
                raise ValueError('powered combat module required')
            hp,damage,reward=ENEMIES[system.anomaly]
            spec={'version':RULESET,'kind':system.anomaly,'hp':hp,'damage':damage,'reward':reward}
            eid='space-'+sha256(_json([galaxy,owner,system.id]).encode()).hexdigest()[:32]
            report=self._report(eid,fleet,system.id,spec,hp,0,0,'active',c.hp,c.temperature,fit)
            db.execute("INSERT INTO space_encounters VALUES(?,?,?,?,?,?,?,0,0,'active',?)",(eid,galaxy,owner,fleet,system.id,_json(spec),hp,_json(report)))
            return report

    def view(self,galaxy,owner,encounter):
        Economy._ids(galaxy,owner,encounter)
        with self.e.transaction() as db:
            return self._view(db,self._encounter(db,galaxy,owner,encounter))

    @staticmethod
    def _project(fit, c, spec, enemy, shield, revision, stance):
        """Pure single-turn rules shared by manual execution and autopilot.

        Projection grants no resources and writes no state. Rule version 1
        retains the prior manual combat semantics for existing saves.
        """
        weapons=frozenset(i for i,m in enumerate(fit.modules) if m and m.id in WEAPON_DAMAGE)
        disabled=weapons if stance!='attack' or c.temperature>=fit.hull.heat_limit else frozenset()
        if stance=='vent':
            disabled=disabled|frozenset(i for i,m in enumerate(fit.modules) if m and m.id=='shield')
        telemetry=simulate(fit,c.temperature,disabled)
        active=[fit.modules[i].id for i in telemetry.powered]
        hp=c.hp; state='active'
        if stance=='withdraw':
            if not any(x.startswith('drive-') for x in active):
                raise ValueError('drive unavailable')
            state='withdrawn'
        else:
            if 'shield' in active:
                shield=min(SHIELD_CAPACITY,shield+SHIELD_RECHARGE)
            if stance=='attack':
                enemy=max(0,enemy-sum(WEAPON_DAMAGE.get(x,0) for x in active))
            if enemy==0:
                state='won'
            else:
                absorbed=min(shield,spec['damage']);shield-=absorbed
                hp=max(1,hp-(spec['damage']-absorbed))
                if hp==1:state='defeated'
                elif revision+1>=TURN_LIMIT:state='withdrawn'
        return {'enemy_hp':enemy,'shield':shield,'hull_hp':hp,
                'temperature':telemetry.temperature,'state':state}

    @classmethod
    def _select_stance(cls, fit, c, spec, enemy, shield, revision, policy):
        """Deterministic, bounded utility AI; no extra power, damage or turns.

        Immediate victory takes precedence over caution. Otherwise stop before
        projected hull loss crosses the policy threshold if the drive works.
        An aggressive captain accepts damage but still avoids certain defeat
        when retreat is possible. Heat-stalled weapons trigger guard/vent.
        """
        choices={s:cls._project(fit,c,spec,enemy,shield,revision,s) for s in ('attack','guard','vent')}
        attack=choices['attack']
        if attack['state']=='won':return 'attack'
        floor=max(1,(wear.HULL_HP[c.hull]*AUTO_POLICIES[policy])//100)
        if c.hp<=floor or attack['hull_hp']<=floor:
            try:
                cls._project(fit,c,spec,enemy,shield,revision,'withdraw')
                return 'withdraw'
            except ValueError:
                pass  # no drive: cannot invent a successful escape
        if attack['enemy_hp']<enemy and attack['state']!='defeated':return 'attack'
        # Prefer actions that survive, cool and preserve hull. If guard's
        # shields cost too much heat, vent instead. A stable tie favors guard.
        def score(s):
            out=choices[s]
            return (out['state']!='defeated', out['temperature']<fit.hull.heat_limit,
                    out['hull_hp'], -out['temperature'], out['shield'], s=='guard')
        return max(('guard','vent','attack'),key=score)

    def _active_context(self,db,galaxy,owner,row,revision):
        _,fleet,system,rules,enemy,shield,current,state,_=row
        if state!='active' or current!=revision:raise ValueError('inactive or stale encounter')
        if self._fleet(db,galaxy,owner,fleet)!=system:raise ValueError('fleet moved during combat')
        fit=self._fit(db,fleet);c=wear.condition(db,fleet,fit.hull.id)
        spec=json.loads(rules)
        if spec['version']!=RULESET:raise ValueError('unsupported encounter rules')
        return fit,c,spec

    def _advance(self,db,owner,row,fit,c,spec,stance):
        encounter,fleet,system,_,enemy,shield,revision,_,_=row
        projected=self._project(fit,c,spec,enemy,shield,revision,stance)
        state=projected['state'];hp=projected['hull_hp'];temperature=projected['temperature']
        enemy=projected['enemy_hp'];shield=projected['shield']
        if state=='won':
            reward=min(spec['reward'],MAX_AMOUNT-self.e._balance(db,owner,'credits'))
            db.execute("INSERT INTO balances VALUES(?,'credits',?) ON CONFLICT(owner,resource) DO UPDATE SET amount=amount+excluded.amount",(owner,reward))
            spec['reward']=reward
        wear.save(db,fleet,c.hull,hp,temperature,c.revision+1)
        out=self._report(encounter,fleet,system,spec,enemy,shield,revision+1,state,hp,temperature,fit)
        db.execute('UPDATE space_encounters SET rules=?,enemy_hp=?,shield=?,revision=?,state=?,report=? WHERE id=?',(_json(spec),enemy,shield,revision+1,state,_json(out),encounter))
        return out

    @staticmethod
    def _receipt(db,encounter,request,payload):
        old=db.execute('SELECT payload,response FROM space_encounter_requests WHERE encounter=? AND request=?',(encounter,request)).fetchone()
        if old:
            if old[0]!=payload:raise ValueError('combat request conflict')
            return json.loads(old[1])
        return None

    @staticmethod
    def _save_receipt(db,encounter,request,payload,result):
        db.execute('INSERT INTO space_encounter_requests VALUES(?,?,?,?)',(encounter,request,payload,_json(result)))

    def act(self,galaxy,owner,encounter,request,revision,stance):
        Economy._ids(galaxy,owner,encounter,request)
        if type(revision) is not int or revision<0 or stance not in ('attack','guard','vent','withdraw'):
            raise ValueError('invalid combat command')
        # Retain exact v013 payload/response format for historical retries.
        payload=_json([revision,stance])
        with self.e.transaction() as db:
            row=self._encounter(db,galaxy,owner,encounter)
            old=self._receipt(db,encounter,request,payload)
            if old is not None:return old
            fit,c,spec=self._active_context(db,galaxy,owner,row,revision)
            out=self._advance(db,owner,row,fit,c,spec,stance)
            self._save_receipt(db,encounter,request,payload,out)
            return out

    def auto(self,galaxy,owner,encounter,request,revision,steps=1,policy='balanced'):
        """Resolve 1–8 turns in a single transaction using the manual rules.

        Each call is explicit and bounded; no autonomous background timer.
        Manual control can resume at the returned revision. A retry returns
        the original receipt and cannot advance or grant rewards twice.
        """
        Economy._ids(galaxy,owner,encounter,request)
        if (type(revision) is not int or revision<0 or type(steps) is not int
                or not 1<=steps<=MAX_AUTO_STEPS or not isinstance(policy,str) or policy not in AUTO_POLICIES):
            raise ValueError('invalid automatic combat command')
        payload=_json(['auto',revision,steps,policy])
        with self.e.transaction() as db:
            row=self._encounter(db,galaxy,owner,encounter)
            old=self._receipt(db,encounter,request,payload)
            if old is not None:return old
            trace=[]
            for i in range(steps):
                fit,c,spec=self._active_context(db,galaxy,owner,row,revision+i)
                stance=self._select_stance(fit,c,spec,row[4],row[5],row[6],policy)
                out=self._advance(db,owner,row,fit,c,spec,stance)
                trace.append({'stance':stance, 'revision':out['revision'], 'enemy_hp':out['enemy_hp'],
                              'hull_hp':out['hull_hp'], 'shield':out['shield'], 'temperature':out['temperature'], 'state':out['state']})
                if out['state']!='active':break
                row=self._encounter(db,galaxy,owner,encounter)
            result={'battle':out,'policy':policy,'steps':trace}
            self._save_receipt(db,encounter,request,payload,result)
            return result

    def repair(self,galaxy,owner,fleet,body,request,revision):
        Economy._ids(galaxy,owner,fleet,body,request)
        if type(revision) is not int or revision<0:raise ValueError('invalid repair revision')
        payload=_json([fleet,body,revision])
        with self.e.transaction() as db:
            system=self._fleet(db,galaxy,owner,fleet)
            old=db.execute('SELECT payload,response FROM fleet_repair_requests WHERE galaxy=? AND owner=? AND request=?',(galaxy,owner,request)).fetchone()
            if old:
                if old[0]!=payload:raise ValueError('repair request conflict')
                return json.loads(old[1])
            self._idle(db,fleet)
            if system!=shipyard_system(db,galaxy,owner,body):raise ValueError('fleet not in shipyard system')
            fit=self._fit(db,fleet);c=wear.condition(db,fleet,fit.hull.id)
            if c.revision!=revision:raise ValueError('stale condition revision')
            missing=wear.HULL_HP[c.hull]-c.hp
            if not missing and not c.temperature:raise ValueError('no repair needed')
            cost=missing*REPAIR_CREDITS_PER_HP
            if self.e._balance(db,owner,'credits')<cost:raise ValueError('insufficient credits')
            if cost:db.execute("UPDATE balances SET amount=amount-? WHERE owner=? AND resource='credits'",(cost,owner))
            wear.save(db,fleet,c.hull,wear.HULL_HP[c.hull],0,c.revision+1)
            result={'fleet':fleet,'hp':wear.HULL_HP[c.hull],'temperature':0,'revision':c.revision+1,'cost':cost}
            db.execute('INSERT INTO fleet_repair_requests VALUES(?,?,?,?,?)',(galaxy,owner,request,payload,_json(result)))
            return result
