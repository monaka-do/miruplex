"""A3 regression controls for thumbnail ownership and image validation on layout stops."""
import json
import subprocess
import sys

from formats import require, unpack
from rich import Q, controls, distinct, pack


def main(office):
    def read(parts):
        result = subprocess.run([office], input=pack(parts), stdout=subprocess.PIPE,
                                check=True, timeout=15)
        return json.loads(result.stdout)

    base = unpack(distinct(controls()[0][Q][0]))
    require(read(base)['status'] == 'strict', 'control')
    duplicate = base.copy()
    duplicate['docProps/dup.jpeg'] = base['docProps/thumbnail.jpeg']
    duplicate['_rels/.rels'] = base['_rels/.rels'].replace(
        b'</Relationships>',
        b'<Relationship Id="rIdExtra" Type="http://schemas.openxmlformats.org/'
        b'package/2006/relationships/metadata/thumbnail" Target="docProps/dup.jpeg"/></Relationships>')
    rejected = read(duplicate)
    require((rejected.get('stage'), rejected['status']) == ('Opc', 'invalid'), 'duplicate thumbnail')

    short = base.copy()
    short['word/document.xml'] = base['word/document.xml'].replace(b'w:h="16838"', b'w:h="3000"')
    stopped = read(short)
    require((stopped.get('stage'), stopped['status']) == ('Layout', 'unsupported'), 'layout stop')
    image = 'word/media/image1.png'
    short[image] = short[image][:-12]  # Remove the entire IEND chunk, keeping the ZIP CRC valid.
    rejected = read(short)
    require((rejected.get('stage'), rejected['status'], rejected.get('part')) ==
            ('Structure', 'invalid', list(short).index(image)+1), 'corrupt picture despite layout stop')
    print('A3 native controls: strict, duplicate thumbnail, layout stop, missing IEND passed')


if __name__ == '__main__':
    main(sys.argv[1])
