"""Versioned outcomes and one frozen SQLite settlement per real final tick.

Named fixtures prepare economic exhaustion or the last capture/combat tick.
The authoritative Operation/Frontier scheduler determines every tested outcome;
the tests never write a winner or a completed report to manufacture success.
"""
import copy
from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
import sqlite3
import tempfile
import unittest

from pulsarark_lab.battle_state import decode, encode
from pulsarark_lab.frontier import MAX_BATTLE_TICKS
from pulsarark_lab.planetary_operations import Operation
from tools.frontier_demo import FrontierDemoSession, GALAXY, PLAYER


def exhausted_operation():
    op=Operation(ruleset=9)
    op.credits={side:20 for side in op.credits}
    op.deposits={pos:0 for pos in op.deposits}
    return op


def capture_operation():
    op=exhausted_operation()
    op.tick=14
    uid=op._add('human','scout',op.objective)
    op.entities[uid].ready=0
    op.command('human',uid,'hold',None)
    op.capture['human']=14
    return op


def headquarters_operation(mutual=False):
    op=exhausted_operation()
    hq={entity.side:entity for entity in op.entities.values() if entity.kind=='hq'}
    sides=('human','android') if mutual else ('human',)
    for side in sides:
        enemy='android' if side=='human' else 'human'
        hq[enemy].hp=1
        pos=(20,21) if side=='human' else (3,1)
        uid=op._add(side,'warden',pos)
        op.entities[uid].ready=0
        op.command(side,uid,'attack',hq[enemy].id)
    return op


class EndgameCheckpoint023Tests(unittest.TestCase):
    def test_active_and_all_terminal_reasons_roundtrip_without_losing_final_tick(self):
        fixtures=((exhausted_operation,'economic_stalemate'),
                  (capture_operation,'objective_captured'),
                  (headquarters_operation,'hq_destroyed'),
                  (lambda:headquarters_operation(True),'mutual_destruction'))
        for factory,reason in fixtures:
            with self.subTest(reason=reason):
                op=factory()
                saved=encode(op)
                other=decode(saved)
                self.assertEqual(encode(other),saved)
                self.assertIsNone(other.view('human')['result'])
                op.step();other.step()
                self.assertEqual(encode(op),encode(other))
                self.assertEqual(op.outcome_reason,reason)
                self.assertEqual(op.finished_tick,op.tick)
                final=encode(op)
                restored=decode(final)
                self.assertEqual(encode(restored),final)
                self.assertEqual(restored.view('human')['result'],op.view('human')['result'])
                restored.step()
                self.assertEqual(encode(restored),final)

    def test_incomplete_or_conflicting_outcome_fields_are_rejected(self):
        active=json.loads(encode(exhausted_operation()))
        for field in ('outcome_reason','finished_tick'):
            bad=copy.deepcopy(active);del bad[field]
            with self.subTest(missing=field),self.assertRaises(ValueError):decode(json.dumps(bad))
        op=exhausted_operation();op.step();terminal=json.loads(encode(op))
        changes=({'outcome_reason':None}, {'outcome_reason':'safety_tick_limit'},
                 {'outcome_reason':[]}, {'finished_tick':None}, {'finished_tick':True},
                 {'finished_tick':op.tick+1}, {'winner':'human'},
                 {'outcome_reason':'mutual_destruction'}, {'outcome_reason':'objective_captured'})
        for change in changes:
            with self.subTest(change=change),self.assertRaises(ValueError):
                decode(json.dumps({**terminal,**change}))
        for change in ({'outcome_reason':'economic_stalemate'}, {'finished_tick':0}):
            with self.subTest(active_change=change),self.assertRaises(ValueError):
                decode(json.dumps({**active,**change}))

    def test_legacy_formats_reject_new_fields_and_keep_their_original_shape(self):
        for version in (1,2,3,4,5,6,8):
            with self.subTest(version=version):
                op=Operation(ruleset=version)
                saved=encode(op)
                data=json.loads(saved)
                self.assertNotIn('outcome_reason',data)
                self.assertNotIn('finished_tick',data)
                self.assertNotIn('result',op.view('human'))
                self.assertEqual(encode(decode(saved)),saved)
                for field in ('outcome_reason','finished_tick'):
                    with self.subTest(field=field),self.assertRaisesRegex(ValueError,'legacy'):
                        decode(json.dumps({**data,field:None}))


class PersistentEndgame023Tests(unittest.TestCase):
    def setUp(self):
        directory=tempfile.TemporaryDirectory();self.addCleanup(directory.cleanup)
        self.path=Path(directory.name)/'endgame.db'
        self.session=FrontierDemoSession(self.path,ruleset=9)
        self.install(exhausted_operation())

    def install(self,op):
        with self.session.e.transaction() as db:
            db.execute('UPDATE frontier_battles SET tick=?,snapshot=? WHERE id=?',
                       (op.tick,encode(op),self.session.battle))

    def checkpoint(self):
        with self.session.e.transaction() as db:
            return db.execute('SELECT snapshot FROM frontier_battles WHERE id=?',
                              (self.session.battle,)).fetchone()[0]

    def settlement_state(self):
        """Only rows affected by this battle, for exact rollback/retry comparisons."""
        with self.session.e.transaction() as db:
            battle=db.execute('SELECT * FROM frontier_battles WHERE id=?',(self.session.battle,)).fetchall()
            body=battle[0][3]
            return {
                'battle':battle,
                'result':db.execute('SELECT * FROM frontier_battle_results').fetchall(),
                'site':db.execute('SELECT owner,revision FROM frontier_sites WHERE galaxy=? AND body=?',
                                  (GALAXY,body)).fetchall(),
                'relations':db.execute('SELECT * FROM frontier_relations ORDER BY galaxy,human,android').fetchall(),
                'history':db.execute('SELECT * FROM frontier_history ORDER BY id').fetchall(),
                'balances':db.execute('SELECT * FROM balances ORDER BY owner,resource').fetchall(),
            }

    def test_economic_draw_settles_once_without_capture_or_campaign_reward(self):
        before=self.session.state()
        self.assertIsNone(before['result'])
        with self.session.e.transaction() as db:
            own=db.execute('SELECT body FROM frontier_sites WHERE galaxy=? AND owner=? LIMIT 1',
                           (GALAXY,PLAYER)).fetchone()[0]
        self.session.f.begin_campaign(GALAXY,PLAYER,own)
        # Isolate the already accepted operations route; settlement must not
        # synthesize its required battle_won event or unlock its claim.
        with self.session.e.transaction() as db:
            cursor=db.execute('SELECT coalesce(max(id),0) FROM frontier_history').fetchone()[0]
            db.execute("UPDATE frontier_campaigns SET stage='route',route='operations',cursor=?",
                       (cursor,))
        snapshot_before=self.settlement_state()
        self.session.step()
        final=self.session.state()
        self.assertEqual(final['state'],'draw')
        self.assertEqual(final['winner'],'draw')
        self.assertEqual(final['frontier'],before['frontier'])
        self.assertEqual(final['result'],{'state':'draw','winner':'draw','reason':'economic_stalemate',
                         'tick':1,'owner_before':before['frontier']['owner'],
                         'owner_after':before['frontier']['owner']})
        after=self.settlement_state()
        self.assertEqual(after['site'],snapshot_before['site'])
        self.assertEqual(after['balances'],snapshot_before['balances'])
        with self.assertRaisesRegex(ValueError,'incomplete'):
            self.session.f.advance_campaign(GALAXY,PLAYER,'advance-after-draw','continue')
        with self.assertRaises(ValueError):
            self.session.f.advance_campaign(GALAXY,PLAYER,'claim-after-draw','claim')
        self.assertEqual(self.session.f.campaign_view(GALAXY,PLAYER)['stage'],'route')
        self.session.step()
        self.assertEqual(self.session.f.advance_battle(self.session.battle,0),'draw')
        self.assertEqual(self.session.f.advance_battle(self.session.battle,1),'draw')
        self.assertEqual(self.session.state(),final)
        self.assertEqual(self.settlement_state(),after)
        events=[row[4] for row in after['history']]
        self.assertEqual(events.count('battle_draw'),1)
        self.assertNotIn('battle_won',events)
        detail=json.loads(next(row[6] for row in after['history'] if row[4]=='battle_draw'))
        self.assertEqual(detail,{'battle':self.session.battle,'reason':'economic_stalemate'})

    def test_concurrent_final_ticks_commit_one_result_event_and_relation_change(self):
        before=self.settlement_state()
        with ThreadPoolExecutor(max_workers=4) as pool:
            states=list(pool.map(lambda _:self.session.f.advance_battle(self.session.battle,0),range(8)))
        self.assertEqual(states,['draw']*8)
        final=self.session.state()
        self.assertEqual((final['tick'],final['revision']),(1,1))
        after=self.settlement_state()
        self.assertEqual(len(after['result']),1)
        self.assertEqual(sum(row[4]=='battle_draw' for row in after['history']),1)
        defender=before['battle'][0][4]
        old=next((row[3] for row in before['relations'] if row[2]==defender),0)
        new=next(row[3] for row in after['relations'] if row[2]==defender)
        self.assertEqual(new,max(-100,old-20))

    def test_report_or_checkpoint_write_failure_rolls_back_the_whole_settlement(self):
        for table,operation in (('frontier_battle_results','INSERT'),('frontier_battles','UPDATE')):
            with self.subTest(table=table):
                before=self.settlement_state()
                with self.session.e.transaction() as db:
                    db.execute(f"CREATE TRIGGER fail_final_write BEFORE {operation} ON {table} "
                               "BEGIN SELECT RAISE(ABORT,'final write unavailable'); END")
                with self.assertRaises(sqlite3.IntegrityError):self.session.step()
                self.assertEqual(self.settlement_state(),before)
                self.assertIsNone(self.session.state()['result'])
                with self.session.e.transaction() as db:db.execute('DROP TRIGGER fail_final_write')
        self.session.step()
        self.assertEqual(self.session.state()['result']['reason'],'economic_stalemate')

    def test_result_survives_resume_and_remains_frozen_after_later_ownership_change(self):
        self.session.step()
        final=self.session.state()
        before=self.settlement_state()
        resumed=FrontierDemoSession(self.path,resume=True)
        self.assertEqual(resumed.state(),final)
        self.assertEqual(self.settlement_state(),before)
        with self.session.e.transaction() as db:
            db.execute('UPDATE frontier_sites SET owner=?,revision=revision+1 WHERE galaxy=? AND body=?',
                       (PLAYER,GALAXY,final['frontier']['body']))
        current=resumed.state()
        self.assertEqual(current['frontier']['owner'],PLAYER)
        self.assertEqual(current['result'],final['result'])
        saved=self.settlement_state()
        for _ in range(3):self.assertEqual(resumed.state(),current)
        resumed.step()
        self.assertEqual(self.settlement_state(),saved)
        self.assertEqual(FrontierDemoSession(self.path,resume=True).state(),current)
        before_bytes=self.path.read_bytes()
        with self.assertRaisesRegex(ValueError,'cannot change'):
            FrontierDemoSession(self.path,resume=True,ruleset=8)
        self.assertEqual(self.path.read_bytes(),before_bytes)

    def test_timeout_is_an_explicit_safety_limit_and_not_an_economic_draw(self):
        op=exhausted_operation();op.tick=MAX_BATTLE_TICKS-1
        uid=op._add('human','scout',(7,7));op.entities[uid].ready=0
        op.command('human',uid,'hold',None)
        self.install(op)
        before=self.session.state()
        self.session.step()
        final=self.session.state()
        self.assertEqual(final['state'],'timeout')
        self.assertIsNone(final['winner'])
        self.assertEqual(final['result'],{'state':'timeout','winner':None,'reason':'safety_tick_limit',
                         'tick':MAX_BATTLE_TICKS,'owner_before':before['frontier']['owner'],
                         'owner_after':before['frontier']['owner']})
        saved=decode(self.checkpoint())
        self.assertIsNone(saved.outcome_reason)
        self.assertIsNone(saved.finished_tick)
        self.assertIsNone(saved.view('human')['result'])
        self.assertEqual(FrontierDemoSession(self.path,resume=True).state(),final)
        self.session.step();self.assertEqual(self.session.state(),final)

    def test_capture_records_actual_owner_transition_and_old_fence_still_rolls_back(self):
        self.install(capture_operation())
        before=self.session.state()
        with self.session.e.transaction() as db:
            db.execute('UPDATE frontier_sites SET revision=revision+1 WHERE galaxy=? AND body=?',
                       (GALAXY,before['frontier']['body']))
        fenced=self.settlement_state()
        with self.assertRaisesRegex(ValueError,'ownership conflict'):self.session.step()
        self.assertEqual(self.settlement_state(),fenced)
        with self.session.e.transaction() as db:
            db.execute('UPDATE frontier_sites SET revision=revision-1 WHERE galaxy=? AND body=?',
                       (GALAXY,before['frontier']['body']))
        self.session.step()
        final=self.session.state()
        self.assertEqual(final['state'],'won')
        self.assertEqual(final['result'],{'state':'won','winner':'human','reason':'objective_captured',
                         'tick':15,'owner_before':before['frontier']['owner'],'owner_after':PLAYER})
        self.assertEqual(final['frontier']['owner'],PLAYER)

    def test_accepted_request_can_retry_after_draw_but_new_or_conflicting_requests_cannot(self):
        request={'action':'control','mode':'manual','request_id':'accepted-before-final','revision':0}
        self.session.action(request)
        self.session.step()
        final=self.session.state();before=self.settlement_state()
        self.assertEqual(self.session.action(request),final)
        with self.assertRaisesRegex(ValueError,'conflict'):
            self.session.action({**request,'mode':'assist'})
        with self.assertRaisesRegex(ValueError,'stale'):
            self.session.action({**request,'request_id':'new-after-final','revision':final['revision']})
        self.assertEqual(self.settlement_state(),before)

    def test_missing_or_conflicting_report_is_rejected_without_reconstructing_it(self):
        self.session.step()
        report=self.session.state()['result']
        with self.session.e.transaction() as db:
            db.execute('DELETE FROM frontier_battle_results WHERE battle=?',(self.session.battle,))
        with self.assertRaisesRegex(ValueError,'missing saved battle result'):self.session.state()
        self.assertEqual(self.settlement_state()['result'],[])
        with self.session.e.transaction() as db:
            db.execute('INSERT INTO frontier_battle_results VALUES(?,?)',
                       (self.session.battle,json.dumps({**report,'owner_after':PLAYER})))
        with self.assertRaisesRegex(ValueError,'invalid saved battle result'):self.session.state()


if __name__=='__main__':unittest.main()
