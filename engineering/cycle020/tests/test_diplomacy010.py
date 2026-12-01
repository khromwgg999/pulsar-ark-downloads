import concurrent.futures
import tempfile
import unittest
from pathlib import Path
from pulsarark_lab.economy import Economy
from pulsarark_lab.exploration import Exploration
from pulsarark_lab.frontier import Frontier
from pulsarark_lab.diplomacy import (identity, round_pairs, advance_android_diplomacy,
    CONTRACT_TTL, CONTRACT_COOLDOWN, PACT_DURATION, TERMS)
from pulsarark_lab.planetary_terrain import operation_for, reachable, BIOMES, BLOCK_PAIRS
from pulsarark_lab.planetary_operations import Operation
from pulsarark_lab.battle_state import encode, decode
from pulsarark_lab.universe import generate_system


class DiplomacyTests(unittest.TestCase):
    def setUp(self):
        td=tempfile.TemporaryDirectory();self.addCleanup(td.cleanup)
        self.e=Economy(Path(td.name)/'db');self.x=Exploration(self.e)
        self.x.register_world('g','demo-seed',300)
        self.f=Frontier(self.e);self.f.bootstrap('g',12,range(100));self.f.register_human('g','p')
        self.f.register_human('g','q');self.e.seed_account('p','ore',1000);self.e.seed_account('p','credits',1000)
        with self.e.transaction() as db:
            self.sites=db.execute("SELECT s.body,s.system_index,s.planet_index,s.owner,a.style FROM frontier_sites s JOIN frontier_actors a ON a.galaxy=s.galaxy AND a.actor=s.owner WHERE s.galaxy='g' AND a.kind='android' ORDER BY s.body").fetchall()
        self.target=self.sites[0];self.aid=self.target[3]

    def discover(self,site=None,player='p'):
        s=site or self.target;self.x.record_scan('g',player,s[1],s[2])
    def advance(self,n):
        for _ in range(n): self.f.advance_world('g',self.f.overview('g','p')['turn'])
    def score(self,value,actor=None):
        with self.e.transaction() as db: self.f._relation(db,'g','p',actor or self.aid,value)
    def stock(self,actor=None):
        with self.e.transaction() as db:return db.execute("SELECT ore FROM frontier_actors WHERE galaxy='g' AND actor=?",(actor or self.aid,)).fetchone()[0]

    def test_identity_and_hidden_contacts(self):
        self.assertEqual(self.f.diplomatic_contact('g','p'),[])
        with self.assertRaises(ValueError):self.f.offer_contract('g','p',self.aid)
        self.discover();contacts=self.f.diplomatic_contact('g','p')
        self.assertEqual(len(contacts),1);self.assertEqual(contacts[0]['id'],self.aid)
        self.assertEqual(self.f.diplomatic_contact('g','q'),[])
        self.assertNotIn('ore',contacts[0]);self.assertNotIn('fleet',contacts[0])
        self.assertEqual(contacts,Frontier(self.e).diplomatic_contact('g','p'))
        self.assertEqual(len({identity('g',s[3],s[4])['name'] for s in self.sites}),12)

    def test_public_network_hides_uncontacted_factions(self):
        other=self.sites[1];third=self.sites[2];self.discover();self.discover(other)
        with self.e.transaction() as db:
            for b in (other[3],third[3]):
                a,c=sorted((self.aid,b));db.execute("INSERT INTO frontier_ai_relations VALUES('g',?,?,40,24)",(a,c))
        contract=self.f.offer_contract('g','p',self.aid)
        v=self.f.overview('g','p')['diplomacy']
        self.assertEqual(len(v['contacts']),2);self.assertEqual(len(v['network']),1)
        self.assertEqual(v['active_contract'],contract);self.assertNotIn(third[3],str(v))
        self.assertEqual(self.f.overview('g','q')['diplomacy'],{'contacts':[],'network':[],'active_contract':None})

    def test_archetype_contracts(self):
        self.discover();c=self.f.offer_contract('g','p',self.aid)
        self.assertEqual((c['kind'],c['amount'],c['trust_reward']),TERMS[self.target[4]][:3]);self.assertEqual(c,self.f.offer_contract('g','p',self.aid))
        other=self.sites[1];self.discover(other)
        with self.assertRaisesRegex(ValueError,'another contract'):self.f.offer_contract('g','p',other[3])

    def test_concurrent_contract_once(self):
        self.discover();c=self.f.offer_contract('g','p',self.aid);before=self.stock()
        with concurrent.futures.ThreadPoolExecutor(max_workers=8) as ex:results=list(ex.map(lambda _:self.f.complete_contract('g','p',c['id']),range(16)))
        self.assertTrue(all(r==results[0] for r in results));self.assertEqual(self.stock(),before+c['amount'])
        self.assertEqual(self.e.balance('p','ore'),1000-c['amount']);self.assertEqual(results[0]['relation'],c['trust_reward'])
        self.assertEqual(Frontier(self.e).complete_contract('g','p',c['id']),results[0]);self.assertEqual(self.f.diplomatic_contact('g','p')[0]['relation'],c['trust_reward'])

    def test_private_contract_and_pact(self):
        self.discover();c=self.f.offer_contract('g','p',self.aid)
        with self.assertRaises(ValueError):self.f.complete_contract('g','q',c['id'])
        with self.assertRaises(ValueError):self.f.sign_pact('g','q',self.aid,'x')
        self.assertEqual(self.e.balance('p','ore'),1000)

    def test_contract_rollback_no_funds(self):
        self.discover();c=self.f.offer_contract('g','p',self.aid);before=self.stock()
        self.e.transfer('drain','p','sink','ore',1000)
        with self.assertRaisesRegex(ValueError,'insufficient ore'):self.f.complete_contract('g','p',c['id'])
        self.assertEqual(self.stock(),before);self.assertEqual(self.f.offer_contract('g','p',self.aid),c)
        self.assertEqual(self.f.diplomatic_contact('g','p')[0]['relation'],0)

    def test_full_android_storage(self):
        self.discover();c=self.f.offer_contract('g','p',self.aid)
        with self.e.transaction() as db:db.execute("UPDATE frontier_actors SET ore=10000 WHERE galaxy='g' AND actor=?",(self.aid,))
        with self.assertRaisesRegex(ValueError,'storage full'):self.f.complete_contract('g','p',c['id'])
        self.assertEqual(self.e.balance('p','ore'),1000)

    def test_expiry_and_cooldown(self):
        self.discover();c=self.f.offer_contract('g','p',self.aid);self.advance(CONTRACT_TTL)
        with self.assertRaisesRegex(ValueError,'expired'):self.f.complete_contract('g','p',c['id'])
        with self.assertRaisesRegex(ValueError,'cooldown'):self.f.offer_contract('g','p',self.aid)
        self.advance(CONTRACT_COOLDOWN-CONTRACT_TTL);self.assertNotEqual(c['id'],self.f.offer_contract('g','p',self.aid)['id'])

    def test_contract_cancelled_by_ownership_change(self):
        self.discover();c=self.f.offer_contract('g','p',self.aid)
        with self.e.transaction() as db:db.execute("UPDATE frontier_sites SET owner='q' WHERE galaxy='g' AND owner=?",(self.aid,))
        with self.assertRaisesRegex(ValueError,'contact unavailable'):self.f.complete_contract('g','p',c['id'])
        self.assertEqual(self.e.balance('p','ore'),1000)

    def test_pact_blocks_open_offer_and_expires(self):
        self.discover();self.score(40);old=self.f.offer('g','p');self.assertIn('operation',old['options'])
        self.assertEqual(self.f.sign_pact('g','p',self.aid,'pact'),PACT_DURATION)
        self.assertNotIn('operation',self.f.offer('g','p')['options'])
        with self.assertRaisesRegex(ValueError,'choice unavailable'):self.f.choose('g','p',old['id'],'operation')
        self.assertEqual(self.e.balance('p','credits'),1000)
        self.advance(1);self.assertEqual(self.f.sign_pact('g','p',self.aid,'repeat-new-key'),PACT_DURATION)
        self.advance(PACT_DURATION-1);self.assertFalse(self.f.diplomatic_contact('g','p')[0]['pact_active'])
        self.assertEqual(self.f.sign_pact('g','p',self.aid,'pact'),PACT_DURATION)
        self.assertIn('operation',self.f.offer('g','p')['options'])
        self.assertEqual(self.f.sign_pact('g','p',self.aid,'new-pact'),2*PACT_DURATION)

    def test_pact_requires_trust_and_no_active_battle(self):
        self.discover()
        with self.assertRaisesRegex(ValueError,'trust'):self.f.sign_pact('g','p',self.aid,'pact')
        self.score(40);o=self.f.offer('g','p');self.f.choose('g','p',o['id'],'operation')
        with self.assertRaisesRegex(ValueError,'contact unavailable'):self.f.sign_pact('g','p',self.aid,'pact')
        with self.assertRaisesRegex(ValueError,'contact unavailable'):self.f.offer_contract('g','p',self.aid)

    def test_pact_request_binding(self):
        self.discover();self.score(40);self.f.sign_pact('g','p',self.aid,'id')
        other=self.sites[1];self.discover(other);self.score(40,other[3])
        with self.assertRaisesRegex(ValueError,'conflict'):self.f.sign_pact('g','p',other[3],'id')

    def test_world_round_robin_and_no_territorial_mutation(self):
        self.advance(12)
        with self.e.transaction() as db:
            rows=db.execute("SELECT turn,actor_a,actor_b FROM frontier_ai_encounters WHERE galaxy='g'").fetchall()
            self.assertEqual(len(rows),12);self.assertEqual(len({(a,b) for _,a,b in rows}),12)
            self.assertEqual(len({(t,a) for t,a,b in rows}|{(t,b) for t,a,b in rows}),24)
        self.f.advance_world('g',11)
        with self.e.transaction() as db:self.assertEqual(db.execute('SELECT count(*) FROM frontier_ai_encounters').fetchone()[0],12)

    def test_ai_relief_conserves_resources_and_rivalries(self):
        with self.e.transaction() as db:
            pair=next((a,b) for a,b in round_pairs([s[3] for s in self.sites],0) if {next(s[4] for s in self.sites if s[3]==a),next(s[4] for s in self.sites if s[3]==b)}!={'guardian','expansionist'})
            a,b=pair;db.execute("UPDATE frontier_actors SET ore=500 WHERE actor=?",(a,));db.execute("UPDATE frontier_actors SET ore=0 WHERE actor=?",(b,))
            db.execute("INSERT INTO frontier_ai_relations VALUES('g',?,?,40,0)",pair)
            before=db.execute('SELECT sum(ore) FROM frontier_actors').fetchone()[0]
            owners=db.execute('SELECT body,owner FROM frontier_sites ORDER BY body').fetchall()
            advance_android_diplomacy(db,'g',6,self.f._log)
            self.assertEqual(db.execute('SELECT sum(ore) FROM frontier_actors').fetchone()[0],before)
            self.assertEqual(db.execute('SELECT ore FROM frontier_actors WHERE actor=?',(a,)).fetchone()[0],490)
            self.assertEqual(db.execute('SELECT ore FROM frontier_actors WHERE actor=?',(b,)).fetchone()[0],10)
            self.assertEqual(db.execute('SELECT body,owner FROM frontier_sites ORDER BY body').fetchall(),owners)
            advance_android_diplomacy(db,'g',6,self.f._log)
            self.assertEqual(db.execute('SELECT ore FROM frontier_actors WHERE actor=?',(b,)).fetchone()[0],10)

    def test_new_operation_uses_catalogue_biome(self):
        self.discover();o=self.f.offer('g','p');bid=self.f.choose('g','p',o['id'],'operation')['battle']
        v=self.f.battle_view('g','p',bid);kind=generate_system('demo-seed',self.target[1]).planets[self.target[2]].kind
        self.assertIn(v['biome'],BIOMES[kind]);self.assertEqual(len(v['blocked']),2*BLOCK_PAIRS[v['biome']]);self.assertEqual(v,Frontier(self.e).battle_view('g','p',bid))


class AlgorithmTests(unittest.TestCase):
    def test_round_robin_even_and_odd(self):
        for n in (1,2,3,7,12,50):
            actors=[str(i) for i in range(n)];rounds=n if n%2 else n-1;pairs=[]
            for i in range(rounds):
                p=round_pairs(actors,i);self.assertEqual(len(p),n//2);self.assertEqual(len({x for pair in p for x in pair}),2*len(p));pairs.extend(p)
            self.assertEqual(len(pairs),n*(n-1)//2);self.assertEqual(len(set(pairs)),len(pairs))

    def test_terrain_diversity_and_connectivity(self):
        signatures=set();biomes=set()
        for kind in BIOMES:
            for i in range(24):
                op=operation_for(f'body-{i}',kind);biomes.add(op.biome);signatures.add(op.blocked)
                self.assertEqual(len(op.blocked),2*BLOCK_PAIRS[op.biome]);self.assertEqual(len(reachable(op.size,op.blocked,(1,1))),op.size**2-len(op.blocked))
                self.assertEqual(op.blocked,frozenset((23-x,23-y) for x,y in op.blocked));self.assertEqual(encode(op),encode(operation_for(f'body-{i}',kind)))
                self.assertEqual(encode(op),encode(decode(encode(op))))
        self.assertEqual(len(biomes),4);self.assertEqual(len(signatures),48)

    def test_legacy_checkpoint_unchanged(self):
        before=encode(Operation());self.assertNotIn('biome',before);self.assertEqual(before,encode(decode(before)))

    def test_gas_surface_rejected(self):
        with self.assertRaises(ValueError):operation_for('gas-1','gas')

if __name__=='__main__':unittest.main()
