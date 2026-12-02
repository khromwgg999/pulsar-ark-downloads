"""Tactical orders, group accounting and mutual-destruction settlement."""
import copy
import hashlib
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from pulsarark_lab.battle_state import encode, decode
from pulsarark_lab.planetary_operations import Operation
from pulsarark_lab.planetary_terrain import operation_for
from pulsarark_lab import tactical_groups, planetary_autopilot
from tools.frontier_demo import FrontierDemoSession, GALAXY, PLAYER


class TacticalGroupTests(unittest.TestCase):
    def group(self, ruleset=4):
        op=Operation(ruleset=ruleset)
        ids=[op._add('human',kind,pos) for kind,pos in
             (('scout',(3,4)),('rover',(4,4)),('warden',(5,4)))]
        return op,ids

    def test_attack_move_assigns_distinct_destinations_and_resumes(self):
        op,ids=self.group()
        self.assertEqual(tactical_groups.apply(op,'human',ids,'attack_move',(8,8)),3)
        destinations={op.entities[uid].order[1] for uid in ids}
        self.assertEqual(len(destinations),3)
        self.assertTrue(all(op._distance(pos,(8,8))<=1 for pos in destinations))
        restored=decode(encode(op))
        for _ in range(30):
            op.step();restored.step()
            self.assertEqual(encode(restored),encode(op))
            positions=[e.pos for e in op.entities.values()]
            self.assertEqual(len(positions),len(set(positions)))
        self.assertEqual({op.entities[uid].pos for uid in ids},destinations)
        self.assertTrue(all(op.entities[uid].order==('hold',op.entities[uid].pos) for uid in ids))

    def test_invalid_member_or_target_rejects_the_entire_new_group_order(self):
        op,ids=self.group()
        miner=op._add('human','harvester',(4,5))
        before=encode(op)
        cases=[(ids+[miner],'attack_move',(8,8)),(ids+['android-2'],'stop',None),
               (ids+[ids[0]],'hold',None),(ids,'stop',(4,4)),
               (ids,'hold','human-1'),(ids,'attack_move',(True,8))]
        for units,kind,target in cases:
            with self.subTest(kind=kind,units=units),self.assertRaises(ValueError):
                tactical_groups.apply(op,'human',units,kind,target)
            self.assertEqual(encode(op),before)

    def test_group_interruption_preserves_cargo_and_clears_the_old_route(self):
        for kind,target in (('stop',None),('hold',None),('move',(7,7))):
            with self.subTest(kind=kind):
                op=Operation(ruleset=4)
                miner=op._add('human','harvester',(3,2))
                unit=op.entities[miner];unit.cargo=15
                op.deposits[(3,3)]-=15;op.logistics_totals['human']['extracted']=15
                op.command('human',miner,'harvest',(3,3))
                tactical_groups.apply(op,'human',[miner],kind,target)
                self.assertEqual(unit.cargo,15)
                self.assertIsNone(unit.harvest_target)
                self.assertIsNone(unit.delivery_target)
                self.assertEqual(unit.unload_remaining,0)
                self.assertEqual(encode(decode(encode(op))),encode(op))

    def test_hidden_destination_occupant_does_not_change_group_planning(self):
        a,ids=self.group();b=decode(encode(a))
        enemy=b._add('android','scout',(16,16))
        self.assertNotIn(enemy,b.visible('human'))
        for op in (a,b):tactical_groups.apply(op,'human',ids,'attack_move',(16,16))
        self.assertEqual([a.entities[i].order for i in ids],[b.entities[i].order for i in ids])

    def test_v1_v2_v3_groups_do_not_gain_new_orders(self):
        for ruleset in (1,2,3):
            op,ids=self.group(ruleset);before=encode(op)
            for kind,target in (('stop',None),('hold',None),('attack_move',(8,8))):
                with self.subTest(ruleset=ruleset,kind=kind),self.assertRaises(ValueError):
                    tactical_groups.apply(op,'human',ids,kind,target)
                self.assertEqual(encode(op),before)


class TacticalCheckpointTests(unittest.TestCase):
    def test_mixed_tactical_and_cargo_orders_continue_exactly(self):
        op=Operation(ruleset=4)
        generator=op._add('human','generator',(1,2))
        refinery=op._add('human','refinery',(2,1))
        miner=op._add('human','harvester',(6,3))
        holder=op._add('human','scout',(8,8))
        stopped=op._add('human','warden',(5,5))
        mover=op._add('human','rover',(4,5))
        enemy=op._add('android','scout',(10,8))
        for entity in op.entities.values():entity.ready=0
        op.entities[miner].cargo=10
        op.deposits[(3,3)]-=10;op.logistics_totals['human']['extracted']=10
        op.command('human',miner,'return',refinery)
        op.command('human',holder,'hold',None)
        op.command('human',stopped,'stop',None)
        op.command('human',mover,'attack_move',(9,9))
        op.command('android',enemy,'hold',None)
        restored=decode(encode(op))
        self.assertIsInstance(restored.entities[holder].order[1],tuple)
        self.assertIsInstance(restored.entities[mover].order[1],tuple)
        self.assertIsNone(restored.entities[stopped].order[1])
        for _ in range(20):
            op.step();restored.step()
            self.assertEqual(encode(restored),encode(op))
            self.assertEqual(encode(decode(encode(op))),encode(op))
        self.assertEqual(op.logistics_totals['human']['delivered'],10)

    def test_checkpoint_rejects_invalid_tactical_targets_and_unarmed_attacks(self):
        op=Operation(ruleset=4)
        unit=op._add('human','scout',(4,4));miner=op._add('human','harvester',(3,2))
        good=json.loads(encode(op))
        cases=[(unit,['stop',[]]),(unit,['hold',[5,4]]),
               (unit,['attack_move',[True,5]]),(unit,['attack_move',[24,5]]),
               (unit,['invented',None]),(miner,['attack_move',[8,8]]),
               ('human-1',['stop',None])]
        for uid,order in cases:
            bad=copy.deepcopy(good)
            next(e for e in bad['entities'] if e['id']==uid)['order']=order
            with self.subTest(order=order),self.assertRaises(ValueError):decode(json.dumps(bad))

    def test_new_orders_and_draw_cannot_be_injected_into_legacy_checkpoints(self):
        for version in (1,2,3):
            op=Operation(ruleset=version);unit=op._add('human','scout',(4,4))
            good=json.loads(encode(op))
            for order in (['stop',None],['hold',[4,4]],['attack_move',[8,8]]):
                bad=copy.deepcopy(good)
                next(e for e in bad['entities'] if e['id']==unit)['order']=order
                with self.subTest(version=version,order=order),self.assertRaises(ValueError):
                    decode(json.dumps(bad))
            bad=copy.deepcopy(good);bad['winner']='draw'
            with self.assertRaises(ValueError):decode(json.dumps(bad))

    def test_v3_published_complete_battle_checkpoint_remains_identical(self):
        op=operation_for('auto014-rocky-0','rocky',ruleset=3)
        while op.winner is None and op.tick<400:
            planetary_autopilot.apply(op,'auto');op.android_turn();op.step()
        self.assertEqual(op.tick,94)
        self.assertEqual(hashlib.sha256(encode(op).encode()).hexdigest(),
                         'bea7a3a6731930b7adb354bbad2f8f3cc88a7c0ccd3bd1b332b79753f609fe6a')
        self.assertEqual(encode(decode(encode(op))),encode(op))


class PersistentTacticalTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.path=Path(self.tmp.name)/'tactics.db'
        self.s=FrontierDemoSession(self.path,ruleset=4)

    @staticmethod
    def seed_members(session,count=8):
        # Trusted setup isolates command persistence, never a client spawn API.
        with session.e.transaction() as db:
            blob=db.execute('SELECT snapshot FROM frontier_battles WHERE id=?',(session.battle,)).fetchone()[0]
            op=decode(blob)
            cells=[(x,y) for x in range(2,7) for y in range(2,6) if op._free((x,y))]
            ids=[op._add('human','scout',p) for p in cells[:count]]
            target=next((x,y) for x in range(7,12) for y in range(7,12) if op._free((x,y)))
            db.execute('UPDATE frontier_battles SET snapshot=? WHERE id=?',(encode(op),session.battle))
        return ids,list(target)

    def test_each_new_group_kind_charges_per_member_and_retry_charges_nothing(self):
        for kind in ('stop','hold','attack_move'):
            session=self.s if kind=='stop' else FrontierDemoSession(self.path.with_name(kind+'.db'),ruleset=4)
            ids,destination=self.seed_members(session)
            target=destination if kind=='attack_move' else None
            first={'action':'group','units':ids,'kind':kind,'target':target,
                   'request_id':'first','revision':0}
            accepted=session.action(first)
            self.assertEqual(session.action(first),accepted)
            second={**first,'request_id':'second','revision':accepted['revision']}
            after=session.action(second)
            with self.assertRaisesRegex(ValueError,'budget'):
                session.action({'action':'command','unit':ids[0],'kind':'stop','target':None,
                                'request_id':'overflow','revision':after['revision']})
            self.assertEqual(session.state(),after)
            with session.e.transaction() as db:
                self.assertEqual(session.f._command_cost(db,session.battle,0),16)
                self.assertEqual(db.execute('SELECT COUNT(*) FROM frontier_commands WHERE battle=?',
                                           (session.battle,)).fetchone()[0],2)

    def test_group_order_retry_and_restart_preserve_current_state(self):
        ids,target=self.seed_members(self.s,2)
        request={'action':'group','units':ids,'kind':'attack_move','target':target,
                 'request_id':'advance','revision':0}
        self.s.action(request);self.s.step()
        checkpoint=self.s.state()
        self.s=FrontierDemoSession(self.path,resume=True)
        self.assertEqual(self.s.state(),checkpoint)
        self.assertEqual(self.s.action(request),checkpoint)
        with self.assertRaisesRegex(ValueError,'conflict'):
            self.s.action({**request,'kind':'stop','target':None})
        self.assertEqual(self.s.state(),checkpoint)

    def test_invalid_stationary_target_and_foreign_group_do_not_mutate_storage(self):
        ids,_=self.seed_members(self.s,2);before=self.s.state()
        for payload in ({'action':'command','unit':ids[0],'kind':'hold','target':[4,4]},
                        {'action':'group','units':ids+['android-2'],'kind':'stop','target':None},
                        {'action':'group','units':ids,'kind':'hold','target':{'x':4}}):
            with self.assertRaises(ValueError):
                self.s.action({**payload,'request_id':'invalid','revision':before['revision']})
            self.assertEqual(self.s.state(),before)
        with self.s.e.transaction() as db:
            self.assertEqual(db.execute('SELECT COUNT(*) FROM frontier_commands WHERE battle=?',
                                       (self.s.battle,)).fetchone()[0],0)

    def test_simultaneous_hq_draw_settles_once_without_conquest(self):
        owner=self.s.state()['frontier']['owner']
        with self.s.e.transaction() as db:
            op=decode(db.execute('SELECT snapshot FROM frontier_battles WHERE id=?',(self.s.battle,)).fetchone()[0])
            hq={e.side:e for e in op.entities.values() if e.kind=='hq'}
            for building in hq.values():building.hp=1
            for side,other in (('human','android'),('android','human')):
                pos=next(p for p in op._neighbors(hq[other].pos) if op._free(p))
                uid=op._add(side,'warden',pos);op.entities[uid].ready=0
                op.command(side,uid,'attack',hq[other].id)
            db.execute('UPDATE frontier_battles SET snapshot=? WHERE id=?',(encode(op),self.s.battle))
        # Controller-free fixture isolates the simultaneous terminal transaction.
        with patch.object(Operation,'android_turn',lambda battle:None):self.s.step()
        final=self.s.state()
        self.assertEqual(final['winner'],'draw');self.assertEqual(final['state'],'draw')
        self.assertEqual(final['frontier']['owner'],owner)
        self.s.step();self.assertEqual(self.s.state(),final)
        self.assertEqual(self.s.f.advance_battle(self.s.battle,final['tick']),'draw')
        self.assertEqual(FrontierDemoSession(self.path,resume=True).state(),final)
        with self.s.e.transaction() as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM frontier_history WHERE kind='battle_draw' AND body=?",
                                       (final['frontier']['body'],)).fetchone()[0],1)
            self.assertEqual(db.execute("SELECT COUNT(*) FROM frontier_history WHERE kind='battle_won'").fetchone()[0],0)

    def test_resume_override_is_rejected_before_writes(self):
        ids,_=self.seed_members(self.s,1)
        self.s.action({'action':'command','unit':ids[0],'kind':'hold','target':None,
                       'request_id':'hold','revision':0})
        original=self.path.read_bytes()
        with self.assertRaisesRegex(ValueError,'cannot change'):
            FrontierDemoSession(self.path,resume=True,ruleset=3)
        self.assertEqual(self.path.read_bytes(),original)

    def test_full_auto_terminal_state_is_frozen_after_restart(self):
        self.s.action({'action':'control','mode':'auto','request_id':'auto','revision':0})
        for _ in range(400):
            if self.s.state()['state']!='active':break
            self.s.step()
        final=self.s.state()
        self.assertIn(final['state'],('won','lost','draw','timeout'))
        self.assertEqual(final['frontier']['owner']==PLAYER,final['state']=='won')
        self.s.step();self.assertEqual(self.s.state(),final)
        self.assertEqual(FrontierDemoSession(self.path,resume=True).state(),final)


if __name__=='__main__':unittest.main()
