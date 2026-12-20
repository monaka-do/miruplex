"""Rebuild-only D1 regressions. Keep synthetic input separate from the legacy viewer."""
from pathlib import Path
import subprocess
import sys
import unittest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0,str(ROOT/'tests/rebuild'))
from formats import PROFILES, p, run, table, unpack, word


class WordPackage(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        subprocess.run(['cargo','build','--locked','--manifest-path','src/rebuild/Cargo.toml',
                        '--target-dir','target/rebuild-vertical','--example','office'],cwd=ROOT,check=True)

    def test_revisions_controls_and_visibility(self):
        for profile in PROFILES:
            docs=table('d')[profile]
            def verify(source,path,before,after,status):
                data=word(profile,docs[source])
                files=unpack(data)
                part='word/'+path+'.xml'
                self.assertIn(before,files[part])
                files[part]=files[part].replace(before,after)
                got=run(p.pack(files))
                self.assertEqual(got['status'],status)
                if status=='strict':
                    self.assertEqual([i['text'] for i in got['pages'][0]['items']],['前'])
                else:
                    self.assertNotIn('pages',got)
                self.assertEqual(run(data)['status'],'strict')
            verify('levels','styles',b'Base',b'','strict')
            verify('revision','document',b'w:delText',b'w:t','invalid')
            verify('cell','document',b'</w:sdtContent>',
                   b'<w:tc><w:p/></w:tc></w:sdtContent>','unsupported')
            verify('direct','document',b'<w:vanish/>',b'<w:vanish w:val=" off "/>','invalid')
