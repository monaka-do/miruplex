## Miruplex performance

Release timings in ms · median / p95

| Case | Base | Current | Median change | Gate |
|---|---:|---:|---:|---|
| mixed/copy | 1.145 / 6.706 | 1.095 / 6.661 | -4.3% | pass |
| mixed/open | 0.366 / 0.701 | 0.345 / 0.681 | -5.7% | pass |
| mixed/json_decode | 0.405 / 1.020 | 0.408 / 1.080 | +0.6% | pass |
| mixed/media | 13.036 / 19.851 | 12.829 / 20.028 | -1.6% | pass |
| mixed/text | 0.851 / 1.075 | 0.810 / 1.048 | -4.7% | pass |
| mixed/gallery | 0.273 / 0.379 | 0.278 / 0.537 | +1.7% | pass |
| mixed/dense | 3.065 / 4.014 | 3.182 / 4.043 | +3.8% | pass |
| mixed/uhd | 0.162 / 0.195 | 0.157 / 0.197 | -2.7% | pass |
| mixed/total | 19.418 / 31.551 | 19.432 / 33.532 | +0.1% | pass |
| charts/copy | 0.034 / 0.074 | 0.033 / 0.086 | -4.5% | pass |
| charts/open | 0.287 / 0.415 | 0.296 / 0.342 | +3.2% | pass |
| charts/json_decode | 0.601 / 3.609 | 0.592 / 1.325 | -1.5% | pass |
| charts/line32 | 8.666 / 9.284 | 8.583 / 9.256 | -1.0% | pass |
| charts/columns3d | 0.390 / 0.545 | 0.391 / 0.488 | +0.1% | pass |
| charts/total | 9.975 / 14.076 | 10.006 / 10.944 | +0.3% | pass |
| DOM/cold | 91.050 / 96.100 | 85.700 / 94.700 | -5.9% | pass |
| DOM/first | 56.450 / 69.900 | 57.700 / 92.800 | +2.2% | pass |
| Tail/first | 59.950 / 69.900 | 61.300 / 92.800 | +2.3% | pass |
| Paint/first | 13.925 / 17.250 | 8.425 / 11.050 | -39.5% | pass |
| DOM/text | 3.500 / 4.900 | 3.200 / 3.800 | -8.6% | pass |
| Tail/text | 4.050 / 6.100 | 3.700 / 5.100 | -8.6% | pass |
| Paint/text | 26.075 / 26.350 | 26.375 / 26.550 | +1.2% | pass |
| DOM/gallery | 73.050 / 94.100 | 71.700 / 86.000 | -1.8% | pass |
| Tail/gallery | 89.600 / 97.100 | 80.700 / 104.700 | -9.9% | pass |
| Paint/gallery | 26.750 / 30.550 | 26.250 / 27.950 | -1.9% | pass |
| DOM/dense | 18.500 / 24.600 | 18.100 / 30.500 | -2.2% | pass |
| Tail/dense | 24.500 / 25.400 | 29.350 / 32.100 | +19.8% | pass |
| Paint/dense | 11.525 / 12.450 | 11.775 / 12.750 | +2.2% | pass |
| DOM/uhd | 104.650 / 157.100 | 96.950 / 179.700 | -7.4% | pass |
| Tail/uhd | 151.350 / 189.300 | 169.900 / 183.900 | +12.3% | pass |
| Paint/uhd | 19.200 / 21.350 | 18.000 / 20.250 | -6.2% | pass |

DOM/cold measures the first file selection after startup. Other DOM rows pool warm samples. Tail rows summarize block maxima and also require pooled DOM p95 growth. Paint rows summarize block medians of the wait from DOM to the second animation callback.

- mixed WASM capacity 7,864,320 → 7,864,320 bytes
- charts WASM capacity 3,473,408 → 3,473,408 bytes
- WASM file 1,078,920 → 1,078,920 bytes

### Instrumented WASM · exclusive ms per deck

| Stage | Calls | Median | p95 |
|---|---:|---:|---:|
| mixed/zip_read | 30 | 13.821 | 15.345 |
| mixed/xml_parse | 17 | 1.626 | 1.726 |
| mixed/text | 166 | 1.391 | 1.780 |
| mixed/shape_tree | 12 | 0.250 | 0.347 |
| mixed/svg_write | 4 | 0.294 | 0.476 |
| mixed/json_encode | 5 | 0.284 | 0.460 |
| charts/zip_read | 15 | 0.911 | 0.976 |
| charts/xml_parse | 15 | 4.637 | 5.460 |
| charts/chart_draw | 2 | 0.326 | 0.623 |
| charts/chart_parse | 2 | 0.359 | 0.460 |
| charts/chart_layout | 2 | 0.010 | 0.025 |
| charts/shape_tree | 6 | 0.068 | 0.142 |
| charts/svg_write | 2 | 2.402 | 2.619 |
| charts/json_encode | 3 | 0.438 | 0.480 |

### Chromium · current median ms (overlapping intervals)

| Scene | Worker round trip | JSON | SVG + layout | Images | DOM | 2 rAF |
|---|---:|---:|---:|---:|---:|---:|
| first | 22.10 | 0.15 | 2.70 | 0.00 | 57.70 | 64.65 |
| text | 0.75 | 0.10 | 2.00 | 0.00 | 3.20 | 29.60 |
| gallery | 4.30 | 0.00 | 1.10 | 65.25 | 71.70 | 96.80 |
| dense | 4.10 | 0.30 | 12.50 | 0.10 | 18.10 | 30.10 |
| uhd | 10.50 | 0.05 | 1.05 | 83.35 | 96.95 | 113.45 |

### Chromium · synchronous viewport reads (diagnostic only)

Calls per samples and median / p95 ms per publication, including skipped reads. N/A indicates a build with inline sizing. Resize callbacks are excluded.

| Scene | Base calls | Base ms | Current calls | Current ms |
|---|---:|---:|---:|---:|
| cold | 4/4 | 0.250 / 1.300 | 0/4 | 0.000 / 0.000 |
| first | 16/16 | 0.100 / 0.300 | 0/16 | 0.000 / 0.000 |
| text | 24/24 | 0.400 / 0.700 | 0/24 | 0.000 / 0.000 |
| gallery | 24/24 | 0.400 / 0.800 | 24/24 | 0.450 / 0.600 |
| dense | 24/24 | 0.500 / 1.200 | 0/24 | 0.000 / 0.000 |
| uhd | 24/24 | 0.350 / 0.700 | 24/24 | 0.450 / 0.600 |

**PASS**
