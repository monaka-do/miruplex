## Miruplex performance

Release timings in ms · median / p95

| Case | Base | Current | Median change | Gate |
|---|---:|---:|---:|---|
| mixed/copy | 1.230 / 5.516 | 1.132 / 5.550 | -8.0% | pass |
| mixed/open | 0.343 / 0.659 | 0.355 / 0.800 | +3.6% | pass |
| mixed/json_decode | 0.413 / 0.929 | 0.395 / 0.749 | -4.3% | pass |
| mixed/media | 13.097 / 16.574 | 13.179 / 19.343 | +0.6% | pass |
| mixed/text | 0.836 / 1.036 | 0.801 / 1.223 | -4.2% | pass |
| mixed/gallery | 0.272 / 0.388 | 0.262 / 0.431 | -3.3% | pass |
| mixed/dense | 3.170 / 3.677 | 3.027 / 5.722 | -4.5% | pass |
| mixed/uhd | 0.161 / 0.231 | 0.157 / 0.266 | -2.3% | pass |
| mixed/total | 19.968 / 23.811 | 19.469 / 25.442 | -2.5% | pass |
| charts/copy | 0.035 / 0.849 | 0.034 / 0.098 | -2.6% | pass |
| charts/open | 0.317 / 1.908 | 0.284 / 0.361 | -10.4% | pass |
| charts/json_decode | 0.619 / 3.395 | 0.622 / 1.430 | +0.5% | pass |
| charts/line32 | 8.884 / 13.752 | 8.892 / 11.201 | +0.1% | pass |
| charts/columns3d | 0.407 / 0.653 | 0.403 / 0.573 | -1.1% | pass |
| charts/total | 10.303 / 19.764 | 10.485 / 12.846 | +1.8% | pass |
| DOM/cold | 91.300 / 120.100 | 89.750 / 94.400 | -1.7% | pass |
| DOM/first | 62.950 / 121.900 | 57.200 / 86.400 | -9.1% | pass |
| Tail/first | 81.700 / 121.900 | 63.200 / 86.400 | -22.6% | pass |
| Paint/first | 10.675 / 17.150 | 20.475 / 23.400 | +91.8% | pass |
| DOM/text | 3.450 / 4.300 | 3.400 / 4.200 | -1.4% | pass |
| Tail/text | 4.250 / 6.600 | 3.650 / 6.800 | -14.1% | pass |
| Paint/text | 26.050 / 26.350 | 26.325 / 26.550 | +1.1% | pass |
| DOM/gallery | 75.100 / 87.900 | 76.750 / 83.400 | +2.2% | pass |
| Tail/gallery | 86.300 / 90.000 | 79.950 / 90.900 | -7.4% | pass |
| Paint/gallery | 23.875 / 27.100 | 22.500 / 24.800 | -5.8% | pass |
| DOM/dense | 19.400 / 33.100 | 18.200 / 36.500 | -6.2% | pass |
| Tail/dense | 31.950 / 37.700 | 33.250 / 40.200 | +4.1% | pass |
| Paint/dense | 10.600 / 11.600 | 12.400 / 13.000 | +17.0% | pass |
| DOM/uhd | 113.150 / 156.000 | 107.400 / 163.400 | -5.1% | pass |
| Tail/uhd | 151.750 / 205.900 | 130.800 / 172.700 | -13.8% | pass |
| Paint/uhd | 19.525 / 22.350 | 17.800 / 20.450 | -8.8% | pass |

DOM/cold measures the first file selection after startup. Other DOM rows pool warm samples. Tail rows summarize block maxima and also require pooled DOM p95 growth. Paint rows summarize block medians of the wait from DOM to the second animation callback.

- mixed WASM capacity 7,864,320 → 7,864,320 bytes
- charts WASM capacity 3,473,408 → 3,473,408 bytes
- WASM file 1,078,920 → 1,078,920 bytes

### Instrumented WASM · exclusive ms per deck

| Stage | Calls | Median | p95 |
|---|---:|---:|---:|
| mixed/zip_read | 30 | 13.674 | 18.105 |
| mixed/xml_parse | 17 | 1.602 | 2.697 |
| mixed/text | 166 | 1.402 | 2.116 |
| mixed/shape_tree | 12 | 0.246 | 0.423 |
| mixed/svg_write | 4 | 0.315 | 0.524 |
| mixed/json_encode | 5 | 0.294 | 0.692 |
| charts/zip_read | 15 | 0.937 | 1.121 |
| charts/xml_parse | 15 | 4.686 | 5.453 |
| charts/chart_draw | 2 | 0.331 | 0.415 |
| charts/chart_parse | 2 | 0.355 | 0.606 |
| charts/chart_layout | 2 | 0.010 | 0.013 |
| charts/shape_tree | 6 | 0.068 | 0.116 |
| charts/svg_write | 2 | 2.426 | 2.862 |
| charts/json_encode | 3 | 0.435 | 0.687 |

### Chromium · current median ms (overlapping intervals)

| Scene | Worker round trip | JSON | SVG + layout | Images | DOM | 2 rAF |
|---|---:|---:|---:|---:|---:|---:|
| first | 21.30 | 0.10 | 2.75 | 0.05 | 57.20 | 78.35 |
| text | 0.70 | 0.10 | 2.05 | 0.00 | 3.40 | 29.70 |
| gallery | 4.70 | 0.00 | 1.15 | 68.80 | 76.75 | 96.55 |
| dense | 4.30 | 0.30 | 12.80 | 0.10 | 18.20 | 30.35 |
| uhd | 11.10 | 0.10 | 1.10 | 92.10 | 107.40 | 128.25 |

### Chromium · synchronous viewport reads (diagnostic only)

Calls per samples and median / p95 ms per publication, including skipped reads. N/A indicates a build with inline sizing. Resize callbacks are excluded.

| Scene | Base calls | Base ms | Current calls | Current ms |
|---|---:|---:|---:|---:|
| cold | 4/4 | 0.200 / 0.200 | 0/4 | 0.000 / 0.000 |
| first | 16/16 | 0.100 / 1.100 | 0/16 | 0.000 / 0.000 |
| text | 24/24 | 0.500 / 0.600 | 0/24 | 0.000 / 0.000 |
| gallery | 24/24 | 0.500 / 0.700 | 24/24 | 0.400 / 0.700 |
| dense | 24/24 | 0.500 / 0.800 | 0/24 | 0.000 / 0.000 |
| uhd | 24/24 | 0.100 / 0.600 | 24/24 | 0.100 / 0.500 |

**PASS**
