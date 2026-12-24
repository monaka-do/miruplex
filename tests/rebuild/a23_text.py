"""A23. Direct DrawingML text box settings, ISO/IEC 29500-1 §§21.1.2.1.1–3."""


def check_autofit(page, out):
    from a21 import deck_guard, q

    def display(n, fit, word='春夏秋冬春', *, height=80, size=1500, textbox=True):
        doc = deck_guard(rect=(250, 220, 100, height))
        body = f'<a:bodyPr wrap="square" anchor="ctr">{fit}</a:bodyPr>'
        xml = doc[q.S].replace(b'FFFFFF', b'111111').replace(
            b'<a:bodyPr anchor="ctr"/>', body.encode()).replace(b'guard', word.encode())
        if not textbox:
            xml = xml.replace(b' txBox="1"', b'').replace(b' wrap="square"', b'')
        doc[q.S] = xml.replace(b'sz="1500"', f'sz="{size}"'.encode())
        return page.evaluate('([d,n])=>reader.openDisplay(new Uint8Array(d),n,1)',
                             [list(q.package(doc)), n])

    # 20px glyphs, 80.8px inner width. At 80% exactly five fit on line one.
    auto = '<a:normAutofit fontScale="80000"/>'
    for n, (fit, px, lines) in enumerate([
        ('<a:normAutofit/>', 20, ['春夏秋冬', '春']),
        ('<a:noAutofit/>', 20, ['春夏秋冬', '春']),
        ('<a:normAutofit fontScale="100000"/>', 20, ['春夏秋冬', '春']),
        (auto, 16, ['春夏秋冬春']),
        ('<a:normAutofit fontScale="80.0%" lnSpcReduction="0%"/>', 16, ['春夏秋冬春']),
        (auto, 16, ['春夏秋冬春', '夏']),
    ], 100):
        status = display(n, fit, ''.join(lines))
        assert status == 'ok', (n, status)
        nodes = page.locator('[data-preset=textBox] text')
        assert nodes.all_text_contents() == lines, n
        assert nodes.evaluate_all('''(ns,px)=>ns.every(t=>+t.getAttribute("font-size")===px &&
            !t.hasAttribute("textLength") && t.getComputedTextLength()>0 &&
            t.getComputedTextLength()<=80.8)''', px), n
    page.locator('#page > svg').screenshot(path=out/'text.png')

    for n, (fit, options) in enumerate([
        ('<a:noAutofit/>'+auto, {}),
        (auto+auto, {}),
        ('<a:normAutofit fontScale="999"/>', {}),
        ('<a:normAutofit fontScale="100001"/>', {}),
        ('<a:normAutofit fontScale="1e2%"/>', {}),
        ('<a:normAutofit fontScale="1000"/>', {}),  # effective size below 1px
        ('<a:normAutofit fontScale="80000" lnSpcReduction="1000"/>', {}),
        (auto, dict(word='春夏秋冬春夏', height=45)),
        (auto, dict(word='春夏秋冬春夏秋冬春夏秋')),
        (auto, dict(textbox=False)),
        ('<a:normAutofit fontScale="2500"/>', dict(size=45000, word='春')),  # scaled 15px fits, source 600px exceeds limit
    ], 110):
        assert display(n, fit, **options) != 'ok' and not page.locator('#page svg').count(), n
