"""Paid production, combat and fog must use each faction's real values.

The small trusted fixtures isolate combat and proof boundaries; large-map HTTP
tests use ordinary accepted build/train commands and never grant free units.
"""
import json
from pathlib import Path
import tempfile
import unittest
from urllib.error import HTTPError

from pulsarark_lab import planetary_autopilot, planetary_factions as factions, planetary_recon
from pulsarark_lab.battle_state import encode, decode
from pulsarark_lab.planetary_operations import Operation, UNITS
from pulsarark_lab.frontier import battle_tick_limit
from tests.test_rts_preview019 import preview, build_base, own
from tools.operation_demo import DemoSession
from tools.frontier_demo import FrontierDemoSession


def operation(faction,enemy='ark'):
    return Operation(ruleset=10,factions={'human':faction,'android':enemy})


def completed_base(op,side='human'):
    """Purchase the ordinary chain through the production API."""
    ids={}
    for kind,pos,duration in (('generator',(0,1),2),('refinery',(0,3),3),('factory',(3,0),4)):
        ids[kind]=op.build(side,kind,pos)
        for _ in range(duration):op.step()
    return ids


class Faction024Tests(unittest.TestCase):
    def test_all_five_complete_paid_chains_use_actual_prices_hp_and_queue_times(self):
        for faction in factions.FACTION_IDS:
            with self.subTest(faction=faction):
                op=operation(faction);op.credits['human']=1200
                ids=completed_base(op)
                cost=sum(op.building_values('human',kind)[0] for kind in ids)
                self.assertEqual(op.credits['human'],1200-cost)
                for kind,uid in ids.items():
                    self.assertEqual(op.entities[uid].hp,op.building_values('human',kind)[1])
                # Queue different roles, including the slow Meridian siege machine.
                for kind in UNITS:
                    op.train('human',ids['factory'],kind)
                self.assertEqual(op.credits['human'],1200-cost-sum(op.unit_values('human',kind)[0] for kind in UNITS))
                self.assertEqual(op.queues[ids['factory']],[[kind,op.unit_values('human',kind)[6]] for kind in UNITS])
                op=decode(encode(op))
                for _ in range(sum(op.unit_values('human',kind)[6] for kind in UNITS)+4):op.step()
                for kind in UNITS:
                    units=[e for e in op.entities.values() if e.kind==kind and e.side=='human']
                    self.assertEqual(len(units),1)
                    self.assertEqual(units[0].hp,op.unit_values('human',kind)[1])
                chain=op.view('human')['catalogue']['faction_chain']
                self.assertEqual(len(chain['nodes']),8)
                self.assertEqual(len(chain['links']),8)
                roles={node['role'] for node in chain['nodes']}
                self.assertEqual(roles,set(factions.ROLES))
                self.assertTrue(all(node['implemented'] for node in chain['nodes']))

    def test_asymmetry_changes_actual_hit_range_cooldown_and_damage(self):
        # Concord can shoot from four cells; Mycel must spend this tick closing.
        for faction,range_value,expected_damage,cooldown in (('concord',4,30,4),('mycel',2,25,2)):
            with self.subTest(faction=faction):
                op=operation(faction)
                uid=op._add('human','rover',(7,7));target=op._add('android','rover',(11,7))
                for e in (op.entities[uid],op.entities[target]):e.ready=0
                op.command('human',uid,'hold',None)
                hp=op.entities[target].hp;op.step()
                self.assertEqual(op.unit_values('human','rover')[2],range_value)
                self.assertEqual(hp-op.entities[target].hp,expected_damage if range_value==4 else 0)
                if range_value==4:self.assertEqual(op.entities[uid].ready,op.tick+cooldown)
        op=operation('mycel')
        uid=op._add('human','rover',(7,7));target=op._add('android','rover',(9,7))
        op.command('human',uid,'hold',None)
        hp=op.entities[target].hp;op.step()
        self.assertEqual(hp-op.entities[target].hp,25)

    def test_controller_name_does_not_change_same_faction_duel(self):
        for faction in factions.FACTION_IDS:
            op=operation(faction,faction)
            ids=[op._add(side,'rover',pos) for side,pos in (('human',(7,7)),('android',(8,7)))]
            for uid in ids:op.command(op.entities[uid].side,uid,'hold',None)
            expected=op.unit_values('human','rover')[1]-op.attack_damage(op.entities[ids[0]],'rover')
            op.step()
            self.assertEqual([op.entities[uid].hp for uid in ids],[expected,expected])

    def test_extended_sight_and_recon_use_the_same_faction_range(self):
        op=operation('concord')
        scout=op._add('human','scout',(8,8));enemy=op._add('android','scout',(16,8))
        self.assertIn(enemy,op.visible('human'))
        self.assertIn((16,8),planetary_recon.observed_cells(op,'human'))
        planetary_recon.refresh(op)
        self.assertIn(enemy,op.recon_contacts['human'])
        op.entities[enemy].pos=(17,8)
        op.entities[scout].pos=(7,8)
        self.assertNotIn(enemy,op.visible('human'))
        self.assertNotIn((17,8),planetary_recon.observed_cells(op,'human'))
        view=op.view('human')
        self.assertFalse(any(e['id']==enemy for e in view['entities']))
        contact=next(c for c in view['contacts'] if c['id']==enemy)
        self.assertNotIn('faction',contact)
        self.assertNotIn('hp',contact)

    def test_economic_endgame_threshold_uses_each_sides_cheapest_armed_unit(self):
        for faction,cost in (('mycel',24),('frontier',26),('ark',30),('concord',32),('meridian',34)):
            for available,expected in ((cost-1,'draw'),(cost,None)):
                with self.subTest(faction=faction,available=available):
                    op=operation(faction,'meridian')
                    op.deposits={pos:0 for pos in op.deposits}
                    op.credits={'human':available,'android':0};op.step()
                    self.assertEqual(op.winner,expected)

    def test_assist_spends_nothing_and_preserves_player_order_in_all_factions(self):
        for faction in factions.FACTION_IDS:
            op=operation(faction)
            uid=op._add('human','scout',(6,6));op.command('human',uid,'move',(8,7))
            before=op.credits.copy();order=op.entities[uid].order
            planetary_autopilot.apply(op,'assist')
            self.assertEqual(op.credits,before);self.assertEqual(op.entities[uid].order,order)

    def test_legacy_keeps_map_limit_default_and_public_contract(self):
        self.assertEqual(Operation().ruleset,1)
        for version in (1,2,3,4,5,6,8,9):
            with self.assertRaises(ValueError):Operation(65,ruleset=version)
            with self.assertRaises(ValueError):Operation(ruleset=version,factions={'human':'ark','android':'ark'})
            view=Operation(ruleset=version).view('human')
            self.assertNotIn('surface',view);self.assertNotIn('faction',view)
        self.assertEqual(battle_tick_limit(DemoSession(10,size=128).op),2048)
        self.assertEqual(battle_tick_limit(DemoSession(10,size=192).op),3072)
        self.assertEqual(battle_tick_limit(Operation(ruleset=9)),400)


class WorldPreview024Tests(unittest.TestCase):
    def test_large_map_http_purchases_faction_chain_and_rejects_world_overrides(self):
        session=DemoSession(10,size=128,profile='earthlike_valley',faction='frontier',enemy_faction='mycel')
        with preview(session) as call:
            state=call();self.assertEqual(state['size'],128)
            self.assertEqual(state['faction']['id'],'frontier')
            self.assertTrue(all(e['side']=='human' for e in state['entities']))
            factory=build_base(session,call)
            self.assertEqual(call()['credits'],260-32-52-78)
            call({'action':'train','factory':factory,'kind':'rover'})
            for _ in range(3):session.step()
            self.assertEqual(own(call(),'rover')['max_hp'],105)
            for forged in ({'faction':'mycel'},{'factions':{'human':'mycel'}},{'surface':{}},{'map_size':192}):
                before=call()
                with self.assertRaises(HTTPError):call({'action':'control','mode':'assist',**forged})
                self.assertEqual(call(),before)

    def test_persistent_creation_rejects_impossible_profile_before_creating_file(self):
        with tempfile.TemporaryDirectory() as directory:
            path=Path(directory)/'invalid.db'
            with self.assertRaises(ValueError):FrontierDemoSession(path,ruleset=10,profile='ocean_platform')
            self.assertFalse(path.exists())

    def test_standalone_all_six_profiles_and_invalid_legacy_flags(self):
        for profile in ('earthlike_valley','desert_badlands','volcanic_caldera','ice_shelf','ocean_platform','lunar_crater'):
            session=DemoSession(10,profile=profile,size=64,faction='concord')
            self.assertEqual(session.op.surface['profile_id'],profile)
        with self.assertRaises(ValueError):DemoSession(9,size=128)
        with self.assertRaises(ValueError):DemoSession(10,faction='')


if __name__=='__main__':unittest.main()
