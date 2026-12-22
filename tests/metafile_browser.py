"""Generated EMF and placeable WMF fixtures. No private slide assets."""
from functools import reduce
from io import BytesIO
from operator import xor
import os
from pathlib import Path
from struct import pack, pack_into, unpack
from zipfile import ZipFile, ZIP_DEFLATED
from PIL import Image
from playwright.sync_api import sync_playwright, expect
from pptx import Presentation
from pptx.util import Inches

def emf():
    b = bytearray(88)
    b += pack("<6I",39,24,1,0,0xDC7430,0)
    b += pack("<3I",37,12,1)
    b += pack("<6I",42,24,10,10,90,90)
    b += pack("<5I",14,20,0,0,20)
    pack_into("<14I",b,0,1,88,0,0,99,99,0,0,100,100,0x464d4520,65536,len(b),5)
    pack_into("<H",b,56,2)
    return b

def wmf():
    header = pack("<IHhhhhHI",0x9AC6CDD7,0,0,0,100,100,1440,0)
    header += pack("<H",reduce(xor,unpack("<10H",header)))
    data = pack("<IHHIH",7,0x2fc,0,0x77AC18,0)
    data += pack("<IHH",4,0x12d,0)
    data += pack("<IH7H",10,0x324,3,50,10,90,90,10,90)
    data += pack("<IH",3,0)
    return header + pack("<HHHIHIH",1,9,0x300,9+len(data)//2,2,10,0)+data

deck = Presentation()
for name in ("EMF     /     WMF", "Invalid record"):
    slide = deck.slides.add_slide(deck.slide_layouts[6])
    slide.shapes.add_textbox(Inches(.9), Inches(.6), Inches(9), Inches(1)).text = name
    for j in range(2):
        image = BytesIO()
        Image.new("RGB",(2,2),(j,len(deck.slides),0)).save(image, "PNG")
        slide.shapes.add_picture(image, Inches(.7+4.5*j), Inches(2), Inches(4), Inches(4))
src, dst = BytesIO(), BytesIO()
deck.save(src)
bad = emf()
pack_into("<I",bad,128,0xffffffff)
with ZipFile(src) as original, ZipFile(dst,"w",ZIP_DEFLATED) as out:
    for name in original.namelist():
        content=original.read(name)
        if name.startswith("ppt/media/"):
            content=[emf(),wmf(),bad,wmf()][int(Path(name).stem[5:])-1]
            name=name.replace(".png",".wmf")
        elif name.endswith(".rels"):
            content=content.replace(b".png",b".wmf")
        elif name=="[Content_Types].xml":
            content=content.replace(b'"png"',b'"wmf"').replace(b"image/png",b"image/x-wmf")
        out.writestr(name,content)

with sync_playwright() as pw:
    browser=pw.chromium.launch(executable_path=os.getenv("CHROME_BIN"))
    page=browser.new_page()
    page.goto("http://127.0.0.1:4173/")
    page.locator("#file").set_input_files(dict(name="mixed.pptx",mimeType="application/octet-stream",buffer=dst.getvalue()))
    slide=page.locator("#slide")
    expect(slide.locator("ellipse[fill='#3074dc']")).to_be_visible()
    expect(slide.locator("path[fill='#18ac77']")).to_be_visible()
    previous=slide.locator("svg").element_handle()
    slide.locator("svg").screenshot(path=Path(__file__).resolve().parents[1]/"target/evidence/screenshots/metafile.png")
    page.locator("#next").click()
    expect(page.locator("#status")).to_contain_text("表示失敗")
    assert previous.evaluate("s=>s===document.querySelector('#slide svg')")
    browser.close()
