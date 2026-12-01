import stat
import tempfile
import unittest
import zipfile
from pathlib import Path
from tools.apk_inspect import inspect_apk, extract_assets, sha256, scan

class APKTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.apk = self.root/'game.apk'
    def make(self, entries):
        with zipfile.ZipFile(self.apk,'w') as z:
            for k,v in entries: z.writestr(k,v)
    def test_inventory(self):
        self.make([('AndroidManifest.xml',b'x'),('lib/arm64-v8a/libgodot_android.so',b'x'),('assets/main.gdc',b'abc'),('assets/world.pck',b'def'),('assets/ui.tscn',b'g')])
        r = inspect_apk(self.apk)
        self.assertEqual(r['asset_count'],3)
        self.assertEqual(r['scripts'],['assets/main.gdc'])
        self.assertEqual(r['packs'],['assets/world.pck'])
        self.assertEqual(r['resource_count'],2)
        self.assertFalse(r['source_restoration_complete'])
        self.assertEqual(r['sha256'],sha256(self.apk))
    def test_extraction_preserves_apk(self):
        self.make([('assets/sub/main.gd','hi'),('lib/a.so','x')])
        h = sha256(self.apk)
        dest = self.root/'export'
        self.assertEqual(extract_assets(self.apk,dest),1)
        self.assertEqual((dest/'assets/sub/main.gd').read_text(),'hi')
        self.assertFalse((dest/'lib').exists())
        self.assertFalse((dest/'.INCOMPLETE_EXTRACTION').exists())
        self.assertEqual(h,sha256(self.apk))
        with self.assertRaises(FileExistsError): extract_assets(self.apk,dest)
    def test_malicious_paths(self):
        for name in ['../evil','assets/../../evil','/etc/passwd','assets/C:bad','assets/CON.txt','assets/a\\b','assets/a/./b','assets/trailing.']:
            with self.subTest(name=name):
                self.make([(name,'x')])
                dest = self.root/'export'
                with self.assertRaises(ValueError): extract_assets(self.apk,dest)
                self.assertFalse(dest.exists())
    def test_case_collision(self):
        self.make([('assets/A.gd','x'),('assets/a.gd','y')])
        with self.assertRaises(ValueError): inspect_apk(self.apk)
    def test_file_dir_collision(self):
        self.make([('assets/a','x'),('assets/a/b','y')])
        with self.assertRaises(ValueError): inspect_apk(self.apk)
    def test_symlink(self):
        zi = zipfile.ZipInfo('assets/link'); zi.create_system=3; zi.external_attr=(stat.S_IFLNK|0o777)<<16
        self.make([(zi,'../x')])
        with self.assertRaises(ValueError): inspect_apk(self.apk)
    def test_no_assets(self):
        self.make([('AndroidManifest.xml','x')])
        with self.assertRaises(ValueError): extract_assets(self.apk,self.root/'export')
