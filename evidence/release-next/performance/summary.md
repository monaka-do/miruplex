## Miruplex performance

Release timings in ms · median / p95

| Case | Base | Current | Median change | Gate |
|---|---:|---:|---:|---|
| mixed/copy | 2.234 / 6.748 | 3.258 / 15.967 | +45.9% | pass |
| mixed/open | 0.626 / 2.569 | 0.610 / 2.795 | -2.6% | pass |
| mixed/json_decode | 0.654 / 1.312 | 0.767 / 2.044 | +17.2% | pass |
| mixed/media | 24.817 / 46.653 | 23.957 / 49.762 | -3.5% | pass |
| mixed/text | 1.268 / 2.915 | 1.333 / 4.162 | +5.1% | pass |
| mixed/gallery | 0.368 / 1.013 | 0.413 / 0.888 | +12.2% | pass |
| mixed/dense | 4.796 / 8.465 | 4.656 / 9.451 | -2.9% | pass |
| mixed/uhd | 0.258 / 1.353 | 0.243 / 2.401 | -6.1% | pass |
| mixed/total | 37.034 / 69.671 | 37.743 / 70.032 | +1.9% | pass |
| charts/copy | 0.061 / 0.165 | 0.057 / 0.282 | -5.2% | pass |
| charts/open | 0.444 / 0.930 | 0.461 / 1.517 | +3.9% | pass |
| charts/json_decode | 1.013 / 4.170 | 0.923 / 2.805 | -8.9% | pass |
| charts/line32 | 12.482 / 31.490 | 12.997 / 40.938 | +4.1% | pass |
| charts/columns3d | 0.644 / 1.427 | 0.610 / 1.019 | -5.2% | pass |
| charts/total | 15.201 / 36.332 | 15.487 / 45.405 | +1.9% | pass |
| DOM/cold | 160.850 / 199.500 | 167.700 / 191.600 | +4.3% | pass |
| DOM/first | 115.150 / 160.700 | 126.700 / 204.500 | +10.0% | pass |
| Tail/first | 140.000 / 160.700 | 182.750 / 204.500 | +30.5% | pass |
| Paint/first | 18.000 / 23.600 | 12.900 / 20.850 | -28.3% | pass |
| DOM/text | 5.000 / 7.200 | 5.300 / 7.300 | +6.0% | pass |
| Tail/text | 6.750 / 8.900 | 6.750 / 7.500 | +0.0% | pass |
| Paint/text | 20.750 / 21.250 | 21.400 / 22.450 | +3.1% | pass |
| DOM/gallery | 131.600 / 194.400 | 128.300 / 150.600 | -2.5% | pass |
| Tail/gallery | 169.300 / 236.800 | 147.400 / 158.300 | -12.9% | pass |
| Paint/gallery | 24.225 / 25.050 | 26.950 / 28.600 | +11.2% | pass |
| DOM/dense | 33.550 / 54.400 | 31.000 / 49.300 | -7.6% | pass |
| Tail/dense | 54.350 / 65.600 | 45.900 / 50.400 | -15.5% | pass |
| Paint/dense | 10.025 / 11.400 | 7.075 / 7.500 | -29.4% | pass |
| DOM/uhd | 185.900 / 258.700 | 191.500 / 276.700 | +3.0% | pass |
| Tail/uhd | 232.250 / 298.700 | 272.350 / 293.400 | +17.3% | pass |
| Paint/uhd | 14.775 / 15.450 | 14.250 / 15.400 | -3.6% | pass |

DOM/cold measures the first file selection after startup. Other DOM rows pool warm samples. Tail rows summarize block maxima and also require pooled DOM p95 growth. Paint rows summarize block medians of the wait from DOM to the second animation callback.

- mixed WASM capacity 7,864,320 → 7,864,320 bytes
- charts WASM capacity 3,473,408 → 3,473,408 bytes
- WASM file 1,079,013 → 1,079,013 bytes

### Instrumented WASM · exclusive ms per deck

| Stage | Calls | Median | p95 |
|---|---:|---:|---:|
| mixed/zip_read | 30 | 23.330 | 117.811 |
| mixed/xml_parse | 17 | 2.349 | 3.903 |
| mixed/text | 166 | 2.055 | 3.173 |
| mixed/shape_tree | 12 | 0.353 | 0.605 |
| mixed/svg_write | 4 | 0.411 | 0.746 |
| mixed/json_encode | 5 | 0.366 | 0.662 |
| charts/zip_read | 15 | 1.496 | 5.147 |
| charts/xml_parse | 15 | 6.730 | 14.514 |
| charts/chart_draw | 2 | 0.483 | 1.751 |
| charts/chart_parse | 2 | 0.652 | 1.871 |
| charts/chart_layout | 2 | 0.015 | 4.284 |
| charts/shape_tree | 6 | 0.170 | 0.454 |
| charts/svg_write | 2 | 3.504 | 11.563 |
| charts/json_encode | 3 | 0.580 | 2.000 |

### Chromium · current median ms (overlapping intervals)

| Scene | Worker round trip | JSON | SVG + layout | Images | DOM | 2 rAF |
|---|---:|---:|---:|---:|---:|---:|
| first | 43.20 | 0.20 | 6.70 | 0.10 | 126.70 | 144.45 |
| text | 1.20 | 0.10 | 3.00 | 0.10 | 5.30 | 26.15 |
| gallery | 7.00 | 0.10 | 1.70 | 116.65 | 128.30 | 150.65 |
| dense | 6.80 | 0.60 | 21.00 | 0.10 | 31.00 | 36.95 |
| uhd | 19.30 | 0.10 | 1.55 | 167.85 | 191.50 | 205.15 |

### Chromium · startup and later cycles (diagnostic only)

Median / p95 ms from request to DOM update and to the second animation callback. Each group has at most 16 samples per build, so nearest-rank p95 is the maximum. Cycle 1 includes screenshot collection after each timed scene. The release gates still use cycles 2 onward and the original open samples.

| Scene | Phase | n per build | Base DOM | Current DOM | Base 2 rAF | Current 2 rAF |
|---|---|---:|---:|---:|---:|---:|
| first | cold | 4 | 160.850 / 199.500 | 167.700 / 191.600 | 166.500 / 206.200 | 174.200 / 211.700 |
| first | reopen | 16 | 115.150 / 160.700 | 126.700 / 204.500 | 132.150 / 179.400 | 144.450 / 215.600 |
| text | cycle 1 | 4 | 6.100 / 10.300 | 6.200 / 9.300 | 30.950 / 34.600 | 30.500 / 31.300 |
| text | cycle 2 | 4 | 4.900 / 5.400 | 5.250 / 7.300 | 25.200 / 27.100 | 28.400 / 28.800 |
| text | cycle 3 | 4 | 5.350 / 6.300 | 5.800 / 7.500 | 27.100 / 28.000 | 26.550 / 28.500 |
| text | cycles 4+ | 16 | 5.050 / 8.900 | 5.200 / 6.000 | 26.750 / 28.600 | 25.750 / 29.600 |
| gallery | cycle 1 | 4 | 149.200 / 158.900 | 142.250 / 149.500 | 174.250 / 177.900 | 166.600 / 175.600 |
| gallery | cycle 2 | 4 | 131.950 / 194.400 | 121.600 / 128.600 | 156.700 / 225.500 | 144.200 / 155.200 |
| gallery | cycle 3 | 4 | 138.200 / 144.200 | 127.800 / 150.600 | 160.750 / 161.700 | 153.100 / 178.200 |
| gallery | cycles 4+ | 16 | 130.500 / 236.800 | 130.200 / 158.300 | 160.450 / 258.800 | 157.300 / 176.700 |
| dense | cycle 1 | 4 | 66.000 / 79.300 | 65.600 / 67.800 | 86.650 / 92.800 | 76.100 / 79.300 |
| dense | cycle 2 | 4 | 52.500 / 54.400 | 45.900 / 50.400 | 64.700 / 80.400 | 52.700 / 58.500 |
| dense | cycle 3 | 4 | 25.800 / 35.800 | 33.150 / 38.700 | 32.300 / 46.900 | 43.300 / 49.900 |
| dense | cycles 4+ | 16 | 31.550 / 65.600 | 27.000 / 39.700 | 44.800 / 76.600 | 34.250 / 47.500 |
| uhd | cycle 1 | 4 | 190.100 / 210.600 | 175.100 / 184.600 | 209.300 / 239.100 | 189.250 / 198.700 |
| uhd | cycle 2 | 4 | 198.200 / 258.700 | 191.500 / 221.700 | 206.550 / 274.700 | 203.550 / 239.300 |
| uhd | cycle 3 | 4 | 177.500 / 187.800 | 237.800 / 264.100 | 194.150 / 202.200 | 247.900 / 274.900 |
| uhd | cycles 4+ | 16 | 185.900 / 298.700 | 181.450 / 293.400 | 197.600 / 318.000 | 200.050 / 305.500 |

### Chromium · SVG stages (diagnostic only)

Median / p95 ms within SVG + layout. Transfer includes importing or adopting the validated root. Layout includes text measurement and placement. Stage quantiles are independent and cannot be added.

| Scene | Phase | Build | Samples | XML parse | Validate | Transfer | Fonts | Layout |
|---|---|---|---:|---:|---:|---:|---:|---:|
| first | cold | Base | 4 | 1.400 / 2.200 | 2.650 / 6.000 | 0.050 / 0.200 | 0.350 / 0.400 | 34.600 / 40.400 |
| first | cold | Current | 4 | 1.250 / 3.500 | 2.550 / 3.200 | 0.050 / 0.100 | 0.350 / 0.400 | 36.300 / 43.200 |
| first | reopen | Base | 16 | 1.200 / 4.100 | 0.300 / 3.000 | 0.000 / 0.200 | 0.000 / 0.400 | 3.300 / 6.500 |
| first | reopen | Current | 16 | 1.350 / 5.500 | 0.400 / 1.300 | 0.050 / 1.300 | 0.050 / 0.100 | 4.050 / 16.100 |
| text | cycle 1 | Base | 4 | 0.500 / 2.100 | 0.300 / 0.600 | 0.000 / 0.000 | 0.100 / 0.200 | 2.300 / 2.800 |
| text | cycle 1 | Current | 4 | 0.600 / 0.700 | 0.450 / 0.700 | 0.000 / 0.000 | 0.100 / 0.100 | 2.300 / 5.200 |
| text | cycle 2 | Base | 4 | 0.550 / 0.700 | 0.150 / 0.400 | 0.050 / 0.100 | 0.000 / 0.100 | 2.000 / 2.700 |
| text | cycle 2 | Current | 4 | 0.500 / 0.500 | 0.250 / 0.600 | 0.000 / 0.100 | 0.000 / 0.000 | 2.250 / 2.500 |
| text | cycle 3 | Base | 4 | 0.500 / 0.600 | 0.400 / 0.600 | 0.000 / 0.000 | 0.050 / 0.200 | 2.750 / 3.000 |
| text | cycle 3 | Current | 4 | 0.650 / 0.800 | 0.200 / 0.400 | 0.000 / 0.100 | 0.000 / 0.100 | 2.000 / 2.600 |
| text | cycles 4+ | Base | 16 | 0.550 / 2.200 | 0.200 / 1.100 | 0.000 / 0.100 | 0.000 / 0.100 | 2.100 / 4.100 |
| text | cycles 4+ | Current | 16 | 0.500 / 0.800 | 0.200 / 0.800 | 0.000 / 0.200 | 0.000 / 0.300 | 2.400 / 3.300 |
| gallery | cycle 1 | Base | 4 | 0.800 / 1.000 | 0.350 / 0.500 | 0.100 / 0.200 | 0.000 / 0.100 | 1.550 / 2.100 |
| gallery | cycle 1 | Current | 4 | 0.350 / 0.400 | 0.400 / 0.800 | 0.100 / 0.200 | 0.000 / 0.100 | 1.100 / 1.400 |
| gallery | cycle 2 | Base | 4 | 0.400 / 0.500 | 0.350 / 0.700 | 0.100 / 0.100 | 0.100 / 0.200 | 1.050 / 1.300 |
| gallery | cycle 2 | Current | 4 | 0.300 / 0.700 | 0.550 / 1.100 | 0.000 / 0.100 | 0.150 / 0.200 | 1.150 / 1.300 |
| gallery | cycle 3 | Base | 4 | 0.600 / 0.800 | 0.150 / 0.300 | 0.000 / 0.000 | 0.050 / 0.100 | 1.100 / 1.300 |
| gallery | cycle 3 | Current | 4 | 0.500 / 0.700 | 0.150 / 0.400 | 0.100 / 0.300 | 0.000 / 0.000 | 1.050 / 1.500 |
| gallery | cycles 4+ | Base | 16 | 0.400 / 1.200 | 0.200 / 0.600 | 0.100 / 0.200 | 0.000 / 0.300 | 0.950 / 1.700 |
| gallery | cycles 4+ | Current | 16 | 0.400 / 0.700 | 0.200 / 0.300 | 0.100 / 0.100 | 0.000 / 0.100 | 0.900 / 1.900 |
| dense | cycle 1 | Base | 4 | 14.600 / 17.300 | 5.050 / 7.400 | 0.200 / 0.300 | 0.150 / 0.200 | 25.000 / 27.200 |
| dense | cycle 1 | Current | 4 | 13.850 / 23.300 | 4.700 / 7.200 | 0.200 / 0.300 | 0.250 / 0.400 | 24.800 / 31.500 |
| dense | cycle 2 | Base | 4 | 13.850 / 18.700 | 7.950 / 10.400 | 0.150 / 0.200 | 0.300 / 0.400 | 15.950 / 20.300 |
| dense | cycle 2 | Current | 4 | 11.500 / 21.000 | 4.200 / 6.100 | 0.150 / 0.600 | 0.550 / 1.600 | 16.200 / 19.500 |
| dense | cycle 3 | Base | 4 | 4.350 / 6.100 | 1.800 / 2.200 | 0.100 / 0.100 | 0.100 / 0.700 | 11.350 / 18.200 |
| dense | cycle 3 | Current | 4 | 4.300 / 7.400 | 2.450 / 4.400 | 0.100 / 0.500 | 0.100 / 0.300 | 14.800 / 21.200 |
| dense | cycles 4+ | Base | 16 | 5.500 / 10.500 | 1.900 / 7.600 | 0.100 / 0.200 | 0.150 / 0.600 | 11.350 / 43.800 |
| dense | cycles 4+ | Current | 16 | 4.700 / 9.000 | 2.150 / 4.500 | 0.100 / 0.300 | 0.100 / 0.300 | 11.000 / 20.400 |
| uhd | cycle 1 | Base | 4 | 0.300 / 0.400 | 0.150 / 0.300 | 0.150 / 0.200 | 0.000 / 0.000 | 1.350 / 2.000 |
| uhd | cycle 1 | Current | 4 | 0.450 / 1.800 | 0.200 / 0.700 | 0.000 / 0.000 | 0.000 / 0.000 | 1.350 / 1.600 |
| uhd | cycle 2 | Base | 4 | 0.300 / 0.300 | 0.200 / 0.500 | 0.050 / 0.200 | 0.050 / 0.100 | 1.100 / 2.400 |
| uhd | cycle 2 | Current | 4 | 0.300 / 0.400 | 0.100 / 0.100 | 0.100 / 0.100 | 0.000 / 0.000 | 0.950 / 1.200 |
| uhd | cycle 3 | Base | 4 | 0.450 / 0.700 | 0.100 / 0.200 | 0.050 / 0.100 | 0.050 / 0.100 | 1.350 / 2.100 |
| uhd | cycle 3 | Current | 4 | 0.250 / 0.600 | 0.100 / 0.200 | 0.000 / 0.100 | 0.050 / 0.100 | 1.150 / 1.700 |
| uhd | cycles 4+ | Base | 16 | 0.300 / 4.600 | 0.100 / 0.400 | 0.050 / 0.500 | 0.000 / 0.200 | 1.100 / 2.500 |
| uhd | cycles 4+ | Current | 16 | 0.300 / 0.600 | 0.100 / 0.300 | 0.100 / 0.300 | 0.000 / 0.100 | 1.000 / 2.400 |

### Chromium · synchronous viewport reads (diagnostic only)

Calls per samples and median / p95 ms per publication, including skipped reads. N/A indicates a build with inline sizing. Resize callbacks are excluded.

| Scene | Base calls | Base ms | Current calls | Current ms |
|---|---:|---:|---:|---:|
| cold | 0/4 | 0.000 / 0.000 | 0/4 | 0.000 / 0.000 |
| first | 0/16 | 0.000 / 0.000 | 0/16 | 0.000 / 0.000 |
| text | 0/24 | 0.000 / 0.000 | 0/24 | 0.000 / 0.000 |
| gallery | 24/24 | 0.400 / 0.800 | 24/24 | 0.500 / 1.300 |
| dense | 0/24 | 0.000 / 0.000 | 0/24 | 0.000 / 0.000 |
| uhd | 24/24 | 0.100 / 0.200 | 24/24 | 0.100 / 0.200 |

**PASS**
