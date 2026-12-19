"""Measurement contract for T15, shared by data collection and both release checks."""
from math import isclose, isfinite


# Specify required work independently of whatever the first measurement contains.
COMMON_STAGES = ("zip_read", "xml_parse", "shape_tree", "svg_write", "json_encode")
MIXED = ("text", "gallery", "dense", "uhd")
CASES = {
    "mixed": dict(slides=MIXED, maxXmlParses=17, required=COMMON_STAGES + ("text",)),
    "charts": dict(slides=("line32", "columns3d"), maxXmlParses=15,
                   required=COMMON_STAGES + ("chart_parse", "chart_layout", "chart_draw")),
}
SCENES = ("first", *MIXED)
ORDER = "abbabaab"
COLD, CYCLES = 5, 7
# After re-opening the first page, Next starts with page two and wraps to page one.
SEQUENCE = ("first",) * COLD + (MIXED[1:] + MIXED[:1]) * CYCLES
SVG_STAGES = ("parse", "validate", "transfer", "fonts", "layout")
BROWSER_TIMINGS = ("roundtrip", "json", "svg", "decode", "dom", "frame")


def _timings(values, keys, where):
    for key in keys:
        value = values.get(key)
        # JSON booleans compare numerically in Python. They aren't measurements.
        if type(value) not in (int, float) or not isfinite(value) or value < 0:
            raise ValueError(f"Missing or invalid timing at {where}/{key}")


def _positive_int(value):
    return type(value) is int and value > 0


def _wasm(wasm):
    if len(wasm["builds"]) != 3:
        raise ValueError("Expected two release builds and an instrumented build")
    for build in wasm["builds"]:
        if not _positive_int(build["size"]) or not isinstance(build["hash"], str) or not build["hash"]:
            raise ValueError("Invalid WASM build metadata")
    if wasm["cases"].keys() != CASES.keys():
        raise ValueError("Unexpected or missing WASM cases")
    for name, spec in CASES.items():
        case = wasm["cases"][name]
        if len(case["rows"]) != 32 or len(case["stages"]) != 16:
            raise ValueError(f"Incomplete WASM benchmark for {name}")
        keys = {"copy", "open", "json_decode", "media", "total", *spec["slides"]}
        for i, pair in enumerate(case["rows"]):
            if len(pair) != 2:
                raise ValueError(f"Incomplete pair at {name}/{i}")
            for side, row in zip("ab", pair):
                where = f"{name}/{i}/{side}"
                if not _positive_int(row["capacity"]) or row["ms"].keys() != keys:
                    raise ValueError(f"Invalid capacity or timing set at {where}")
                ms = row["ms"]
                _timings(ms, keys, where)
                total = sum(v for k, v in ms.items() if k != "total")
                if not isclose(ms["total"], total, rel_tol=1e-12, abs_tol=1e-9):
                    raise ValueError(f"Inconsistent total at {where}")
        # The report uses the first call counts for this fixed input.
        expected = case["stages"][0]["calls"]
        for i, sample in enumerate(case["stages"]):
            calls = sample["calls"]
            if (calls != expected or calls.keys() != sample["ms"].keys()
                    or any(type(v) is not int or v < 0 for v in calls.values())
                    or any(not calls.get(key) for key in spec["required"])
                    or calls["xml_parse"] > spec["maxXmlParses"]):
                raise ValueError(f"Invalid stage calls at {name}/{i}")
            _timings(sample["ms"], calls, f"{name}/stages/{i}")


def validate_browser(blocks):
    if len(blocks) != len(ORDER):
        raise ValueError("Incomplete browser benchmark")
    version = blocks[0]["version"]
    if not isinstance(version, str) or not version:
        raise ValueError("Missing Chromium version")
    modes = {}
    for i, (tag, block) in enumerate(zip(ORDER, blocks)):
        if block["tag"] != tag or block["version"] != version:
            raise ValueError(f"Unexpected Chromium arm or version at block {i}")
        if tuple(row["scene"] for row in block["rows"]) != SEQUENCE:
            raise ValueError(f"Unexpected Chromium sequence at block {i}")
        for j, row in enumerate(block["rows"]):
            # CT-105: transit is a signed cross-clock diagnostic, not a duration.
            _timings(row, BROWSER_TIMINGS, f"browser/{i}/{j}")
            stages = row.get("svgStages")
            if not isinstance(stages, dict) or stages.keys() != set(SVG_STAGES):
                raise ValueError(f"Missing or unexpected SVG stages at {i}/{j}")
            _timings(stages, SVG_STAGES, f"browser/{i}/{j}/svgStages")
            # phase41 rounds top-level times to four decimals, but retains
            # the full precision of the nested durations.
            if not isclose(sum(stages.values()), row["svg"], rel_tol=0, abs_tol=.000050001):
                raise ValueError(f"Inconsistent SVG interval at {i}/{j}")
            if row["frame"] < row["dom"]:
                raise ValueError(f"Invalid Chromium frame time at {i}/{j}")
            # CT-153. Distinguish an unsupported measurement from a skipped
            # read, and a skipped read from one below the clock resolution.
            mode = row.get("viewportMode")
            if mode not in ("legacy", "all", "images") or modes.setdefault(tag, mode) != mode:
                raise ValueError(f"Invalid viewport mode at {i}/{j}")
            if mode == "legacy":
                if row.get("viewportCalls", -1) is not None or row.get("viewportMs", -1) is not None:
                    raise ValueError(f"Unexpected legacy viewport timing at {i}/{j}")
                continue
            _timings(row, ("viewportMs",), f"browser/{i}/{j}")
            calls = row.get("viewportCalls")
            expected = int(mode == "all" or row["scene"] in ("gallery", "uhd"))
            if type(calls) is not int or calls != expected or row["viewportMs"] > row["dom"] or (
                    calls == 0 and row["viewportMs"] != 0):
                raise ValueError(f"Invalid viewport measurement at {i}/{j}")


def validate(wasm, blocks, *, require_browser=False):
    try:
        _wasm(wasm)
        if require_browser or blocks != []:
            validate_browser(blocks)
    except (KeyError, TypeError, AttributeError, IndexError, OverflowError) as error:
        raise ValueError(f"Malformed benchmark data: {error}") from error
