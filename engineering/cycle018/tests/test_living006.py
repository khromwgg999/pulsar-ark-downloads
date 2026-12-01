import unittest,tempfile
from pathlib import Path
from pulsarark_lab.living_world import populate,advance
from pulsarark_lab.body_materials import material_for,PALETTES
from pulsarark_lab.quests import Quests
from pulsarark_lab.economy import Economy
from pulsarark_lab.planet_rts import Battle
class Living(unittest.TestCase):
    def test_population(self):
        a=populate('world');self.assertEqual(a,populate('world'));self.assertEqual(len({x.id for x in a}),12)
    def test_progress(self):
        for a in populate('world'):
            for i in range(500): a,action=advance(a)
            self.assertEqual(a.turn,500);self.assertGreater(a.tech,0);self.assertLessEqual(a.colonies,20);self.assertLessEqual(a.fleet,100)
    def test_materials(self):
        for family in PALETTES:
            a=material_for('body',family);self.assertEqual(a,material_for('body',family));self.assertNotEqual(a.id,material_for('other',family).id)
        self.assertEqual(len({material_for(str(i),'rocky').id for i in range(1000)}),1000)
    def test_bad_material(self):
        with self.assertRaises(ValueError): material_for('x','unknown')
    def test_quests(self):
        with tempfile.TemporaryDirectory() as d:
            e=Economy(Path(d)/'db');q=Quests(e);q.assign('p','q','scan',2,100)
            with self.assertRaises(ValueError): q.claim('p','q')
            self.assertTrue(q.record('p','1','scan'));self.assertFalse(q.record('p','1','scan'))
            with self.assertRaises(ValueError): q.record('p','1','trade')
            q.record('p','2','trade');q.record('p','3','scan');self.assertTrue(q.claim('p','q'));self.assertFalse(q.claim('p','q'));self.assertEqual(e.balance('p','credits'),100)
    def test_battle(self):
        b=Battle();b.spawn('human','a',0,0);b.spawn('android','b',3,0)
        with self.assertRaises(ValueError): b.move('android','a',1,0)
        with self.assertRaises(ValueError): b.move('human','a',4,0)
        b.move('human','a',1,0)
        for i in range(5): b.attack('human','a','b')
        self.assertNotIn('b',b.units);self.assertEqual(b.credits['human'],75)
        b.step();self.assertEqual(b.credits['human'],77)
