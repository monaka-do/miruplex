"""H2/H3 の独立対照。事前に inspect をビルドし、リポジトリ直下から python3 -B で実行。"""
from collections import Counter
from copy import deepcopy
from itertools import product
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "tools/rebuild"))
from inheritance import S, L, M, T, document, shape
from verify import ensure, pack, package_run, same

PART = {S: 1, L: 2, M: 3, T: 4}
NAME = {S: "slide", L: "layout", M: "master"}
ROOT = {S: "<p:sld ", L: "<p:sldLayout "}
BOX = (914400, 457200, 3657600, 914400)
FULL = dict(off=BOX[:2], ext=BOX[2:], rect=True, fill="accent1")
RGB = dict(dk1="111111", lt1="FFFFFF", dk2="223344", lt2="DADADA",
           accent1="B32435", accent2="1859AE", accent3="008060",
           accent4="69419F", accent5="905011", accent6="9F1759",
           hlink="0000EE", folHlink="770077")
counts = Counter()


def match(label, observed, expected):
    ensure(same(observed, expected), (label, observed, expected))


def source(files, part, token, rule="explicit", after=""):
    raw = files[part].encode()
    at = raw.index(token.encode(), raw.index(after.encode()))
    return dict(part=PART[part], byte=at, rule=rule)


def trace(files, part, token, dependencies, after=""):
    rule = "explicit" if part == S else "inherited"
    return dict(**source(files, part, token, rule, after), dependencies=dependencies)


def expected(files, origins, color, mapping, slot):
    """入力とは別に指定した部品とスロットから、原文での出所を計算する。"""
    off, ext, geom, fill = origins
    idx = {p: (source(files, p, "idx=") if " idx=" in files[p]
               else source(files, p, "<p:ph", "default")) for p in NAME if "<p:ph" in files[p]}
    keys = {S: [], L: [idx[S], idx[L]], M: list(idx.values())}
    out = dict(index=dict(**idx[S], dependencies=[]),
               layout_index=dict(**idx[L], dependencies=[]),
               geometry=trace(files, geom, "prst=", keys[geom]))
    for name, p in zip(("x", "y", "cx", "cy"), (off, off, ext, ext)):
        out[name] = trace(files, p, name+"=", keys[p], "<a:off " if len(name) == 1 else "<a:ext ")
    deps = keys[fill].copy()
    if mapping:
        part, key, markers = mapping
        for p, marker in markers:
            if marker is None:
                deps.append(source(files, p, ROOT[p], "default"))
            else:
                deps.append(source(files, p, "<a:"+marker+"ClrMapping"))
        deps.append(source(files, part, key+"="))
    if slot:
        tag = "<a:"+slot+">"
        deps += [source(files, T, tag), source(files, T, "val=", after=tag)]
    out["fill"] = trace(files, fill, "val=" if color else "<a:noFill", deps)
    return dict(xml="ok", structure="ok", observations=out,
                meaning=dict(fill=color, source=NAME[fill], geometry=NAME[geom]))


def check_lineage(actual, want):
    # 依存の列挙順は契約外。重複・欠落・余剰は不許可。
    for arg in (actual, want):
        for field in arg.get("observations", {}).values():
            if "dependencies" in field:
                field["dependencies"].sort(key=lambda d: (d["part"], d["byte"], d["rule"]))
    match("keys", sorted(actual), sorted(want))
    for k, value in want.items():
        if k == "observations":
            match("fields", sorted(actual[k]), sorted(value))
            for name, entry in value.items():
                match(name, actual[k][name], entry)
        else:
            match(k, actual[k], value)


def success(files, origins=(M, M, M, M), *, color="B32435", box=BOX,
            mapping=(M, "accent1", [(S, None), (L, None)]), slot="accent1", perturb=False):
    data = pack(files)
    want = expected(files, origins, color, mapping, slot)
    actual = package_run(data, "lineage")
    check_lineage(actual, want)
    if perturb:
        for name in ("fill", "geometry", "x"):
            bad = deepcopy(actual)
            dep = bad["observations"][name]["dependencies"][-1]
            dep["byte"] += 1
            try:
                check_lineage(bad, want)
            except AssertionError:
                counts["検査器対照"] += 1
            else:
                raise AssertionError("誤った依存位置を受理")
    layout = package_run(data, "layout")
    projection = dict(boxEmu=list(box))
    match("layout", layout["layout"], projection)
    pixels = [v / 9525 for v in box]
    match("commands", layout["observations"]["commands"],
          [dict(origin=projection, order=0, bounds=pixels, clip=pixels, text="TITLE", fill=color)])
    counts["採用"] += 1


def stop(files, reason="unsupported", *, part=None, stage="meaning", token=None):
    data = pack(files)
    want = {"xml": "ok", stage: reason}
    if stage == "meaning":
        want["structure"] = "ok"
    for mode in ("lineage", "layout"):
        result = package_run(data, mode)
        if reason != "suppressed":
            d = result.pop("diagnostic")
            ensure(set(d) == {"part", "byte", "retryable"} and d["retryable"] is False, d)
            p = next(p for p, n in PART.items() if n == d["part"])
            ensure((part is None or part == p) and 0 <= d["byte"] < len(files[p].encode()), d)
            if token:
                match("diagnostic.byte", d["byte"], source(files, part, token)["byte"])
        match(mode, result, want)
    counts[stage + "/" + reason] += 1


def cases(profile):
    def doc(**kw):
        return document(profile, **kw)

    # H3 表をそのまま期待値にする。全ての表で accent1 を二度引くと異なる色になる。
    slide_map = dict(accent1="accent4", accent4="accent5")
    layout_map = dict(accent1="accent2", accent2="accent3")
    master_map = dict(accent1="accent6", accent6="accent1")
    slots = {S: "accent4", L: "accent2", M: "accent6"}
    markers = [None, "master", "override"]
    for (i, j), selected in zip(product(range(3), repeat=2), [M, M, L, M, M, M, S, S, S]):
        maps = dict(smap=[None, "master", slide_map][i], lmap=[None, "master", layout_map][j],
                    mmap=master_map)
        via = [(S, markers[i])] if i else [(S, None), (L, markers[j])]
        slot = slots[selected]
        for p in NAME:
            files = doc(**maps, **{NAME[p]: dict(fill="accent1")})
            success(files, (M, M, M, p), color=RGB[slot], slot=slot, mapping=(selected, "accent1", via))

    # 12 写像キーをどれも既定とは異なるスロットに置換。4 直接色では表の依存はない。
    mapping = dict(bg1="dk2", tx1="lt2", bg2="dk1", tx2="lt1", accent1="accent2",
                   accent2="accent3", accent3="accent4", accent4="accent5", accent5="accent6",
                   accent6="hlink", hlink="folHlink", folHlink="accent1")
    for key, slot in mapping.items():
        success(doc(smap=mapping, master=dict(fill=key)), color=RGB[slot], slot=slot,
                mapping=(S, key, [(S, "override")]))
    for key in ("dk1", "dk2", "lt1", "lt2"):
        success(doc(smap=mapping, master=dict(fill=key)), color=RGB[key], slot=key, mapping=None)
    stop(doc(slide=dict(fill="phClr")), part=S)
    success(doc(palette=dict(accent1="00ffe0")), color="00FFE0")
    for part in NAME:
        stop(doc(theme=False, **{NAME[part]: dict(fill="accent1")}), part=part, token="val=")
        for fill, color in (("#b32435", "B32435"), ("none", None)):
            success(doc(theme=False, **{NAME[part]: dict(fill=fill)}),
                    (M, M, M, part), color=color, mapping=None, slot=None)
    for parent_fill in ("#B32435", "#001122"):
        success(doc(layout=dict(fill=parent_fill)), (M, M, M, L),
                color=parent_fill[1:], mapping=None, slot=None)
        success(doc(slide=dict(fill="#B32435"), layout=dict(fill=parent_fill)),
                (M, M, M, S), mapping=None, slot=None)

    # H2 位置、寸法、形状、塗りを独立に選択する。idx の省略、0、先頭ゼロも対象。
    success(doc())
    files = doc()
    files[S] = files[S].replace("<p:spPr>", "<p:spPr><a:xfrm/>")
    success(files)
    files = doc(slide=dict(idx=0), master=dict(idx=0))
    for p, n in PART.items():
        files[p] = "\ufeff<!--" + "位置" * n + "-->\r\n" + files[p]
    success(files, perturb=True)
    success(doc(slide=dict(kind="ctrTitle", idx="007"), layout=dict(kind="ctrTitle", idx=7),
                master=dict(idx=7)))
    success(doc(layout=FULL, master=False), (L, L, L, L))
    success(doc(slide=FULL, layout=FULL), (S, S, S, S))
    pos, size = (0, 9525), (1905000, 476250)
    success(doc(slide=dict(off=pos), layout=dict(ext=size)), (S, L, M, M), box=pos+size)
    success(doc(layout=dict(off=pos, rect=True), slide=dict(ext=size)), (L, S, L, M), box=pos+size)
    success(doc(layout=dict(off=pos, ext=size), slide=dict(rect=True)), (L, L, S, M), box=pos+size)
    for arg in ("off", "ext", "rect", "fill"):
        stop(doc(master={arg: None}))
    # 寸法 0 を省略扱いして M の正寸法で補ってはならない。
    stop(doc(slide=dict(ext=(0, 914400))), part=S)
    for part in NAME:
        stop(doc(slide={**FULL, "idx": int(part == S)}, layout=dict(idx=int(part == L)),
                 master=dict(idx=int(part == M))))
        for kind in ("obj", None, "ctrTitle"):
            files = doc(**{NAME[part]: dict(kind=kind)})
            stop(files, "invalid" if part == M else "unsupported", part=None if kind == "ctrTitle" and part != M else part)
        files = doc(slide=FULL)
        extra = shape("EXTRA").replace('id="2"', 'id="3"')
        files[part] = files[part].replace("</p:spTree>", extra+"</p:spTree>")
        stop(files, part=part)
        files = doc(**{NAME[part]: dict(fill="accent1")})
        files[part] = files[part].replace('<a:schemeClr val="accent1"/>', '')
        stop(files, part=part)
    files = doc()
    files[S] = files[S].replace("<p:sld ", '<p:sld show="0" ')
    stop(files, "suppressed")
    files = doc(slide=dict(off=pos))
    files[S] = files[S].replace('<a:xfrm>', '<a:xfrm rot="60000">')
    stop(files, part=S)
    files = doc(slide=dict(rect=True))
    files[S] = files[S].replace('prst="rect"', 'prst="ellipse"')
    stop(files, part=S)
    files = doc(slide=dict(fill="#B32435"))
    files[S] = files[S].replace('val="B32435"/>', 'val="B32435"><a:tint val="50000"/></a:srgbClr>')
    stop(files, part=S, stage="structure")


if __name__ == "__main__":
    for profile in ("Strict", "Transitional"):
        cases(profile)
    print("H2/H3 Strict + Transitional", dict(counts))
