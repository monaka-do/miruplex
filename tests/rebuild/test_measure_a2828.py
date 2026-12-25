"""A28-28 synthetic placement and transport contracts."""
import sys
import unittest
from copy import deepcopy
from pathlib import Path
from xml.etree import ElementTree as ET

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'tools/rebuild'))
import a2828

REL = 'http://schemas.openxmlformats.org/officeDocument/2006/relationships'


class Gate(unittest.TestCase):
    def setUp(self):
        self.slide = ET.Element('slide')
        self.names = [f'ppt/media/{n}' for n in range(1,35)]
        self.rels = []
        for i in range(1,5):
            fill = ET.SubElement(ET.SubElement(self.slide,'pic'),'blipFill')
            ET.SubElement(fill,'blip',{'{'+REL+'}embed':f'rId{i}'})
            self.rels.append(ET.Element('Relationship',Id=f'rId{i}',Type=REL+'/image',
                                        Target='../media/30'))

    def valid(self, part=30):
        return a2828.binding(self.slide,self.rels,self.names,part)

    def test_four(self):
        self.assertTrue(self.valid())
        self.slide[1],self.slide[2] = self.slide[2],self.slide[1]
        self.assertFalse(self.valid())

    def test_bad_relation(self):
        for k,v in [('TargetMode','External'),('Target','../media/29'),('Type',REL+'/chart')]:
            with self.subTest(k=k):
                original = deepcopy(self.rels)
                self.rels[-1].set(k,v)
                self.assertFalse(self.valid())
                self.rels = original
        self.rels.append(self.rels[-1])
        self.assertFalse(self.valid())
        del self.rels[-2:]
        self.assertFalse(self.valid())

    def test_background(self):
        self.slide[:] = self.slide[:1]
        self.slide[0].tag = 'bgPr'
        self.rels = self.rels[:1]
        self.rels[0].set('Target','../media/33')
        self.assertTrue(self.valid(33))
        self.slide[0][0][0].set('{'+REL+'}link','rId1')
        self.assertFalse(self.valid(33))
        self.slide.clear()
        self.assertFalse(self.valid(33))

    def test_repeated_same_part_is_charged(self):
        planes = [(None,512,512,None)]*4
        self.assertEqual(a2828.preflight(planes),(4194304,0,1048576,0))
        self.assertEqual(a2828.preflight(planes+[(None,1,1,None)]),(0,0,1048576,1))


if __name__ == '__main__':
    unittest.main()
