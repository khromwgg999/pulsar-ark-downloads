"""Actual loopback HTTP for multi-cell bases, private service and factory rally."""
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
def preview(session):
    with PreviewServer(0,'base019-test-token',session) as server:
        worker=threading.Thread(target=server.serve_forever,daemon=True);worker.start()
        base='http://127.0.0.1:'+str(server.server_port)
        def call(payload=None):
            request=Request(base+('/state' if payload is None else '/action'),
                data=None if payload is None else json.dumps(payload).encode(),
                headers={'X-Preview-Token':'base019-test-token','Content-Type':'application/json'})
            with urlopen(request,timeout=3) as response:return json.load(response)
        try:yield call
        finally:server.shutdown();worker.join(3)


def entity(view,uid):
    return next(e for e in view['entities'] if e['id']==uid)


def own(view,kind):
    return next(e for e in view['entities'] if e['kind']==kind and e['side']=='human')


def build_base(session,call,submit=None):
    submit=submit or call
    for kind,pos,duration in (('generator',[0,1],2),('refinery',[0,3],3),('factory',[3,0],4)):
        submit({'action':'build','kind':kind,'pos':pos})
        for _ in range(duration):session.step()
    return own(call(),'factory')['id']


def queued_fixture():
    # A trusted setup isolates queue projection and HTTP interruption; only
    # this fixture preplaces carriers/cargo. Paid play is a separate test.
    session=DemoSession(5);op=session.op;ids={}
    for kind,pos,n in (('generator',(0,1),2),('refinery',(0,3),3),('factory',(3,0),4)):
        ids[kind]=op.build('human',kind,pos)
        for _ in range(n):op.step()
    miners=[]
    for pos,amount in (((2,3),10),((2,4),15)):
        uid=op._add('human','harvester',pos);unit=op.entities[uid]
        unit.cargo=amount;unit.ready=op.tick
        op.deposits[(3,3)]-=amount;op.logistics_totals['human']['extracted']+=amount
        op.command('human',uid,'return',ids['refinery']);miners.append(uid)
    op.step()
    return session,ids,miners


class BasePreview019Tests(unittest.TestCase):
    def rejected(self,call,payload):
        before=call()
        with self.assertRaises(HTTPError) as error:call(payload)
        self.assertEqual(error.exception.code,400)
        self.assertEqual(call(),before)

    def test_paid_base_and_rally_assign_future_units_without_rewriting_existing_orders(self):
        session=DemoSession(5)
        with preview(session) as call:
            factory=build_base(session,call);state=call()
            self.assertEqual(state['credits'],75)
            self.assertEqual(own(state,'hq')['footprint'],[2,2])
            self.assertEqual(own(state,'refinery')['footprint'],[2,2])
            self.assertEqual(own(state,'factory')['footprint'],[3,2])
            self.assertEqual(state['catalogue']['logistics']['unload_slots'],1)
            self.rejected(call,{'action':'build','kind':'generator','pos':[5,1]})
            def rally(target):return call({'action':'command','unit':factory,'kind':'rally','target':target})
            rally([7,4]);call({'action':'train','factory':factory,'kind':'scout'})
            for _ in range(2):session.step()
            scout=own(call(),'scout');self.assertEqual(scout['order'],{'kind':'attack_move','target':[7,4]})
            before=scout['order'];state=rally([7,5])
            self.assertEqual(entity(state,scout['id'])['order'],before)
            call({'action':'train','factory':factory,'kind':'harvester'})
            for _ in range(2):session.step()
            miner=own(call(),'harvester');self.assertEqual(miner['order'],{'kind':'move','target':[7,5]})
            before=call();after=rally(None)
            self.assertIsNone(entity(after,factory)['rally'])
            for uid in (scout['id'],miner['id']):
                self.assertEqual(entity(before,uid)['order'],entity(after,uid)['order'])
            self.assertEqual(after['credits'],10)

    def test_http_stop_releases_only_its_fifo_slot_and_keeps_physical_cargo(self):
        session,ids,miners=queued_fixture();op=session.op
        with preview(session) as call:
            before=call();service=entity(before,ids['refinery'])['service']
            self.assertEqual(service['queue'],miners)
            self.assertEqual(service['unload_remaining'],1)
            self.assertEqual(entity(before,miners[1])['cargo']['queue_position'],2)
            after=call({'action':'command','unit':miners[0],'kind':'stop','target':None})
            self.assertEqual(entity(after,ids['refinery'])['service']['queue'],[miners[1]])
            self.assertEqual(entity(after,miners[0])['cargo']['amount'],10)
            self.assertIsNone(entity(after,miners[0])['cargo']['queue_position'])
            credits=after['credits']
            op.step();self.assertEqual(call()['credits'],credits)
            op.step();self.assertEqual(call()['credits'],credits+15)
            self.assertEqual(entity(call(),miners[0])['cargo']['amount'],10)
            self.assertEqual(call()['logistics']['delivered'],15)

    def test_visible_enemy_footprints_do_not_disclose_rally_service_or_cargo(self):
        session,ids,miners=queued_fixture();op=session.op
        observer=op._add('human','scout',(4,4));op.entities[observer].ready=op.tick
        factory=op._add('android','factory',(7,1));refinery=op._add('android','refinery',(7,4))
        miner=op._add('android','harvester',(6,4))
        for uid in (factory,refinery,miner):op.entities[uid].ready=op.tick
        op.entities[miner].cargo=9;op.deposits[(20,20)]-=9;op.logistics_totals['android']['extracted']=9
        op.command('android',factory,'rally',(18,16));op.command('android',miner,'return',refinery)
        op.step()
        with preview(session) as call:
            state=call()
            self.assertEqual(entity(state,factory)['footprint'],[3,2])
            self.assertEqual(entity(state,refinery)['footprint'],[2,2])
            for uid in (factory,refinery,miner):
                for key in ('rally','production_state','service','cargo','order'):
                    self.assertNotIn(key,entity(state,uid))
            self.assertNotIn(factory,state['queues'])
            self.assertNotIn('refinery_queues',state)
            self.assertNotIn('[18, 16]',json.dumps(state))

    def test_http_cannot_set_service_state_footprint_or_invalid_rally(self):
        session=DemoSession(5)
        with preview(session) as call:
            factory=build_base(session,call)
            good={'action':'command','unit':factory,'kind':'rally','target':[7,4]}
            for extra in ({'footprint':[1,1]},{'refinery_queues':{}},{'queue_position':1},
                          {'tick':100},{'credits':999},{'ruleset':4}):
                with self.subTest(extra=extra):self.rejected(call,{**good,**extra})
            for target in ([True,4],[24,4],{},'human-1',[5,1],[8,9]):
                with self.subTest(target=target):self.rejected(call,{**good,'target':target})
            self.rejected(call,{**good,'unit':'android-2'})
            self.rejected(call,{'action':'group','units':['human-1'],'kind':'rally','target':[7,4]})
            call({'action':'control','mode':'auto'})
            self.rejected(call,good)

    def test_legacy_http_keeps_single_cell_projection_and_rejects_rally(self):
        for version in (1,2,3,4):
            session=DemoSession(version)
            with self.subTest(version=version),preview(session) as call:
                self.assertNotIn('footprint',own(call(),'hq'))
                self.assertNotIn('factory_commands',call().get('catalogue',{}))
                self.rejected(call,{'action':'command','unit':'human-1','kind':'rally','target':None})

    def test_persistent_http_rally_retry_survives_restart_and_newer_policy(self):
        with tempfile.TemporaryDirectory() as directory:
            path=Path(directory)/'preview.db';session=FrontierDemoSession(path,ruleset=5)
            with preview(session) as call:
                sequence=0
                def submit(payload):
                    nonlocal sequence
                    sequence+=1
                    return call({**payload,'request_id':'http-base-'+str(sequence),'revision':call()['revision']})
                factory=build_base(session,call,submit)
                old={'action':'command','unit':factory,'kind':'rally','target':[7,4],
                     'request_id':'http-original-rally','revision':call()['revision']}
                call(old);session.step()
                submit({'action':'command','unit':factory,'kind':'rally','target':[7,5]})
                expected=call()
            session=FrontierDemoSession(path,resume=True)
            with preview(session) as call:
                self.assertEqual(call(),expected);self.assertEqual(call(old),expected)
                self.rejected(call,{**old,'target':None})


if __name__=='__main__':unittest.main()
