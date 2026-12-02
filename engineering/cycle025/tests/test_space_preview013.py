import json
from pathlib import Path
import tempfile
import threading
import unittest
from urllib.request import Request,urlopen
from urllib.error import HTTPError
from tools.space_combat_demo import CombatDemoSession
from tools.operation_demo import PreviewServer

class SpacePreviewTests(unittest.TestCase):
    def test_local_http_and_repair(self):
        with tempfile.TemporaryDirectory() as d:
            s=CombatDemoSession(Path(d)/'db')
            with PreviewServer(0,'fixture-token',s) as server:
                t=threading.Thread(target=server.serve_forever,daemon=True);t.start()
                try:
                    url=f'http://127.0.0.1:{server.server_port}'
                    def send(data=None,token='fixture-token'):
                        req=Request(url+('/state' if data is None else '/action'),data=None if data is None else json.dumps(data).encode(),headers={'X-Preview-Token':token,'Content-Type':'application/json'})
                        with urlopen(req,timeout=3) as r:return json.load(r)
                    before=send();self.assertEqual(before['battle']['state'],'active')
                    with self.assertRaises(HTTPError) as err:send(token='bad')
                    self.assertEqual(err.exception.code,403)
                    for i in range(3):
                        cmd={'action':'stance','request_id':f'attack-{i}','revision':i,'stance':'attack'}
                        out=send(cmd);self.assertEqual(send(cmd),out)
                    self.assertEqual(out['battle']['state'],'won');self.assertEqual(out['credits'],before['credits']+40)
                    cmd={'action':'repair','request_id':'repair','revision':out['ship']['condition']['revision']}
                    repaired=send(cmd);self.assertEqual(repaired['ship']['condition']['hp'],100)
                    self.assertEqual(repaired['battle']['hull_hp'],82);self.assertEqual(repaired['credits'],out['credits']-36)
                    self.assertEqual(send(cmd),repaired)
                    with self.assertRaises(HTTPError) as err:send({**cmd,'request_id':'stale'})
                    self.assertEqual(err.exception.code,400)
                finally:server.shutdown();t.join(3)
    def test_no_existing_database(self):
        with tempfile.TemporaryDirectory() as d:
            path=Path(d)/'existing';path.write_text('leave me alone')
            with self.assertRaisesRegex(ValueError,'fresh'):CombatDemoSession(path)
            self.assertEqual(path.read_text(),'leave me alone')
