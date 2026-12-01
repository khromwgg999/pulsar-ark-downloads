"""Cargo, unloading and production intentions survive trusted checkpoints."""
import copy
import hashlib
import json
from pathlib import Path
import tempfile
import unittest

from pulsarark_lab.battle_state import encode, decode
from pulsarark_lab.planetary_operations import Operation
from pulsarark_lab import planetary_autopilot
from tools.frontier_demo import FrontierDemoSession, GALAXY, PLAYER


def prepare_operation(ruleset=3):
    op=Operation(ruleset=ruleset)
    buildings={}
    for kind,pos,duration in (('generator',(1,2),2),('refinery',(2,1),3),('factory',(2,2),4)):
        buildings[kind]=op.build('human',kind,pos)
        for _ in range(duration):op.step()
    op.train('human',buildings['factory'],'harvester')
    op.step();op.step()
    miner=next(e.id for e in op.entities.values() if e.kind=='harvester')
    op.command('human',miner,'harvest',(3,3))
    return op,miner,buildings


class LogisticsCheckpointTests(unittest.TestCase):
    def test_v2_checkpoint_bytes_match_published_cycle016(self):
        op,_,_=prepare_operation(2)
        for _ in range(6):op.step()
        blob=encode(op)
        expected='49b2f6ad24497cfa243a6b3c6cfb46af2ec41d074c1f5d62218704db487b1925'
        self.assertEqual(hashlib.sha256(blob.encode()).hexdigest(),expected)
        self.assertEqual(encode(decode(blob)),blob)
        self.assertNotIn('logistics_totals',json.loads(blob))
        self.assertTrue(all('cargo' not in e for e in json.loads(blob)['entities']))

    def test_every_loaded_phase_resumes_without_duplicate_resource(self):
        for phase in ('mining','returning','unloading'):
            with self.subTest(phase=phase):
                op,miner,_=prepare_operation()
                for _ in range(60):
                    if op.entities[miner].cargo>0 and op.entities[miner].cargo_state==phase:break
                    op.step()
                self.assertEqual(op.entities[miner].cargo_state,phase)
                restored=decode(encode(op))
                self.assertEqual(restored.entities[miner].harvest_target,(3,3))
                for _ in range(16):
                    op.step();restored.step()
                    self.assertEqual(encode(restored),encode(op))
                    for side in ('human','android'):
                        totals=restored.logistics_totals[side]
                        held=sum(e.cargo for e in restored.entities.values() if e.side==side)
                        self.assertEqual(totals['extracted'],totals['delivered']+totals['lost']+held)
                self.assertGreater(restored.logistics_totals['human']['delivered'],0)

    def test_unloading_pauses_across_power_loss_and_restart(self):
        op,miner,buildings=prepare_operation()
        for _ in range(60):
            if op.entities[miner].cargo_state=='unloading' and op.entities[miner].unload_remaining==1:break
            op.step()
        self.assertEqual(op.entities[miner].unload_remaining,1)
        cargo=op.entities[miner].cargo;credits=op.credits['human']
        del op.entities[buildings['generator']]
        op.step()
        self.assertEqual(op.entities[miner].cargo_state,'waiting_power')
        self.assertEqual(op.entities[miner].unload_remaining,1)
        restored=decode(encode(op))
        for battle in (op,restored):
            for _ in range(3):battle.step()
            self.assertEqual(battle.credits['human'],credits)
            self.assertEqual(battle.entities[miner].cargo,cargo)
            battle.build('human','generator',(1,2))
        for _ in range(3):
            op.step();restored.step()
            self.assertEqual(encode(op),encode(restored))
        self.assertEqual(restored.credits['human'],credits-40+cargo)
        self.assertEqual(restored.logistics_totals['human']['delivered'],cargo)

    def test_missing_receiver_after_restore_keeps_cargo_until_rebuilt(self):
        op,miner,buildings=prepare_operation()
        for _ in range(60):
            if (op.entities[miner].cargo_state=='returning'
                    and op.entities[miner].delivery_target==buildings['refinery']):break
            op.step()
        amount=op.entities[miner].cargo
        self.assertGreater(amount,0)
        self.assertEqual(op.entities[miner].delivery_target,buildings['refinery'])
        del op.entities[buildings['refinery']]
        # The stored receiver may refer to a building destroyed on this tick.
        restored=decode(encode(op));credits=restored.credits['human']
        for _ in range(5):restored.step()
        self.assertEqual(restored.entities[miner].cargo,amount)
        self.assertEqual(restored.credits['human'],credits)
        self.assertEqual(restored.entities[miner].cargo_state,'waiting_refinery')
        # A trusted fixture funds the replacement; no automatic mint exists.
        restored.credits['human']+=60
        restored.build('human','refinery',(2,1))
        for _ in range(20):
            if restored.logistics_totals['human']['delivered']:break
            restored.step()
        self.assertEqual(restored.logistics_totals['human']['delivered'],amount)
        self.assertEqual(restored.credits['human'],credits+amount)

    def test_cargo_checkpoint_rejects_corrupt_accounting_and_types(self):
        op,miner,_=prepare_operation();op.step();op.step()
        good=json.loads(encode(op))
        mutations=[('cargo',-1),('cargo',31),('cargo',True),('unload_remaining',3),
                   ('unload_remaining',False),('cargo_state','untrusted'),
                   ('harvest_target',[True,3]),('delivery_target',{})]
        for key,value in mutations:
            bad=copy.deepcopy(good)
            next(e for e in bad['entities'] if e['id']==miner)[key]=value
            with self.subTest(field=key,value=value),self.assertRaises(ValueError):decode(json.dumps(bad))
        for field in ('logistics_totals','production_plans'):
            bad=copy.deepcopy(good);bad.pop(field)
            with self.subTest(missing=field),self.assertRaises(ValueError):decode(json.dumps(bad))
        bad=copy.deepcopy(good);bad['logistics_totals']['human']['delivered']+=1
        with self.assertRaisesRegex(ValueError,'conservation'):decode(json.dumps(bad))

    def test_plans_are_persistent_and_cannot_encode_client_prices(self):
        op,_,_=prepare_operation()
        op.production_plans['human']={'unit':'rover','reason':'combined_arms','since_tick':op.tick}
        saved=encode(op);restored=decode(saved)
        self.assertEqual(restored.production_plans,op.production_plans)
        for plan in ({'unit':'rover','reason':'combined_arms','since_tick':op.tick,'cost':0},
                     {'unit':'unknown','reason':'combined_arms','since_tick':0},
                     {'unit':'rover','reason':'combined_arms','since_tick':op.tick+1},
                     {'unit':'rover','reason':'combined_arms','since_tick':True}):
            bad=json.loads(saved);bad['production_plans']['human']=plan
            with self.subTest(plan=plan),self.assertRaises(ValueError):decode(json.dumps(bad))

    def test_legacy_versions_cannot_import_new_cargo_fields(self):
        for version in (1,2):
            good=json.loads(encode(Operation(ruleset=version)))
            bad=copy.deepcopy(good);bad['entities'][0]['cargo']=10
            with self.assertRaisesRegex(ValueError,'legacy entity'):decode(json.dumps(bad))
            bad=copy.deepcopy(good);bad['logistics_totals']={}
            with self.assertRaisesRegex(ValueError,'legacy checkpoint'):decode(json.dumps(bad))
        for version,ruleset in ((3,2),(2,3),(3,True),(5,5)):
            bad=json.loads(encode(Operation(ruleset=3)))
            bad.update(version=version,ruleset=ruleset)
            with self.subTest(version=version,ruleset=ruleset),self.assertRaises(ValueError):decode(json.dumps(bad))

    def test_two_sided_auto_with_plans_continues_deterministically(self):
        op=Operation(ruleset=3)
        for _ in range(14):
            planetary_autopilot.apply(op,'auto');op.android_turn();op.step()
        restored=decode(encode(op))
        for _ in range(80):
            if op.winner:break
            for battle in (op,restored):
                planetary_autopilot.apply(battle,'auto');battle.android_turn();battle.step()
            self.assertEqual(encode(restored),encode(op))
            # Decode validates every resource-conservation equation again.
            self.assertEqual(encode(decode(encode(restored))),encode(op))


class PersistentLogisticsTests(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory();self.addCleanup(tmp.cleanup)
        self.path=Path(tmp.name)/'cargo.db'
        self.s=FrontierDemoSession(self.path,ruleset=3)
        self.sequence=0

    def submit(self,payload):
        self.sequence+=1
        return self.s.action({**payload,'request_id':f'cargo-{self.sequence}',
                              'revision':self.s.state()['revision']})

    def setup_miner(self):
        for kind,pos,duration in (('generator',[1,2],2),('refinery',[2,1],3),('factory',[2,2],4)):
            self.submit({'action':'build','kind':kind,'pos':pos})
            for _ in range(duration):self.s.step()
        view=self.s.state()
        factory=next(e['id'] for e in view['entities'] if e['side']=='human' and e['kind']=='factory')
        refinery=next(e['id'] for e in view['entities'] if e['side']=='human' and e['kind']=='refinery')
        self.submit({'action':'train','factory':factory,'kind':'harvester'})
        self.s.step();self.s.step()
        miner=next(e['id'] for e in self.s.state()['entities'] if e['side']=='human' and e['kind']=='harvester')
        self.submit({'action':'command','unit':miner,'kind':'harvest','target':[3,3]})
        for _ in range(2):self.s.step()
        return miner,refinery

    def test_partial_return_retry_does_not_restart_unload_or_credit_twice(self):
        miner,refinery=self.setup_miner()
        before=self.s.state();amount=next(e['cargo']['amount'] for e in before['entities'] if e['id']==miner)
        self.assertGreater(amount,0);self.assertLess(amount,30)
        payload={'action':'command','unit':miner,'kind':'return','target':refinery,
                 'request_id':'forced-return','revision':before['revision']}
        first=self.s.action(payload)
        self.assertEqual(self.s.action(payload),first)
        for _ in range(20):
            unit=next(e for e in self.s.state()['entities'] if e['id']==miner)
            if unit['cargo']['unload_remaining']==1:break
            self.s.step()
        view=self.s.state()
        self.assertEqual(unit['cargo']['unload_remaining'],1)
        self.s=FrontierDemoSession(self.path,resume=True)
        self.assertEqual(self.s.state(),view)
        self.s.action(payload)
        self.assertEqual(self.s.state(),view)
        self.s.step();delivered=self.s.state()
        self.assertEqual(delivered['credits'],before['credits']+amount)
        self.assertEqual(delivered['logistics']['delivered'],amount)
        self.s.action(payload)
        self.s.f.advance_battle(self.s.battle,view['tick'])
        self.assertEqual(self.s.state(),delivered)

    def test_invalid_return_and_foreign_scope_leave_snapshot_unchanged(self):
        miner,refinery=self.setup_miner()
        view=self.s.state()
        hq=next(e['id'] for e in view['entities'] if e['kind']=='hq')
        for subject,target in ((miner,hq),(refinery,refinery)):
            with self.assertRaises(ValueError):
                self.submit({'action':'command','unit':subject,'kind':'return','target':target})
            self.assertEqual(self.s.state(),view)
        with self.assertRaisesRegex(ValueError,'unknown battle'):
            self.s.f.command(GALAXY,'intruder',self.s.battle,'intruder-return',view['revision'],'return',miner,refinery)
        self.assertEqual(self.s.state(),view)

    def test_resume_override_is_rejected_before_any_write(self):
        self.setup_miner();before=self.s.state()
        data=self.path.read_bytes()
        with self.assertRaisesRegex(ValueError,'cannot change'):
            FrontierDemoSession(self.path,resume=True,ruleset=2)
        self.assertEqual(self.path.read_bytes(),data)
        self.assertEqual(FrontierDemoSession(self.path,resume=True).state(),before)

    def test_auto_settlement_and_cargo_accounting_are_frozen(self):
        initial=self.s.state()
        self.submit({'action':'control','mode':'auto'})
        for _ in range(400):
            if self.s.state()['state']!='active':break
            self.s.step()
        final=self.s.state()
        self.assertIn(final['state'],('won','lost','timeout'))
        self.assertEqual(final['frontier']['owner'],PLAYER if final['state']=='won' else initial['frontier']['owner'])
        self.assertEqual(final['logistics']['extracted'],final['logistics']['delivered']+
                         final['logistics']['lost']+sum(e.get('cargo',{}).get('amount',0) for e in final['entities']))
        self.s.f.advance_battle(self.s.battle,final['tick'])
        self.assertEqual(self.s.state(),final)
        self.assertEqual(FrontierDemoSession(self.path,resume=True).state(),final)
        with self.s.e.transaction() as db:
            count=db.execute("SELECT COUNT(*) FROM frontier_history WHERE galaxy=? AND actor=? AND kind IN ('battle_won','battle_lost','battle_timeout')",(GALAXY,PLAYER)).fetchone()[0]
        self.assertEqual(count,1)


if __name__=='__main__':unittest.main()
