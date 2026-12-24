"""A23. A closed preset vocabulary at the Worker/DOM boundary."""


def check_presets(page):
    page.evaluate("""async () => {
        const {validateSection} = await import('./view.js');
        const shape = {rect:[10,10,64,48], fill:"AABBCC", ink:"000000", text:"",
            px:1, bold:false, italic:false, align:0, border:false, line:0, image:null,
            row:0, col:0, rowSpan:0, span:0, turn:0, insets:[0,0,0,0], anchor:0, shadow:null};
        function check(preset, patch={}) {
            validateSection(JSON.stringify({position:1,kind:"pptx",size:[96,96],
                items:[{...shape,...patch,preset}]}),1);
        }
        function reject(...args) {
            try { check(...args); } catch { return; }
            throw Error("unsafe or inconsistent preset accepted");
        }
        const oval = ["ellipse",10,10,64,48,1,false,false];
        check(oval);
        check([...oval,2,"445566",false,false]);
        const line = ["line",12,12,60,0,1,true,false,4,"445566",true,true];
        const geometry = {rect:[10,10,64,4],fill:null};
        check(line,geometry);
        for (const [index,value] of [[0,"unknown"],[0,"url(#x)"],[0,"textBox"],
                [1,-99],[2,4097],[3,0],[4,5000],[5,0],[5,1.1],[6,true],[7,0],[7,[]]]) {
            const bad=oval.slice();
            bad[index]=value;
            reject(bad);
        }
        reject([...oval,1]);
        reject([...oval,2,"445566",false,true]);
        reject(oval,{text:"A"});
        reject(oval,{fill:null});
        for (const [index,value] of [[4,1],[8,0],[8,129],[9,"url(#x)"],[10,1],[11,1]]) {
            const bad=line.slice();
            bad[index]=value;
            reject(bad,geometry);
        }
    }""")


def check_wrapping(page):
    """One full-width word exactly fills the line, then one more character."""
    from a21 import deck_guard, q

    def display(doc, n):
        return page.evaluate('([d,n])=>reader.openDisplay(new Uint8Array(d),n,1)',
                             [list(q.package(doc)), n])

    def textbox(word, height=80):
        doc = deck_guard(rect=(250, 220, 100, height))
        return {**doc, q.S: doc[q.S].replace(b'FFFFFF', b'111111').replace(
            b'<a:bodyPr ', b'<a:bodyPr wrap="square" ').replace(b'guard', word.encode())}

    for n, lines in enumerate((['春夏秋冬'], ['春夏秋冬', '春']), 10):
        assert display(textbox(''.join(lines)), n) == 'ok'
        nodes = page.locator('[data-preset=textBox] text')
        assert nodes.all_text_contents() == lines
        assert nodes.evaluate_all('''ns=>ns.every(n=>!n.hasAttribute("textLength") &&
            n.getComputedTextLength() <= 80.8 && n.getComputedTextLength() > 0)''')

    # Do not leak text if the second line would be clipped or painted over.
    short = textbox('春夏秋冬春', 45)
    assert display(short, 12) != 'ok' and not page.locator('#page svg').count()
    after = textbox('春夏秋冬春')
    shape = deck_guard('rect')[q.S].split(b'<p:sp>', 1)[1].split(b'</p:sp>', 1)[0]
    shape = shape.replace(b'y="476250"', b'y="2600325"')  # y=273, below the old single-line box
    after[q.S] = after[q.S].replace(b'</p:spTree>', b'<p:sp>'+shape+b'</p:sp></p:spTree>')
    assert display(after, 13) != 'ok' and not page.locator('#page svg').count()

    # The bottom tip of the wedge extends by 1/8 of the callout height.
    for n, top in ((14, 455), (15, 505)):
        doc = deck_guard(rect=(180, top, 120, 40))
        doc[q.S] = doc[q.S].replace(b'FFFFFF', b'000000')
        callout = deck_guard('wedgeRoundRectCallout')[q.S].split(
            b'<p:sp>', 1)[1].split(b'</p:sp>', 1)[0]
        doc[q.S] = doc[q.S].replace(b'</p:spTree>', b'<p:sp>'+callout+b'</p:sp></p:spTree>')
        status = display(doc, n)
        if n == 14:
            assert status != 'ok' and not page.locator('#page svg').count()
        else:
            assert status == 'ok'
