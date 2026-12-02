"""Actual HTTP commands expose own traffic and public capture geometry only."""
import json
from pathlib import Path
import tempfile
import unittest
from urllib.error import HTTPError

from tools.operation_demo import DemoSession
from tools.frontier_demo import FrontierDemoSession
from tests.test_rts_preview019 import preview,entity,own,build_base


class TrafficPreview020Tests(unittest.TestCase):
    def rejected(self,call,payload):
        before=call()
        with self.assertRaises(HTTPError) as error:call(payload)
        self.assertEqual(error.exception.code,400)
        self.assertEqual(call(),before)

    def test_paid_http_wait_stop_and_resume_movement(self):
        session=DemoSession(6)
        with preview(session) as call:
            factory=build_base(session,call)
            call({'action':'train','factory':factory,'kind':'scout'})
            session.step();session.step();state=call();scout=own(state,'scout')['id']
            self.assertEqual(state['credits'],45)
            self.assertEqual(len(state['objective_cells']),4);self.assertEqual(len(state['capture_cells']),12)
            self.assertEqual(len(state['deposits']),4)
            call({'action':'command','unit':scout,'kind':'move','target':[1,1]})
            session.step();session.step();state=call()
            self.assertEqual(entity(state,scout)['traffic'],{'waiting':True,'waiting_ticks':2})
            state=call({'action':'command','unit':scout,'kind':'stop','target':None})
            self.assertEqual(entity(state,scout)['traffic'],{'waiting':False,'waiting_ticks':0})
            call({'action':'command','unit':scout,'kind':'move','target':[7,4]})
            before=entity(call(),scout)['pos'];session.step()
            self.assertNotEqual(entity(call(),scout)['pos'],before)

    def test_visible_enemy_does_not_disclose_waiting_priority_or_intention(self):
        session=DemoSession(6);op=session.op
        observer=op._add('human','scout',(5,7))
        enemy=op._add('android','scout',(7,7))
        hidden=op._add('android','scout',(18,4))
        for uid in (observer,enemy,hidden):op.entities[uid].ready=0
        op.command('human',observer,'stop',None)
        for uid in (enemy,hidden):op.command('android',uid,'move',(21,21))
        op.step();op.step()
        self.assertEqual(op.traffic_wait[enemy],2)
        with preview(session) as call:
            state=call();public=entity(state,enemy)
            self.assertNotIn('traffic',public);self.assertNotIn('order',public)
            self.assertNotIn('traffic_wait',state);self.assertNotIn('deployment',state)
            self.assertNotIn(hidden,json.dumps(state))
            self.assertIn('traffic',entity(state,observer))

    def test_http_cannot_override_layout_priority_clock_or_controlled_side(self):
        session=DemoSession(6)
        with preview(session) as call:
            factory=build_base(session,call)
            call({'action':'train','factory':factory,'kind':'scout'})
            session.step();session.step();scout=own(call(),'scout')['id']
            good={'action':'command','unit':scout,'kind':'move','target':[7,4]}
            for extra in ({'traffic_wait':{scout:255}},{'deployment':{}},{'capture_cells':[[1,1]]},
                          {'tick':100},{'credits':999},{'ruleset':5},{'side':'android'}):
                with self.subTest(extra=extra):self.rejected(call,{**good,**extra})
            call({'action':'control','mode':'auto'});self.rejected(call,good)
            call({'action':'control','mode':'assist'});call(good)

    def test_v1_to_v5_http_do_not_gain_new_geometry_or_priority_fields(self):
        for ruleset in range(1,6):
            session=DemoSession(ruleset)
            uid=session.op._add('human','scout',(5,7))
            with self.subTest(ruleset=ruleset),preview(session) as call:
                state=call()
                self.assertNotIn('objective_cells',state);self.assertNotIn('capture_cells',state)
                self.assertNotIn('traffic',entity(state,uid))

    def test_real_persistent_http_retry_keeps_newer_stop_and_current_priority(self):
        with tempfile.TemporaryDirectory() as directory:
            path=Path(directory)/'traffic.db';session=FrontierDemoSession(path,ruleset=6)
            with preview(session) as call:
                sequence=0
                def submit(payload):
                    nonlocal sequence
                    sequence+=1
                    return call({**payload,'revision':call()['revision'],'request_id':'http-traffic-'+str(sequence)})
                factory=build_base(session,call,submit)
                submit({'action':'train','factory':factory,'kind':'scout'})
                session.step();session.step();scout=own(call(),'scout')['id']
                old={'action':'command','unit':scout,'kind':'move','target':[1,1],
                     'revision':call()['revision'],'request_id':'old-http-move'}
                call(old);session.step();session.step()
                self.assertTrue(entity(call(),scout)['traffic']['waiting'])
                submit({'action':'command','unit':scout,'kind':'stop','target':None})
                expected=call()
            session=FrontierDemoSession(path,resume=True)
            with preview(session) as call:
                self.assertEqual(call(),expected);self.assertEqual(call(old),expected)
                self.assertFalse(entity(call(),scout)['traffic']['waiting'])


if __name__=='__main__':unittest.main()
