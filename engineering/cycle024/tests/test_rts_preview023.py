"""Actual HTTP boundaries for terminal reports, command gates and SQLite resume."""
from copy import deepcopy
import json
from pathlib import Path
import tempfile
import unittest
from urllib.error import HTTPError

from pulsarark_lab.battle_state import encode
from tests.test_rts_preview019 import preview
from tools.operation_demo import DemoSession
from tools.validate_godot_preview import EndgameValidationSession


def exhausted_preview(ruleset=9):
    session = DemoSession(ruleset)
    session.op.credits = {side: 20 for side in ('human', 'android')}
    session.op.deposits = {point: 0 for point in session.op.deposits}
    return session


class EndgamePreview023Tests(unittest.TestCase):
    def rejected(self, call, payload):
        before = call()
        with self.assertRaises(HTTPError) as error:
            call(payload)
        self.assertEqual(error.exception.code, 400)
        self.assertEqual(call(), before)

    def test_standalone_http_exposes_only_the_actual_authoritative_result(self):
        session = exhausted_preview()
        with preview(session) as call:
            self.assertIsNone(call()['result'])
            session.step()
            result = {'winner': 'draw', 'reason': 'economic_stalemate', 'tick': 1}
            state = call()
            self.assertEqual(state['result'], result)
            self.assertEqual(state['winner'], 'draw')
            snapshot = encode(session.op)
            for _ in range(3):
                session.step()
                self.assertEqual(call(), state)
            self.assertEqual(encode(session.op), snapshot)

    def test_persistent_real_tick_reopen_and_receipt_retry_keep_one_result(self):
        with tempfile.TemporaryDirectory() as directory:
            session = EndgameValidationSession(Path(directory) / 'endgame.db')
            with preview(session) as call:
                initial = call()
                self.assertEqual(initial['state'], 'active')
                self.assertIsNone(initial['result'])
                request = {'action': 'control', 'mode': 'assist',
                           'revision': initial['revision'], 'request_id': 'accepted-before-draw'}
                self.assertEqual(call(request)['control_mode'], 'assist')
                session.step()
                self.assertTrue(session.reopened)
                state = call()
                self.assertEqual(state, json.loads(json.dumps(session.before_resume)))
                self.assertEqual(state, json.loads(json.dumps(session.after_resume)))
                self.assertEqual(state['result'], {
                    'state': 'draw', 'winner': 'draw', 'reason': 'economic_stalemate',
                    'tick': 1, 'owner_before': initial['frontier']['owner'],
                    'owner_after': initial['frontier']['owner']})
                self.assertEqual(state['frontier']['credits'], initial['frontier']['credits'])
                self.assertEqual(call(request), state)
                for _ in range(3):
                    session.step()
                    self.assertEqual(call(), state)
                with session.session.e.transaction() as db:
                    events = db.execute("SELECT count(*) FROM frontier_history WHERE kind='battle_draw'").fetchone()[0]
                    reports = db.execute('SELECT count(*) FROM frontier_battle_results WHERE battle=?',
                                         (session.session.battle,)).fetchone()[0]
                self.assertEqual((events, reports), (1, 1))

    def test_http_result_stays_frozen_when_planet_changes_owner_later(self):
        with tempfile.TemporaryDirectory() as directory:
            session = EndgameValidationSession(Path(directory) / 'owner.db')
            session.step()
            with preview(session) as call:
                before = call()
                frozen = deepcopy(before['result'])
                with session.session.e.transaction() as db:
                    db.execute('UPDATE frontier_sites SET owner=?, revision=revision+1 WHERE body=?',
                               (before['frontier']['player'], before['frontier']['body']))
                after = call()
                self.assertEqual(after['result'], frozen)
                self.assertEqual(after['frontier']['owner'], before['frontier']['player'])
                self.assertNotEqual(after['frontier']['owner'], frozen['owner_after'])

    def test_terminal_http_rejects_every_mutating_action_without_state_changes(self):
        with tempfile.TemporaryDirectory() as directory:
            session = EndgameValidationSession(Path(directory) / 'gates.db')
            session.step()
            with preview(session) as call:
                state = call()
                own_hq = next(entity['id'] for entity in state['entities']
                              if entity['side'] == 'human' and entity['kind'] == 'hq')
                actions = (
                    {'action': 'control', 'mode': 'manual'},
                    {'action': 'build', 'kind': 'generator', 'pos': [3, 1]},
                    {'action': 'train', 'factory': own_hq, 'kind': 'scout'},
                    {'action': 'command', 'unit': own_hq, 'kind': 'move', 'target': [4, 4]},
                    {'action': 'command', 'unit': own_hq, 'kind': 'rally', 'target': None},
                    {'action': 'group', 'units': [own_hq], 'kind': 'hold', 'target': None},
                )
                for index, action in enumerate(actions):
                    with self.subTest(action=action):
                        self.rejected(call, {**action, 'revision': state['revision'],
                                             'request_id': 'terminal-' + str(index)})

    def test_client_cannot_submit_outcome_or_reason_in_either_http_adapter(self):
        with tempfile.TemporaryDirectory() as directory:
            persistent = EndgameValidationSession(Path(directory) / 'spoof.db')
            for session in (exhausted_preview(), persistent):
                with self.subTest(adapter=type(session).__name__), preview(session) as call:
                    state = call()
                    command = {'action': 'control', 'mode': 'assist'}
                    if 'frontier' in state:
                        command.update(revision=state['revision'], request_id='spoof-result')
                    for forged in ({'winner': 'human'}, {'reason': 'objective_captured'},
                                   {'result': {'winner': 'human', 'reason': 'objective_captured', 'tick': 0}}):
                        self.rejected(call, {**command, **forged})
                    self.assertIsNone(call()['result'])

    def test_version8_http_does_not_acquire_new_endgame_rules(self):
        session = exhausted_preview(8)
        with preview(session) as call:
            self.assertNotIn('result', call())
            for _ in range(3):
                session.step()
            self.assertIsNone(call()['winner'])
            self.assertEqual(call()['tick'], 3)
            self.assertNotIn('result', call())


if __name__ == '__main__':
    unittest.main()
