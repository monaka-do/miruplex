"""One-variable contrasts localizing R3 limitations. Not release samples."""
import json
import re
import p
import x
from start import package, probe, digest


def remove(files,path,pattern):
    raw,n=re.subn(pattern,'',files[path])
    if n!=1:
        raise ValueError(path)
    return {**files,path:raw}


def run(profile):
    out={}
    def observe(key,files):
        body=p.pack({k:s.encode() for k,s in files.items()})
        row=package(body,'contrast')
        if row.get('part'):
            row['path']=list(files)[row['part']-1]
        out[key]=row

    ppt={k:b.decode() for k,b in p.package(profile,'base').items()}
    observe('P1/2',ppt)
    ppt.pop('s1.xml')
    ppt.pop('_rels/s1.xml.rels')
    ppt=remove(ppt,'_rels/p.xml.rels',r'<Relationship Id="B"[^>]*/>')
    ppt=remove(ppt,'p.xml',r'<p:sldId id="256"[^>]*/>')
    ppt=remove(ppt,'[Content_Types].xml',r'<Override PartName="/s1.xml"[^>]*/>')
    observe('P1/1',ppt)
    for role,path in [('Slide','s2.xml'),('Master','m.xml'),('Layout','l2.xml')]:
        out['P1/'+role]=dict(status=probe(['inspect',profile,role],ppt[path].encode()))

    book=x.package(profile)
    observe('X1/2',book)
    book.pop(x.OTHER)
    book=remove(book,x.RELS,r'<Relationship Id="later"[^>]*/>')
    book=remove(book,x.BOOK,r'<sheet name="Other"[^>]*/>')
    book=remove(book,'[Content_Types].xml',r'<Override PartName="/xl/worksheets/a.xml"[^>]*/>')
    observe('X1/1',book)
    out['X1/sheetView']=dict(status=probe(['inspect',profile,'Worksheet'],book[x.DATA].encode()))
    book=remove(book,x.BOOK,r'<bookViews>.*?</bookViews>')
    book=remove(book,x.DATA,r'<sheetViews>.*?</sheetViews>')
    observe('X1/1-no-views',book)

    ns='http://purl.oclc.org/ooxml/wordprocessingml/main' if profile=='Strict' else 'http://schemas.openxmlformats.org/wordprocessingml/2006/main'
    for key,body in [('text','<w:t>A</w:t>'),('break','<w:t>A</w:t><w:br/>'),
                     ('hidden','<w:rPr><w:vanish/></w:rPr><w:t>A</w:t>')]:
        raw=f'<w:document xmlns:w="{ns}"><w:body><w:p><w:r>{body}</w:r></w:p></w:body></w:document>'.encode()
        out['D1/'+key]=dict(status=probe(['inspect',profile,'Document'],raw),sha256=digest(raw))
    return out


if __name__=='__main__':
    print(json.dumps({profile:run(profile) for profile in ('Strict','Transitional')},indent=2))
