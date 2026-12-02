"""Real SQLite/HTTP boundaries for server-owned recon and exploration orders.

The initial two-scout observation is a named fixture. Commands, revisions,
receipts, rollback, resumption and subsequent scheduler ticks use Frontier.
"""
from contextlib import closing
import json
from pathlib import Path
import sqlite3
import tempfile
import unittest
from urllib.error import HTTPError

from pulsarark_lab.battle_state import decode, encode
from pulsarark_lab.planetary_operations import Operation
from tools.frontier_demo import FrontierDemoSession, GALAXY, PLAYER
from tests.test_rts_preview019 import preview


class PersistentRecon022Tests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.path = Path(directory.name) / 'recon.db'
        self.session = FrontierDemoSession(self.path, ruleset=8)
        op = Operation(ruleset=8)
        self.scout = op._add('human', 'scout', (7, 8))
        self.second = op._add('human', 'scout', (4, 6))
        self.enemy = op._add('android', 'scout', (12, 8))
        for entity in op.entities.values():
            entity.ready = 0
        op.command('human', self.scout, 'move', (3, 8))
        op.command('android', self.enemy, 'stop', None)
        for _ in range(4):
            op.step()
        self.assertEqual([c['id'] for c in op.view('human')['contacts']], [self.enemy])
        with self.session.e.transaction() as db:
            db.execute('UPDATE frontier_battles SET tick=?,snapshot=? WHERE id=?',
                       (op.tick, encode(op), self.session.battle))

    def checkpoint(self, session=None):
        session = session or self.session
        with session.e.transaction() as db:
            return db.execute('SELECT snapshot FROM frontier_battles WHERE id=?',
                              (session.battle,)).fetchone()[0]

    def command(self, request='investigate', **overrides):
        return {'action': 'command', 'unit': self.scout, 'kind': 'investigate',
                'target': [12, 8], 'request_id': request,
                'revision': self.session.state()['revision'], **overrides}

    def test_database_resume_matches_independent_continuation_and_is_read_only(self):
        saved = self.checkpoint()
        before = self.session.state()
        for _ in range(4):
            self.assertEqual(self.session.state(), before)
        self.assertEqual(self.checkpoint(), saved)
        other_path = self.path.with_name('independent.db')
        with closing(sqlite3.connect(self.path)) as source, closing(sqlite3.connect(other_path)) as target:
            source.backup(target)
        self.session = FrontierDemoSession(self.path, resume=True)
        other = FrontierDemoSession(other_path, resume=True)
        self.assertEqual(self.session.state(), before)
        self.assertEqual(self.checkpoint(), saved)
        request = self.command()
        for session in (self.session, other):
            session.action(request)
        for _ in range(8):
            self.session.step()
            other.step()
            self.assertEqual(self.session.state(), other.state())
            self.assertEqual(self.checkpoint(), self.checkpoint(other))
        with self.assertRaisesRegex(ValueError, 'cannot change'):
            FrontierDemoSession(self.path, resume=True, ruleset=6)

    def test_retry_after_newer_order_does_not_rewind_memory_or_intention(self):
        request = self.command()
        self.session.action(request)
        self.session.step()
        self.session.action(self.command('later-stop', kind='stop', target=None))
        before, saved = self.session.state(), self.checkpoint()
        self.session = FrontierDemoSession(self.path, resume=True)
        self.assertEqual(self.session.action(request), before)
        self.assertEqual(self.checkpoint(), saved)
        with self.assertRaisesRegex(ValueError, 'conflict'):
            self.session.action({**request, 'target': [13, 8]})
        self.assertEqual(self.checkpoint(), saved)
        with self.assertRaisesRegex(ValueError, 'stale'):
            self.session.action({**request, 'request_id': 'stale-new-request'})

    def test_failed_receipt_rolls_back_recon_order_revision_and_checkpoint(self):
        before, saved = self.session.state(), self.checkpoint()
        with self.session.e.transaction() as db:
            db.execute("CREATE TRIGGER reject_recon_receipt BEFORE INSERT ON frontier_commands "
                       "WHEN NEW.request='fail-recon' BEGIN SELECT RAISE(ABORT,'receipt unavailable'); END")
        with self.assertRaises(sqlite3.IntegrityError):
            self.session.action(self.command('fail-recon'))
        self.assertEqual(self.session.state(), before)
        self.assertEqual(self.checkpoint(), saved)
        self.session.action(self.command('valid-after-rollback'))
        self.assertEqual(decode(self.checkpoint()).entities[self.scout].order,
                         ('investigate', (12, 8)))

    def test_group_exploration_costs_each_unit_and_retry_costs_nothing(self):
        original = None
        for index in range(8):
            request = {'action': 'group', 'units': [self.scout, self.second],
                       'kind': 'investigate', 'target': [12, 8],
                       'request_id': 'group-recon-' + str(index),
                       'revision': self.session.state()['revision']}
            self.session.action(request)
            if original is None:
                original = request
        before, saved = self.session.state(), self.checkpoint()
        self.assertEqual(self.session.action(original), before)
        with self.assertRaisesRegex(ValueError, 'budget'):
            self.session.action(self.command('over-budget'))
        self.assertEqual(self.checkpoint(), saved)
        with self.session.e.transaction() as db:
            self.assertEqual(self.session.f._command_cost(db, self.session.battle, before['tick']), 16)
        op = decode(saved)
        self.assertNotEqual(op.entities[self.scout].order[1], op.entities[self.second].order[1])

    def test_auto_ownership_and_foreign_scope_do_not_mutate_recon(self):
        before = self.checkpoint()
        for request in (self.command(unit=self.enemy), self.command(target=self.enemy),
                        self.command(target=[True, 8]), self.command(target=[64, 8])):
            with self.subTest(request=request), self.assertRaises(ValueError):
                self.session.action(request)
            self.assertEqual(self.checkpoint(), before)
        with self.assertRaisesRegex(ValueError, 'unknown battle'):
            self.session.f.command(GALAXY, 'other-player', self.session.battle, 'foreign',
                                   self.session.state()['revision'], 'investigate', self.scout, (12, 8))
        self.assertEqual(self.checkpoint(), before)
        self.session.action({'action': 'control', 'mode': 'auto', 'request_id': 'auto',
                             'revision': self.session.state()['revision']})
        with self.assertRaisesRegex(ValueError, 'manual or assist'):
            self.session.action(self.command('in-auto'))
        self.session.action({'action': 'control', 'mode': 'assist', 'request_id': 'assist',
                             'revision': self.session.state()['revision']})
        self.session.action(self.command('in-assist'))
        self.assertEqual(decode(self.checkpoint()).entities[self.scout].order,
                         ('investigate', (12, 8)))

    def test_real_http_gets_do_not_disclose_or_modify_hidden_contacts(self):
        with preview(self.session) as call:
            before = call()
            saved = self.checkpoint()
            contact = before['contacts'][0]
            self.assertEqual(set(contact), {'id', 'side', 'kind', 'pos', 'footprint',
                                           'last_seen_tick', 'age_ticks'})
            self.assertNotIn(self.enemy, [entity['id'] for entity in before['entities']])
            for _ in range(3):
                self.assertEqual(call(), before)
            self.assertEqual(self.checkpoint(), saved)
            for extra in ({'recon_contacts': {}}, {'contacts': []}, {'tick': 500},
                          {'side': 'android'}, {'last_seen_tick': 1000}):
                with self.subTest(extra=extra), self.assertRaises(HTTPError) as error:
                    call({**self.command(), **extra})
                self.assertEqual(error.exception.code, 400)
                self.assertEqual(call(), before)
            request = self.command()
            expected = call(request)
            self.assertEqual(call(request), expected)
            with self.assertRaises(HTTPError):
                call(self.command('hidden-attack', kind='attack', target=self.enemy))
            self.assertEqual(call(), expected)


if __name__ == '__main__':
    unittest.main()
