import concurrent.futures
import tempfile
import unittest
from pathlib import Path
from pulsarark_lab.economy import Economy, MAX_AMOUNT
from pulsarark_lab.exploration import Exploration
from pulsarark_lab.frontier import Frontier, COLONY_COST, BATTLE_COST, COMMANDS_PER_TICK
from pulsarark_lab.battle_state import encode, decode
from pulsarark_lab.planetary_operations import Operation, UNITS


class CheckpointTests(unittest.TestCase):
    def test_roundtrip(self):
        a=Operation(); f=a.build('human','factory',(2,1)); a.train('human',f,'scout')
        for _ in range(5):a.android_turn();a.step()
        u=next(e for e in a.entities.values() if e.side=='human' and e.kind=='scout')
        a.command('human',u.id,'move',(12,12))
        b=decode(encode(a));self.assertEqual(encode(a),encode(b))
        for _ in range(100):
            if a.winner:break
            a.android_turn();a.step();b.android_turn();b.step()
            self.assertEqual(encode(a),encode(b))

    def test_version(self):
        with self.assertRaises(ValueError):decode(encode(Operation()).replace('"version":1','"version":99'))


class FrontierTests(unittest.TestCase):
    def setUp(self):
        t=tempfile.TemporaryDirectory();self.addCleanup(t.cleanup)
        self.e=Economy(Path(t.name)/'db');self.x=Exploration(self.e)
        self.x.register_world('g','demo-seed',300)
        self.f=Frontier(self.e);self.f.bootstrap('g',4,range(100));self.f.register_human('g','p')
        self.e.seed_account('p','credits',1000)

    def site(self,owned=False):
        with self.e.transaction() as db:
            return db.execute('SELECT body,system_index,planet_index,owner,resource FROM frontier_sites WHERE galaxy=\'g\' AND '+('owner IS NOT NULL AND owner<>\'p\'' if owned else 'owner IS NULL AND protected=1')+' ORDER BY body LIMIT 1').fetchone()

    def discover(self,site,player='p'):
        self.x.record_scan('g',player,site[1],site[2])

    def found(self):
        s=self.site();self.discover(s);o=self.f.offer('g','p');self.assertEqual(o['body'],s[0]);self.f.choose('g','p',o['id'],'colonize');return s

    def ticks(self,n=2):
        for _ in range(n):
            self.f.advance_world('g',self.f.overview('g','p')['turn'])

    def battle(self):
        s=self.site(True);self.discover(s);o=self.f.offer('g','p');self.assertEqual(o['body'],s[0]);b=self.f.choose('g','p',o['id'],'operation')['battle'];return b,s

    def cmd(self,b,request,action,subject,target):
        rev=self.f.battle_view('g','p',b)['revision'];return self.f.command('g','p',b,request,rev,action,subject,target)

    def test_bootstrap_no_reset(self):
        self.assertFalse(self.f.bootstrap('g',4,range(100)))
        with self.assertRaises(ValueError):self.f.bootstrap('g',5,range(100))
        with self.e.transaction() as db:
            self.assertEqual(db.execute('SELECT count(*) FROM frontier_sites WHERE owner IS NOT NULL').fetchone()[0],4)
            self.assertEqual(db.execute('SELECT count(DISTINCT system_index) FROM frontier_sites WHERE owner IS NOT NULL').fetchone()[0],4)
            self.assertEqual(db.execute('SELECT count(*) FROM frontier_sites WHERE protected=1 AND owner IS NOT NULL').fetchone()[0],0)

    def test_ai_not_human_slots(self):
        with self.e.transaction() as db:
            self.assertEqual(db.execute("SELECT count(*) FROM frontier_actors WHERE kind='human'").fetchone()[0],1)
            self.assertEqual(db.execute("SELECT count(*) FROM frontier_actors WHERE kind='android'").fetchone()[0],4)
        for i in range(99):self.f.register_human('g',f'person-{i}')
        with self.assertRaises(ValueError):self.f.register_human('g','overflow')
        self.assertFalse(self.f.register_human('g','p'))

    def test_ai_competes_for_real_sites(self):
        self.ticks(50)
        with self.e.transaction() as db:
            rows=db.execute("SELECT actor,ore,tech,fleet FROM frontier_actors WHERE kind='android'").fetchall()
            self.assertTrue(all(0<=r[1]<=10000 and r[2]>0 and r[3]>=0 for r in rows))
            counts=[db.execute('SELECT count(*) FROM frontier_sites WHERE owner=?',(r[0],)).fetchone()[0] for r in rows]
            self.assertTrue(all(1<=n<=8 for n in counts));self.assertGreater(sum(counts),4)
            self.assertEqual(db.execute('SELECT count(*) FROM frontier_sites WHERE protected=1 AND owner IS NOT NULL').fetchone()[0],0)

    def test_world_tick_idempotent_and_future(self):
        self.f.advance_world('g',0);self.assertEqual(self.f.advance_world('g',0),1)
        with self.assertRaises(ValueError):self.f.advance_world('g',2)

    def test_hidden_sites(self):
        self.assertIsNone(self.f.offer('g','p'));self.assertEqual(self.f.overview('g','p')['known_sites'],[])
        self.discover(self.site(True));self.assertEqual(len(self.f.overview('g','p')['known_sites']),1)
        self.assertNotIn('ore',str(self.f.overview('g','p')))

    def test_colony_cost_and_income_once(self):
        s=self.site();self.discover(s);o=self.f.offer('g','p');self.assertEqual(o,self.f.offer('g','p'))
        a=self.f.choose('g','p',o['id'],'colonize');self.assertEqual(a,self.f.choose('g','p',o['id'],'colonize'))
        self.assertEqual(self.e.balance('p','credits'),1000-COLONY_COST)
        with self.assertRaises(ValueError):self.f.choose('g','p',o['id'],'decline')
        self.f.advance_world('g',0);self.f.advance_world('g',0);self.assertEqual(self.e.balance('p','ore'),1+s[4]//25)
        self.assertIsNone(self.f.offer('g','p'))

    def test_colony_concurrent(self):
        self.f.register_human('g','q');self.e.seed_account('q','credits',1000)
        s=self.site();self.discover(s);self.discover(s,'q')
        offers={p:self.f.offer('g',p) for p in ('p','q')}
        def buy(p):
            try:return self.f.choose('g',p,offers[p]['id'],'colonize')['choice']
            except ValueError:return 'rejected'
        with concurrent.futures.ThreadPoolExecutor(max_workers=2) as ex:r=list(ex.map(buy,('p','q')))
        self.assertEqual(sorted(r),['colonize','rejected']);self.assertEqual(self.e.balance('p','credits')+self.e.balance('q','credits'),2000-COLONY_COST)

    def test_diplomacy_trade(self):
        s=self.site(True);self.discover(s)
        for score in (20,40,60):
            o=self.f.offer('g','p');self.assertIn('negotiate',o['options']);r=self.f.choose('g','p',o['id'],'negotiate');self.assertEqual(r['relation'],score);self.ticks()
        o=self.f.offer('g','p');self.assertEqual(o['options'],['trade','decline'])
        with self.assertRaises(ValueError):self.f.choose('g','p',o['id'],'operation')
        with self.e.transaction() as db:db.execute("UPDATE frontier_actors SET ore=100 WHERE galaxy='g' AND actor=?",(s[3],))
        self.f.choose('g','p',o['id'],'trade');self.assertEqual(self.e.balance('p','ore'),10);self.assertEqual(self.e.balance('p','credits'),910)
        with self.e.transaction() as db:self.assertEqual(db.execute('SELECT ore FROM frontier_actors WHERE galaxy=? AND actor=?',('g',s[3])).fetchone()[0],90)

    def test_no_funds_atomic(self):
        s=self.site();self.discover(s);o=self.f.offer('g','p')
        self.e.transfer('drain','p','sink','credits',1000)
        with self.assertRaises(ValueError):self.f.choose('g','p',o['id'],'colonize')
        self.assertEqual(self.f.offer('g','p'),o);self.assertIsNone(self.f.overview('g','p')['known_sites'][0]['owner'])

    def test_offer_expires(self):
        s=self.site();self.discover(s);o=self.f.offer('g','p');self.ticks(4)
        with self.assertRaises(ValueError):self.f.choose('g','p',o['id'],'colonize')
        self.assertNotEqual(o['id'],self.f.offer('g','p')['id'])

    def test_offer_owner(self):
        self.discover(self.site());o=self.f.offer('g','p');self.f.register_human('g','q')
        with self.assertRaises(ValueError):self.f.choose('g','q',o['id'],'colonize')

    def test_battle_atomic_charge_and_site_lock(self):
        s=self.site(True);self.discover(s);self.f.register_human('g','q');self.e.seed_account('q','credits',1000);self.discover(s,'q')
        a,b=self.f.offer('g','p'),self.f.offer('g','q')
        first=self.f.choose('g','p',a['id'],'operation');self.assertEqual(first,self.f.choose('g','p',a['id'],'operation'))
        self.assertEqual(self.e.balance('p','credits'),1000-BATTLE_COST)
        self.assertIsNone(self.f.offer('g','q'))
        with self.assertRaises(ValueError):self.f.choose('g','q',b['id'],'operation')
        self.assertEqual(self.e.balance('q','credits'),1000)

    def test_battle_private_and_retry(self):
        b,_=self.battle();self.f.register_human('g','q')
        with self.assertRaises(ValueError):self.f.battle_view('g','q',b)
        with self.assertRaises(ValueError):self.f.command('g','q',b,'x',0,'build','factory',(2,1))
        self.assertTrue(all(e['side']=='human' for e in self.f.battle_view('g','p',b)['entities']))
        self.assertEqual(self.cmd(b,'build1','build','factory',(2,1)),1)
        self.assertEqual(self.f.command('g','p',b,'build1',0,'build','factory',[2,1]),1)
        with self.assertRaises(ValueError):self.f.command('g','p',b,'build1',0,'build','generator',[2,1])
        with self.assertRaises(ValueError):self.f.command('g','p',b,'new',0,'build','generator',[1,2])
        self.assertEqual(self.f.battle_view('g','p',b)['credits'],175)
        self.f.advance_battle(b,0);a=self.f.battle_view('g','p',b)
        self.f=Frontier(self.e);self.assertEqual(a,self.f.battle_view('g','p',b));self.f.advance_battle(b,0);self.assertEqual(a,self.f.battle_view('g','p',b))

    def test_invalid_battle_intents(self):
        b,_=self.battle()
        for action,subject,target in [('win','human-1','human'),('build','hq',(2,1)),('move','android-2',(5,5)),('build','factory',(True,1)),('build','factory',(-1,1)),('build','factory',('2',1))]:
            with self.subTest(action=action,target=target),self.assertRaises(ValueError):self.cmd(b,'bad',action,subject,target)
        self.assertEqual(self.f.battle_view('g','p',b)['revision'],0)

    def test_battle_loss(self):
        b,s=self.battle()
        for t in range(100):
            status=self.f.advance_battle(b,t)
            if status!='active':break
        self.assertEqual(status,'lost');self.assertEqual(self.f.overview('g','p')['known_sites'][0]['owner'],s[3]);self.assertEqual(self.e.balance('p','ore'),0)
        self.assertEqual(self.f.advance_battle(b,t),'lost')
        self.assertEqual([x['kind'] for x in self.f.overview('g','p')['history']].count('battle_lost'),1)

    def play_win(self,b):
        # Execute actual public intent adapter, no direct mutation of simulator.
        self.cmd(b,'factory','build','factory',(2,1))
        factory=next(e['id'] for e in self.f.battle_view('g','p',b)['entities'] if e['kind']=='factory')
        self.cmd(b,'train1','train',factory,'warden');self.cmd(b,'train2','train',factory,'warden')
        for t in range(100):
            v=self.f.battle_view('g','p',b)
            units=[e for e in v['entities'] if e['side']=='human' and e['kind']=='warden']
            foes=[e for e in v['entities'] if e['side']=='android']
            taken={e['pos'] for e in v['entities']}
            for i,u in enumerate(units):
                if foes:
                    a=min(foes,key=lambda e:(abs(e['pos'][0]-u['pos'][0])+abs(e['pos'][1]-u['pos'][1]),e['id']))
                    self.cmd(b,f'{t}-{i}','attack',u['id'],a['id'])
                else:
                    target=next((x for x in ((12,12),(11,12),(12,11),(13,12),(12,13)) if x not in taken or x==u['pos']), (12,12))
                    self.cmd(b,f'{t}-{i}','move',u['id'],target)
            status=self.f.advance_battle(b,t)
            if status!='active':return status,t
        return status,t

    def test_battle_win_transfers_planet_and_income(self):
        b,s=self.battle();status,t=self.play_win(b)
        self.assertEqual(status,'won');self.assertEqual(self.f.overview('g','p')['known_sites'][0]['owner'],'p')
        self.assertEqual(self.f.advance_battle(b,t),'won');self.assertEqual([x['kind'] for x in self.f.overview('g','p')['history']].count('battle_won'),1)
        self.f.advance_world('g',0);self.f.advance_world('g',0);self.assertEqual(self.e.balance('p','ore'),1+s[4]//25)

    def test_command_limit(self):
        b,_=self.battle();self.cmd(b,'factory','build','factory',(2,1));factory=next(e['id'] for e in self.f.battle_view('g','p',b)['entities'] if e['kind']=='factory');self.cmd(b,'scout','train',factory,'scout')
        for t in range(3):self.f.advance_battle(b,t)
        u=next(e['id'] for e in self.f.battle_view('g','p',b)['entities'] if e['kind']=='scout')
        for i in range(COMMANDS_PER_TICK):self.cmd(b,f'move{i}','move',u,(12,12))
        with self.assertRaises(ValueError):self.cmd(b,'extra','move',u,(12,12))
        self.f.advance_battle(b,3);self.cmd(b,'next','move',u,(12,12))

    def test_concurrent_world_tick_once(self):
        s=self.found()
        with concurrent.futures.ThreadPoolExecutor(max_workers=8) as ex: turns=list(ex.map(lambda _:self.f.advance_world('g',0),range(16)))
        self.assertEqual(turns,[1]*16);self.assertEqual(self.e.balance('p','ore'),1+s[4]//25)

    def test_concurrent_battle_tick_once(self):
        b,_=self.battle()
        with concurrent.futures.ThreadPoolExecutor(max_workers=8) as ex: states=list(ex.map(lambda _:self.f.advance_battle(b,0),range(16)))
        self.assertEqual(states,['active']*16);self.assertEqual(self.f.battle_view('g','p',b)['tick'],1)

    def test_settlement_fence_rollback(self):
        b,s=self.battle()
        # Trusted fixture positions a player one tick before victory; the
        # separate full-play test reaches victory via normal game commands.
        with self.e.transaction() as db:
            op=decode(db.execute('SELECT snapshot FROM frontier_battles WHERE id=?',(b,)).fetchone()[0]);op._add('human','scout',op.objective);op.capture['human']=14
            db.execute('UPDATE frontier_battles SET snapshot=? WHERE id=?',(encode(op),b))
            db.execute('UPDATE frontier_sites SET revision=revision+1 WHERE galaxy=? AND body=?',('g',s[0]))
        before=self.f.battle_view('g','p',b)
        with self.assertRaisesRegex(ValueError,'site ownership conflict'):self.f.advance_battle(b,0)
        self.assertEqual(self.f.battle_view('g','p',b),before)
        self.assertNotIn('battle_won',[x['kind'] for x in self.f.overview('g','p')['history']])

    def test_overflow_income_caps(self):
        self.found();self.e.seed_account('p','ore',MAX_AMOUNT);self.f.advance_world('g',0);self.assertEqual(self.e.balance('p','ore'),MAX_AMOUNT)


if __name__=='__main__':unittest.main()
