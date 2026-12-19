"""Diagnostics for the browser SVG interval, independent of release gates."""
from perf_validation import SVG_STAGES


def stage_report(phases, quantiles):
    """Consume the same validated scene groups as the DOM timing report."""
    lines = [
        "", "### Chromium · SVG stages (diagnostic only)", "",
        "Median / p95 ms within SVG + layout. Transfer includes importing or adopting "
        "the validated root. Layout includes text measurement and placement. "
        "Stage quantiles are independent and cannot be added.", "",
        "| Scene | Phase | Build | Samples | XML parse | Validate | Transfer | Fonts | Layout |",
        "|---|---|---|---:|---:|---:|---:|---:|---:|",
    ]
    for scene, phase, base, current in phases:
        for label, rows in (("Base", base), ("Current", current)):
            cells = []
            for stage in SVG_STAGES:
                mid, tail = quantiles([row["svgStages"][stage] for row in rows])
                cells.append(f"{mid:.3f} / {tail:.3f}")
            lines.append(f"| {scene} | {phase} | {label} | {len(rows)} | " +
                         " | ".join(cells) + " |")
    return lines
