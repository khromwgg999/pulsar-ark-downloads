"""Real loopback checks for the individual-ship desktop preview contract."""
from contextlib import contextmanager
import json
from pathlib import Path
import tempfile
import threading
import unittest
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from tools.operation_demo import PreviewServer
from tools.space_combat_demo import CombatDemoSession


class SquadronPreviewTests(unittest.TestCase):
    @contextmanager
    def preview(self, ships=3):
        with tempfile.TemporaryDirectory() as directory:
            session=CombatDemoSession(Path(directory)/'preview.db',ships)
            with PreviewServer(0,'squadron-fixture',session) as server:
                thread=threading.Thread(target=server.serve_forever,daemon=True)
                thread.start()
                url=f'http://127.0.0.1:{server.server_port}'
                def send(data=None,token='squadron-fixture'):
                    request=Request(url+('/state' if data is None else '/action'),
                                    data=None if data is None else json.dumps(data).encode(),
                                    headers={'X-Preview-Token':token,'Content-Type':'application/json'})
                    with urlopen(request,timeout=3) as response:return json.load(response)
                try:yield session,send
                finally:server.shutdown();thread.join(3)

    def test_count_bounds_do_not_create_database(self):
        with tempfile.TemporaryDirectory() as directory:
            path=Path(directory)/'invalid.db'
            for ships in (True,False,0,-1,9,1.5,'3',None):
                with self.subTest(ships=ships):
                    with self.assertRaisesRegex(ValueError,'ships'):CombatDemoSession(path,ships)
                    self.assertFalse(path.exists())

    def test_legacy_default_and_eight_ship_bootstrap(self):
        with tempfile.TemporaryDirectory() as directory:
            legacy=CombatDemoSession(Path(directory)/'legacy.db').state()
            self.assertEqual(len(legacy['roster']['ships']),1)
            self.assertNotIn('ships',legacy['battle'])
            self.assertEqual(legacy['battle']['kind'],'signal')
            largest=CombatDemoSession(Path(directory)/'largest.db',8).state()
            self.assertEqual(len(largest['roster']['ships']),8)
            self.assertEqual(len({s['id'] for s in largest['battle']['ships']}),8)
            self.assertEqual(sum(s['flagship'] for s in largest['roster']['ships']),1)
            self.assertEqual(largest['battle']['kind'],'ion_cloud')
            self.assertEqual(largest['battle']['fleet_hull_hp'],800)

    def test_http_individual_orders_auto_and_manual_switch(self):
        with self.preview() as (session,send):
            initial=send()
            escort=initial['roster']['ships'][1]['id']
            command={'action':'stance','request_id':'selected','revision':0,
                     'stance':'guard','orders':{escort:'attack'}}
            first=send(command)
            self.assertEqual(send(command),first)
            self.assertEqual(first['battle']['enemy_hp'],80)
            self.assertEqual({s['id']:s['stance'] for s in first['battle']['ships']},
                             {s['id']:'attack' if s['id']==escort else 'guard' for s in initial['roster']['ships']})
            automatic=send({'action':'auto','request_id':'auto','revision':1,'steps':1,'policy':'balanced'})
            self.assertEqual(automatic['battle']['revision'],2)
            self.assertEqual(len(automatic['receipt']['steps']),1)
            self.assertIn('orders',automatic['receipt']['steps'][0])
            self.assertEqual(automatic['battle']['state'],'active')
            finished=send({'action':'stance','request_id':'manual','revision':2,'stance':'attack'})
            self.assertEqual(finished['battle']['state'],'won')
            self.assertEqual(finished['credits'],initial['credits']+90)
            self.assertEqual(session.combat.view(session.galaxy,session.player,session.encounter),finished['battle'])

    def test_http_selected_repair_and_frozen_battle(self):
        with self.preview() as (_,send):
            initial=send()
            escort=initial['roster']['ships'][1]['id']
            active=send({'action':'stance','request_id':'screen','revision':0,
                         'stance':'attack','orders':{escort:'guard'}})
            injured=next(s for s in active['roster']['ships'] if s['id']==escort)
            self.assertLess(injured['condition']['hp'],injured['condition']['max_hp'])
            repair={'action':'repair_ship','request_id':'repair','revision':injured['condition']['revision'],'ship_id':escort}
            with self.assertRaises(HTTPError) as error:send(repair)
            self.assertEqual(error.exception.code,400)
            withdrawn=send({'action':'stance','request_id':'withdraw','revision':1,'stance':'withdraw'})
            current=next(s for s in withdrawn['roster']['ships'] if s['id']==escort)
            repair['revision']=current['condition']['revision']
            repaired=send(repair)
            healed=next(s for s in repaired['roster']['ships'] if s['id']==escort)
            self.assertEqual(healed['condition']['hp'],healed['condition']['max_hp'])
            self.assertEqual(healed['condition']['temperature'],0)
            self.assertEqual(repaired['battle'],withdrawn['battle'])
            self.assertEqual(repaired['credits'],withdrawn['credits']-2*(current['condition']['max_hp']-current['condition']['hp']))
            self.assertEqual(send(repair),repaired)
            self.assertEqual([s for s in repaired['roster']['ships'] if s['id']!=escort],
                             [s for s in withdrawn['roster']['ships'] if s['id']!=escort])
            with self.assertRaises(HTTPError) as error:send({**repair,'request_id':'stale-repair'})
            self.assertEqual(error.exception.code,400)

    def test_http_schema_auth_and_unknown_ship_do_not_advance(self):
        with self.preview() as (_,send):
            before=send()
            with self.assertRaises(HTTPError) as error:send(token='invalid')
            self.assertEqual(error.exception.code,403)
            base={'action':'stance','request_id':'invalid','revision':0,'stance':'guard'}
            for fields in ({'orders':{'not-in-fleet':'attack'}}, {'orders':[]},
                           {'orders':{before['roster']['ships'][1]['id']:'withdraw'}},
                           {'orders':{},'reward':999}, {'owner':'intruder'}, {'orders':None}):
                with self.subTest(fields=fields):
                    with self.assertRaises(HTTPError) as error:send({**base,**fields})
                    self.assertEqual(error.exception.code,400)
                    self.assertEqual(send(),before)


if __name__=='__main__':unittest.main()
