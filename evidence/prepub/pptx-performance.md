## Miruplex performance

Release timings in ms · median / p95

| Case | Base | Current | Median change | Gate |
|---|---:|---:|---:|---|
| mixed/copy | 1.833 / 7.075 | 1.721 / 10.681 | -6.1% | pass |
| mixed/open | 0.490 / 1.777 | 0.501 / 1.001 | +2.0% | pass |
| mixed/json_decode | 0.648 / 1.033 | 0.623 / 1.612 | -3.7% | pass |
| mixed/media | 20.279 / 32.172 | 20.162 / 31.852 | -0.6% | pass |
| mixed/text | 1.038 / 1.539 | 1.031 / 1.883 | -0.6% | pass |
| mixed/gallery | 0.323 / 0.564 | 0.318 / 0.722 | -1.5% | pass |
| mixed/dense | 3.597 / 4.893 | 3.745 / 4.805 | +4.1% | pass |
| mixed/uhd | 0.219 / 0.349 | 0.226 / 0.652 | +3.2% | pass |
| mixed/total | 29.096 / 60.923 | 29.129 / 48.600 | +0.1% | pass |
| charts/copy | 0.050 / 0.076 | 0.049 / 0.305 | -1.8% | pass |
| charts/open | 0.377 / 0.578 | 0.407 / 1.406 | +7.7% | pass |
| charts/json_decode | 0.813 / 4.472 | 0.822 / 2.065 | +1.1% | pass |
| charts/line32 | 11.102 / 12.430 | 10.650 / 13.683 | -4.1% | pass |
| charts/columns3d | 0.503 / 0.688 | 0.510 / 0.666 | +1.4% | pass |
| charts/total | 12.882 / 18.523 | 12.908 / 16.145 | +0.2% | pass |
| DOM/cold | 189.350 / 199.400 | 202.000 / 237.800 | +6.7% | pass |
| DOM/first | 114.150 / 183.700 | 109.950 / 161.100 | -3.7% | pass |
| Tail/first | 136.400 / 183.700 | 133.000 / 161.100 | -2.5% | pass |
| Paint/first | 13.600 / 15.650 | 15.625 / 19.800 | +14.9% | pass |
| DOM/text | 5.650 / 10.200 | 5.150 / 8.500 | -8.8% | pass |
| Tail/text | 8.400 / 13.200 | 6.150 / 9.400 | -26.8% | pass |
| Paint/text | 20.275 / 21.050 | 21.900 / 22.350 | +8.0% | pass |
| DOM/gallery | 138.900 / 230.800 | 129.250 / 160.800 | -6.9% | pass |
| Tail/gallery | 194.950 / 266.800 | 160.300 / 169.300 | -17.8% | pass |
| Paint/gallery | 27.075 / 30.450 | 21.500 / 25.800 | -20.6% | pass |
| DOM/dense | 31.050 / 72.300 | 25.700 / 69.800 | -17.2% | pass |
| Tail/dense | 64.500 / 77.300 | 59.300 / 80.200 | -8.1% | pass |
| Paint/dense | 8.150 / 10.850 | 6.025 / 7.550 | -26.1% | pass |
| DOM/uhd | 205.350 / 287.100 | 171.750 / 256.200 | -16.4% | pass |
| Tail/uhd | 272.300 / 365.800 | 236.100 / 259.100 | -13.3% | pass |
| Paint/uhd | 17.725 / 19.800 | 16.050 / 16.950 | -9.4% | pass |

DOM/cold measures the first file selection after startup. Other DOM rows pool warm samples. Tail rows summarize block maxima and also require pooled DOM p95 growth. Paint rows summarize block medians of the wait from DOM to the second animation callback.

- mixed WASM capacity 7,864,320 → 7,864,320 bytes
- charts WASM capacity 3,473,408 → 3,473,408 bytes
- WASM file 1,079,013 → 1,079,013 bytes

### Instrumented WASM · exclusive ms per deck

| Stage | Calls | Median | p95 |
|---|---:|---:|---:|
| mixed/zip_read | 30 | 20.900 | 37.314 |
| mixed/xml_parse | 17 | 1.990 | 22.236 |
| mixed/text | 166 | 1.779 | 2.680 |
| mixed/shape_tree | 12 | 0.313 | 1.135 |
| mixed/svg_write | 4 | 0.456 | 1.021 |
| mixed/json_encode | 5 | 0.349 | 0.580 |
| charts/zip_read | 15 | 1.401 | 2.304 |
| charts/xml_parse | 15 | 5.714 | 11.184 |
| charts/chart_draw | 2 | 0.528 | 0.885 |
| charts/chart_parse | 2 | 0.505 | 1.342 |
| charts/chart_layout | 2 | 0.015 | 0.019 |
| charts/shape_tree | 6 | 0.148 | 0.285 |
| charts/svg_write | 2 | 2.880 | 7.285 |
| charts/json_encode | 3 | 0.572 | 1.255 |

### Chromium · current median ms (overlapping intervals)

| Scene | Worker round trip | JSON | SVG + layout | Images | DOM | 2 rAF |
|---|---:|---:|---:|---:|---:|---:|
| first | 41.90 | 0.10 | 7.15 | 0.10 | 109.95 | 125.00 |
| text | 1.20 | 0.10 | 3.15 | 0.10 | 5.15 | 27.65 |
| gallery | 7.30 | 0.10 | 1.90 | 115.95 | 129.25 | 154.10 |
| dense | 7.05 | 0.55 | 17.25 | 0.10 | 25.70 | 32.70 |
| uhd | 19.35 | 0.00 | 1.50 | 150.50 | 171.75 | 196.60 |

### Chromium · startup and later cycles (diagnostic only)

Median / p95 ms from request to DOM update and to the second animation callback. Each group has at most 16 samples per build, so nearest-rank p95 is the maximum. Cycle 1 includes screenshot collection after each timed scene. The release gates still use cycles 2 onward and the original open samples.

| Scene | Phase | n per build | Base DOM | Current DOM | Base 2 rAF | Current 2 rAF |
|---|---|---:|---:|---:|---:|---:|
| first | cold | 4 | 189.350 / 199.400 | 202.000 / 237.800 | 196.450 / 208.000 | 211.000 / 245.900 |
| first | reopen | 16 | 114.150 / 183.700 | 109.950 / 161.100 | 132.600 / 189.800 | 125.000 / 186.900 |
| text | cycle 1 | 4 | 5.800 / 9.500 | 6.050 / 6.600 | 26.950 / 32.300 | 23.700 / 26.900 |
| text | cycle 2 | 4 | 5.100 / 10.200 | 5.400 / 6.200 | 28.700 / 40.500 | 26.700 / 34.300 |
| text | cycle 3 | 4 | 5.200 / 8.500 | 4.750 / 8.500 | 25.400 / 42.800 | 26.800 / 30.900 |
| text | cycles 4+ | 16 | 5.800 / 13.200 | 5.300 / 9.400 | 26.500 / 36.900 | 27.900 / 32.100 |
| gallery | cycle 1 | 4 | 137.950 / 140.800 | 144.150 / 229.900 | 160.400 / 160.700 | 182.450 / 249.600 |
| gallery | cycle 2 | 4 | 145.700 / 163.900 | 130.050 / 152.300 | 174.300 / 191.400 | 150.950 / 174.800 |
| gallery | cycle 3 | 4 | 155.250 / 230.800 | 140.450 / 156.800 | 178.400 / 260.800 | 161.950 / 175.800 |
| gallery | cycles 4+ | 16 | 136.300 / 266.800 | 125.100 / 169.300 | 161.700 / 287.700 | 145.450 / 198.700 |
| dense | cycle 1 | 4 | 76.500 / 78.100 | 63.100 / 75.400 | 85.650 / 92.000 | 77.800 / 86.500 |
| dense | cycle 2 | 4 | 54.650 / 72.300 | 59.300 / 80.200 | 64.100 / 79.300 | 67.300 / 86.100 |
| dense | cycle 3 | 4 | 29.450 / 35.700 | 26.500 / 27.700 | 37.700 / 42.200 | 32.550 / 34.800 |
| dense | cycles 4+ | 16 | 29.650 / 77.300 | 25.350 / 69.800 | 36.650 / 98.300 | 30.800 / 76.500 |
| uhd | cycle 1 | 4 | 180.850 / 277.500 | 168.300 / 172.100 | 197.450 / 279.400 | 182.850 / 188.800 |
| uhd | cycle 2 | 4 | 186.850 / 287.100 | 187.400 / 259.100 | 203.500 / 293.700 | 200.550 / 271.500 |
| uhd | cycle 3 | 4 | 211.250 / 365.800 | 182.750 / 206.700 | 232.100 / 385.900 | 192.950 / 210.700 |
| uhd | cycles 4+ | 16 | 207.350 / 286.300 | 167.600 / 256.200 | 224.100 / 316.900 | 197.400 / 276.300 |

### Chromium · SVG stages (diagnostic only)

Median / p95 ms within SVG + layout. Transfer includes importing or adopting the validated root. Layout includes text measurement and placement. Stage quantiles are independent and cannot be added.

| Scene | Phase | Build | Samples | XML parse | Validate | Transfer | Fonts | Layout |
|---|---|---|---:|---:|---:|---:|---:|---:|
| first | cold | Base | 4 | 1.800 / 3.700 | 2.650 / 4.400 | 0.100 / 0.100 | 0.500 / 1.200 | 35.150 / 45.400 |
| first | cold | Current | 4 | 1.500 / 8.400 | 2.750 / 3.600 | 0.100 / 0.300 | 0.700 / 1.900 | 37.800 / 61.800 |
| first | reopen | Base | 16 | 0.850 / 9.400 | 0.450 / 1.900 | 0.000 / 0.100 | 0.050 / 0.400 | 3.450 / 5.800 |
| first | reopen | Current | 16 | 1.150 / 15.300 | 0.300 / 3.000 | 0.000 / 0.100 | 0.100 / 0.800 | 3.500 / 8.700 |
| text | cycle 1 | Base | 4 | 0.650 / 0.800 | 0.200 / 0.700 | 0.000 / 0.100 | 0.000 / 0.100 | 2.400 / 4.300 |
| text | cycle 1 | Current | 4 | 0.600 / 0.900 | 0.200 / 0.300 | 0.000 / 0.100 | 0.050 / 0.100 | 2.300 / 2.900 |
| text | cycle 2 | Base | 4 | 0.500 / 1.500 | 0.150 / 0.300 | 0.000 / 0.000 | 0.100 / 0.300 | 2.250 / 2.500 |
| text | cycle 2 | Current | 4 | 0.900 / 1.200 | 0.200 / 0.200 | 0.050 / 0.100 | 0.000 / 0.100 | 1.950 / 2.700 |
| text | cycle 3 | Base | 4 | 0.800 / 1.100 | 0.250 / 0.500 | 0.000 / 0.000 | 0.100 / 0.100 | 2.200 / 4.900 |
| text | cycle 3 | Current | 4 | 0.650 / 2.200 | 0.150 / 0.200 | 0.000 / 0.100 | 0.050 / 0.100 | 1.900 / 3.100 |
| text | cycles 4+ | Base | 16 | 0.500 / 1.200 | 0.200 / 1.100 | 0.000 / 0.100 | 0.000 / 0.100 | 2.400 / 3.200 |
| text | cycles 4+ | Current | 16 | 0.550 / 1.000 | 0.100 / 0.300 | 0.000 / 0.100 | 0.000 / 0.200 | 2.300 / 6.900 |
| gallery | cycle 1 | Base | 4 | 0.450 / 0.700 | 0.400 / 0.400 | 0.050 / 0.100 | 0.000 / 0.000 | 1.200 / 1.400 |
| gallery | cycle 1 | Current | 4 | 0.800 / 1.400 | 0.300 / 0.800 | 0.050 / 0.100 | 0.050 / 0.100 | 1.150 / 2.100 |
| gallery | cycle 2 | Base | 4 | 0.700 / 1.100 | 0.550 / 2.600 | 0.200 / 0.200 | 0.000 / 0.100 | 1.450 / 2.000 |
| gallery | cycle 2 | Current | 4 | 1.250 / 1.900 | 0.500 / 1.300 | 0.200 / 0.600 | 0.050 / 0.100 | 1.350 / 1.600 |
| gallery | cycle 3 | Base | 4 | 0.950 / 2.200 | 0.250 / 0.300 | 0.050 / 0.200 | 0.000 / 0.300 | 1.750 / 2.300 |
| gallery | cycle 3 | Current | 4 | 0.500 / 0.700 | 0.200 / 0.700 | 0.050 / 0.100 | 0.050 / 0.100 | 2.050 / 4.100 |
| gallery | cycles 4+ | Base | 16 | 0.400 / 3.000 | 0.200 / 1.300 | 0.100 / 0.200 | 0.000 / 0.100 | 0.900 / 3.500 |
| gallery | cycles 4+ | Current | 16 | 0.350 / 1.700 | 0.200 / 1.400 | 0.100 / 0.300 | 0.000 / 0.200 | 0.950 / 3.900 |
| dense | cycle 1 | Base | 4 | 16.750 / 17.600 | 5.300 / 11.900 | 0.150 / 0.200 | 0.200 / 1.000 | 32.250 / 33.800 |
| dense | cycle 1 | Current | 4 | 13.000 / 16.000 | 3.800 / 4.800 | 0.000 / 0.200 | 0.200 / 0.200 | 24.700 / 39.800 |
| dense | cycle 2 | Base | 4 | 19.100 / 24.100 | 3.950 / 6.600 | 0.100 / 0.200 | 0.200 / 0.300 | 16.950 / 22.000 |
| dense | cycle 2 | Current | 4 | 14.200 / 16.200 | 3.850 / 15.800 | 0.200 / 0.500 | 0.200 / 1.800 | 21.100 / 46.500 |
| dense | cycle 3 | Base | 4 | 4.650 / 7.500 | 2.350 / 3.000 | 0.150 / 0.300 | 0.100 / 0.200 | 12.850 / 16.700 |
| dense | cycle 3 | Current | 4 | 4.450 / 6.400 | 1.750 / 2.000 | 0.000 / 0.200 | 0.250 / 0.300 | 10.900 / 12.600 |
| dense | cycles 4+ | Base | 16 | 5.750 / 15.200 | 2.050 / 6.200 | 0.100 / 0.200 | 0.150 / 0.300 | 11.450 / 25.700 |
| dense | cycles 4+ | Current | 16 | 4.800 / 35.400 | 2.050 / 6.900 | 0.100 / 0.600 | 0.150 / 0.300 | 9.350 / 30.600 |
| uhd | cycle 1 | Base | 4 | 0.250 / 0.600 | 0.300 / 0.400 | 0.050 / 0.300 | 0.150 / 0.400 | 2.300 / 2.800 |
| uhd | cycle 1 | Current | 4 | 0.300 / 0.500 | 0.250 / 0.700 | 0.050 / 0.100 | 0.050 / 0.100 | 1.850 / 2.600 |
| uhd | cycle 2 | Base | 4 | 0.300 / 0.400 | 0.100 / 0.200 | 0.000 / 0.000 | 0.050 / 0.100 | 1.050 / 1.200 |
| uhd | cycle 2 | Current | 4 | 0.250 / 0.400 | 0.100 / 0.200 | 0.050 / 0.100 | 0.050 / 0.100 | 0.800 / 1.000 |
| uhd | cycle 3 | Base | 4 | 0.300 / 0.600 | 0.150 / 0.400 | 0.050 / 1.700 | 0.000 / 0.200 | 1.000 / 1.600 |
| uhd | cycle 3 | Current | 4 | 0.250 / 0.300 | 0.100 / 0.100 | 0.100 / 0.100 | 0.050 / 0.100 | 1.050 / 2.200 |
| uhd | cycles 4+ | Base | 16 | 0.300 / 1.500 | 0.100 / 2.900 | 0.000 / 0.300 | 0.000 / 0.200 | 1.400 / 3.500 |
| uhd | cycles 4+ | Current | 16 | 0.300 / 0.500 | 0.100 / 0.200 | 0.050 / 0.300 | 0.000 / 0.100 | 1.100 / 3.100 |

### Chromium · synchronous viewport reads (diagnostic only)

Calls per samples and median / p95 ms per publication, including skipped reads. N/A indicates a build with inline sizing. Resize callbacks are excluded.

| Scene | Base calls | Base ms | Current calls | Current ms |
|---|---:|---:|---:|---:|
| cold | 0/4 | 0.000 / 0.000 | 0/4 | 0.000 / 0.000 |
| first | 0/16 | 0.000 / 0.000 | 0/16 | 0.000 / 0.000 |
| text | 0/24 | 0.000 / 0.000 | 0/24 | 0.000 / 0.000 |
| gallery | 24/24 | 0.400 / 0.900 | 24/24 | 0.400 / 0.600 |
| dense | 0/24 | 0.000 / 0.000 | 0/24 | 0.000 / 0.000 |
| uhd | 24/24 | 0.100 / 0.200 | 24/24 | 0.100 / 0.200 |

**PASS**
