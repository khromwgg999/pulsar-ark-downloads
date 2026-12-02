"""Cargo is authoritative inventory; HTTP carries only ordinary intentions."""
from contextlib import contextmanager
import json
from pathlib import Path
import tempfile
import threading
import unittest
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from tools.frontier_demo import FrontierDemoSession
from tools.operation_demo import DemoSession, PreviewServer


@contextmanager
def http_preview(session):
    with PreviewServer(0,'rts-017-test',session) as server:
        thread=threading.Thread(target=server.serve_forever,daemon=True)
        thread.start()
        base='http://127.0.0.1:'+str(server.server_port)
        def call(path='/state',payload=None,token='rts-017-test'):
            request=Request(base+path,
                data=None if payload is None else json.dumps(payload).encode(),
                headers={'X-Preview-Token':token,'Content-Type':'application/json'})
            with urlopen(request,timeout=3) as response:return json.load(response)
        try:yield call
        finally:
            server.shutdown();thread.join(3)


def own(view,kind):
    return next(e for e in view['entities'] if e['side']=='human' and e['kind']==kind)


class CargoPreview017Tests(unittest.TestCase):
    @staticmethod
    def advance(session,count=1):
        # Only this trusted scheduler advances the state. No client tick API.
        for _ in range(count):session.step()

    def rejected(self,call,payload):
        before=call()
        with self.assertRaises(HTTPError) as error:call('/action',payload)
        self.assertEqual(error.exception.code,400)
        self.assertEqual(call(),before)

    def prepare_miner(self,session,call,submit):
        for kind,pos,duration in (('generator',[1,2],2),('refinery',[2,1],3),
                                  ('factory',[2,2],4)):
            submit({'action':'build','kind':kind,'pos':pos})
            self.advance(session,duration)
        factory=own(call(),'factory')['id']
        submit({'action':'train','factory':factory,'kind':'harvester'})
        self.advance(session,2)
        view=call();miner=own(view,'harvester')['id']
        self.assertEqual(view['credits'],40)
        submit({'action':'command','unit':miner,'kind':'harvest','target':[3,3]})
        for _ in range(15):
            if own(call(),'harvester')['cargo']['amount']>0:break
            self.advance(session)
        loaded=call()
        self.assertGreater(own(loaded,'harvester')['cargo']['amount'],0)
        self.assertLess(own(loaded,'harvester')['cargo']['amount'],30)
        self.assertEqual(loaded['credits'],40)
        return miner,own(loaded,'refinery')['id']

    def until_delivered(self,session,call,amount):
        for _ in range(20):
            view=call()
            if view['logistics']['delivered']>=amount:return view
            self.assertEqual(view['credits'],40,'Extraction and travel must not credit cargo')
            self.advance(session)
        self.fail('The ordinary return order did not deliver its cargo')

    def test_real_http_partial_return_credits_only_after_unload(self):
        session=DemoSession(ruleset=3)
        with http_preview(session) as call:
            submit=lambda payload:call('/action',payload)
            miner,refinery=self.prepare_miner(session,call,submit)
            loaded=call();cargo=own(loaded,'harvester')['cargo']
            self.assertEqual(loaded['catalogue']['logistics'],
                {'cargo_capacity':30,'extraction_per_tick':5,'unload_ticks':2})
            self.assertEqual(loaded['logistics']['extracted'],cargo['amount'])
            self.assertEqual(loaded['logistics']['delivered'],0)
            returning=submit({'action':'command','unit':miner,'kind':'return','target':refinery})
            self.assertEqual(own(returning,'harvester')['cargo']['amount'],cargo['amount'])
            self.assertEqual(returning['credits'],40)
            delivered=self.until_delivered(session,call,cargo['amount'])
            self.assertEqual(delivered['credits'],40+cargo['amount'])
            self.assertEqual(delivered['logistics']['delivered'],cargo['amount'])
            self.assertEqual(own(delivered,'harvester')['cargo']['amount'],0)
            self.assertEqual(call(),delivered,'Reading must not unload a second time')
            self.assertEqual(call(),delivered)

    def test_http_cannot_supply_cargo_accounting_plan_or_unload_clock(self):
        session=DemoSession(ruleset=3)
        with http_preview(session) as call:
            submit=lambda payload:call('/action',payload)
            miner,refinery=self.prepare_miner(session,call,submit)
            command={'action':'command','unit':miner,'kind':'return','target':refinery}
            for injected in ({'cargo':999},{'credits':999},{'unload_remaining':0},
                             {'logistics':{'delivered':999}},
                             {'production_plan':{'unit':'warden'}},{'ruleset':1}):
                with self.subTest(injected=injected):self.rejected(call,{**command,**injected})
            self.rejected(call,{**command,'target':own(call(),'factory')['id']})
            self.rejected(call,{**command,'target':'android-secret-refinery'})
            before=call()
            with self.assertRaises(HTTPError) as error:call('/tick',{'ticks':50})
            self.assertEqual(error.exception.code,404)
            self.assertEqual(call(),before)

    def test_http_private_cargo_and_plans_belong_only_to_the_requesting_side(self):
        session=DemoSession(ruleset=3)
        op=session.op
        mine=op._add('human','harvester',(2,1))
        visible=op._add('android','harvester',(4,1))
        hidden=op._add('android','harvester',(20,21))
        # Trusted fixtures isolate projection: no client can write these fields.
        op.entities[mine].cargo=10
        op.entities[mine].harvest_target=(3,3)
        for uid in (visible,hidden):
            op.entities[uid].cargo=25
            op.entities[uid].harvest_target=(20,20)
            op.entities[uid].delivery_target='private-enemy-refinery'
        op.logistics_totals['android']={'extracted':100,'delivered':50,'lost':0}
        op.production_plans['android']={'unit':'warden','reason':'siege_support','since_tick':0}
        op.production_plans['human']={'unit':'rover','reason':'combined_arms','since_tick':0}
        with http_preview(session) as call:
            view=call()
            own_cargo=next(e for e in view['entities'] if e['id']==mine)['cargo']
            self.assertEqual(own_cargo['amount'],10)
            self.assertEqual(own_cargo['source'],[3,3])
            seen=next(e for e in view['entities'] if e['id']==visible)
            self.assertNotIn('cargo',seen)
            self.assertNotIn(hidden,[e['id'] for e in view['entities']])
            self.assertEqual(view['logistics'],{'extracted':0,'delivered':0,'lost':0})
            self.assertEqual(view['production_plan'],op.production_plans['human'])
            self.assertNotIn('private-enemy-refinery',json.dumps(view))

    def test_persistent_http_return_retry_and_restart_keep_one_delivery(self):
        with tempfile.TemporaryDirectory() as directory:
            path=Path(directory)/'cargo.db'
            session=FrontierDemoSession(path,ruleset=3)
            with http_preview(session) as call:
                sequence=0
                def submit(payload):
                    nonlocal sequence
                    sequence+=1
                    return call('/action',{**payload,'request_id':'cargo-'+str(sequence),
                                           'revision':call()['revision']})
                miner,refinery=self.prepare_miner(session,call,submit)
                before=call();amount=own(before,'harvester')['cargo']['amount']
                command={'action':'command','unit':miner,'kind':'return','target':refinery,
                         'request_id':'partial-return','revision':before['revision']}
                accepted=call('/action',command)
                self.assertEqual(call('/action',command),accepted)
                self.advance(session)
                checkpoint=call()
                self.assertGreater(own(checkpoint,'harvester')['cargo']['amount'],0)
            restored=FrontierDemoSession(path,resume=True)
            with http_preview(restored) as call:
                self.assertEqual(call(),checkpoint)
                self.assertEqual(call('/action',command),checkpoint)
                delivered=self.until_delivered(restored,call,amount)
                self.assertEqual(delivered['credits'],40+amount)
                self.assertEqual(delivered['logistics']['delivered'],amount)
                self.assertEqual(call('/action',command),delivered)
                self.assertEqual(call(),delivered)
                self.rejected(call,{**command,'request_id':'stale-return'})

    def test_legacy_http_keeps_old_projection_and_rejects_return(self):
        for ruleset in (1,2):
            with self.subTest(ruleset=ruleset):
                session=DemoSession(ruleset=ruleset)
                miner=session.op._add('human','harvester',(2,1))
                refinery=session.op._add('human','refinery',(1,2))
                with http_preview(session) as call:
                    view=call()
                    for key in ('logistics','production_plan'):self.assertNotIn(key,view)
                    self.assertNotIn('cargo',own(view,'harvester'))
                    self.rejected(call,{'action':'command','unit':miner,
                                        'kind':'return','target':refinery})


if __name__=='__main__':unittest.main()
