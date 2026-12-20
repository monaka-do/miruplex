"""ECMA-376 第5版の合成部品用部分文法を生成する。

python3 tools/rebuild/schema.py path/to/ECMA-376 > src/rebuild/src/schema.rs
指定した局所要素だけをたどる。未対応の要素の遷移は消すが、空遷移には
変換しない。未対応の属性も省略による必須条件の緩和を認めない。
"""
from collections import defaultdict
from hashlib import sha256
from itertools import count
from json import dumps, loads
from pathlib import Path
import sys
from xml.etree import ElementTree as ET

if not __debug__:
    raise RuntimeError("XSD 検証に assert が必要です。Python の最適化を解除してください。")

HASHES = loads((Path(__file__).resolve().parents[2] / 'docs/rebuild/xsd-sha256.json').read_text())
FILES = dict(w='wml', x='sml', p='pml', a='dml-main',
             s='shared-commonSimpleTypes', m='shared-math', r='shared-relationshipReference')
ROOTS = dict(Document='w:document', Worksheet='x:worksheet', Slide='p:sld', Layout='p:sldLayout',
             Master='p:sldMaster', Theme='a:theme')
ELEMENTS = {
    'w': 'body tbl tblPr tblGrid gridCol tr tc tcPr gridSpan p r t',
    'x': 'sheetData row c v',
    'p': 'cSld spTree nvGrpSpPr cNvPr cNvGrpSpPr nvPr grpSpPr sp nvSpPr cNvSpPr ph spPr txBody',
    'a': 'xfrm off ext chOff chExt prstGeom avLst solidFill noFill srgbClr bodyPr p r t',
}
# H1: 拡張は親型を限定。特に図形の ln・effectLst と、Theme 内の
# schemeClr 再参照・線の装飾・noFill 以外のスタイルは対象に含めない。
CHILDREN = {
    'p:CT_Slide': 'p:cSld p:clrMapOvr',
    'p:CT_SlideLayout': 'p:cSld p:clrMapOvr',
    'p:CT_SlideMaster': 'p:cSld p:clrMap p:sldLayoutIdLst',
    'p:CT_SlideLayoutIdList': 'p:sldLayoutId',
    'a:CT_ColorMappingOverride': 'a:masterClrMapping a:overrideClrMapping',
    'a:CT_SolidColorFillProperties': 'a:srgbClr a:schemeClr',
    'a:CT_OfficeStyleSheet': 'a:themeElements',
    'a:CT_BaseStyles': 'a:clrScheme a:fontScheme a:fmtScheme',
    'a:CT_ColorScheme': ('a:dk1 a:lt1 a:dk2 a:lt2 a:accent1 a:accent2 a:accent3 '
                         'a:accent4 a:accent5 a:accent6 a:hlink a:folHlink'),
    'a:CT_Color': 'a:srgbClr',
    'a:CT_FontScheme': 'a:majorFont a:minorFont',
    'a:CT_FontCollection': 'a:latin a:ea a:cs',
    'a:CT_StyleMatrix': 'a:fillStyleLst a:lnStyleLst a:effectStyleLst a:bgFillStyleLst',
    'a:CT_FillStyleList': 'a:noFill',
    'a:CT_BackgroundFillStyleList': 'a:noFill',
    'a:CT_LineStyleList': 'a:ln',
    'a:CT_LineProperties': '',
    'a:CT_EffectStyleList': 'a:effectStyle',
    'a:CT_EffectStyleItem': 'a:effectLst',
}
# この2型では必須属性だけに限定し、任意属性の使用時は未対応で停止する。
REQUIRED_ONLY = {'a:CT_TextFont', 'a:CT_LineProperties'}
BOUNDS = {
    'xsd:unsignedLong': (0, 2**64-1), 'xsd:unsignedInt': (0, 2**32-1),
    'xsd:unsignedByte': (0, 255), 'xsd:long': (-2**63, 2**63-1), 'xsd:int': (-2**31, 2**31-1),
}


def qname(ns, name):
    return name if ':' in name else ns + ':' + name


def tag(node):
    return node.tag.split('}')[1]


def array(items):
    return '&[' + ', '.join(items) + ']'


def boolean(value):
    return str(value).lower()


class Vocabulary:
    def __init__(self, folder):
        self.docs = {}
        self.types = []
        for ns, file in FILES.items():
            data = (folder / (file + '.xsd')).read_bytes()
            key = f'{folder.name}/{file}.xsd'
            if sha256(data).hexdigest() != HASHES[key]:
                raise ValueError(f'XSD SHA256 mismatch: {key}')
            print(f'// {key} SHA256 {HASHES[key]}')
            root = ET.fromstring(data)
            assert root.get('elementFormDefault') == 'qualified'
            self.docs[ns] = root

    def lookup(self, kind, name):
        ns, local = name.split(':')
        result = self.docs[ns].find(f'{{*}}{kind}[@name="{local}"]')
        assert result is not None, (kind, name)
        return result

    def register(self, ns, node):
        ty = qname(ns, node.attrib['type'])
        if ty not in self.types:
            self.types.append(ty)
        return ty

    def bounds(self, ty):
        if ty in BOUNDS:
            return BOUNDS[ty]
        r, = self.lookup('simpleType', ty)
        lo, hi = self.bounds(qname(ty.split(':')[0], r.attrib['base']))
        for f in r:
            if tag(f) == 'minInclusive':
                lo = max(lo, int(f.attrib['value']))
            elif tag(f) == 'maxInclusive':
                hi = min(hi, int(f.attrib['value']))
            else:
                raise ValueError(ty)
        return lo, hi

    def scalar(self, ty):
        if ty in BOUNDS:
            lo, hi = BOUNDS[ty]
            return f'Range({lo}, {hi})'
        if ty.startswith('xsd:'):
            return {'xsd:string': 'StringValue', 'xsd:boolean': 'Boolean',
                    'xsd:integer': 'Integer', 'xsd:double': 'Double'}[ty]
        ns = ty.split(':')[0]
        r, = self.lookup('simpleType', ty)
        if tag(r) == 'union':
            numeric, measure = [qname(ns, v) for v in r.attrib['memberTypes'].split()]
            lo, hi = self.bounds(numeric)
            signed = measure == 's:ST_UniversalMeasure'
            assert signed or measure == 's:ST_PositiveUniversalMeasure'
            pattern = self.lookup('simpleType', measure)[0][0].attrib['value']
            assert pattern == ('-?' if signed else '') + r'[0-9]+(\.[0-9]+)?(mm|cm|in|pt|pc|pi)'
            return f'Measure({lo}, {hi}, {boolean(signed)})'
        if tag(r) == 'list':
            assert self.scalar(qname(ns, r.attrib['itemType'])) == 'StringValue'
            return 'StringList'
        assert tag(r) == 'restriction'
        base = qname(ns, r.attrib['base'])
        if not len(r):
            return self.scalar(base)
        if base == 'xsd:hexBinary':
            assert len(r) == 1 and tag(r[0]) == 'length'
            return f'Hex({int(r[0].attrib["value"]) * 2})'
        if base in ('xsd:string', 'xsd:token'):
            assert all(tag(f) == 'enumeration' and ' ' not in f.attrib['value'] for f in r)
            values = ' '.join(f.attrib['value'] for f in r)
            return f'Enum({dumps(values)}, {boolean(base == "xsd:token")})'
        lo, hi = self.bounds(ty)
        return f'Range({lo}, {hi})'


class Model:
    def __init__(self, vocab, ty):
        self.vocab = vocab
        self.owner = ty
        self.next = count(2).__next__
        self.edges = defaultdict(list)
        self.excluded = set()
        self.attrs = {}
        self.content = 'Empty'
        if ty.startswith('xsd:') or ':ST_' in ty:
            assert vocab.scalar(ty) == 'StringValue'
            self.content = 'Text'
            self.edges[0].append((None, 1))
        else:
            self.expand(ty.split(':')[0], vocab.lookup('complexType', ty), 0, 1)

    def attribute(self, ns, node):
        if tag(node) == 'attributeGroup':
            ref = qname(ns, node.attrib['ref'])
            for a in self.vocab.lookup('attributeGroup', ref):
                self.attribute(ref.split(':')[0], a)
            return
        assert tag(node) == 'attribute' and 'fixed' not in node.attrib
        required = node.get('use') == 'required'
        if 'ref' in node.attrib:
            ref = node.attrib['ref']
            if ref == 'xml:space':
                assert not required
                self.excluded.add('xml:space')
                return
            assert ref == 'r:id' and required
            node = self.vocab.lookup('attribute', ref)
            prefix = ns = ref.split(':')[0]
        else:
            prefix = ns if self.vocab.docs[ns].get('attributeFormDefault') == 'qualified' else ''
        name = node.attrib['name']
        assert 'form' not in node.attrib and (prefix, name) not in self.attrs
        if self.owner in REQUIRED_ONLY and not required:
            assert not prefix
            self.excluded.add(':' + name)
            return
        ty = qname(ns, node.attrib['type'])
        default = 'Some(' + dumps(node.attrib['default']) + ')' if 'default' in node.attrib else 'None'
        self.attrs[prefix, name] = (f'Attr("{prefix}", "{name}", "{ty}", {boolean(required)}, '
                                    f'{default}, {self.vocab.scalar(ty)})')

    def expand(self, ns, node, start, end):
        """Thompson 構成。各粒子の反復は兄弟へ戻る辺を作らない。"""
        minimum = int(node.get('minOccurs', '1'))
        assert minimum in (0, 1, 3)
        # 最後の1回だけをループさせ、必須の先頭2回は別々の状態に展開。
        if minimum > 1:
            assert node.get('maxOccurs') == 'unbounded'
            for _ in range(minimum - 1):
                mid = self.next()
                self.once(ns, node, start, mid)
                start = mid
        assert node.get('maxOccurs', '1') in ('1', 'unbounded')
        if node.get('minOccurs') == '0':
            self.edges[start].append((None, end))
        if node.get('maxOccurs') == 'unbounded':
            left, right = self.next(), self.next()
            self.edges[start].append((None, left))
            self.edges[right].extend([(None, end), (None, left)])
            start, end = left, right
        self.once(ns, node, start, end)

    def once(self, ns, node, start, end):
        kind = tag(node)
        if kind == 'element':
            self.content = 'Elements'
            assert 'form' not in node.attrib
            name = qname(ns, node.attrib.get('ref') or node.attrib['name'])
            prefix, local = name.split(':')
            allowed = (name in CHILDREN[self.owner].split() if self.owner in CHILDREN
                       else local in ELEMENTS.get(prefix, '').split())
            if not allowed:
                self.excluded.add(name)
                return
            el = self.vocab.lookup('element', name) if 'ref' in node.attrib else node
            self.edges[start].append(((prefix, local, self.vocab.register(prefix, el)), end))
        elif kind == 'choice':
            for child in node:
                self.expand(ns, child, start, end)
        elif kind == 'group' and 'ref' in node.attrib:
            ref = qname(ns, node.attrib['ref'])
            self.expand(ref.split(':')[0], self.vocab.lookup('group', ref), start, end)
        else:
            assert kind in ('sequence', 'complexType', 'complexContent', 'simpleContent',
                            'extension', 'group'), kind
            if kind == 'extension':
                base = qname(ns, node.attrib['base'])
                if ':ST_' in base:
                    assert self.vocab.scalar(base) == 'StringValue'
                    self.content = 'Text'
                else:
                    mid = self.next()
                    self.expand(base.split(':')[0], self.vocab.lookup('complexType', base), start, mid)
                    start = mid
            for child in node:
                if tag(child) in ('attribute', 'attributeGroup'):
                    self.attribute(ns, child)
                else:
                    mid = self.next()
                    self.expand(ns, child, start, mid)
                    start = mid
            self.edges[start].append((None, end))

    def closure(self, points):
        stack = list(points)
        seen = set(stack)
        while stack:
            for label, end in self.edges[stack.pop()]:
                if label is None and end not in seen:
                    seen.add(end)
                    stack.append(end)
        return frozenset(seen)

    def compile(self):
        states = [self.closure([0])]
        result = []
        names = {}
        for state in states:
            by_label = defaultdict(set)
            for start in state:
                for label, end in self.edges[start]:
                    if label is not None:
                        by_label[label].add(end)
            steps = []
            for (ns, local, ty), ends in sorted(by_label.items()):
                assert names.setdefault(local, (ns, ty)) == (ns, ty)
                target = self.closure(ends)
                if target not in states:
                    states.append(target)
                steps.append(f'Step("{ns}", "{local}", "{ty}", {states.index(target)})')
            result.append(f'State({boolean(1 in state)}, {array(steps)})')
        omitted = dumps(' '.join(sorted(self.excluded)))
        return (f'Rule({self.content}, {omitted},\n'
                f'            {array(self.attrs.values())},\n            {array(result)})')


def emit(name, signature, cases):
    print(f'\n#[rustfmt::skip]\npub(crate) fn {name}(profile: Profile, {signature} {{')
    print('    match (profile, key) {')
    for key, (strict, trans) in cases.items():
        if strict == trans:
            print(f'        (_, {key}) => {strict},')
        else:
            print(f'        (Profile::Strict, {key}) => {strict},')
            print(f'        (Profile::Transitional, {key}) => {trans},')
    if name != 'root':
        print('        _ => unreachable!("generated schema key"),')
    print('    }\n}')


def main(directory):
    print('//! 自動生成。生成対象と手順は tools/rebuild/schema.py。')
    namespaces, roots, rules = defaultdict(list), defaultdict(list), defaultdict(list)
    for profile in ('Strict', 'Transitional'):
        v = Vocabulary(Path(directory) / ('OfficeOpenXML-XMLSchema-' + profile))
        for ns, doc in v.docs.items():
            namespaces[dumps(ns)].append(dumps(doc.attrib['targetNamespace']))
        for role, name in ROOTS.items():
            ns, local = name.split(':')
            ty = v.register(ns, v.lookup('element', name))
            roots['Role::' + role].append(f'("{ns}", "{local}", "{ty}")')
        for ty in v.types:
            rules[dumps(ty)].append('&' + Model(v, ty).compile())
    print('use crate::structure::{Attr, Content::*, Rule, Scalar::*, State, Step};')
    print('use crate::{Profile, Role};')
    emit('uri', "key: &str) -> &'static str", namespaces)
    emit('root', "key: Role) -> (&'static str, &'static str, &'static str)", roots)
    emit('rule', "key: &str) -> &'static Rule", rules)


if __name__ == '__main__':
    main(sys.argv[1])
