"""Exercise ruleset-2 public commands and metadata over the real local HTTP API."""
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
    with PreviewServer(0, 'rts-016-test', session) as server:
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        base = 'http://127.0.0.1:' + str(server.server_port)

        def call(path='/state', payload=None, token='rts-016-test'):
            request = Request(base + path,
                              data=None if payload is None else json.dumps(payload).encode(),
                              headers={'X-Preview-Token': token,
                                       'Content-Type': 'application/json'})
            with urlopen(request, timeout=3) as response:
                return json.load(response)

        try:
            yield call
        finally:
            server.shutdown()
            thread.join(3)


def entry(view, section, kind):
    return next(item for item in view['catalogue'][section] if item['id'] == kind)


def entity(view, kind):
    return next(item for item in view['entities']
                if item['side'] == 'human' and item['kind'] == kind)


class RTSPreview016Tests(unittest.TestCase):
    def rejected(self, call, payload, code=400):
        before = call()
        with self.assertRaises(HTTPError) as error:
            call('/action', payload)
        self.assertEqual(error.exception.code, code)
        self.assertEqual(call(), before, 'A rejected command must not mutate the public state')

    @staticmethod
    def advance(session, ticks):
        # Trusted scheduler calls are deliberately outside the client protocol.
        for _ in range(ticks):
            session.step()

    def prepare_factory(self, session, call, submit):
        for kind, pos, duration in (
                ('generator', [1, 2], 2), ('refinery', [2, 1], 3),
                ('factory', [2, 2], 4)):
            state = submit({'action': 'build', 'kind': kind, 'pos': pos})
            self.assertEqual(entity(state, kind)['construction_remaining'], duration)
            self.assertFalse(entity(state, kind)['is_ready'])
            self.advance(session, duration)
        return entity(call(), 'factory')['id']

    def test_live_catalogue_construction_queue_and_produced_roles(self):
        session = DemoSession(ruleset=2)
        with http_preview(session) as call:
            start = call()
            self.assertEqual(start['ruleset'], 2)
            self.assertEqual(start['catalogue']['resource'], 'credits')
            self.assertTrue(entry(start, 'buildings', 'generator')['available'])
            self.assertEqual(entry(start, 'buildings', 'refinery')['disabled_reasons'],
                             ['requires:generator'])
            self.assertEqual(entry(start, 'units', 'rover')['damage_by_armor']['armored'], 27)
            self.rejected(call, {'action': 'build', 'kind': 'refinery', 'pos': [2, 1]})
            submit = lambda payload: call('/action', payload)
            factory = self.prepare_factory(session, call, submit)
            ready = call()
            self.assertTrue(entry(ready, 'units', 'scout')['available'])
            self.assertEqual(ready['energy'], [25, 13])
            self.assertEqual(ready['credits'], 75)
            queued = submit({'action': 'train', 'factory': factory, 'kind': 'scout'})
            self.assertEqual(queued['queues'][factory], [['scout', 2]])
            self.assertEqual(queued['credits'], 45)
            self.rejected(call, {'action': 'train', 'factory': factory, 'kind': 'warden'})
            self.advance(session, 2)
            produced = call()
            self.assertEqual(produced['queues'][factory], [])
            scout = entity(produced, 'scout')
            self.assertEqual((scout['role'], scout['armor']), ('recon_anti_light', 'light'))
            self.assertIn('ready_tick', scout)

    def test_http_rejects_forged_rules_prices_damage_and_client_ticks(self):
        session = DemoSession(ruleset=2)
        with http_preview(session) as call:
            with self.assertRaises(HTTPError) as error:
                call(token='wrong')
            self.assertEqual(error.exception.code, 403)
            for injected in ({'ruleset': 1}, {'cost': 0}, {'credits': 9999},
                             {'damage': 9999}, {'ready_tick': 0}, {'tick': 100}):
                with self.subTest(injected=injected):
                    self.rejected(call, {'action': 'build', 'kind': 'generator',
                                         'pos': [1, 2], **injected})
            before = call()
            with self.assertRaises(HTTPError) as error:
                call('/tick', {'ticks': 100})
            self.assertEqual(error.exception.code, 404)
            self.assertEqual(call(), before)

    def test_control_modes_keep_server_authority_on_v2(self):
        session = DemoSession(ruleset=2)
        with http_preview(session) as call:
            automatic = call('/action', {'action': 'control', 'mode': 'auto'})
            self.assertEqual(automatic['control_mode'], 'auto')
            self.rejected(call, {'action': 'build', 'kind': 'generator', 'pos': [1, 2]})
            assisted = call('/action', {'action': 'control', 'mode': 'assist'})
            self.assertEqual(assisted['control_mode'], 'assist')
            self.advance(session, 2)
            self.assertEqual(call()['credits'], 260)
            built = call('/action', {'action': 'build', 'kind': 'generator', 'pos': [1, 2]})
            self.assertEqual(built['credits'], 220)
            manual = call('/action', {'action': 'control', 'mode': 'manual'})
            self.assertEqual(manual['control_mode'], 'manual')
            self.assertEqual(entity(manual, 'generator')['construction_remaining'], 2)

    def test_visible_enemy_does_not_expose_private_queue_or_readiness(self):
        session = DemoSession(ruleset=2)
        # Trusted fixture: a visible hostile factory and a hidden hostile factory.
        visible = session.op._add('android', 'factory', (5, 1))
        hidden = session.op._add('android', 'factory', (20, 21))
        session.op.queues[visible] = [['warden', 4]]
        session.op.queues[hidden] = [['rover', 3]]
        with http_preview(session) as call:
            view = call()
            seen = next(item for item in view['entities'] if item['id'] == visible)
            self.assertEqual(seen['armor'], 'structure')
            self.assertNotIn('ready_tick', seen)
            self.assertNotIn(hidden, [item['id'] for item in view['entities']])
            self.assertEqual(view['queues'], {})
            self.assertEqual(entry(view, 'units', 'scout')['disabled_reasons'],
                             ['operational_factory_required'])

    def test_persistent_http_retry_stale_rejection_and_queue_restore(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'rts-preview.db'
            session = FrontierDemoSession(path, ruleset=2)
            with http_preview(session) as call:
                sequence = 0

                def submit(payload):
                    nonlocal sequence
                    sequence += 1
                    return call('/action', {**payload, 'request_id': 'rts-command-' + str(sequence),
                                            'revision': call()['revision']})

                initial = call()
                payload = {'action': 'build', 'kind': 'generator', 'pos': [1, 2],
                           'request_id': 'first-generator', 'revision': initial['revision']}
                built = call('/action', payload)
                self.assertEqual(call('/action', payload), built)
                self.assertEqual(built['credits'], 220)
                self.rejected(call, {**payload, 'request_id': 'stale-generator'})
                self.rejected(call, {'action': 'train', 'factory': entity(built, 'generator')['id'],
                                     'kind': 'scout', 'request_id': 'invalid-factory',
                                     'revision': built['revision']})
                self.rejected(call, {**payload, 'request_id': 'forged-ready',
                                     'revision': built['revision'], 'ready_tick': 0})
                self.advance(session, 2)
                submit({'action': 'build', 'kind': 'refinery', 'pos': [2, 1]})
                self.advance(session, 3)
                building = submit({'action': 'build', 'kind': 'factory', 'pos': [2, 2]})
                factory = entity(building, 'factory')['id']
                self.rejected(call, {'action': 'train', 'factory': factory, 'kind': 'scout',
                                     'request_id': 'unfinished-factory', 'revision': building['revision']})
                self.advance(session, 4)
                queued = submit({'action': 'train', 'factory': factory, 'kind': 'scout'})
                self.assertEqual(queued['queues'][factory], [['scout', 2]])
            restored = FrontierDemoSession(path, resume=True)
            self.assertEqual(restored.state(), session.state())
            self.assertEqual(restored.state()['ruleset'], 2)
            self.advance(restored, 2)
            self.assertEqual(entity(restored.state(), 'scout')['armor'], 'light')
            self.assertEqual(restored.state()['queues'][factory], [])


if __name__ == '__main__':
    unittest.main()
