"""Test-only geometric expectations, separate from observations and engine code."""
from pathlib import Path
from hashlib import sha256
from collections import Counter
import json
import subprocess

HERE = Path(__file__).resolve().parent
LATIN = "Liberation Sans"
JP = "Noto Sans CJK JP"
EMOJI = "Noto Color Emoji"


def checked_font(name, bold=False):
    spec = name+(':style=Bold' if bold else '')
    family, path = subprocess.check_output(['fc-match','-f','%{family}\\n%{file}',spec],text=True).splitlines()
    if family != name:
        raise ValueError(f'{name} unavailable')
    return dict(family=name,bold=bold,file=Path(path).name,sha256=sha256(Path(path).read_bytes()).hexdigest())


def cases(letter):
    return json.loads((HERE/(letter+'.json')).read_text())


def expectations():
    for key, data in cases('p').items():
        if data['load']!='strict':
            continue
        for position, slide in enumerate(data['slides'],1):
            for element in slide:
                text, rect, color, pt, fill_part, font_part = element
                title = text.startswith('HEAD')
                source = 's'+text[-1]+'.xml'
                shape = 2 if title else 3
                yield f'P1/{key}/{source}/shape{shape}', dict(
                    position=position, text=text, rect=rect, fill=color, font=LATIN,
                    px=pt*96/72, bold=pt==24, ink='FFFFFF' if title else '000000',
                    layout="l"+text[-1]+".xml",fillPart=fill_part,fontPart=font_part)
    for key, data in cases('x').items():
        if data['load']!='strict':
            continue
        case = key.split('/')[-1]
        for cell in data['visible']:
            addr, text = cell.split('=')
            if addr=='Main/D7':
                rect=[80 if case=='hidden-col-nine' else 240,144,80,24]
            elif addr=='Main/A8':
                rect=[0,144 if case=='hidden-row' else 168,80,
                      20*96/72 if case in ('height-inferred','height-explicit') else 24]
            elif addr=='Other/A1':
                rect=[0,0,80,24]
            else:
                raise ValueError(addr)
            yield f'X1/{key}/{addr}', dict(text=text, rect=rect, font=LATIN,
                                           px=16, bold=False, ink='000000',fill=None)
    for profile, group in cases('d').items():
        for name, data in group.items():
            y=0
            for i, item in enumerate(data['expected']['elements']):
                text=item['text']
                if item['kind']=='cell':
                    rect=[i*1000/15,0,1000/15,32]
                else:
                    height=24*(1+text.count('\n'))
                    rect=[0,y,960,height]
                    y+=height
                yield 'D1/'+item['id'], dict(text=text,rect=rect,font=[JP,EMOJI],px=16,bold=False,
                                            ink='000000',fill=None,visible=item['visible'])


def main():
    elements = {}
    totals = Counter()
    for key, row in expectations():
        if key in elements:
            raise ValueError(key)
        elements[key] = row
        x,y,w,h = row['rect']
        if not (0<=x<x+w<=960 and 0<=y<y+h<=720):
            raise ValueError(key)
        totals[key[:2] if row.get('visible',True) else 'empty'] += 1
    if totals!=dict(P1=64,X1=70,D1=46,empty=2):
        raise ValueError(totals)
    for key, row in elements.items():
        if elements[key.replace('/Strict/','/Transitional/')] != row:
            raise ValueError('different paired expectations '+key)
    fonts=[checked_font(LATIN),checked_font(LATIN,True),checked_font(JP),checked_font(EMOJI)]
    if fonts[0]['sha256']==fonts[1]['sha256']:
        raise ValueError('missing bold')
    print(json.dumps(dict(status='trial',fonts=fonts,counts=totals,
                          expectations=elements),ensure_ascii=False,indent=2))


if __name__=='__main__':
    main()
