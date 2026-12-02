"""Persistent fictional PvE encounters, using the existing fleet and shipyard lab.

This is a bounded command-driven simulation; only a trusted server adapter may
resolve actor identity or advance a combat turn. No PvP, territory capture or
real-time transport. The server catalog owns all costs, damage and rewards.
"""
import json
from dataclasses import replace
from fractions import Fraction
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
from . import fleet_roster_state as roster

# enemy hull, incoming damage, victory reward (credits)
ENEMIES = MappingProxyType({'signal': (48, 9, 40), 'relic': (72, 12, 65), 'ion_cloud': (96, 15, 90)})
WEAPON_DAMAGE = MappingProxyType({'pulse': 16, 'disruptor': 25})
SHIELD_CAPACITY = 24
SHIELD_RECHARGE = 8
TURN_LIMIT = 40
REPAIR_CREDITS_PER_HP = 2
RULESET = 1
SQUADRON_RULESET = 2
MAX_AUTO_STEPS = 8
# Provisional automatic retreat thresholds, % of maximum hull.
AUTO_POLICIES = MappingProxyType({'balanced': 25, 'aggressive': 0, 'cautious': 40})


def _json(value):
    return json.dumps(value, separators=(',', ':'), sort_keys=True)


class SpaceCombat:
    def __init__(self, economy: Economy):
        self.e = economy
        self.e.install_schema(FLEET_SCHEMA+FIT_SCHEMA+EXPLORATION_SCHEMA+wear.SCHEMA+roster.SCHEMA)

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
            ships=roster.members(db,fleet)
            if len(ships)>1:
                return self._begin_squadron(db,galaxy,owner,fleet,system,ships)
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
    def _roster_snapshot(ships):
        """Immutable combat participants and loadouts, independent of repair history."""
        return [{'id':s.id,'hull':s.hull,'slots':list(s.slots),
                 'fitting_revision':s.fitting_revision,'flagship':s.flagship} for s in ships]

    def _begin_squadron(self,db,galaxy,owner,fleet,system,ships):
        if any(s.hp*2<wear.HULL_HP[s.hull] for s in ships):
            raise ValueError('repair hull before new encounter')
        if system.anomaly not in ENEMIES:
            raise ValueError('no combat anomaly in this system')
        fits=[fit_ship(s.hull,s.slots) for s in ships]
        if not any(any(fit.modules[i].id in WEAPON_DAMAGE for i in simulate(fit,0).powered) for fit in fits):
            raise ValueError('powered combat module required')
        hp,damage,reward=ENEMIES[system.anomaly]
        spec={'version':SQUADRON_RULESET,'kind':system.anomaly,'hp':hp,'damage':damage,'reward':reward,
              'roster':self._roster_snapshot(ships),'roster_revision':roster.revision(db,fleet)}
        eid='space-'+sha256(_json([galaxy,owner,system.id]).encode()).hexdigest()[:32]
        projected={'enemy_hp':hp,'state':'active','target':None,
                   'ships':[{'id':s.id,'hp':s.hp,'temperature':s.temperature,'shield':0,
                             'stance':'ready','damage':0,'disabled':False} for s in ships]}
        report=self._squadron_report(eid,fleet,system.id,spec,0,ships,projected)
        db.execute("INSERT INTO space_encounters VALUES(?,?,?,?,?,?,?,0,0,'active',?)",
                   (eid,galaxy,owner,fleet,system.id,_json(spec),hp,_json(report)))
        return report

    @staticmethod
    def _squadron_report(eid,fleet,system,spec,revision,ships,projected):
        details=[]
        for ship,p in zip(ships,projected['ships']):
            fit=fit_ship(ship.hull,ship.slots)
            details.append({**p,'hull':ship.hull,'flagship':ship.flagship,
                            'max_hp':wear.HULL_HP[ship.hull],'heat_limit':fit.hull.heat_limit})
        flagship=next(s for s in details if s['flagship'])
        state=projected['state']
        # Original HUD fields continue to describe the flagship. Fleet totals
        # and individual temperatures have explicit fields, never averaged heat.
        return {'id':eid,'fleet':fleet,'system':system,'kind':spec['kind'],'rules_version':SQUADRON_RULESET,
                'state':state,'revision':revision,'enemy_hp':projected['enemy_hp'],'enemy_max_hp':spec['hp'],
                'hull_hp':flagship['hp'],'hull_max_hp':flagship['max_hp'],'shield':flagship['shield'],
                'temperature':flagship['temperature'],'heat_limit':flagship['heat_limit'],
                'reward':spec['reward'] if state=='won' else 0,
                'fleet_hull_hp':sum(s['hp'] for s in details),'fleet_hull_max_hp':sum(s['max_hp'] for s in details),
                'active_ships':sum(not s['disabled'] for s in details),'ships':details,'target':projected['target']}

    def _active_squadron_context(self,db,galaxy,owner,row,revision):
        _,fleet,system,rules,_,_,current,state,report=row
        if state!='active' or current!=revision:
            raise ValueError('inactive or stale encounter')
        if self._fleet(db,galaxy,owner,fleet)!=system:
            raise ValueError('fleet moved during combat')
        spec=json.loads(rules)
        if spec['version']!=SQUADRON_RULESET:
            raise ValueError('unsupported encounter rules')
        ships=roster.members(db,fleet)
        if (spec['roster']!=self._roster_snapshot(ships)
                or spec['roster_revision']!=roster.revision(db,fleet)):
            raise ValueError('fleet composition changed during encounter')
        previous=json.loads(report)
        if [s['id'] for s in previous['ships']]!=[s.id for s in ships]:
            raise ValueError('inconsistent encounter participants')
        shields={s['id']:s['shield'] for s in previous['ships']}
        return ships,spec,shields

    @classmethod
    def _project_squadron(cls,ships,spec,enemy,shields,revision,stance,orders=None):
        """All ship actions, then one enemy volley; no inventory or reward writes.

        Weapons, power, shield recharge and heat use the unchanged v1 single
        ship projection with incoming damage set to zero. A defending ship
        screens the formation; otherwise the enemy focuses its weakest hull.
        Disabled hulls retain 1 HP and are towed during a fleet withdrawal.
        """
        orders={} if orders is None else orders
        active={s.id for s in ships if s.hp>1}
        if any(sid not in active for sid in orders):
            raise ValueError('orders require an active ship in this encounter')
        if stance=='withdraw' and orders:
            raise ValueError('withdraw is a fleet-wide command')
        results=[]
        for ship in ships:
            if ship.hp==1:
                results.append({'id':ship.id,'hp':1,'temperature':ship.temperature,'shield':0,
                                'stance':'disabled','damage':0,'disabled':True})
                continue
            action=orders.get(ship.id,stance)
            fit=fit_ship(ship.hull,ship.slots)
            condition=wear.Condition(ship.hull,ship.hp,ship.temperature,ship.condition_revision)
            p=cls._project(fit,condition,{'damage':0},enemy,shields[ship.id],0,action)
            results.append({'id':ship.id,'hp':ship.hp,'temperature':p['temperature'],'shield':p['shield'],
                            'stance':action,'damage':enemy-p['enemy_hp'],'disabled':False})
        if stance=='withdraw':
            return {'enemy_hp':enemy,'state':'withdrawn','target':None,'ships':results}
        remaining=max(0,enemy-sum(p['damage'] for p in results))
        target=None;state='active'
        if remaining==0:
            state='won'
        else:
            survivors=[p for p in results if not p['disabled']]
            if survivors:
                maximum={s.id:wear.HULL_HP[s.hull] for s in ships}
                guards=[p for p in survivors if p['stance']=='guard']
                if guards:
                    chosen=min(guards,key=lambda p:(-Fraction(p['hp'],maximum[p['id']]),p['id']))
                else:
                    chosen=min(survivors,key=lambda p:(Fraction(p['hp'],maximum[p['id']]),p['id']))
                target=chosen['id']
                absorbed=min(chosen['shield'],spec['damage']);chosen['shield']-=absorbed
                chosen['hp']=max(1,chosen['hp']-(spec['damage']-absorbed))
                chosen['disabled']=chosen['hp']==1
                if chosen['disabled']:chosen['shield']=0
            if all(p['disabled'] for p in results):state='defeated'
            elif revision+1>=TURN_LIMIT:state='withdrawn'
        return {'enemy_hp':remaining,'state':state,'target':target,'ships':results}

    @classmethod
    def _select_squadron_orders(cls,ships,spec,enemy,shields,revision,policy):
        """Bounded tactical search: all-fire, cooling, then one screening change.

        At most 2 + 2*N candidate volleys and one follow-up all-fire estimate
        per candidate. A finishing volley wins over caution. No extra actions,
        intelligence, random rolls or alternate damage rules are introduced.
        """
        active=[s for s in ships if s.hp>1]
        attack={s.id:'attack' for s in active}
        full=cls._project_squadron(ships,spec,enemy,shields,revision,'attack',attack)
        if full['state']=='won':
            return 'attack',attack,{s.id:'finishing_volley' for s in active}
        cooling=dict(attack)
        for ship,p in zip(ships,full['ships']):
            if ship.hp==1 or p['damage']:
                continue
            fit=fit_ship(ship.hull,ship.slots)
            condition=wear.Condition(ship.hull,ship.hp,ship.temperature,ship.condition_revision)
            candidates={action:cls._project(fit,condition,{'damage':0},enemy,shields[ship.id],0,action)
                        for action in ('guard','vent')}
            cooling[ship.id]=max(candidates,key=lambda action:(
                candidates[action]['temperature']<fit.hull.heat_limit,
                -candidates[action]['temperature'],candidates[action]['shield'],action=='guard'))
        plans=[attack,cooling]
        for ship in active:
            for action in ('guard','vent'):
                plans.append({**cooling,ship.id:action})
        unique={_json(plan):plan for plan in plans}
        maximum={s.id:wear.HULL_HP[s.hull] for s in ships}
        floors={s.id:max(1,maximum[s.id]*AUTO_POLICIES[policy]//100) for s in active}
        evaluated=[]
        for key,plan in unique.items():
            out=cls._project_squadron(ships,spec,enemy,shields,revision,'attack',plan)
            states={p['id']:p for p in out['ships']}
            next_ships=tuple(replace(s,hp=states[s.id]['hp'],temperature=states[s.id]['temperature']) for s in ships)
            next_shields={p['id']:p['shield'] for p in out['ships']}
            follow=cls._project_squadron(next_ships,spec,out['enemy_hp'],next_shields,0,'attack')
            next_damage=out['enemy_hp']-follow['enemy_hp']
            turns=(out['enemy_hp']+next_damage-1)//next_damage if next_damage else TURN_LIMIT+1
            disabled=sum(states[s.id]['disabled'] for s in active)
            unsafe=sum(states[s.id]['hp']<=floors[s.id] for s in active)
            excess=sum(max(0,p['temperature']-fit_ship(s.hull,s.slots).hull.heat_limit) for s,p in zip(ships,out['ships']))
            score=(disabled,unsafe,turns,-sum(p['hp'] for p in out['ships']),excess,
                   out['enemy_hp'],-sum(p['shield'] for p in out['ships']),key)
            evaluated.append((score,plan,out))
        _,best,out=min(evaluated,key=lambda item:item[0])
        if any(p['hp']<=floors[p['id']] for p in out['ships'] if p['id'] in floors):
            try:
                cls._project_squadron(ships,spec,enemy,shields,revision,'withdraw')
                return 'withdraw',{}, {s.id:'retreat_threshold' for s in active}
            except ValueError:
                pass
        reasons={}
        for ship in active:
            action=best[ship.id]
            if action=='guard':reason='shield_screen' if out['target']==ship.id else 'hold_shields'
            elif action=='vent':reason='cooling'
            else:reason='focused_fire'
            reasons[ship.id]=reason
        return 'attack',best,reasons

    def _advance_squadron(self,db,owner,row,ships,spec,shields,stance,orders=None):
        encounter,fleet,system,_,enemy,_,revision,_,_=row
        projected=self._project_squadron(ships,spec,enemy,shields,revision,stance,orders)
        if projected['state']=='won':
            reward=min(spec['reward'],MAX_AMOUNT-self.e._balance(db,owner,'credits'))
            db.execute("INSERT INTO balances VALUES(?,'credits',?) ON CONFLICT(owner,resource) DO UPDATE SET amount=amount+excluded.amount",(owner,reward))
            spec['reward']=reward
        for ship,p in zip(ships,projected['ships']):
            if ship.hp>1:
                roster.save_condition(db,fleet,ship,p['hp'],p['temperature'])
        out=self._squadron_report(encounter,fleet,system,spec,revision+1,ships,projected)
        db.execute('UPDATE space_encounters SET rules=?,enemy_hp=?,shield=?,revision=?,state=?,report=? WHERE id=?',
                   (_json(spec),out['enemy_hp'],out['shield'],out['revision'],out['state'],_json(out),encounter))
        return out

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

    def act(self,galaxy,owner,encounter,request,revision,stance,orders=None):
        Economy._ids(galaxy,owner,encounter,request)
        if type(revision) is not int or revision<0 or stance not in ('attack','guard','vent','withdraw'):
            raise ValueError('invalid combat command')
        if orders is not None:
            if (not isinstance(orders,dict) or len(orders)>8
                    or any(not isinstance(sid,str) or action not in ('attack','guard','vent') for sid,action in orders.items())
                    or stance=='withdraw'):
                raise ValueError('invalid squadron orders')
            Economy._ids(*orders)
        # Retain exact v013 payload/response format for historical retries.
        payload=_json([revision,stance] if orders is None else ['squadron',revision,stance,orders])
        with self.e.transaction() as db:
            row=self._encounter(db,galaxy,owner,encounter)
            old=self._receipt(db,encounter,request,payload)
            if old is not None:return old
            if json.loads(row[3])['version']==SQUADRON_RULESET:
                ships,spec,shields=self._active_squadron_context(db,galaxy,owner,row,revision)
                out=self._advance_squadron(db,owner,row,ships,spec,shields,stance,orders)
            else:
                if orders is not None:raise ValueError('ship orders require a squadron encounter')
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
                extra={}
                if json.loads(row[3])['version']==SQUADRON_RULESET:
                    ships,spec,shields=self._active_squadron_context(db,galaxy,owner,row,revision+i)
                    stance,orders,reasons=self._select_squadron_orders(ships,spec,row[4],shields,row[6],policy)
                    out=self._advance_squadron(db,owner,row,ships,spec,shields,stance,orders)
                    extra={'orders':None if stance=='withdraw' else orders,'reasons':reasons,'target':out['target'],
                           'fleet_hull_hp':out['fleet_hull_hp'],'active_ships':out['active_ships']}
                else:
                    fit,c,spec=self._active_context(db,galaxy,owner,row,revision+i)
                    stance=self._select_stance(fit,c,spec,row[4],row[5],row[6],policy)
                    out=self._advance(db,owner,row,fit,c,spec,stance)
                trace.append({'stance':stance, 'revision':out['revision'], 'enemy_hp':out['enemy_hp'],
                              'hull_hp':out['hull_hp'], 'shield':out['shield'], 'temperature':out['temperature'],
                              'state':out['state'],**extra})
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
