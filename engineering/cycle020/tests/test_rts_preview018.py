"""Actual loopback HTTP for tactical intentions, own orders and frozen draws."""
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
    with PreviewServer(0,'rts-018-test',session) as server:
        thread=threading.Thread(target=server.serve_forever,daemon=True)
        thread.start()
        base='http://127.0.0.1:'+str(server.server_port)
        def call(path='/state',payload=None):
            request=Request(base+path,
                data=None if payload is None else json.dumps(payload).encode(),
                headers={'X-Preview-Token':'rts-018-test','Content-Type':'application/json'})
            with urlopen(request,timeout=3) as response:return json.load(response)
        try:yield call
        finally:
            server.shutdown();thread.join(3)


def own(view,kind):
    return next(e for e in view['entities'] if e['side']=='human' and e['kind']==kind)


def entity(view,uid):
    return next(e for e in view['entities'] if e['id']==uid)


class TacticalPreview018Tests(unittest.TestCase):
    @staticmethod
    def advance(session,count=1):
        # The fixture owns this scheduler; the HTTP client cannot tick a battle.
        for _ in range(count):session.step()

    def rejected(self,call,payload):
        before=call()
        with self.assertRaises(HTTPError) as error:call('/action',payload)
        self.assertEqual(error.exception.code,400)
        self.assertEqual(call(),before)

    def prepare_unit(self,session,call,submit,kind):
        for building,pos,duration in (('generator',[1,2],2),('refinery',[2,1],3),
                                      ('factory',[2,2],4)):
            submit({'action':'build','kind':building,'pos':pos})
            self.advance(session,duration)
        submit({'action':'train','factory':own(call(),'factory')['id'],'kind':kind})
        for _ in range(5):
            self.advance(session)
            if any(e['side']=='human' and e['kind']==kind for e in call()['entities']):break
        return own(call(),kind)['id']

    def test_paid_unit_http_stop_hold_attack_move_and_assistance(self):
        session=DemoSession(ruleset=4)
        with http_preview(session) as call:
            submit=lambda payload:call('/action',payload)
            uid=self.prepare_unit(session,call,submit,'scout')
            catalogue=call()['catalogue']['tactical_commands']
            self.assertEqual({e['id'] for e in catalogue},{'stop','hold','attack_move'})
            self.assertEqual({e['id']:e['target'] for e in catalogue},
                             {'stop':'none','hold':'none','attack_move':'position'})
            before=call();credits=before['credits']
            moving=submit({'action':'command','unit':uid,'kind':'attack_move','target':[5,3]})
            self.assertEqual(entity(moving,uid)['order'],{'kind':'attack_move','target':[5,3]})
            for _ in range(12):
                self.advance(session)
                if entity(call(),uid)['order']['kind']=='hold':break
            arrived=entity(call(),uid)
            self.assertEqual(arrived['pos'],[5,3])
            self.assertEqual(arrived['order'],{'kind':'hold','target':[5,3]})
            stopped=submit({'action':'command','unit':uid,'kind':'stop','target':None})
            self.assertEqual(entity(stopped,uid)['order'],{'kind':'stop','target':None})
            self.advance(session,3)
            self.assertEqual(entity(call(),uid)['pos'],[5,3])
            held=submit({'action':'command','unit':uid,'kind':'hold','target':None})
            self.assertEqual(entity(held,uid)['order'],{'kind':'hold','target':[5,3]})
            submit({'action':'control','mode':'assist'})
            self.advance(session,3)
            self.assertEqual(entity(call(),uid)['order'],{'kind':'hold','target':[5,3]})
            self.assertEqual(entity(call(),uid)['pos'],[5,3])
            self.assertEqual(call()['credits'],credits)
            submit({'action':'control','mode':'auto'})
            self.rejected(call,{'action':'command','unit':uid,'kind':'stop','target':None})
            submit({'action':'control','mode':'manual'})
            resumed=submit({'action':'command','unit':uid,'kind':'move','target':[6,3]})
            self.assertEqual(entity(resumed,uid)['order'],{'kind':'move','target':[6,3]})

    def test_loaded_harvester_stop_and_hold_keep_cargo_until_return(self):
        session=DemoSession(ruleset=4)
        with http_preview(session) as call:
            submit=lambda payload:call('/action',payload)
            uid=self.prepare_unit(session,call,submit,'harvester')
            submit({'action':'command','unit':uid,'kind':'harvest','target':[3,3]})
            for _ in range(12):
                self.advance(session)
                if entity(call(),uid)['cargo']['amount']>0:break
            loaded=call();cargo=entity(loaded,uid)['cargo']['amount']
            self.assertGreater(cargo,0);self.assertLess(cargo,30)
            credits=loaded['credits'];position=entity(loaded,uid)['pos']
            for kind in ('stop','hold'):
                submit({'action':'command','unit':uid,'kind':kind,'target':None})
                self.advance(session,3)
                unit=entity(call(),uid)
                self.assertEqual(unit['order']['kind'],kind)
                self.assertEqual(unit['pos'],position)
                self.assertEqual(unit['cargo']['amount'],cargo)
                self.assertEqual(call()['credits'],credits)
                self.assertEqual(call()['logistics']['delivered'],0)
            self.rejected(call,{'action':'command','unit':uid,'kind':'attack_move','target':[5,5]})
            submit({'action':'command','unit':uid,'kind':'return','target':own(call(),'refinery')['id']})
            for _ in range(16):
                self.advance(session)
                if call()['logistics']['delivered']:break
            delivered=call()
            self.assertEqual(delivered['logistics']['delivered'],cargo)
            self.assertEqual(delivered['credits'],credits+cargo)
            self.assertEqual(entity(delivered,uid)['cargo']['amount'],0)
            self.assertIsNone(entity(delivered,uid)['order'])

    def test_http_rejects_client_targets_state_and_extra_fields(self):
        session=DemoSession(ruleset=4)
        uid=session.op._add('human','scout',(2,1))
        with http_preview(session) as call:
            for kind in ('stop','hold'):
                for target in ([2,1],'human-1',False,{}):
                    with self.subTest(kind=kind,target=target):
                        self.rejected(call,{'action':'command','unit':uid,'kind':kind,'target':target})
            for target in (None,'android-2',[True,2],[2.0,2],[24,1],[8,9]):
                with self.subTest(target=target):
                    self.rejected(call,{'action':'command','unit':uid,'kind':'attack_move','target':target})
            command={'action':'command','unit':uid,'kind':'hold','target':None}
            for extra in ({'damage':999},{'cooldown':0},{'tick':90},{'winner':'human'},
                          {'order':{'kind':'attack'}},{'ruleset':1}):
                with self.subTest(extra=extra):self.rejected(call,{**command,**extra})
            self.rejected(call,{**command,'unit':'android-2'})
            before=call()
            with self.assertRaises(HTTPError) as error:call('/tick',{'ticks':50})
            self.assertEqual(error.exception.code,404)
            self.assertEqual(call(),before)

    def test_http_orders_are_only_projected_for_owned_mobile_units(self):
        session=DemoSession(ruleset=4);op=session.op
        # Trusted fixtures isolate visibility; no request supplies these orders.
        mine=op._add('human','scout',(2,1))
        visible=op._add('android','scout',(4,1))
        hidden=op._add('android','scout',(20,21))
        op.command('human',mine,'stop',None)
        op.command('android',visible,'attack_move',(19,17))
        op.command('android',hidden,'hold',None)
        with http_preview(session) as call:
            view=call()
            self.assertEqual(entity(view,mine)['order'],{'kind':'stop','target':None})
            self.assertNotIn('order',entity(view,visible))
            self.assertNotIn(hidden,[e['id'] for e in view['entities']])
            self.assertNotIn('order',own(view,'hq'))
            self.assertNotIn('[19, 17]',json.dumps(view))

    def test_group_http_orders_keep_selection_intent_and_distinct_destinations(self):
        session=DemoSession(ruleset=4);op=session.op
        units=[op._add('human','scout',(2,1)),op._add('human','rover',(1,2))]
        with http_preview(session) as call:
            for kind in ('stop','hold'):
                view=call('/action',{'action':'group','units':units,'kind':kind,'target':None})
                self.assertTrue(all(entity(view,uid)['order']['kind']==kind for uid in units))
            moving=call('/action',{'action':'group','units':units,'kind':'attack_move','target':[5,5]})
            destinations={tuple(entity(moving,uid)['order']['target']) for uid in units}
            self.assertEqual(len(destinations),2)
            self.assertTrue(all(entity(moving,uid)['order']['kind']=='attack_move' for uid in units))
            call('/action',{'action':'control','mode':'assist'})
            for _ in range(18):
                self.advance(session)
                if all(entity(call(),uid)['order']['kind']=='hold' for uid in units):break
            final=call()
            self.assertEqual({tuple(entity(final,uid)['pos']) for uid in units},destinations)
            self.assertTrue(all(entity(final,uid)['order']['kind']=='hold' for uid in units))

    def test_persistent_http_retry_and_resume_preserve_hold_and_stop(self):
        with tempfile.TemporaryDirectory() as directory:
            path=Path(directory)/'orders.db'
            session=FrontierDemoSession(path,ruleset=4)
            with http_preview(session) as call:
                sequence=0
                def submit(payload):
                    nonlocal sequence
                    sequence+=1
                    return call('/action',{**payload,'request_id':'orders-'+str(sequence),
                                           'revision':call()['revision']})
                uid=self.prepare_unit(session,call,submit,'scout')
                command={'action':'command','unit':uid,'kind':'hold','target':None,
                         'request_id':'hold-once','revision':call()['revision']}
                accepted=call('/action',command)
                self.assertEqual(call('/action',command),accepted)
                self.advance(session,2)
                saved=call()
            restored=FrontierDemoSession(path,resume=True)
            with http_preview(restored) as call:
                self.assertEqual(call(),saved)
                self.assertEqual(call('/action',command),saved)
                stop={'action':'command','unit':uid,'kind':'stop','target':None,
                      'request_id':'stop-once','revision':call()['revision']}
                stopped=call('/action',stop)
                self.assertEqual(entity(stopped,uid)['order'],{'kind':'stop','target':None})
                self.advance(restored,2)
                final=call()
                self.assertEqual(entity(final,uid)['pos'],entity(stopped,uid)['pos'])
                self.assertEqual(call('/action',stop),final)

    def test_http_draw_is_terminal_after_simultaneous_headquarters_loss(self):
        session=DemoSession(ruleset=4);op=session.op
        # Trusted encounter setup isolates simultaneous HQ loss; the human's
        # attack still passes through the ordinary authenticated HTTP route.
        human_hq=next(e.id for e in op.entities.values() if e.side=='human' and e.kind=='hq')
        android_hq=next(e.id for e in op.entities.values() if e.side=='android' and e.kind=='hq')
        human=op._add('human','warden',(21,22))
        android=op._add('android','warden',(2,1))
        for uid in (human,android):op.entities[uid].ready=0
        for uid in (human_hq,android_hq):op.entities[uid].hp=1
        op.command('android',android,'attack',human_hq)
        with http_preview(session) as call:
            call('/action',{'action':'command','unit':human,'kind':'attack','target':android_hq})
            op.step()
            final=call();self.assertEqual(final['winner'],'draw')
            self.assertTrue(all(e['kind']!='hq' for e in final['entities']))
            self.rejected(call,{'action':'command','unit':human,'kind':'hold','target':None})
            self.rejected(call,{'action':'control','mode':'manual'})
            session.step();self.assertEqual(call(),final)

    def test_legacy_http_keeps_old_projection_and_rejects_new_orders(self):
        for version in (1,2,3):
            with self.subTest(version=version):
                session=DemoSession(ruleset=version)
                uid=session.op._add('human','scout',(2,1))
                with http_preview(session) as call:
                    view=call()
                    self.assertNotIn('tactical_commands',view.get('catalogue',{}))
                    self.assertNotIn('order',entity(view,uid))
                    for kind,target in (('stop',None),('hold',None),('attack_move',[5,5])):
                        self.rejected(call,{'action':'command','unit':uid,'kind':kind,'target':target})


if __name__=='__main__':unittest.main()
