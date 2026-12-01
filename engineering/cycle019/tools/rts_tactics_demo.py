"""Reproduce RTS-018 combat resolution, ordinary control and reference matches.

Run: python -m tools.rts_tactics_demo [--output NEW_FILE.json]
Existing output files are refused. Everything uses disposable local state.

The equal-scout duels and simultaneous-HQ-loss examples are explicitly trusted
combat fixtures with controllers disabled. Their units are preplaced without
payment; the HQ example also sets the two headquarters to 1 HP. These are not
ordinary matches or campaign-settlement demonstrations. Losing both duel units
does not end the operation while its headquarters survive.

The separate persistent walkthrough pays for its base and unit with ordinary
commands, resumes a checkpoint, compares continuation against a database copy,
and finishes the actual operation. The eight auto matches use unchanged normal
prices and maps. Private diagnostic fields here are never a client projection.
"""
import argparse
from collections import Counter
from contextlib import closing
from copy import deepcopy
import hashlib
import json
from pathlib import Path
import sqlite3
import tempfile

from pulsarark_lab.battle_state import decode, encode
from pulsarark_lab.planetary_operations import SIDES, UNITS, Operation
from pulsarark_lab.planetary_terrain import operation_for
from pulsarark_lab import planetary_autopilot
from tools.frontier_demo import FrontierDemoSession, PLAYER


def _require(condition, message):
    if not condition:
        raise RuntimeError(message)


def _digest(text):
    return hashlib.sha256(text.encode()).hexdigest()


def _economy(op, initial_ore):
    sides={}
    for side in SIDES:
        totals=dict(op.logistics_totals[side])
        totals['held']=sum(e.cargo for e in op.entities.values()
                           if e.side==side and e.kind=='harvester')
        _require(totals['extracted']==totals['delivered']+totals['lost']+totals['held'],
                 f'{side} cargo conservation failed at tick {op.tick}')
        totals['conserved']=True
        sides[side]=totals
    remaining=sum(op.deposits.values())
    accounted=remaining+sum(t['delivered']+t['lost']+t['held'] for t in sides.values())
    _require(accounted==initial_ore, f'global resource conservation failed at tick {op.tick}')
    return {'initial_ore':initial_ore,'remaining_ore':remaining,
            'accounted_ore':accounted,'conserved':True,'sides':sides}


def equal_scout_duels():
    cases=[]
    v4_reference=None
    for version in (3,4):
        for names in ('ordinary_ids','human_sorts_first'):
            for reverse in (False,True):
                op=Operation(ruleset=version)
                ids={'human':op._add('human','scout',(5,5)),
                     'android':op._add('android','scout',(6,5))}
                if names=='human_sorts_first':
                    for side,new_id in (('human','aaa-human'),('android','zzz-android')):
                        unit=op.entities.pop(ids[side]);unit.id=new_id
                        op.entities[new_id]=unit;ids[side]=new_id
                if reverse:op.entities=dict(reversed(tuple(op.entities.items())))
                op.command('human',ids['human'],'attack',ids['android'])
                op.command('android',ids['android'],'attack',ids['human'])
                timeline=[]
                def record():
                    timeline.append({'tick':op.tick,'combatants':{
                        side:({'alive':True,'hp':op.entities[uid].hp,
                               'ready_tick':op.entities[uid].ready,
                               'position':op.entities[uid].pos}
                              if uid in op.entities else {'alive':False,'hp':None,
                                                          'ready_tick':None,'position':None})
                        for side,uid in ids.items()}})
                record()
                for _ in range(20):
                    if any(uid not in op.entities for uid in ids.values()):break
                    op.step();record()
                survivors=[side for side,uid in ids.items() if uid in op.entities]
                hq_sides=sorted(e.side for e in op.entities.values() if e.kind=='hq')
                _require(len(survivors)<2,'duel did not reach a lethal exchange')
                _require(op.winner is None and hq_sides==sorted(SIDES),
                         'an isolated scout duel unexpectedly ended the operation')
                if version==4:
                    _require(not survivors,'simultaneous ready scout shots must kill both duel units')
                    normalized=json.dumps(timeline,sort_keys=True,separators=(',',':'))
                    if v4_reference is None:v4_reference=normalized
                    _require(normalized==v4_reference,
                             'v4 HP timeline depends on entity names or insertion order')
                cases.append({'ruleset':version,'id_assignment':names,
                              'reversed_entity_insertion':reverse,'unit_ids':ids,
                              'ticks':op.tick,'initial_hp_per_scout':UNITS['scout'][1],
                              'hp_timeline':timeline,'surviving_sides':survivors,
                              'operation_winner':op.winner,'headquarters_survive':hq_sides,
                              'both_duel_units_destroyed':not survivors,
                              'final_checkpoint_sha256':_digest(encode(op))})
    return {'setup':'isolated_preplaced_equal_scouts_not_a_paid_build_order',
            'controllers':'disabled; both units receive explicit ordinary attack orders',
            'fixture_mutations':['two scouts added via _add without payment',
                                 'selected cases rename only entity IDs before orders',
                                 'selected cases reverse entity dictionary insertion'],
            'stats':'unmodified scout HP, damage, range and cooldown',
            'v4_timeline_invariant_under_names_and_insertion':True,
            'mutual_unit_loss_is_not_operation_draw':True,'cases':cases}


def simultaneous_headquarters_fixture():
    op=Operation(ruleset=4)
    initial_ore=sum(op.deposits.values())
    hq={e.side:e.id for e in op.entities.values() if e.kind=='hq'}
    units={'human':op._add('human','warden',(21,22)),
           'android':op._add('android','warden',(2,1))}
    for uid in hq.values():op.entities[uid].hp=1
    op.command('human',units['human'],'attack',hq['android'])
    op.command('android',units['android'],'attack',hq['human'])
    before={'tick':op.tick,'headquarters_hp':{s:op.entities[u].hp for s,u in hq.items()},
            'shooters':{s:{'id':u,'hp':op.entities[u].hp,'ready_tick':op.entities[u].ready}
                        for s,u in units.items()}}
    op.step()
    _require(op.winner=='draw' and not any(e.kind=='hq' for e in op.entities.values()),
             'same-tick HQ destruction must resolve as an explicit draw')
    saved=encode(op);restored=decode(saved)
    _require(encode(restored)==saved,'draw checkpoint round trip diverged')
    op.step();restored.step()
    _require(encode(op)==saved==encode(restored),'terminal draw changed after a step or restore')
    return {'setup':'isolated_simultaneous_headquarters_loss_fixture',
            'controllers':'disabled',
            'fixture_mutations':['one Warden per side added without payment next to the opposing HQ',
                                 'both headquarters explicitly set to 1 HP'],
            'ordinary_orders':'both sides use command(attack, opponent_hq)',
            'scope':'Operation-level draw only; campaign ownership/settlement is tested separately.',
            'before':before,'after':{'tick':op.tick,'winner':op.winner,
                                   'remaining_headquarters':0,
                                   'surviving_sides':sorted(e.side for e in op.entities.values())},
            'checkpoint_sha256':_digest(saved),'frozen_after_step_and_restore':True,
            'economy':_economy(op,initial_ore)}


def _stored_checkpoint(session):
    with session.e.transaction() as db:
        return db.execute('SELECT snapshot FROM frontier_battles WHERE id=?',
                          (session.battle,)).fetchone()[0]


def _settlements(session):
    with session.e.transaction() as db:
        rows=db.execute('SELECT kind,detail FROM frontier_history WHERE actor=?',
                        (PLAYER,)).fetchall()
    return [kind for kind,detail in rows if kind.startswith('battle_')
            and json.loads(detail).get('battle')==session.battle]


def persistent_walkthrough():
    with tempfile.TemporaryDirectory(prefix='pulsarark-tactics018-') as directory:
        path=Path(directory)/'operation.db'
        shadow_path=Path(directory)/'comparison.db'
        session=FrontierDemoSession(path,ruleset=4)
        initial_owner=session.state()['frontier']['owner']
        initial_ore=sum(decode(_stored_checkpoint(session)).deposits.values())
        shadow=None;continued_steps=0;sequence=0;unit_id=None
        trace=[];transitions=[]

        def compare():
            if shadow is None:return
            _require(session.state()==shadow.state(),'resumed public state diverged from database copy')
            _require(_stored_checkpoint(session)==_stored_checkpoint(shadow),
                     'resumed private simulation diverged from database copy')

        def record(event, **details):
            view=session.state()
            unit=next((e for e in view['entities'] if e['id']==unit_id),None)
            op=decode(_stored_checkpoint(session))
            _economy(op,initial_ore)
            trace.append({'event':event,'tick':view['tick'],'revision':view['revision'],
                          'control_mode':view['control_mode'],'status':view['state'],
                          'credits':view['credits'],'capture':dict(op.capture),
                          'unit':deepcopy(unit),'own_logistics':dict(view['logistics']),**details})

        def submit(payload,event):
            nonlocal sequence
            sequence+=1
            request={**payload,'request_id':'tactics018-'+str(sequence),
                     'revision':session.state()['revision']}
            session.action(request)
            if shadow is not None:shadow.action(request)
            compare();record(event)

        def step(event):
            nonlocal continued_steps
            session.step()
            if shadow is not None:
                shadow.step();continued_steps+=1
            compare();record(event)

        def mode(value):
            before=session.state()
            submit({'action':'control','mode':value},'control_'+value)
            after=session.state()
            _require(before['tick']==after['tick'] and before['credits']==after['credits']
                     and before['entities']==after['entities'],
                     'switching control mode changed simulation state immediately')
            transitions.append({'from':before['control_mode'],'to':value,'tick':after['tick']})

        record('initial')
        for kind,pos,duration in (('generator',[1,2],2),('refinery',[2,1],3),
                                  ('factory',[2,2],4)):
            submit({'action':'build','kind':kind,'pos':pos},'build_'+kind)
            for _ in range(duration):step('construction_tick')
        factory=next(e['id'] for e in session.state()['entities']
                     if e['side']=='human' and e['kind']=='factory')
        submit({'action':'train','factory':factory,'kind':'scout'},'paid_scout_order')
        for _ in range(5):
            step('production_tick')
            unit_id=next((e['id'] for e in session.state()['entities']
                          if e['side']=='human' and e['kind']=='scout'),None)
            if unit_id is not None:break
        _require(unit_id is not None,'paid scout did not finish production')
        _require(session.state()['credits']==45,'ordinary starting purchases have unexpected cost')
        record('scout_produced')
        submit({'action':'command','unit':unit_id,'kind':'attack_move','target':[7,4]},
               'attack_move_ordered')
        step('first_route_tick')
        before=session.state()
        unit=next(e for e in before['entities'] if e['id']==unit_id)
        _require(unit['order']['kind']=='attack_move' and list(unit['pos'])!=[7,4],
                 'expected an unfinished attack-move checkpoint')
        checkpoint=_stored_checkpoint(session)
        with closing(sqlite3.connect(path.as_uri()+'?mode=ro',uri=True)) as source:
            with closing(sqlite3.connect(shadow_path)) as destination:source.backup(destination)
        shadow=FrontierDemoSession(shadow_path,resume=True)
        session=FrontierDemoSession(path,resume=True)
        _require(session.state()==before and _stored_checkpoint(session)==checkpoint,
                 'actual persistent resume changed its checkpoint')
        compare();record('midroute_resume_exact')
        checkpoint_details={'tick':before['tick'],'unit_position':unit['pos'],
                            'order':unit['order'],'sha256':_digest(checkpoint),
                            'actual_restart_exact':True,
                            'comparison':'SQLite backup at the same checkpoint receives identical later commands/ticks'}
        step('continued_route_tick')
        submit({'action':'command','unit':unit_id,'kind':'stop','target':None},'stop_ordered')
        stopped=next(e for e in session.state()['entities'] if e['id']==unit_id)['pos']
        for _ in range(3):
            step('stopped_tick')
            current=next(e for e in session.state()['entities'] if e['id']==unit_id)
            _require(current['pos']==stopped and current['order']['kind']=='stop',
                     'stopped unit did not keep its explicit waiting order')
        submit({'action':'command','unit':unit_id,'kind':'hold','target':None},'hold_ordered')
        for _ in range(2):step('held_tick')
        mode('assist');assist_credits=session.state()['credits']
        for _ in range(3):
            step('assisted_hold_tick')
            current=next(e for e in session.state()['entities'] if e['id']==unit_id)
            _require(current['pos']==stopped and current['order']['kind']=='hold',
                     'assistance replaced the player hold')
            _require(session.state()['credits']==assist_credits,'assistance spent credits')
        mode('manual');mode('auto')
        for _ in range(3):step('auto_tick')
        mode('manual');step('returned_manual_tick');mode('auto')
        for _ in range(400):
            if session.state()['state']!='active':break
            step('automatic_battle_tick')
        final=session.state();final_checkpoint=_stored_checkpoint(session)
        _require(final['state'] in ('won','lost','draw','timeout'),
                 'persistent operation did not reach its configured terminal limit')
        owner=PLAYER if final['state']=='won' else initial_owner
        _require(final['frontier']['owner']==owner,'settlement changed planet ownership incorrectly')
        events=_settlements(session)
        _require(events==['battle_'+final['state']],'settlement must have exactly one matching event')
        session.step()
        _require(session.state()==final and _stored_checkpoint(session)==final_checkpoint
                 and _settlements(session)==events,'completed operation changed after another step')
        restarted=FrontierDemoSession(path,resume=True)
        _require(restarted.state()==final and _stored_checkpoint(restarted)==final_checkpoint,
                 'completed operation changed after restart')
        checkpoint_details.update(compared_continuation_steps=continued_steps,
                                  continuation_exact=True)
        final_op=decode(final_checkpoint)
        return {'setup':'ordinary_paid_persistent_build_train_and_command_workflow',
                'opponent_controller':'normal android auto on every trusted session tick',
                'manual_start_credit_spend':{'initial':260,'after_base_and_scout':45},
                'checkpoint':checkpoint_details,'mode_transitions':transitions,
                'stop_kept_position':True,'assist_kept_hold_and_wallet':True,
                'trace':trace,'final':{'tick':final['tick'],'outcome':final['state'],
                                     'winner':final['winner'],'credits':final['credits'],
                                     'initial_owner':initial_owner,'final_owner':final['frontier']['owner'],
                                     'player_owns_planet':final['frontier']['owner']==PLAYER,
                                     'settlement_events':events,'frozen_after_step_and_restart':True,
                                     'checkpoint_sha256':_digest(final_checkpoint),
                                     'economy':_economy(final_op,initial_ore)}}


def auto_matches():
    matches=[]
    for kind in ('rocky','ice'):
        for seed in range(4):
            body=f'auto014-{kind}-{seed}'
            op=operation_for(body,kind,ruleset=4)
            initial_ore=sum(op.deposits.values())
            produced={side:Counter() for side in SIDES}
            purchases={side:[] for side in SIDES}
            plans={side:[] for side in SIDES}
            previous_plans={side:None for side in SIDES}
            original_add=op._add;original_train=op.train
            def observe_add(side,unit_kind,position):
                uid=original_add(side,unit_kind,position)
                if unit_kind in UNITS:produced[side][unit_kind]+=1
                return uid
            def observe_train(side,factory,unit_kind):
                plan=deepcopy(op.production_plans.get(side))
                original_train(side,factory,unit_kind)
                purchases[side].append({'tick':op.tick,'unit':unit_kind,'factory':factory,
                                        'plan':plan,'cost':UNITS[unit_kind][0]})
            op._add=observe_add;op.train=observe_train
            occupation=[];previous_occupants=None
            for _ in range(400):
                if op.winner is not None:break
                planetary_autopilot.apply(op,'auto');op.android_turn()
                for side in SIDES:
                    plan=op.production_plans.get(side)
                    if plan!=previous_plans[side]:
                        plans[side].append({'observed_tick':op.tick,'plan':deepcopy(plan)})
                        previous_plans[side]=deepcopy(plan)
                op.step();_economy(op,initial_ore)
                occupants=sorted({e.side for e in op.entities.values() if e.kind in UNITS
                                  and UNITS[e.kind][3] and op._distance(e.pos,op.objective)<=1})
                if occupants!=previous_occupants:
                    occupation.append({'tick':op.tick,'sides_in_objective_zone':occupants,
                                       'capture':dict(op.capture)})
                    previous_occupants=occupants
            economy=_economy(op,initial_ore)
            sides={}
            for side in SIDES:
                sides[side]={**economy['sides'][side],'credits':op.credits[side],
                             'produced_units':dict(sorted(produced[side].items())),
                             'produced_types':sorted(produced[side]),
                             'successful_training_orders':purchases[side],
                             'pending_plan_changes':plans[side],
                             'final_plan':deepcopy(op.production_plans.get(side)),
                             'surviving_units':dict(sorted(Counter(e.kind for e in op.entities.values()
                                                                  if e.side==side and e.kind in UNITS).items())),
                             'pending_paid_queues':{uid:deepcopy(queue) for uid,queue in sorted(op.queues.items())
                                                    if uid in op.entities and op.entities[uid].side==side and queue}}
            matches.append({'map_id':body,'kind':kind,'seed':seed,'biome':op.biome,
                            'ruleset':4,'winner':op.winner or 'timeout','ticks':op.tick,
                            'capture':dict(op.capture),'objective_occupation_changes':occupation,
                            'economy':economy,'sides':sides,
                            'final_checkpoint_sha256':_digest(encode(op))})
    return {'map_set':'unchanged auto014 rocky/ice map IDs, seeds 0..3','tick_limit':400,
            'controller':'same ruleset-4 auto controller, normal prices and shared per-side command limit',
            'observation':'Offline diagnostics. Wrappers only observe actual births and successful paid orders; '
                          'no prices, stats, outcomes or commands are modified.',
            'matches':matches,'outcomes':dict(sorted(Counter(m['winner'] for m in matches).items()))}


def run():
    return {'cycle':18,'ruleset':4,'report_version':1,
            'scope':'Deterministic reference-lab scenarios, not production integration, graphical acceptance '
                    'or a measured player-balance claim. Fixtures and ordinary play are separate.',
            'isolated_equal_scout_duels':equal_scout_duels(),
            'ordinary_persistent_control_walkthrough':persistent_walkthrough(),
            'full_auto_reference_matches':auto_matches(),
            'isolated_simultaneous_headquarters_loss':simultaneous_headquarters_fixture()}


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output',type=Path,help='Create a new JSON file; refuse an existing path')
    args=parser.parse_args()
    if args.output is not None and args.output.exists():
        parser.error(f'output already exists: {args.output}')
    report=json.dumps(run(),ensure_ascii=False,indent=2,sort_keys=True)+'\n'
    if args.output is None:
        print(report,end='')
    else:
        try:
            with args.output.open('x',encoding='utf-8') as output:output.write(report)
        except OSError as error:parser.error(f'cannot create output: {error}')


if __name__=='__main__':main()
