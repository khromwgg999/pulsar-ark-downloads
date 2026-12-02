"""Deterministic 2-side planetary RTS lab; fictional game rules, trusted tick loop.
Build orders, energy, finite deposits, unit production, fog and capture. No network
transport, live PvP or meta-game rewards in this module. A client cannot tick it.
"""
from collections import deque
from dataclasses import dataclass
from copy import deepcopy
from . import (rts_rules, planetary_logistics, planetary_combat, planetary_spatial,
               planetary_layout, planetary_movement, planetary_recon, planetary_endgame,
               planetary_factions)

SIDES=('human','android')
REPAIR_COST=12
REPAIR_AMOUNT=24
REPAIR_RANGE=2
REPAIR_COOLDOWN=6
# cost, hp, range, damage, cooldown, sight, construction ticks
UNITS={'scout':(30,60,2,8,2,6,2), 'rover':(55,120,3,18,3,4,3), 'harvester':(35,90,0,0,1,3,2), 'warden':(80,180,4,26,4,4,4)}
# cost, hp, power supply, power draw
BUILDINGS={'hq':(0,350,10,0),'generator':(40,100,15,0),'refinery':(60,150,0,5),'factory':(85,180,0,8)}

@dataclass
class Entity:
    id: str
    side: str
    kind: str
    pos: tuple[int,int]
    hp: int
    ready: int=0
    order: tuple|None=None
    repair_ready: int=0
    cargo: int=0
    cargo_state: str='idle'
    harvest_target: tuple|None=None
    delivery_target: str|None=None
    unload_remaining: int=0

class Operation:
    def __init__(self,size=24,blocked=(),*,ruleset=1,factions=None):
        self.ruleset=rts_rules.validate_version(ruleset)
        maximum=192 if self.ruleset>=rts_rules.WORLD_VERSION else 64
        if type(size) is not int or not 12<=size<=maximum: raise ValueError('invalid map')
        if self.ruleset>=rts_rules.WORLD_VERSION:
            self.factions=planetary_factions.validate_assignment(factions)
        elif factions is not None:
            raise ValueError('legacy operation cannot select factions')
        self.size=size; self.blocked=frozenset(blocked);self.tick=0
        self.entities={};self.credits={s:260 for s in SIDES};self.queues={};self.winner=None
        self.control=None;self.capture={s:0 for s in SIDES};self.objective=(size//2,size//2)
        self.deposits={(3,3):180,(size-4,size-4):180,(size//2-2,size//2):100}
        margin=3 if self.ruleset>=rts_rules.SPATIAL_VERSION else 2
        self.starts={'human':(1,1),'android':(size-margin,size-margin)};self._serial=0
        self.logistics_totals={side:{'extracted':0,'delivered':0,'lost':0} for side in SIDES}
        self.production_plans={}
        if self.ruleset>=rts_rules.SPATIAL_VERSION:
            self.rally_points={};self.refinery_queues={}
        if self.ruleset>=rts_rules.TRAFFIC_VERSION:
            self.starts=planetary_layout.initial_starts(size)
            self.deposits=planetary_layout.initial_deposits(size)
            self.traffic_wait={}
        if self.ruleset>=rts_rules.RECON_VERSION:
            self.recon_contacts={side:{} for side in SIDES}
        if self.ruleset>=rts_rules.ENDGAME_VERSION:
            self.outcome_reason=None;self.finished_tick=None
        if any(not self._inside(p) for p in self.blocked) or self.blocked.intersection(set(self.starts.values())|set(self.deposits)|set(planetary_layout.objective_cells(self))):
            raise ValueError('invalid terrain')
        if self.ruleset>=rts_rules.SPATIAL_VERSION and any(
                set(planetary_spatial.footprint(self,'hq',pos)).intersection(self.blocked)
                for pos in self.starts.values()):
            raise ValueError('invalid terrain')
        for side in SIDES:
            uid=self._add(side,'hq',self.starts[side])
            if self.ruleset>=2:self.entities[uid].ready=0
        if self.ruleset>=rts_rules.RECON_VERSION:
            planetary_recon.refresh(self)
        if self.ruleset>=rts_rules.WORLD_VERSION:
            from .planetary_battlefield import training_surface
            self.surface=training_surface(self)
    def unit_values(self,side,kind):return planetary_factions.unit_values(self,side,kind)
    def building_values(self,side,kind):return planetary_factions.building_values(self,side,kind)
    def entity_values(self,entity):return planetary_factions.entity_values(self,entity)
    def attack_damage(self,entity,target_kind):return planetary_factions.damage(self,entity,target_kind)
    def _inside(self,p):return isinstance(p,tuple) and len(p)==2 and all(type(v) is int and 0<=v<self.size for v in p)
    @staticmethod
    def _distance(a,b):return abs(a[0]-b[0])+abs(a[1]-b[1])
    def _neighbors(self,p):
        x,y=p;return ((x+1,y),(x-1,y),(x,y+1),(x,y-1))
    def _free(self,p):
        if self.ruleset>=rts_rules.SPATIAL_VERSION:
            return (self._inside(p) and p not in self.blocked
                    and not any(p in planetary_spatial.cells(self,e) for e in self.entities.values()))
        return self._inside(p) and p not in self.blocked and not any(e.pos==p for e in self.entities.values())
    def _add(self,side,kind,pos):
        self._serial+=1;uid=f'{side}-{self._serial}'
        values=self.building_values(side,kind) if kind in BUILDINGS else self.unit_values(side,kind)
        e=Entity(uid,side,kind,pos,values[1],self.tick+1)
        self.entities[uid]=e;return uid
    def _active(self,side):
        if self.winner is not None or side not in SIDES:raise ValueError('operation not active')
    def _own(self,side,uid):
        self._active(side);e=self.entities.get(uid)
        if not e or e.side!=side:raise ValueError('entity not controlled')
        return e
    def _completed_buildings(self,side):
        return {e.kind for e in self.entities.values() if e.side==side and e.kind in BUILDINGS
                and (self.ruleset==1 or e.ready<=self.tick)}
    def _requirements_met(self,side,kind):
        return (self.ruleset==1 or
                set(rts_rules.BUILD_REQUIREMENTS[kind]).issubset(self._completed_buildings(side)))
    def _factory_available(self,factory):
        return (factory.kind=='factory' and self.powered(factory.side)
                and (self.ruleset==1 or (factory.ready<=self.tick
                     and self._requirements_met(factory.side,'factory'))))
    def energy(self,side):
        own=[e for e in self.entities.values() if e.side==side and e.kind in BUILDINGS
             and (self.ruleset==1 or e.ready<=self.tick)]
        return sum(self.building_values(side,e.kind)[2] for e in own),sum(self.building_values(side,e.kind)[3] for e in own)
    def powered(self,side):
        supply,draw=self.energy(side);return supply>=draw
    def build(self,side,kind,pos):
        self._active(side)
        if self.ruleset>=rts_rules.SPATIAL_VERSION:
            if not planetary_spatial.buildable(self,side,kind,pos):raise ValueError('invalid build footprint or exit')
        elif kind not in BUILDINGS or kind=='hq' or not self._free(pos) or pos in self.deposits or pos==self.objective:raise ValueError('invalid build')
        if not self._requirements_met(side,kind):raise ValueError('completed construction prerequisite required')
        if self.ruleset<rts_rules.SPATIAL_VERSION and not any(e.side==side and e.kind in BUILDINGS and self._distance(e.pos,pos)<=2
                   and (self.ruleset==1 or e.ready<=self.tick) for e in self.entities.values()):raise ValueError('outside construction radius')
        cost=self.building_values(side,kind)[0]
        if len(self.entities)+sum(len(q) for q in self.queues.values())>=256 or self.credits[side]<cost:raise ValueError('insufficient budget')
        self.credits[side]-=cost
        uid=self._add(side,kind,pos)
        if self.ruleset>=2:self.entities[uid].ready=self.tick+rts_rules.BUILD_TICKS[kind]
        return uid
    def train(self,side,factory,kind):
        e=self._own(side,factory)
        if not self._factory_available(e) or kind not in UNITS:raise ValueError('production unavailable')
        # New rules do not create even an empty queue for a rejected purchase;
        # the original ruleset retains its historical checkpoint behavior.
        q=self.queues.get(factory,[]) if self.ruleset>=2 else self.queues.setdefault(factory,[])
        values=self.unit_values(side,kind)
        if len(q)>=4 or len(self.entities)+sum(len(v) for v in self.queues.values())>=256 or self.credits[side]<values[0]:raise ValueError('production budget')
        self.credits[side]-=values[0];q.append([kind,values[6]])
        if self.ruleset>=2:self.queues[factory]=q
    def visible(self,side):
        if side not in SIDES:raise ValueError('unknown side')
        own=[e for e in self.entities.values() if e.side==side]
        if self.ruleset>=rts_rules.SPATIAL_VERSION:
            return frozenset(e.id for e in self.entities.values() if e.side==side or any(
                planetary_spatial.distance(self,a,e)<=(self.unit_values(a.side,a.kind)[5] if a.kind in UNITS else 4)
                for a in own))
        return frozenset(e.id for e in self.entities.values() if e.side==side or any(self._distance(a.pos,e.pos)<=(UNITS[a.kind][5] if a.kind in UNITS else 4) for a in own))
    def view(self,side):
        ids=self.visible(side)
        result={'tick':self.tick,'side':side,'credits':self.credits[side],'energy':self.energy(side),'objective':self.objective,
                'control':self.control,'winner':self.winner,'entities':[{ 'id':e.id,'side':e.side,'kind':e.kind,'pos':e.pos,'hp':e.hp,'max_hp':self.entity_values(e)[1],**({'repair_ready':e.repair_ready} if e.side==side and e.kind=='harvester' else {})} for e in sorted(self.entities.values(),key=lambda x:x.id) if e.id in ids]}
        if self.ruleset>=2:
            for public in result['entities']:
                e=self.entities[public['id']]
                public['armor']=rts_rules.ARMOR[e.kind]
                public['role']=rts_rules.UNITS[e.kind].role if e.kind in UNITS else 'infrastructure'
                if e.kind in BUILDINGS:
                    public['construction_remaining']=max(0,e.ready-self.tick)
                    public['is_ready']=e.ready<=self.tick
                if e.side==side:public['ready_tick']=e.ready
            result.update(ruleset=self.ruleset,catalogue=self.catalogue(side),
                queues={uid:[list(item) for item in q] for uid,q in self.queues.items()
                        if uid in self.entities and self.entities[uid].side==side})
        if self.ruleset>=rts_rules.CARGO_VERSION:
            for public in result['entities']:
                entity=self.entities[public['id']]
                if entity.side==side and entity.kind=='harvester':
                    public['cargo']=planetary_logistics.view(entity,self)
            result['logistics']=dict(self.logistics_totals[side])
            result['production_plan']=deepcopy(self.production_plans.get(side))
        if self.ruleset>=rts_rules.TACTICAL_VERSION:
            for public in result['entities']:
                entity=self.entities[public['id']]
                if entity.side==side and entity.kind in UNITS:
                    public['order']=(None if entity.order is None else
                                     {'kind':entity.order[0],'target':entity.order[1]})
        if self.ruleset>=rts_rules.SPATIAL_VERSION:
            for public in result['entities']:
                entity=self.entities[public['id']]
                public['footprint']=list(planetary_spatial.dimensions(self,entity.kind))
                if entity.side==side and entity.kind=='factory':
                    public['rally']=self.rally_points.get(entity.id)
                    public['production_state']=planetary_spatial.factory_view(self,entity)
                if entity.side==side and entity.kind=='refinery':
                    public['service']=planetary_logistics.refinery_view(self,entity)
        if self.ruleset>=rts_rules.TRAFFIC_VERSION:
            result['objective_cells']=list(planetary_layout.objective_cells(self))
            result['capture_cells']=list(planetary_layout.zone_cells(self))
            for public in result['entities']:
                entity=self.entities[public['id']]
                if entity.side==side and entity.kind in UNITS:
                    public['traffic']=planetary_movement.view(self,entity)
        if self.ruleset>=rts_rules.RECON_VERSION:
            result['contacts']=planetary_recon.contacts(self,side)
        if self.ruleset>=rts_rules.ENDGAME_VERSION:
            result['result']=planetary_endgame.public_result(self)
        if self.ruleset>=rts_rules.WORLD_VERSION:
            result['surface']=deepcopy(self.surface)
            result['faction']=planetary_factions.profile(self.factions[side])
            for public in result['entities']:
                entity=self.entities[public['id']]
                public['faction']=self.factions[entity.side]
                public['name']=planetary_factions.display_name(self,entity.side,entity.kind)
        return result

    def catalogue(self,side):
        """Own availability plus public costs/counters; no hidden opponent data.

        Available means own economic/technology checks pass. Building placement,
        global simulation capacity and a particular factory's queue still
        require normal command checks. Hidden opponents do not alter this menu.
        """
        if side not in SIDES:raise ValueError('unknown side')
        completed=self._completed_buildings(side)
        capacity=(sum(e.side==side for e in self.entities.values())
                  +sum(len(q) for uid,q in self.queues.items()
                       if uid in self.entities and self.entities[uid].side==side))>=256
        factories=[e for e in self.entities.values() if e.side==side and self._factory_available(e)]
        units=[];buildings=[]
        for kind in UNITS:
            values=self.unit_values(side,kind)
            reasons=[]
            if self.winner is not None:reasons.append('operation_finished')
            if not factories:reasons.append('operational_factory_required')
            elif not any(len(self.queues.get(e.id,()))<4 for e in factories):reasons.append('production_queues_full')
            if not self.powered(side):reasons.append('insufficient_power')
            if capacity:reasons.append('entity_capacity')
            if self.credits[side]<values[0]:reasons.append('insufficient_credits')
            role=rts_rules.UNITS[kind]
            units.append({'id':kind,'name':planetary_factions.display_name(self,side,kind),'cost':values[0],'hp':values[1],'range':values[2],
                          'cooldown':values[4],'sight':values[5],'production_ticks':values[6],
                          'requires':['factory'],'role':role.role,'armor':role.armor,'weapon':role.weapon,
                          'damage_by_armor':({armor:max(1,values[3]*percentage//100) if values[3] else 0
                                             for armor,percentage in rts_rules.EFFECTIVENESS[role.weapon].items()}
                                            if self.ruleset>=rts_rules.WORLD_VERSION else rts_rules.damage_table(kind)) if self.ruleset>=2
                                            else {armor:values[3] for armor in ('light','armored','structure')},
                          'available':not reasons,'status':'locked' if reasons else 'available',
                          'reasons':reasons,'disabled_reasons':list(reasons)})
        for kind in BUILDINGS:
            values=self.building_values(side,kind)
            requires=rts_rules.BUILD_REQUIREMENTS[kind] if self.ruleset>=2 else ()
            reasons=[]
            if self.winner is not None:reasons.append('operation_finished')
            if kind=='hq':reasons.append('bootstrap_only')
            reasons.extend('requires:'+needed for needed in requires if needed not in completed)
            if capacity:reasons.append('entity_capacity')
            if self.credits[side]<values[0]:reasons.append('insufficient_credits')
            buildings.append({'id':kind,'name':planetary_factions.display_name(self,side,kind),'cost':values[0],'hp':values[1],'power_supply':values[2],
                              'power_draw':values[3],'construction_ticks':rts_rules.BUILD_TICKS[kind] if self.ruleset>=2 else 0,
                              'requires':list(requires),'armor':'structure','available':not reasons,
                              'status':'locked' if reasons else 'available','reasons':reasons,
                              'disabled_reasons':list(reasons)})
            if self.ruleset>=rts_rules.SPATIAL_VERSION:
                buildings[-1]['footprint']=list(planetary_spatial.dimensions(self,kind))
        result={'version':self.ruleset,'resource':'credits','units':units,'buildings':buildings,
                'completed_buildings':sorted(completed)}
        if self.ruleset>=rts_rules.WORLD_VERSION:
            result['faction_chain']=planetary_factions.chain(self.factions[side])
        if self.ruleset>=rts_rules.CARGO_VERSION:result['logistics']=planetary_logistics.catalogue(self)
        if self.ruleset>=rts_rules.TACTICAL_VERSION:result['tactical_commands']=planetary_combat.catalogue()
        if self.ruleset>=rts_rules.RECON_VERSION:
            result['tactical_commands'].append({'id':'investigate','name':'Проверить район',
                                                'target':'position','armed_only':True})
        if self.ruleset>=rts_rules.SPATIAL_VERSION:
            result['factory_commands']=[{'id':'rally','name':'Точка сбора','target':'position_or_none'}]
        return result
    def command(self,side,uid,kind,target):
        result=self._command(side,uid,kind,target)
        if self.ruleset>=rts_rules.TRAFFIC_VERSION and kind not in ('rally','repair'):
            planetary_movement.cancel(self,uid)
        return result
    def _command(self,side,uid,kind,target):
        e=self._own(side,uid)
        if kind=='rally' and self.ruleset>=rts_rules.SPATIAL_VERSION:
            planetary_spatial.rally(self,e,target);return
        if e.kind not in UNITS:raise ValueError('not mobile')
        if kind=='repair':
            self.repair(side,uid,target);return
        if kind in ('stop','hold') and self.ruleset>=rts_rules.TACTICAL_VERSION:
            if target is not None:raise ValueError('stationary command requires no target')
            if e.kind=='harvester':
                if self.ruleset>=rts_rules.SPATIAL_VERSION:planetary_logistics.detach(self,e)
                planetary_logistics.manual_move(e);e.cargo_state='idle'
            e.order=(kind,e.pos if kind=='hold' else None)
            return
        if kind=='investigate' and self.ruleset>=rts_rules.RECON_VERSION:
            if not UNITS[e.kind][3]:raise ValueError('investigation requires an armed unit')
            if not self._inside(target) or target in self.blocked:raise ValueError('invalid destination')
        elif kind=='attack_move' and self.ruleset>=rts_rules.TACTICAL_VERSION:
            if not UNITS[e.kind][3]:raise ValueError('attack-move requires an armed unit')
            if not self._inside(target) or target in self.blocked:raise ValueError('invalid destination')
        elif kind=='move':
            if not self._inside(target) or target in self.blocked:raise ValueError('invalid destination')
        elif kind=='attack':
            enemy=self.entities.get(target) if isinstance(target,str) else None
            if not enemy or enemy.side==side or target not in self.visible(side) or not UNITS[e.kind][3]:raise ValueError('invalid target')
        elif kind=='harvest':
            if e.kind!='harvester' or not self._inside(target) or target not in self.deposits:raise ValueError('invalid deposit')
        elif kind=='return' and self.ruleset>=rts_rules.CARGO_VERSION:
            planetary_logistics.request_return(self,e,target);return
        else:raise ValueError('unknown command')
        if self.ruleset>=rts_rules.CARGO_VERSION and e.kind=='harvester':
            if kind=='move':
                if self.ruleset>=rts_rules.SPATIAL_VERSION:planetary_logistics.detach(self,e)
                planetary_logistics.manual_move(e)
            elif kind=='harvest':planetary_logistics.harvest(self,e,target)
        e.order=(kind,target)
    def repair(self,side,uid,target):
        """Instant limited field service. No enemy queries or damage/price from client."""
        mechanic=self._own(side,uid)
        if mechanic.kind!='harvester' or mechanic.ready>self.tick or mechanic.repair_ready>self.tick:
            raise ValueError('repair unavailable')
        if not isinstance(target,str) or target==uid:raise ValueError('invalid repair target')
        unit=self._own(side,target)
        if unit.kind not in UNITS or self._distance(mechanic.pos,unit.pos)>REPAIR_RANGE:
            raise ValueError('invalid repair target')
        max_hp=self.unit_values(unit.side,unit.kind)[1]
        if unit.hp>=max_hp:raise ValueError('unit undamaged')
        if not self.powered(side) or self.credits[side]<REPAIR_COST:raise ValueError('repair requires resources and power')
        self.credits[side]-=REPAIR_COST
        unit.hp=min(max_hp,unit.hp+REPAIR_AMOUNT)
        mechanic.repair_ready=self.tick+REPAIR_COOLDOWN
        return unit.hp
    def _move_toward(self,e,goal,reach=0,*,target_entity=None):
        if self.ruleset>=rts_rules.TRAFFIC_VERSION:
            planetary_movement.move_toward(self,e,goal,reach,target_entity=target_entity);return
        if self.ruleset>=rts_rules.SPATIAL_VERSION:
            planetary_spatial.move_toward(self,e,goal,reach,target_entity=target_entity);return
        # Shortest path on a small bounded grid. New battles plan only with
        # known occupancy; a distant unseen occupant must not freeze movement.
        if self._distance(e.pos,goal)<=reach:return
        if self.ruleset>=rts_rules.CARGO_VERSION:
            visible=self.visible(e.side)
            occupied={a.pos for a in self.entities.values() if a.id!=e.id
                      and (a.side==e.side or a.id in visible)}
        else:
            occupied={a.pos for a in self.entities.values() if a.id!=e.id}
        occupied.update(self.blocked)
        seen={e.pos};q=deque([(e.pos,None)])
        while q:
            p,first=q.popleft()
            if self._distance(p,goal)<=reach:
                # Visibility grants planning information, not permission to
                # overlap an entity. Recheck the actual first step before it.
                if first is not None and (self.ruleset<rts_rules.CARGO_VERSION or self._free(first)):
                    e.pos=first
                return
            neighbors=self._neighbors(p)
            if self.ruleset>=2:
                # Prefer progress when shortest routes tie. FIFO still explores
                # every distance layer, including necessary detours away from
                # the goal. Legacy v1 retains its original neighbor order.
                # This avoids the reproduced miner/pursuer two-cell loop.
                neighbors=sorted(neighbors,key=lambda n:self._distance(n,goal))
            for n in neighbors:
                if self._inside(n) and n not in seen and n not in occupied:
                    seen.add(n);q.append((n,first if first is not None else n))
    def step(self):
        if self.winner is not None:return
        if self.ruleset>=rts_rules.RECON_VERSION:
            planetary_recon.refresh(self)
        self.tick+=1
        queues=list(self.queues.items())
        if self.ruleset>=rts_rules.TRAFFIC_VERSION:
            queues.sort(key=lambda item:planetary_layout.turn_key(self,self.entities[item[0]].pos)
                        if item[0] in self.entities else (-1,-1))
        else:queues.sort()
        for uid,q in queues:
            f=self.entities.get(uid)
            if not f:del self.queues[uid];continue
            if not q or not self._factory_available(f):continue
            if q[0][1]>0:q[0][1]-=1
            if q[0][1]==0:
                if self.ruleset>=rts_rules.SPATIAL_VERSION:
                    goal=self.rally_points.get(f.id,self.objective)
                    exits=planetary_spatial.factory_exit_cells(self,f)
                    p=(exits[0] if f.id in self.rally_points and exits else
                       min(exits,key=lambda pos:(planetary_layout.distance_to_objective(self,pos),
                                                planetary_layout.local_key(self,f.side,pos)),default=None)
                       if self.ruleset>=rts_rules.TRAFFIC_VERSION else
                       min(exits,key=lambda pos:(self._distance(pos,goal),pos),default=None))
                    if p is not None:
                        kind=q.pop(0)[0]
                        born=self._add(f.side,kind,p)
                        if f.id in self.rally_points:
                            self.command(f.side,born,'attack_move' if UNITS[kind][3] else 'move',self.rally_points[f.id])
                else:
                    p=next((x for x in self._neighbors(f.pos) if self._free(x) and x not in self.deposits),None)
                    if p is not None:self._add(f.side,q.pop(0)[0],p)
        if self.ruleset>=rts_rules.TACTICAL_VERSION:
            planetary_combat.resolve_units(self)
            if self.winner is not None:
                if self.ruleset>=rts_rules.ENDGAME_VERSION:
                    planetary_endgame.finish(self, 'mutual_destruction' if self.winner=='draw'
                                             else 'hq_destroyed')
                if self.ruleset>=rts_rules.RECON_VERSION:planetary_recon.refresh(self)
                return
        else:
            for uid in sorted(tuple(self.entities)):
                e=self.entities.get(uid)
                if not e or e.kind not in UNITS or not e.order or e.ready>self.tick:continue
                kind,target=e.order
                if kind=='move':
                    self._move_toward(e,target)
                    if e.pos==target:
                        e.order=None
                        if self.ruleset>=rts_rules.CARGO_VERSION and e.kind=='harvester':e.cargo_state='idle'
                elif kind=='attack':
                    enemy=self.entities.get(target)
                    if not enemy or target not in self.visible(e.side):e.order=None;continue
                    _,_,reach,damage,cooldown,_,_=UNITS[e.kind]
                    if self._distance(e.pos,enemy.pos)<=reach:
                        if self.ruleset>=2:damage=rts_rules.damage(e.kind,enemy.kind)
                        enemy.hp-=damage;e.ready=self.tick+cooldown
                        if enemy.hp<=0:
                            if self.ruleset>=rts_rules.CARGO_VERSION:planetary_logistics.lost(self,enemy)
                            del self.entities[enemy.id];self.queues.pop(enemy.id,None)
                            if enemy.kind=='hq':self.winner=e.side;return
                    else:self._move_toward(e,enemy.pos,reach)
                elif self.ruleset>=rts_rules.CARGO_VERSION and kind in ('harvest','return'):
                    planetary_logistics.tick(self,e)
                elif kind=='harvest':
                    if 'refinery' not in self._completed_buildings(e.side) or not self.powered(e.side):continue
                    if self.deposits[target]<=0:e.order=None;continue
                    if self._distance(e.pos,target)>1:self._move_toward(e,target,1);continue
                    amount=min(5,self.deposits[target]);self.deposits[target]-=amount;self.credits[e.side]+=amount
        sides={e.side for e in self.entities.values() if e.kind in UNITS and UNITS[e.kind][3] and planetary_layout.in_capture_zone(self,e.pos)}
        for side in SIDES:self.capture[side]=self.capture[side]+1 if sides=={side} else 0
        for side in SIDES:
            if self.capture[side]>=5:self.control=side
            if self.capture[side]>=15:self.winner=side
        if self.ruleset>=rts_rules.ENDGAME_VERSION:
            if self.winner is not None:
                planetary_endgame.finish(self,'objective_captured')
            elif planetary_endgame.economic_stalemate(self):
                self.winner='draw'
                planetary_endgame.finish(self,'economic_stalemate')
        if self.ruleset>=rts_rules.RECON_VERSION:
            planetary_recon.refresh(self)
    def android_turn(self):
        """Trusted simple PvE controller, same prices, power and visibility."""
        side='android';self._active(side)
        if self.ruleset>=rts_rules.CARGO_VERSION:
            from .planetary_autopilot import apply_side
            apply_side(self,side,'auto',16);return
        own=[e for e in self.entities.values() if e.side==side]
        for kind in ('generator','refinery','factory'):
            if not any(e.kind==kind for e in own) and self.credits[side]>=BUILDINGS[kind][0] and self._requirements_met(side,kind):
                cells=sorted({n for e in own if e.kind in BUILDINGS and (self.ruleset==1 or e.ready<=self.tick) for n in self._neighbors(e.pos) if self._free(n) and n not in self.deposits and n!=self.objective})
                if cells:self.build(side,kind,cells[0]);return
        for f in own:
            if self._factory_available(f) and not self.queues.get(f.id):
                kind='harvester' if not any(x.kind=='harvester' for x in own) else 'scout'
                if self.credits[side]>=UNITS[kind][0] and len(self.entities)+sum(len(q) for q in self.queues.values())<256:self.train(side,f.id,kind)
        for e in own:
            if e.kind=='harvester' and not e.order:
                targets=[p for p,v in self.deposits.items() if v>0]
                if targets:self.command(side,e.id,'harvest',min(targets,key=lambda p:(self._distance(e.pos,p),p)))
            elif e.kind in UNITS and UNITS[e.kind][3] and not e.order:
                enemies=[v for v in self.entities.values() if v.side!=side and v.id in self.visible(side)]
                self.command(side,e.id,'attack',min(enemies,key=lambda v:(self._distance(e.pos,v.pos),v.id)).id) if enemies else self.command(side,e.id,'move',self.objective)
