import json
from pathlib import Path
import tempfile
import threading
import unittest
from urllib.request import Request,urlopen
from urllib.error import HTTPError
from tools.frontier_demo import FrontierDemoSession
from tools.operation_demo import PreviewServer

class PersistentPreviewTests(unittest.TestCase):
    def setUp(self):
        t=tempfile.TemporaryDirectory();self.addCleanup(t.cleanup);self.path=Path(t.name)/'preview.db'
        self.session=FrontierDemoSession(self.path)

    def test_persistent_http(self):
        server=PreviewServer(0,'fixture-token',self.session)
        thread=threading.Thread(target=server.serve_forever,daemon=True);thread.start()
        try:
            base='http://127.0.0.1:'+str(server.server_port)
            def call(path,payload=None,token='fixture-token'):
                req=Request(base+path,data=None if payload is None else json.dumps(payload).encode(),headers={'X-Preview-Token':token,'Content-Type':'application/json'})
                with urlopen(req,timeout=3) as response:return json.load(response)
            with self.assertRaises(HTTPError) as err:call('/state',token='invalid')
            self.assertEqual(err.exception.code,403)
            before=call('/state');self.assertEqual(before['revision'],0);self.assertEqual(len(before['entities']),1);self.assertIn('frontier',before)
            payload={'action':'build','kind':'factory','pos':[2,1],'request_id':'request-1','revision':0}
            after=call('/action',payload);self.assertEqual(after['credits'],175);self.assertEqual(call('/action',payload),after)
            bad={**payload,'request_id':'request-2'}
            with self.assertRaises(HTTPError) as err:call('/action',bad)
            self.assertEqual(err.exception.code,400)
            self.assertEqual(call('/state'),after)
        finally:
            server.shutdown();thread.join(3);server.server_close()
        restored=FrontierDemoSession(self.path,resume=True)
        self.assertEqual(restored.state(),self.session.state());restored.step();self.assertEqual(restored.state()['tick'],1)

    def test_never_overwrite(self):
        with self.assertRaises(FileExistsError):FrontierDemoSession(self.path)
        bad=self.path.parent/'other.db';bad.write_bytes(b'not a database')
        with self.assertRaises(ValueError):FrontierDemoSession(bad,resume=True)
        self.assertEqual(bad.read_bytes(),b'not a database')
