## Miruplex performance

Release timings in ms · median / p95

| Case | Base | Current | Median change | Gate |
|---|---:|---:|---:|---|
| mixed/copy | 1.169 / 5.761 | 1.097 / 6.225 | -6.1% | pass |
| mixed/open | 0.347 / 0.494 | 0.350 / 0.625 | +0.9% | pass |
| mixed/json_decode | 0.364 / 0.924 | 0.362 / 0.867 | -0.6% | pass |
| mixed/media | 13.113 / 14.085 | 13.065 / 16.818 | -0.4% | pass |
| mixed/text | 0.834 / 1.073 | 0.841 / 2.241 | +0.8% | pass |
| mixed/gallery | 0.267 / 0.346 | 0.273 / 0.356 | +2.4% | pass |
| mixed/dense | 3.097 / 4.623 | 3.057 / 3.380 | -1.3% | pass |
| mixed/uhd | 0.156 / 0.188 | 0.156 / 0.214 | +0.2% | pass |
| mixed/total | 19.719 / 28.908 | 19.371 / 25.736 | -1.8% | pass |
| charts/copy | 0.035 / 0.039 | 0.035 / 0.366 | -1.5% | pass |
| charts/open | 0.292 / 0.371 | 0.290 / 0.665 | -0.6% | pass |
| charts/json_decode | 0.601 / 3.043 | 0.569 / 1.376 | -5.3% | pass |
| charts/line32 | 8.817 / 10.247 | 8.809 / 12.688 | -0.1% | pass |
| charts/columns3d | 0.398 / 0.539 | 0.395 / 0.493 | -0.7% | pass |
| charts/total | 10.176 / 13.034 | 10.238 / 15.981 | +0.6% | pass |
| DOM/cold | 98.550 / 167.900 | 86.550 / 151.800 | -12.2% | pass |
| DOM/first | 61.750 / 74.000 | 60.850 / 79.000 | -1.5% | pass |
| Tail/first | 71.350 / 74.000 | 71.000 / 79.000 | -0.5% | pass |
| Paint/first | 11.500 / 15.500 | 10.350 / 20.700 | -10.0% | pass |
| DOM/text | 3.500 / 5.700 | 3.450 / 4.500 | -1.4% | pass |
| Tail/text | 5.000 / 6.700 | 4.150 / 21.700 | -17.0% | pass |
| Paint/text | 26.000 / 26.150 | 26.225 / 26.600 | +0.9% | pass |
| DOM/gallery | 77.300 / 91.800 | 75.850 / 96.800 | -1.9% | pass |
| Tail/gallery | 89.750 / 95.300 | 92.600 / 111.800 | +3.2% | pass |
| Paint/gallery | 23.825 / 24.950 | 26.375 / 27.400 | +10.7% | pass |
| DOM/dense | 19.350 / 47.300 | 19.300 / 33.200 | -0.3% | pass |
| Tail/dense | 45.950 / 53.000 | 30.250 / 47.600 | -34.2% | pass |
| Paint/dense | 10.950 / 11.950 | 12.600 / 13.550 | +15.1% | pass |
| DOM/uhd | 104.400 / 171.300 | 113.150 / 176.600 | +8.4% | pass |
| Tail/uhd | 141.750 / 178.900 | 171.700 / 188.600 | +21.1% | pass |
| Paint/uhd | 19.725 / 21.950 | 17.100 / 22.350 | -13.3% | pass |

DOM/cold measures the first file selection after startup. Other DOM rows pool warm samples. Tail rows summarize block maxima and also require pooled DOM p95 growth. Paint rows summarize block medians of the wait from DOM to the second animation callback.

- mixed WASM capacity 7,864,320 → 7,864,320 bytes
- charts WASM capacity 3,473,408 → 3,473,408 bytes
- WASM file 1,078,920 → 1,078,920 bytes

### Instrumented WASM · exclusive ms per deck

| Stage | Calls | Median | p95 |
|---|---:|---:|---:|
| mixed/zip_read | 30 | 13.721 | 17.994 |
| mixed/xml_parse | 17 | 1.622 | 3.286 |
| mixed/text | 166 | 1.427 | 2.150 |
| mixed/shape_tree | 12 | 0.252 | 0.362 |
| mixed/svg_write | 4 | 0.304 | 0.421 |
| mixed/json_encode | 5 | 0.286 | 0.497 |
| charts/zip_read | 15 | 0.942 | 1.119 |
| charts/xml_parse | 15 | 4.961 | 5.546 |
| charts/chart_draw | 2 | 0.326 | 0.472 |
| charts/chart_parse | 2 | 0.347 | 0.734 |
| charts/chart_layout | 2 | 0.011 | 0.012 |
| charts/shape_tree | 6 | 0.067 | 0.073 |
| charts/svg_write | 2 | 2.381 | 3.093 |
| charts/json_encode | 3 | 0.443 | 0.622 |

### Chromium · current median ms (overlapping intervals)

| Scene | Worker round trip | JSON | SVG + layout | Images | DOM | 2 rAF |
|---|---:|---:|---:|---:|---:|---:|
| first | 20.50 | 0.10 | 4.15 | 0.00 | 60.85 | 73.50 |
| text | 0.80 | 0.10 | 2.20 | 0.00 | 3.45 | 29.55 |
| gallery | 4.70 | 0.05 | 1.25 | 68.45 | 75.85 | 102.30 |
| dense | 4.30 | 0.30 | 12.80 | 0.10 | 19.30 | 30.40 |
| uhd | 11.20 | 0.10 | 1.20 | 93.80 | 113.15 | 130.45 |

### Chromium · startup and later cycles (diagnostic only)

Median / p95 ms from request to DOM update and to the second animation callback. Each group has at most 16 samples per build, so nearest-rank p95 is the maximum. Cycle 1 includes screenshot collection after each timed scene. The release gates still use cycles 2 onward and the original open samples.

| Scene | Phase | n per build | Base DOM | Current DOM | Base 2 rAF | Current 2 rAF |
|---|---|---:|---:|---:|---:|---:|
| first | cold | 4 | 98.550 / 167.900 | 86.550 / 151.800 | 107.150 / 178.700 | 94.700 / 156.400 |
| first | reopen | 16 | 61.750 / 74.000 | 60.850 / 79.000 | 77.700 / 89.800 | 73.500 / 88.800 |
| text | cycle 1 | 4 | 4.200 / 9.700 | 3.500 / 4.300 | 24.100 / 28.900 | 28.150 / 32.400 |
| text | cycle 2 | 4 | 3.800 / 6.700 | 3.600 / 3.800 | 28.900 / 29.700 | 29.650 / 31.300 |
| text | cycle 3 | 4 | 3.550 / 5.700 | 3.400 / 21.700 | 29.650 / 30.100 | 30.250 / 53.900 |
| text | cycles 4+ | 16 | 3.500 / 4.800 | 3.400 / 4.500 | 29.500 / 42.300 | 29.500 / 30.100 |
| gallery | cycle 1 | 4 | 85.100 / 88.000 | 82.800 / 123.400 | 112.250 / 112.600 | 112.200 / 145.000 |
| gallery | cycle 2 | 4 | 73.950 / 79.800 | 81.050 / 92.700 | 96.750 / 104.200 | 110.800 / 119.300 |
| gallery | cycle 3 | 4 | 84.800 / 88.900 | 88.450 / 96.800 | 112.300 / 112.700 | 112.100 / 129.400 |
| gallery | cycles 4+ | 16 | 75.250 / 95.300 | 74.700 / 111.800 | 96.550 / 112.700 | 96.450 / 138.700 |
| dense | cycle 1 | 4 | 40.450 / 43.100 | 36.950 / 48.000 | 47.000 / 48.300 | 42.600 / 55.700 |
| dense | cycle 2 | 4 | 30.850 / 44.600 | 26.700 / 33.200 | 36.150 / 50.200 | 33.750 / 53.100 |
| dense | cycle 3 | 4 | 19.350 / 26.000 | 18.850 / 47.600 | 30.750 / 31.800 | 30.600 / 54.000 |
| dense | cycles 4+ | 16 | 18.350 / 53.000 | 18.650 / 22.500 | 30.600 / 60.800 | 30.250 / 36.400 |
| uhd | cycle 1 | 4 | 100.700 / 110.000 | 123.500 / 137.900 | 122.850 / 124.700 | 146.200 / 155.300 |
| uhd | cycle 2 | 4 | 101.700 / 130.900 | 105.650 / 165.900 | 124.350 / 155.200 | 125.600 / 175.300 |
| uhd | cycle 3 | 4 | 105.400 / 110.300 | 107.450 / 166.800 | 119.450 / 134.200 | 122.300 / 178.600 |
| uhd | cycles 4+ | 16 | 106.950 / 178.900 | 114.400 / 188.600 | 128.100 / 190.000 | 133.100 / 211.700 |

### Chromium · SVG stages (diagnostic only)

Median / p95 ms within SVG + layout. Transfer includes importing or adopting the validated root. Layout includes text measurement and placement. Stage quantiles are independent and cannot be added.

| Scene | Phase | Build | Samples | XML parse | Validate | Transfer | Fonts | Layout |
|---|---|---|---:|---:|---:|---:|---:|---:|
| first | cold | Base | 4 | 1.100 / 2.800 | 1.150 / 1.400 | 0.100 / 0.200 | 0.150 / 0.200 | 22.850 / 26.300 |
| first | cold | Current | 4 | 1.500 / 1.700 | 1.350 / 2.100 | 0.000 / 0.000 | 0.100 / 0.200 | 20.900 / 23.200 |
| first | reopen | Base | 16 | 0.500 / 3.000 | 0.300 / 0.900 | 0.100 / 0.300 | 0.000 / 0.100 | 1.900 / 5.600 |
| first | reopen | Current | 16 | 1.150 / 9.800 | 0.300 / 2.100 | 0.050 / 0.100 | 0.050 / 0.100 | 2.200 / 4.300 |
| text | cycle 1 | Base | 4 | 0.450 / 1.100 | 0.250 / 1.100 | 0.100 / 0.200 | 0.050 / 0.200 | 1.200 / 3.100 |
| text | cycle 1 | Current | 4 | 0.400 / 0.400 | 0.150 / 0.200 | 0.000 / 0.000 | 0.050 / 0.100 | 1.400 / 1.600 |
| text | cycle 2 | Base | 4 | 0.500 / 0.600 | 0.200 / 0.400 | 0.000 / 0.000 | 0.000 / 0.100 | 1.150 / 4.000 |
| text | cycle 2 | Current | 4 | 0.350 / 0.600 | 0.200 / 0.400 | 0.000 / 0.100 | 0.000 / 0.100 | 1.550 / 1.700 |
| text | cycle 3 | Base | 4 | 0.300 / 0.700 | 0.200 / 0.300 | 0.050 / 0.200 | 0.100 / 0.100 | 1.150 / 2.300 |
| text | cycle 3 | Current | 4 | 0.400 / 0.600 | 0.200 / 2.300 | 0.000 / 0.000 | 0.000 / 0.100 | 1.500 / 3.300 |
| text | cycles 4+ | Base | 16 | 0.400 / 0.500 | 0.200 / 0.200 | 0.000 / 0.200 | 0.000 / 0.100 | 1.050 / 1.700 |
| text | cycles 4+ | Current | 16 | 0.400 / 0.500 | 0.200 / 0.200 | 0.000 / 0.100 | 0.000 / 0.100 | 1.500 / 2.700 |
| gallery | cycle 1 | Base | 4 | 0.400 / 2.800 | 0.250 / 0.300 | 0.000 / 0.100 | 0.000 / 0.000 | 0.850 / 2.000 |
| gallery | cycle 1 | Current | 4 | 0.400 / 0.800 | 0.300 / 0.600 | 0.050 / 0.100 | 0.000 / 0.100 | 0.800 / 1.300 |
| gallery | cycle 2 | Base | 4 | 0.350 / 1.000 | 0.200 / 0.200 | 0.000 / 0.100 | 0.050 / 0.100 | 0.750 / 0.800 |
| gallery | cycle 2 | Current | 4 | 0.300 / 0.400 | 0.300 / 0.500 | 0.000 / 0.100 | 0.100 / 0.100 | 0.800 / 1.900 |
| gallery | cycle 3 | Base | 4 | 0.300 / 0.400 | 0.100 / 0.200 | 0.050 / 0.200 | 0.000 / 0.000 | 0.650 / 1.000 |
| gallery | cycle 3 | Current | 4 | 0.400 / 0.400 | 0.200 / 0.300 | 0.000 / 0.100 | 0.000 / 0.000 | 0.700 / 0.800 |
| gallery | cycles 4+ | Base | 16 | 0.400 / 0.500 | 0.200 / 0.300 | 0.100 / 0.100 | 0.000 / 0.100 | 0.700 / 3.600 |
| gallery | cycles 4+ | Current | 16 | 0.400 / 6.000 | 0.100 / 0.300 | 0.100 / 0.200 | 0.000 / 0.100 | 0.600 / 1.100 |
| dense | cycle 1 | Base | 4 | 7.900 / 9.100 | 3.100 / 3.700 | 0.900 / 1.100 | 0.200 / 0.200 | 16.550 / 17.900 |
| dense | cycle 1 | Current | 4 | 7.400 / 13.500 | 3.550 / 4.000 | 0.100 / 0.100 | 0.200 / 3.700 | 15.900 / 19.300 |
| dense | cycle 2 | Base | 4 | 8.600 / 22.200 | 2.650 / 4.800 | 0.650 / 1.400 | 0.100 / 0.200 | 8.650 / 11.400 |
| dense | cycle 2 | Current | 4 | 9.000 / 12.500 | 2.400 / 2.700 | 0.150 / 0.400 | 0.250 / 0.400 | 9.100 / 11.700 |
| dense | cycle 3 | Base | 4 | 3.050 / 6.000 | 1.500 / 1.900 | 0.500 / 0.500 | 0.100 / 0.200 | 7.800 / 11.300 |
| dense | cycle 3 | Current | 4 | 3.450 / 11.600 | 2.000 / 3.400 | 0.150 / 0.400 | 0.100 / 0.100 | 8.150 / 26.800 |
| dense | cycles 4+ | Base | 16 | 3.000 / 26.600 | 1.500 / 5.500 | 0.450 / 0.800 | 0.100 / 0.300 | 6.750 / 36.000 |
| dense | cycles 4+ | Current | 16 | 3.300 / 4.900 | 1.400 / 2.300 | 0.100 / 0.400 | 0.100 / 0.200 | 7.150 / 11.100 |
| uhd | cycle 1 | Base | 4 | 0.250 / 0.300 | 0.100 / 0.200 | 0.050 / 0.100 | 0.000 / 0.000 | 0.800 / 0.900 |
| uhd | cycle 1 | Current | 4 | 0.300 / 0.300 | 0.150 / 0.300 | 0.050 / 0.100 | 0.000 / 0.000 | 1.000 / 1.200 |
| uhd | cycle 2 | Base | 4 | 0.250 / 0.300 | 0.100 / 0.300 | 0.000 / 0.100 | 0.000 / 0.100 | 0.900 / 0.900 |
| uhd | cycle 2 | Current | 4 | 0.250 / 0.500 | 0.050 / 0.200 | 0.000 / 0.100 | 0.000 / 0.100 | 0.800 / 0.900 |
| uhd | cycle 3 | Base | 4 | 0.200 / 0.300 | 0.150 / 3.300 | 0.000 / 0.100 | 0.000 / 0.000 | 0.650 / 4.800 |
| uhd | cycle 3 | Current | 4 | 0.250 / 0.400 | 0.150 / 1.000 | 0.000 / 0.100 | 0.000 / 0.100 | 0.700 / 1.000 |
| uhd | cycles 4+ | Base | 16 | 0.200 / 0.400 | 0.100 / 0.200 | 0.000 / 0.100 | 0.000 / 0.100 | 0.800 / 1.300 |
| uhd | cycles 4+ | Current | 16 | 0.250 / 0.600 | 0.100 / 0.400 | 0.000 / 0.100 | 0.000 / 0.100 | 0.800 / 2.200 |

### Chromium · synchronous viewport reads (diagnostic only)

Calls per samples and median / p95 ms per publication, including skipped reads. N/A indicates a build with inline sizing. Resize callbacks are excluded.

| Scene | Base calls | Base ms | Current calls | Current ms |
|---|---:|---:|---:|---:|
| cold | 4/4 | 0.200 / 0.300 | 0/4 | 0.000 / 0.000 |
| first | 16/16 | 0.100 / 0.400 | 0/16 | 0.000 / 0.000 |
| text | 24/24 | 0.500 / 0.700 | 0/24 | 0.000 / 0.000 |
| gallery | 24/24 | 0.500 / 0.700 | 24/24 | 0.500 / 0.700 |
| dense | 24/24 | 0.600 / 1.000 | 0/24 | 0.000 / 0.000 |
| uhd | 24/24 | 0.100 / 0.700 | 24/24 | 0.200 / 0.700 |

**PASS**
