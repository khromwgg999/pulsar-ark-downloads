"""Real HTTP projection, validation and persistent retry for recon commands."""
from pathlib import Path
import tempfile
import unittest
from urllib.error import HTTPError

from pulsarark_lab.battle_state import encode
from tools.operation_demo import DemoSession
from tools.frontier_demo import FrontierDemoSession
from tests.test_rts_preview019 import preview, entity, own, build_base


class ReconPreview022Tests(unittest.TestCase):
    def fixture(self, ruleset=8):
        session = DemoSession(ruleset)
        op = session.op
        observer = op._add('human', 'scout', (10, 6))
        enemy = op._add('android', 'scout', (14, 6))
        miner = op._add('human', 'harvester', (1, 5))
        for uid in (observer, enemy, miner):
            op.entities[uid].ready = 0
            if ruleset >= 4:
                op.command(op.entities[uid].side, uid, 'stop', None)
        op.step()
        return session, observer, enemy, miner

    def rejected(self, call, payload):
        before = call()
        with self.assertRaises(HTTPError) as error:
            call(payload)
        self.assertEqual(error.exception.code, 400)
        self.assertEqual(call(), before)

    def test_http_memory_is_observed_once_and_reads_do_not_refresh_it(self):
        session, observer, enemy, _ = self.fixture()
        op = session.op
        with preview(session) as call:
            self.assertEqual(entity(call(), enemy)['pos'], [14, 6])
            self.assertEqual(call()['contacts'], [])
            call({'action': 'command', 'unit': observer, 'kind': 'move', 'target': [3, 6]})
            for _ in range(8):
                op.step()
            state = call()
            record = next(c for c in state['contacts'] if c['id'] == enemy)
            self.assertEqual(record['pos'], [14, 6])
            self.assertEqual(set(record), {'id', 'side', 'kind', 'pos', 'footprint',
                                           'last_seen_tick', 'age_ticks'})
            self.assertFalse(any(e['id'] == enemy for e in state['entities']))
            before = encode(op)
            for _ in range(3):
                self.assertEqual(call(), state)
            self.assertEqual(encode(op), before)
            op.command('android', enemy, 'move', (18, 6))
            for _ in range(4):
                op.step()
            moved = next(c for c in call()['contacts'] if c['id'] == enemy)
            self.assertEqual(moved['pos'], record['pos'])
            self.assertEqual(moved['last_seen_tick'], record['last_seen_tick'])
            self.assertEqual(moved['age_ticks'], record['age_ticks'] + 4)
            self.assertEqual(op.entities[enemy].pos, (18, 6))

    def test_http_investigate_requires_own_armed_unit_and_position(self):
        session, observer, enemy, miner = self.fixture()
        with preview(session) as call:
            good = {'action': 'command', 'unit': observer,
                    'kind': 'investigate', 'target': [12, 7]}
            for payload in (
                {**good, 'unit': enemy}, {**good, 'unit': miner},
                {**good, 'target': enemy}, {**good, 'target': [True, 7]},
                {**good, 'target': [-1, 7]}, {**good, 'target': None},
                {**good, 'contacts': []}, {**good, 'tick': 99},
                {**good, 'side': 'android'},
            ):
                with self.subTest(payload=payload):
                    self.rejected(call, payload)
            state = call(good)
            self.assertEqual(entity(state, observer)['order'],
                             {'kind': 'investigate', 'target': [12, 7]})
            call({'action': 'control', 'mode': 'auto'})
            self.rejected(call, good)
            call({'action': 'control', 'mode': 'assist'})
            self.assertEqual(entity(call(good), observer)['order']['kind'], 'investigate')

    def test_http_reobservation_removes_ghost_instead_of_duplicating_enemy(self):
        session, observer, enemy, _ = self.fixture()
        op = session.op
        with preview(session) as call:
            call({'action': 'command', 'unit': observer, 'kind': 'move', 'target': [3, 6]})
            for _ in range(8):
                op.step()
            self.assertTrue(any(c['id'] == enemy for c in call()['contacts']))
            call({'action': 'command', 'unit': observer, 'kind': 'investigate', 'target': [14, 6]})
            for _ in range(8):
                op.step()
                state = call()
                if any(e['id'] == enemy for e in state['entities']):
                    break
            self.assertTrue(any(e['id'] == enemy for e in state['entities']))
            self.assertFalse(any(c['id'] == enemy for c in state['contacts']))

    def test_legacy_http_does_not_enable_recon_implicitly(self):
        for version in range(1, 7):
            with self.subTest(ruleset=version):
                session, observer, _, _ = self.fixture(version)
                with preview(session) as call:
                    state = call()
                    self.assertNotIn('contacts', state)
                    commands = state.get('catalogue', {}).get('tactical_commands', [])
                    self.assertFalse(any(c['id'] == 'investigate' for c in commands))
                    self.rejected(call, {'action': 'command', 'unit': observer,
                                         'kind': 'investigate', 'target': [12, 7]})

    def test_persistent_http_retry_never_replaces_a_newer_stop(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'recon.db'
            session = FrontierDemoSession(path, ruleset=8)
            with preview(session) as call:
                sequence = 0

                def submit(payload):
                    nonlocal sequence
                    sequence += 1
                    return call({**payload, 'revision': call()['revision'],
                                 'request_id': 'recon-http-' + str(sequence)})

                factory = build_base(session, call, submit)
                submit({'action': 'train', 'factory': factory, 'kind': 'scout'})
                session.step()
                session.step()
                scout = own(call(), 'scout')['id']
                old = {'action': 'command', 'unit': scout, 'kind': 'investigate',
                       'target': [7, 4], 'revision': call()['revision'],
                       'request_id': 'old-recon-command'}
                self.assertEqual(entity(call(old), scout)['order']['kind'], 'investigate')
                submit({'action': 'command', 'unit': scout, 'kind': 'stop', 'target': None})
                expected = call()
            resumed = FrontierDemoSession(path, resume=True)
            with preview(resumed) as call:
                self.assertEqual(call(), expected)
                self.assertEqual(call(old), expected)
                self.assertEqual(entity(call(), scout)['order']['kind'], 'stop')


if __name__ == '__main__':
    unittest.main()
