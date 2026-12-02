"""Versioned private checkpoints for the existing deterministic Operation.
Only trusted server-owned storage can be decoded. Never accept a client checkpoint.
"""
import json
from dataclasses import asdict
from .planetary_operations import Operation, Entity, SIDES, UNITS, BUILDINGS
from .planetary_logistics import CAPACITY, UNLOAD_TICKS, STATES, ENTITY_FIELDS
from . import rts_rules, planetary_recon, planetary_factions

VERSION = 1
RTS_VERSION = 2
LOGISTICS_VERSION = 3
TACTICAL_VERSION = 4
SPATIAL_VERSION = 5
TRAFFIC_VERSION = 6
RECON_VERSION = rts_rules.RECON_VERSION
ENDGAME_VERSION = rts_rules.ENDGAME_VERSION
TACTICAL_ORDERS = frozenset(('stop', 'hold', 'attack_move'))


def _entity_state(entity, ruleset):
    # Adding fields to Entity must not rewrite published v1/v2 checkpoints.
    return {key:value for key,value in asdict(entity).items()
            if not (key=='repair_ready' and value==0)
            and not (ruleset<LOGISTICS_VERSION and key in ENTITY_FIELDS)}


def encode(op):
    return json.dumps({
        **({'biome':op.biome} if getattr(op,'biome','training')!='training' else {}),
        'version': op.ruleset,
        **({'ruleset':op.ruleset} if op.ruleset >= RTS_VERSION else {}),
        **({'logistics_totals':op.logistics_totals,'production_plans':op.production_plans}
           if op.ruleset >= LOGISTICS_VERSION else {}),
        **({'rally_points':op.rally_points,'refinery_queues':op.refinery_queues}
           if op.ruleset >= SPATIAL_VERSION else {}),
        **({'deployment':op.starts,'traffic_wait':op.traffic_wait}
           if op.ruleset >= TRAFFIC_VERSION else {}),
        **({'recon_contacts':op.recon_contacts} if op.ruleset >= RECON_VERSION else {}),
        **({'outcome_reason':op.outcome_reason,'finished_tick':op.finished_tick}
           if op.ruleset >= ENDGAME_VERSION else {}),
        **({'faction_version':planetary_factions.VERSION,'factions':op.factions,'surface':op.surface}
           if op.ruleset >= rts_rules.WORLD_VERSION else {}),
        'size': op.size, 'blocked': sorted(op.blocked),
        'tick': op.tick, 'serial': op._serial, 'entities': [_entity_state(e,op.ruleset) for e in op.entities.values()],
        'credits': op.credits, 'queues': op.queues, 'winner': op.winner,
        'control': op.control, 'capture': op.capture,
        'deposits': [[list(p), v] for p,v in sorted(op.deposits.items())],
    }, sort_keys=True, separators=(',', ':'))


def decode(blob):
    d = json.loads(blob)
    if not isinstance(d,dict) or type(d.get('version')) is not int or d['version'] not in rts_rules.SUPPORTED:
        raise ValueError('unsupported battle checkpoint')
    ruleset = 1 if d['version'] == VERSION else d.get('ruleset')
    if d['version'] >= RTS_VERSION and (type(ruleset) is not int or ruleset != d['version']):
        raise ValueError('unsupported battle ruleset')
    if d['version'] == VERSION and 'ruleset' in d:
        raise ValueError('legacy checkpoint cannot change ruleset')
    if ruleset<LOGISTICS_VERSION and any(key in d for key in ('logistics_totals','production_plans')):
        raise ValueError('legacy checkpoint cannot contain logistics')
    if ruleset<SPATIAL_VERSION and any(key in d for key in ('rally_points','refinery_queues')):
        raise ValueError('legacy checkpoint cannot contain base service state')
    if ruleset<TRAFFIC_VERSION and any(key in d for key in ('deployment','traffic_wait')):
        raise ValueError('legacy checkpoint cannot contain traffic state')
    if ruleset<RECON_VERSION and 'recon_contacts' in d:
        raise ValueError('legacy checkpoint cannot contain reconnaissance')
    if ruleset<ENDGAME_VERSION and any(key in d for key in ('outcome_reason','finished_tick')):
        raise ValueError('legacy checkpoint cannot contain an endgame result')
    if ruleset<rts_rules.WORLD_VERSION and any(key in d for key in ('surface','factions','faction_version')):
        raise ValueError('legacy checkpoint cannot contain world or faction state')
    assignment=None
    if ruleset>=rts_rules.WORLD_VERSION:
        if (type(d.get('faction_version')) is not int or d['faction_version']!=planetary_factions.VERSION
                or not {'factions','surface'}.issubset(d) or not isinstance(d['factions'],dict)):
            raise ValueError('incomplete or unsupported ground faction version')
        assignment=planetary_factions.validate_assignment(d['factions'])
    op = Operation(d['size'], [tuple(p) for p in d['blocked']], ruleset=ruleset,factions=assignment)
    if 'biome' in d:op.biome=d['biome']
    op.tick, op._serial = d['tick'], d['serial']
    op.credits, op.queues = d['credits'], d['queues']
    op.winner, op.control, op.capture = d['winner'], d['control'], d['capture']
    if op.winner=='draw' and ruleset<TACTICAL_VERSION:
        raise ValueError('legacy checkpoint cannot contain a mutual-destruction draw')
    if ruleset>=TACTICAL_VERSION and op.winner not in (None,*SIDES,'draw'):
        raise ValueError('invalid saved battle outcome')
    op.deposits = {tuple(p):v for p,v in d['deposits']}
    op.entities = {}
    for e in d['entities']:
        if ruleset>=SPATIAL_VERSION:
            _validate_spatial_entity_shape(op,e)
        if ruleset<LOGISTICS_VERSION and any(key in e for key in ENTITY_FIELDS):
            raise ValueError('legacy entity cannot contain cargo')
        if ruleset>=LOGISTICS_VERSION:
            _validate_cargo_entity(op,e)
        e['pos'] = tuple(e['pos'])
        if ruleset>=TACTICAL_VERSION:
            _restore_tactical_order(op,e)
        elif e['order'] is not None:
            kind, target = e['order']
            if kind in TACTICAL_ORDERS or kind=='investigate':
                raise ValueError('legacy checkpoint cannot contain tactical orders')
            e['order'] = (kind, tuple(target) if kind in ('move', 'harvest') else target)
        op.entities[e['id']] = Entity(**e)
    if ruleset>=LOGISTICS_VERSION:
        _restore_logistics(op,d)
    if ruleset>=SPATIAL_VERSION:
        _restore_spatial(op,d)
    if ruleset>=TRAFFIC_VERSION:
        from . import planetary_layout, planetary_movement
        if not _natural(op.tick):raise ValueError('invalid saved traffic tick')
        op.starts=planetary_layout.validate_deployment(op,d.get('deployment'))
        if any(entity.kind=='hq' and entity.pos!=op.starts[entity.side]
               for entity in op.entities.values()):
            raise ValueError('saved headquarters does not match deployment')
        op.traffic_wait=planetary_movement.validate_saved(op,d.get('traffic_wait'))
    if ruleset>=RECON_VERSION:
        op.recon_contacts=planetary_recon.validate_saved(op,d.get('recon_contacts'))
    if ruleset>=rts_rules.WORLD_VERSION:
        from .planetary_battlefield import validate_saved
        op.surface=validate_saved(op,d['surface'])
        if op.surface['body_id']!='training' and d.get('biome')!=op.surface['profile_id']:
            raise ValueError('saved biome does not match the battlefield profile')
    if ruleset>=ENDGAME_VERSION:
        from . import planetary_endgame
        if not {'outcome_reason','finished_tick'}.issubset(d):
            raise ValueError('incomplete saved endgame result')
        op.outcome_reason=d['outcome_reason']
        op.finished_tick=d['finished_tick']
        planetary_endgame.validate(op)
    return op


def _restore_tactical_order(op, entity):
    """Restore v4 intentions, not transient target-acquisition decisions."""
    order=entity['order']
    if order is None:return
    if (entity['kind'] not in UNITS or not isinstance(order,(list,tuple))
            or len(order)!=2 or not isinstance(order[0],str)):
        raise ValueError('invalid saved tactical order')
    kind,target=order
    allowed=('move','harvest','attack','return',*TACTICAL_ORDERS)
    if op.ruleset>=RECON_VERSION:allowed+=('investigate',)
    if kind not in allowed:
        raise ValueError('invalid saved tactical order')
    if kind in ('attack','attack_move','investigate') and not UNITS[entity['kind']][3]:
        raise ValueError('saved attack requires an armed unit')
    if kind in ('harvest','return') and entity['kind']!='harvester':
        raise ValueError('saved logistics order requires a harvester')
    if kind in ('move','harvest','hold','attack_move','investigate'):
        if not isinstance(target,(list,tuple)) or not op._inside(tuple(target)):
            raise ValueError('invalid saved tactical destination')
        target=tuple(target)
        if target in op.blocked or (kind=='harvest' and target not in op.deposits):
            raise ValueError('invalid saved tactical destination')
        if kind=='hold' and target!=entity['pos']:
            raise ValueError('saved hold anchor must match the unit position')
    elif kind=='stop':
        if target is not None:raise ValueError('saved stop must not contain a target')
    elif not isinstance(target,str) or not 0<len(target)<=128:
        raise ValueError('invalid saved entity target')
    entity['order']=(kind,target)


def _natural(value):
    return type(value) is int and value>=0


def _validate_cargo_entity(op, entity):
    if not set(ENTITY_FIELDS).issubset(entity):
        raise ValueError('incomplete cargo checkpoint')
    cargo=entity['cargo'];remaining=entity['unload_remaining']
    if not _natural(cargo) or cargo>CAPACITY:
        raise ValueError('invalid saved cargo')
    if not _natural(remaining) or remaining>UNLOAD_TICKS:
        raise ValueError('invalid saved unloading progress')
    if not isinstance(entity['cargo_state'],str) or entity['cargo_state'] not in STATES:
        raise ValueError('invalid saved cargo state')
    if op.ruleset<SPATIAL_VERSION and entity['cargo_state']=='waiting_queue':
        raise ValueError('legacy entity cannot wait in a refinery queue')
    target=entity['harvest_target']
    if target is not None:
        if not isinstance(target,(list,tuple)) or not op._inside(tuple(target)) or tuple(target) not in op.deposits:
            raise ValueError('invalid saved harvest source')
        entity['harvest_target']=tuple(target)
    destination=entity['delivery_target']
    if destination is not None and (not isinstance(destination,str) or not 0<len(destination)<=128):
        raise ValueError('invalid saved delivery target')
    if entity['kind']!='harvester' and (cargo or remaining or target is not None
            or destination is not None or entity['cargo_state']!='idle'):
        raise ValueError('cargo belongs to harvesters only')


def _restore_logistics(op, data):
    totals=data.get('logistics_totals')
    if not isinstance(totals,dict) or set(totals)!=set(SIDES):
        raise ValueError('invalid saved logistics totals')
    for side in SIDES:
        values=totals[side]
        if (not isinstance(values,dict) or set(values)!={'extracted','delivered','lost'}
                or not all(_natural(value) for value in values.values())):
            raise ValueError('invalid saved logistics totals')
        held=sum(entity.cargo for entity in op.entities.values() if entity.side==side)
        if values['extracted']!=values['delivered']+values['lost']+held:
            raise ValueError('saved cargo conservation mismatch')
    for entity in op.entities.values():
        destination=op.entities.get(entity.delivery_target)
        # A refinery can disappear on the previous tick. The job reroutes on
        # the next one; absence is valid, a foreign live receiver is not.
        if destination is not None and (destination.side!=entity.side or destination.kind!='refinery'):
            raise ValueError('invalid saved refinery ownership')
    plans=data.get('production_plans')
    if not isinstance(plans,dict) or not set(plans).issubset(SIDES):
        raise ValueError('invalid saved production plans')
    for plan in plans.values():
        if not isinstance(plan,dict) or set(plan)!={'unit','reason','since_tick'}:
            raise ValueError('invalid saved production plan')
        if not isinstance(plan['unit'],str) or plan['unit'] not in UNITS:
            raise ValueError('invalid saved production unit')
        if not isinstance(plan['reason'],str) or not 0<len(plan['reason'])<=128:
            raise ValueError('invalid saved production reason')
        if not _natural(plan['since_tick']) or plan['since_tick']>op.tick:
            raise ValueError('invalid saved production tick')
    op.logistics_totals={side:dict(totals[side]) for side in SIDES}
    op.production_plans={side:dict(plan) for side,plan in plans.items()}


def _validate_spatial_entity_shape(op,entity):
    if (not isinstance(entity,dict) or not isinstance(entity.get('id'),str)
            or not 0<len(entity['id'])<=128 or entity['id'] in op.entities
            or entity.get('side') not in SIDES
            or not isinstance(entity.get('kind'),str)
            or entity['kind'] not in (*UNITS,*BUILDINGS)
            or not isinstance(entity.get('pos'),(list,tuple))
            or not op._inside(tuple(entity['pos']))):
        raise ValueError('invalid saved spatial entity')


def _restore_spatial(op,data):
    """Restore v5 jobs exactly; reject malformed occupancy and service ownership."""
    from . import planetary_spatial, planetary_layout, refinery_service
    occupied=set()
    for entity in op.entities.values():
        footprint=planetary_spatial.cells(op,entity)
        if (any(not op._inside(pos) or pos in op.blocked or pos in occupied
                for pos in footprint)
                or (entity.kind in BUILDINGS and
                    any(pos in op.deposits or pos in planetary_layout.objective_cells(op) for pos in footprint))):
            raise ValueError('invalid saved building footprint or overlapping entity')
        occupied.update(footprint)
    rally=data.get('rally_points')
    if not isinstance(rally,dict):raise ValueError('invalid saved rally points')
    restored={}
    for factory_id,pos in rally.items():
        factory=op.entities.get(factory_id)
        if (factory is None or factory.kind!='factory' or factory.ready>op.tick
                or not isinstance(pos,(list,tuple)) or not op._inside(tuple(pos))
                or tuple(pos) in op.blocked):
            raise ValueError('invalid saved factory rally point')
        # A new obstruction can appear after setting a valid point. Preserve
        # that intention; current visibility/occupancy must not rewrite saves.
        restored[factory_id]=tuple(pos)
    queues=refinery_service.validate_saved(op,data.get('refinery_queues'))
    op.rally_points=restored
    op.refinery_queues=queues
