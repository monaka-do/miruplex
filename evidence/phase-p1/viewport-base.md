## Miruplex performance

Release timings in ms · median / p95

| Case | Base | Current | Median change | Gate |
|---|---:|---:|---:|---|
| mixed/copy | 1.132 / 7.271 | 1.170 / 8.640 | +3.4% | pass |
| mixed/open | 0.393 / 0.900 | 0.377 / 0.723 | -4.0% | pass |
| mixed/json_decode | 0.455 / 1.055 | 0.431 / 1.441 | -5.3% | pass |
| mixed/media | 14.037 / 18.787 | 13.890 / 25.474 | -1.0% | pass |
| mixed/text | 0.924 / 1.450 | 0.879 / 1.202 | -4.8% | pass |
| mixed/gallery | 0.296 / 0.533 | 0.285 / 0.430 | -3.7% | pass |
| mixed/dense | 3.235 / 4.520 | 3.189 / 5.549 | -1.4% | pass |
| mixed/uhd | 0.163 / 0.345 | 0.165 / 0.410 | +1.7% | pass |
| mixed/total | 20.869 / 32.968 | 20.847 / 43.361 | -0.1% | pass |
| charts/copy | 0.034 / 0.075 | 0.035 / 0.205 | +1.3% | pass |
| charts/open | 0.316 / 0.435 | 0.301 / 0.693 | -4.9% | pass |
| charts/json_decode | 0.645 / 3.165 | 0.637 / 1.376 | -1.1% | pass |
| charts/line32 | 8.807 / 13.519 | 8.862 / 10.453 | +0.6% | pass |
| charts/columns3d | 0.404 / 0.551 | 0.396 / 0.558 | -2.1% | pass |
| charts/total | 10.271 / 16.481 | 10.243 / 12.296 | -0.3% | pass |
| DOM/cold | 90.400 / 91.400 | 89.600 / 91.700 | -0.9% | pass |
| DOM/first | 59.900 / 113.700 | 64.450 / 81.900 | +7.6% | pass |
| Tail/first | 73.400 / 113.700 | 74.750 / 81.900 | +1.8% | pass |
| Paint/first | 12.925 / 16.300 | 11.475 / 23.700 | -11.2% | pass |
| DOM/text | 3.500 / 4.500 | 3.600 / 4.700 | +2.9% | pass |
| Tail/text | 3.850 / 5.200 | 4.150 / 5.100 | +7.8% | pass |
| Paint/text | 25.675 / 26.200 | 25.800 / 25.900 | +0.5% | pass |
| DOM/gallery | 79.750 / 93.000 | 79.250 / 111.100 | -0.6% | pass |
| Tail/gallery | 91.200 / 96.500 | 106.950 / 120.000 | +17.3% | pass |
| Paint/gallery | 23.325 / 27.000 | 21.575 / 24.350 | -7.5% | pass |
| DOM/dense | 20.600 / 30.800 | 20.750 / 39.000 | +0.7% | pass |
| Tail/dense | 30.450 / 58.000 | 35.500 / 55.300 | +16.6% | pass |
| Paint/dense | 11.325 / 12.200 | 11.025 / 12.100 | -2.6% | pass |
| DOM/uhd | 114.600 / 184.500 | 108.100 / 167.000 | -5.7% | pass |
| Tail/uhd | 173.900 / 224.700 | 152.950 / 177.100 | -12.0% | pass |
| Paint/uhd | 18.825 / 23.000 | 19.050 / 21.700 | +1.2% | pass |

DOM/cold measures the first file selection after startup. Other DOM rows pool warm samples. Tail rows summarize block maxima and also require pooled DOM p95 growth. Paint rows summarize block medians of the wait from DOM to the second animation callback.

- mixed WASM capacity 7,864,320 → 7,864,320 bytes
- charts WASM capacity 3,473,408 → 3,473,408 bytes
- WASM file 1,078,920 → 1,078,920 bytes

### Instrumented WASM · exclusive ms per deck

| Stage | Calls | Median | p95 |
|---|---:|---:|---:|
| mixed/zip_read | 30 | 14.022 | 15.463 |
| mixed/xml_parse | 17 | 1.629 | 1.931 |
| mixed/text | 166 | 1.413 | 1.878 |
| mixed/shape_tree | 12 | 0.239 | 0.322 |
| mixed/svg_write | 4 | 0.315 | 0.504 |
| mixed/json_encode | 5 | 0.282 | 0.378 |
| charts/zip_read | 15 | 0.982 | 2.229 |
| charts/xml_parse | 15 | 4.886 | 5.185 |
| charts/chart_draw | 2 | 0.319 | 0.395 |
| charts/chart_parse | 2 | 0.361 | 0.737 |
| charts/chart_layout | 2 | 0.010 | 0.012 |
| charts/shape_tree | 6 | 0.069 | 0.153 |
| charts/svg_write | 2 | 2.411 | 3.643 |
| charts/json_encode | 3 | 0.449 | 1.451 |

### Chromium · current median ms (overlapping intervals)

| Scene | Worker round trip | JSON | SVG + layout | Images | DOM | 2 rAF |
|---|---:|---:|---:|---:|---:|---:|
| first | 24.60 | 0.10 | 3.10 | 0.10 | 64.45 | 81.85 |
| text | 0.80 | 0.10 | 2.15 | 0.00 | 3.60 | 29.35 |
| gallery | 4.75 | 0.10 | 1.20 | 72.45 | 79.25 | 104.60 |
| dense | 5.10 | 0.40 | 13.60 | 0.10 | 20.75 | 31.75 |
| uhd | 12.50 | 0.10 | 1.20 | 90.85 | 108.10 | 126.35 |

### Chromium · startup and later cycles (diagnostic only)

Median / p95 ms from request to DOM update and to the second animation callback. Each group has at most 16 samples per build, so nearest-rank p95 is the maximum. Cycle 1 includes screenshot collection after each timed scene. The release gates still use cycles 2 onward and the original open samples.

| Scene | Phase | n per build | Base DOM | Current DOM | Base 2 rAF | Current 2 rAF |
|---|---|---:|---:|---:|---:|---:|
| first | cold | 4 | 90.400 / 91.400 | 89.600 / 91.700 | 97.300 / 102.800 | 95.000 / 102.800 |
| first | reopen | 16 | 59.900 / 113.700 | 64.450 / 81.900 | 80.350 / 120.000 | 81.850 / 111.500 |
| text | cycle 1 | 4 | 3.450 / 3.800 | 4.050 / 4.100 | 21.450 / 26.000 | 23.200 / 28.600 |
| text | cycle 2 | 4 | 3.500 / 3.600 | 3.600 / 5.100 | 29.600 / 33.000 | 29.400 / 29.600 |
| text | cycle 3 | 4 | 3.500 / 5.200 | 3.350 / 3.700 | 29.350 / 29.500 | 29.200 / 29.800 |
| text | cycles 4+ | 16 | 3.550 / 4.500 | 3.600 / 4.700 | 29.300 / 29.700 | 29.350 / 30.000 |
| gallery | cycle 1 | 4 | 87.300 / 90.300 | 95.350 / 115.500 | 110.600 / 113.100 | 119.850 / 146.200 |
| gallery | cycle 2 | 4 | 77.850 / 79.200 | 87.250 / 97.100 | 105.350 / 108.300 | 110.350 / 121.300 |
| gallery | cycle 3 | 4 | 87.250 / 90.300 | 77.900 / 111.100 | 109.350 / 112.700 | 96.500 / 143.200 |
| gallery | cycles 4+ | 16 | 80.400 / 96.500 | 79.250 / 120.000 | 111.400 / 129.000 | 103.900 / 145.800 |
| dense | cycle 1 | 4 | 39.900 / 44.000 | 52.250 / 57.700 | 44.350 / 50.200 | 60.200 / 66.100 |
| dense | cycle 2 | 4 | 30.450 / 58.000 | 35.500 / 55.300 | 34.900 / 63.400 | 41.150 / 64.800 |
| dense | cycle 3 | 4 | 20.100 / 21.900 | 19.800 / 24.700 | 31.050 / 36.600 | 30.700 / 39.700 |
| dense | cycles 4+ | 16 | 19.500 / 26.500 | 19.700 / 23.400 | 30.400 / 36.900 | 30.100 / 36.600 |
| uhd | cycle 1 | 4 | 105.250 / 109.700 | 104.500 / 127.500 | 121.950 / 125.900 | 126.800 / 142.200 |
| uhd | cycle 2 | 4 | 116.450 / 148.400 | 98.900 / 133.300 | 139.750 / 170.900 | 122.550 / 156.900 |
| uhd | cycle 3 | 4 | 165.750 / 224.700 | 109.050 / 122.900 | 185.350 / 246.800 | 126.150 / 146.800 |
| uhd | cycles 4+ | 16 | 110.650 / 175.700 | 108.700 / 177.100 | 129.150 / 186.500 | 127.800 / 195.700 |

### Chromium · SVG stages (diagnostic only)

Median / p95 ms within SVG + layout. Transfer includes importing or adopting the validated root. Layout includes text measurement and placement. Stage quantiles are independent and cannot be added.

| Scene | Phase | Build | Samples | XML parse | Validate | Transfer | Fonts | Layout |
|---|---|---|---:|---:|---:|---:|---:|---:|
| first | cold | Base | 4 | 1.550 / 2.300 | 2.600 / 3.600 | 0.150 / 0.200 | 0.150 / 0.200 | 21.700 / 22.800 |
| first | cold | Current | 4 | 0.850 / 1.000 | 1.050 / 1.300 | 0.000 / 0.000 | 0.200 / 0.300 | 21.800 / 22.700 |
| first | reopen | Base | 16 | 0.600 / 2.200 | 0.300 / 1.200 | 0.100 / 0.400 | 0.000 / 0.100 | 1.850 / 3.600 |
| first | reopen | Current | 16 | 0.600 / 2.200 | 0.200 / 0.400 | 0.000 / 0.100 | 0.000 / 0.200 | 2.100 / 4.600 |
| text | cycle 1 | Base | 4 | 0.400 / 0.400 | 0.250 / 0.300 | 0.100 / 0.100 | 0.000 / 0.000 | 1.450 / 1.500 |
| text | cycle 1 | Current | 4 | 0.400 / 0.600 | 0.250 / 0.400 | 0.000 / 0.000 | 0.000 / 0.100 | 1.700 / 1.800 |
| text | cycle 2 | Base | 4 | 0.500 / 0.500 | 0.100 / 0.200 | 0.050 / 0.100 | 0.050 / 0.100 | 1.450 / 1.600 |
| text | cycle 2 | Current | 4 | 0.450 / 0.600 | 0.150 / 0.200 | 0.000 / 0.000 | 0.000 / 0.100 | 1.600 / 2.400 |
| text | cycle 3 | Base | 4 | 0.400 / 1.500 | 0.100 / 0.300 | 0.100 / 0.100 | 0.000 / 0.000 | 1.550 / 1.700 |
| text | cycle 3 | Current | 4 | 0.400 / 0.400 | 0.100 / 0.200 | 0.000 / 0.100 | 0.000 / 0.100 | 1.500 / 1.800 |
| text | cycles 4+ | Base | 16 | 0.400 / 0.700 | 0.200 / 0.300 | 0.000 / 0.100 | 0.000 / 0.100 | 1.500 / 2.100 |
| text | cycles 4+ | Current | 16 | 0.500 / 0.600 | 0.200 / 0.300 | 0.000 / 0.100 | 0.000 / 0.200 | 1.550 / 2.500 |
| gallery | cycle 1 | Base | 4 | 0.300 / 0.500 | 0.300 / 0.600 | 0.100 / 0.100 | 0.000 / 0.100 | 1.050 / 1.400 |
| gallery | cycle 1 | Current | 4 | 0.400 / 0.500 | 0.300 / 0.400 | 0.100 / 0.100 | 0.000 / 0.100 | 1.250 / 3.300 |
| gallery | cycle 2 | Base | 4 | 0.500 / 0.800 | 0.250 / 0.300 | 0.000 / 0.000 | 0.050 / 0.100 | 0.650 / 0.800 |
| gallery | cycle 2 | Current | 4 | 0.400 / 3.200 | 0.200 / 0.300 | 0.050 / 0.100 | 0.000 / 0.000 | 0.750 / 2.300 |
| gallery | cycle 3 | Base | 4 | 0.350 / 0.500 | 0.200 / 0.300 | 0.000 / 0.100 | 0.000 / 0.100 | 0.700 / 0.700 |
| gallery | cycle 3 | Current | 4 | 0.250 / 0.500 | 0.200 / 0.200 | 0.100 / 0.100 | 0.000 / 0.000 | 0.650 / 0.800 |
| gallery | cycles 4+ | Base | 16 | 0.300 / 0.500 | 0.200 / 0.200 | 0.000 / 0.200 | 0.000 / 0.100 | 0.600 / 0.900 |
| gallery | cycles 4+ | Current | 16 | 0.300 / 0.500 | 0.150 / 0.200 | 0.000 / 0.200 | 0.100 / 0.100 | 0.650 / 1.000 |
| dense | cycle 1 | Base | 4 | 9.500 / 10.600 | 3.000 / 3.300 | 0.750 / 1.000 | 0.100 / 0.200 | 16.400 / 19.400 |
| dense | cycle 1 | Current | 4 | 9.750 / 10.700 | 4.100 / 8.200 | 0.100 / 0.300 | 0.250 / 4.600 | 19.150 / 29.900 |
| dense | cycle 2 | Base | 4 | 7.300 / 37.800 | 3.500 / 4.900 | 0.550 / 0.800 | 0.150 / 0.200 | 8.150 / 11.100 |
| dense | cycle 2 | Current | 4 | 9.950 / 13.500 | 4.750 / 10.200 | 0.100 / 0.400 | 0.200 / 0.300 | 10.450 / 26.400 |
| dense | cycle 3 | Base | 4 | 2.950 / 3.500 | 1.500 / 2.700 | 0.500 / 0.600 | 0.100 / 0.100 | 7.900 / 10.700 |
| dense | cycle 3 | Current | 4 | 3.400 / 3.700 | 1.400 / 2.300 | 0.100 / 0.200 | 0.100 / 0.100 | 8.200 / 10.100 |
| dense | cycles 4+ | Base | 16 | 3.200 / 4.500 | 1.550 / 2.100 | 0.400 / 1.100 | 0.100 / 0.800 | 7.000 / 12.400 |
| dense | cycles 4+ | Current | 16 | 3.600 / 4.900 | 1.500 / 2.600 | 0.100 / 0.200 | 0.100 / 0.400 | 7.750 / 10.600 |
| uhd | cycle 1 | Base | 4 | 0.200 / 0.300 | 0.150 / 0.300 | 0.000 / 0.100 | 0.050 / 0.100 | 0.800 / 1.000 |
| uhd | cycle 1 | Current | 4 | 0.250 / 0.300 | 0.200 / 0.300 | 0.100 / 0.100 | 0.000 / 0.000 | 0.900 / 0.900 |
| uhd | cycle 2 | Base | 4 | 0.350 / 1.000 | 0.100 / 0.200 | 0.000 / 0.100 | 0.000 / 0.100 | 0.850 / 0.900 |
| uhd | cycle 2 | Current | 4 | 0.300 / 0.400 | 0.000 / 0.100 | 0.050 / 0.200 | 0.000 / 0.100 | 0.800 / 0.900 |
| uhd | cycle 3 | Base | 4 | 0.250 / 0.300 | 0.100 / 0.100 | 0.000 / 0.000 | 0.000 / 0.000 | 0.900 / 1.900 |
| uhd | cycle 3 | Current | 4 | 0.250 / 0.300 | 0.100 / 0.100 | 0.000 / 0.100 | 0.000 / 0.100 | 0.800 / 0.900 |
| uhd | cycles 4+ | Base | 16 | 0.200 / 3.500 | 0.100 / 0.200 | 0.000 / 0.200 | 0.000 / 0.200 | 0.800 / 1.500 |
| uhd | cycles 4+ | Current | 16 | 0.200 / 0.400 | 0.100 / 0.300 | 0.050 / 0.100 | 0.000 / 0.200 | 0.850 / 3.400 |

### Chromium · synchronous viewport reads (diagnostic only)

Calls per samples and median / p95 ms per publication, including skipped reads. N/A indicates a build with inline sizing. Resize callbacks are excluded.

| Scene | Base calls | Base ms | Current calls | Current ms |
|---|---:|---:|---:|---:|
| cold | 0/4 | 0.000 / 0.000 | 0/4 | 0.000 / 0.000 |
| first | 0/16 | 0.000 / 0.000 | 0/16 | 0.000 / 0.000 |
| text | 0/24 | 0.000 / 0.000 | 0/24 | 0.000 / 0.000 |
| gallery | 24/24 | 0.500 / 0.700 | 24/24 | 0.500 / 0.800 |
| dense | 0/24 | 0.000 / 0.000 | 0/24 | 0.000 / 0.000 |
| uhd | 24/24 | 0.150 / 0.800 | 24/24 | 0.100 / 0.600 |

**PASS**
