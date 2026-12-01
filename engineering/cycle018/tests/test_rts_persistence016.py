"""Saved RTS rules belong to a battle, not to the current service default."""
import hashlib
import json
from pathlib import Path
import tempfile
import unittest

from pulsarark_lab.battle_state import encode, decode
from pulsarark_lab.frontier import Frontier
from pulsarark_lab.planetary_operations import Operation
from pulsarark_lab.planetary_terrain import operation_for
from tools.frontier_demo import FrontierDemoSession, GALAXY, PLAYER


class CheckpointRulesTests(unittest.TestCase):
    def test_legacy_checkpoint_bytes_match_cycle015_fixture(self):
        op=Operation()
        factory=op.build('human','factory',(2,1))
        op.train('human',factory,'harvester')
        for _ in range(2):op.step()
        miner=next(e.id for e in op.entities.values() if e.kind=='harvester')
        op.command('human',miner,'harvest',(3,3));op.step()
        blob=encode(op)
        # Independently recorded from the published 015 implementation.
        expected='7eba7787636e40a2a745a8e4259e9b1028279bd96ccd6cbbc1185f50aaa7650f'
        self.assertEqual(hashlib.sha256(blob.encode()).hexdigest(),expected)
        self.assertEqual(encode(decode(blob)),blob)
        self.assertEqual(decode(blob).ruleset,1)

    def test_mid_construction_and_paid_production_resume_exactly(self):
        op=Operation(ruleset=2)
        op.build('human','generator',(1,2));op.step()
        restored=decode(encode(op))
        self.assertEqual(restored.ruleset,2)
        self.assertEqual(restored.energy('human'),(10,0))
        for battle in (op,restored):
            battle.step()
            battle.build('human','refinery',(2,1))
            for _ in range(3):battle.step()
            factory=battle.build('human','factory',(2,2))
            for _ in range(4):battle.step()
            battle.train('human',factory,'rover');battle.step()
        self.assertEqual(encode(restored),encode(op))
        restored=decode(encode(restored))
        for _ in range(5):
            op.step();restored.step()
            self.assertEqual(encode(restored),encode(op))
        self.assertEqual(sum(e.kind=='rover' for e in restored.entities.values()),1)
        self.assertEqual(restored.credits['human'],20)

    def test_combat_damage_and_cooldown_survive_restore(self):
        op=Operation(ruleset=2)
        attacker=op._add('human','scout',(4,4))
        victim=op._add('android','rover',(5,4))
        op.command('human',attacker,'attack',victim);op.step()
        self.assertEqual(op.entities[victim].hp,116)
        restored=decode(encode(op))
        for _ in range(4):
            op.step();restored.step()
            self.assertEqual(encode(restored),encode(op))
        self.assertEqual(restored.entities[victim].hp,108)

    def test_version_header_cannot_silently_reinterpret_a_battle(self):
        old=json.loads(encode(Operation()))
        new=json.loads(encode(Operation(ruleset=2)))
        bad=[{**old,'version':True},{**old,'version':1.0},
             {**old,'version':3},{**old,'ruleset':2},
             {k:v for k,v in new.items() if k!='ruleset'}]
        bad += [{**new,'ruleset':v} for v in (1,True,2.0,'2',None)]
        for blob in bad:
            with self.subTest(blob=blob),self.assertRaises(ValueError):
                decode(json.dumps(blob))

    def test_rules_do_not_regenerate_the_planetary_map(self):
        for kind in ('rocky','ice'):
            old=operation_for('persistent-planet-016',kind)
            new=operation_for('persistent-planet-016',kind,ruleset=2)
            self.assertEqual(old.blocked,new.blocked)
            self.assertEqual(old.biome,new.biome)
            self.assertEqual(old.deposits,new.deposits)
            self.assertEqual(old.starts,new.starts)


class PersistentRulesTests(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory();self.addCleanup(tmp.cleanup)
        self.path=Path(tmp.name)/'preview.db'
        self.s=FrontierDemoSession(self.path,ruleset=2)

    def mode(self,value,request):
        return self.s.action({'action':'control','mode':value,
            'request_id':request,'revision':self.s.state()['revision']})

    def test_service_default_cannot_change_an_existing_ruleset(self):
        view=self.s.state()
        self.assertEqual(view['ruleset'],2)
        self.s.f=Frontier(self.s.e)  # Default for NEW battles is still legacy.
        self.assertEqual(self.s.state(),view)
        self.s.step()
        self.assertEqual(self.s.state()['ruleset'],2)
        legacy=FrontierDemoSession(self.path.with_name('legacy.db'))
        before=legacy.state()
        legacy.f=Frontier(legacy.e,operation_ruleset=2)
        self.assertEqual(legacy.state(),before)
        self.assertNotIn('ruleset',legacy.state())

    def test_resume_keeps_rules_and_rejects_override_before_writes(self):
        self.s.action({'action':'build','kind':'generator','pos':[1,2],
                       'request_id':'generator','revision':0})
        self.s.step()
        before=self.s.state()
        self.assertEqual(FrontierDemoSession(self.path,resume=True).state(),before)
        original=self.path.read_bytes()
        with self.assertRaisesRegex(ValueError,'cannot change'):
            FrontierDemoSession(self.path,resume=True,ruleset=1)
        self.assertEqual(self.path.read_bytes(),original)
        for invalid in (True,False,0,5,2.0,'2'):
            other=self.path.with_name('invalid.db')
            with self.subTest(invalid=invalid),self.assertRaises(ValueError):
                FrontierDemoSession(other,ruleset=invalid)
            self.assertFalse(other.exists())

    def test_prerequisite_rejection_is_atomic_and_retry_spends_once(self):
        before=self.s.state()
        request={'action':'build','kind':'refinery','pos':[2,1],
                 'request_id':'refinery','revision':0}
        with self.assertRaisesRegex(ValueError,'prerequisite'):self.s.action(request)
        self.assertEqual(self.s.state(),before)
        with self.s.e.transaction() as db:
            self.assertEqual(db.execute('SELECT COUNT(*) FROM frontier_commands WHERE battle=?',
                                       (self.s.battle,)).fetchone()[0],0)
        request={**request,'kind':'generator','request_id':'generator'}
        first=self.s.action(request)
        self.assertEqual(first['credits'],220)
        self.assertEqual(self.s.action(request),first)
        self.s.step()
        after=self.s.state()
        self.s.action(request)
        self.assertEqual(self.s.state(),after)
        self.s.f.advance_battle(self.s.battle,0)
        self.assertEqual(self.s.state(),after)

    def test_manual_auto_assist_share_persisted_economy(self):
        before=self.s.state()
        self.mode('auto','start-auto')
        self.assertEqual(self.s.state()['entities'],before['entities'])
        self.assertEqual(self.s.state()['tick'],0)
        self.s.step()
        building=self.s.state()
        self.assertEqual(building['credits'],220)
        self.assertEqual(building['energy'],(10,0))
        selected=self.mode('assist','take-assist')
        self.assertEqual(selected['credits'],building['credits'])
        self.assertEqual(selected['entities'],building['entities'])
        restored=FrontierDemoSession(self.path,resume=True)
        self.assertEqual(restored.state(),selected)
        for _ in range(4):restored.step()
        self.assertEqual(restored.state()['credits'],220)
        self.assertEqual(restored.state()['control_mode'],'assist')
        self.s=restored
        self.mode('manual','take-manual')
        revision=self.s.state()['revision']
        self.s.action({'action':'build','kind':'refinery','pos':[2,1],
                       'request_id':'manual-refinery','revision':revision})
        self.assertEqual(self.s.state()['credits'],160)

    def test_auto_battle_finishes_once_and_restores_frozen_result(self):
        owner=self.s.state()['frontier']['owner']
        self.mode('auto','auto')
        for _ in range(400):
            if self.s.state()['state']!='active':break
            self.s.step()
        final=self.s.state()
        self.assertIn(final['state'],('won','lost','timeout'))
        self.assertEqual(final['frontier']['owner'],PLAYER if final['state']=='won' else owner)
        self.assertGreaterEqual(final['credits'],0)
        self.assertEqual(final['ruleset'],2)
        self.s.f.advance_battle(self.s.battle,final['tick'])
        self.s.f.advance_battle(self.s.battle,final['tick']-1)
        self.assertEqual(self.s.state(),final)
        self.assertEqual(FrontierDemoSession(self.path,resume=True).state(),final)
        with self.s.e.transaction() as db:
            history=db.execute('SELECT kind FROM frontier_history WHERE galaxy=? AND actor=?',
                               (GALAXY,PLAYER)).fetchall()
        self.assertEqual(sum(row[0] in ('battle_won','battle_lost','battle_timeout') for row in history),1)


if __name__=='__main__':unittest.main()
