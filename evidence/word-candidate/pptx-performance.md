## Miruplex performance

Release timings in ms · median / p95

| Case | Base | Current | Median change | Gate |
|---|---:|---:|---:|---|
| mixed/copy | 1.211 / 6.332 | 1.182 / 6.983 | -2.4% | pass |
| mixed/open | 0.356 / 0.662 | 0.351 / 0.785 | -1.4% | pass |
| mixed/json_decode | 0.414 / 1.023 | 0.386 / 1.071 | -6.6% | pass |
| mixed/media | 13.396 / 15.144 | 13.807 / 20.650 | +3.1% | pass |
| mixed/text | 0.831 / 1.059 | 0.822 / 1.205 | -1.1% | pass |
| mixed/gallery | 0.279 / 0.388 | 0.278 / 0.402 | -0.2% | pass |
| mixed/dense | 3.159 / 3.525 | 3.181 / 4.415 | +0.7% | pass |
| mixed/uhd | 0.160 / 0.281 | 0.167 / 0.246 | +4.5% | pass |
| mixed/total | 19.978 / 26.309 | 20.429 / 56.275 | +2.3% | pass |
| charts/copy | 0.036 / 0.119 | 0.035 / 0.243 | -3.3% | pass |
| charts/open | 0.312 / 0.493 | 0.302 / 0.605 | -3.1% | pass |
| charts/json_decode | 0.702 / 3.578 | 0.638 / 1.834 | -9.1% | pass |
| charts/line32 | 9.228 / 14.078 | 8.985 / 10.604 | -2.6% | pass |
| charts/columns3d | 0.410 / 1.084 | 0.402 / 0.496 | -2.0% | pass |
| charts/total | 10.789 / 28.068 | 10.417 / 14.232 | -3.4% | pass |
| DOM/cold | 91.400 / 127.500 | 87.000 / 99.500 | -4.8% | pass |
| DOM/first | 59.700 / 88.800 | 61.350 / 83.400 | +2.8% | pass |
| Tail/first | 68.350 / 88.800 | 70.250 / 83.400 | +2.8% | pass |
| Paint/first | 14.950 / 26.950 | 17.425 / 25.800 | +16.6% | pass |
| DOM/text | 3.450 / 4.200 | 3.500 / 4.500 | +1.4% | pass |
| Tail/text | 4.100 / 11.200 | 4.400 / 4.900 | +7.3% | pass |
| Paint/text | 25.925 / 26.000 | 25.250 / 25.650 | -2.6% | pass |
| DOM/gallery | 77.450 / 88.400 | 84.300 / 112.400 | +8.8% | pass |
| Tail/gallery | 86.900 / 89.900 | 102.600 / 180.000 | +18.1% | pass |
| Paint/gallery | 26.700 / 29.250 | 22.850 / 24.800 | -14.4% | pass |
| DOM/dense | 19.500 / 31.800 | 20.800 / 32.700 | +6.7% | pass |
| Tail/dense | 30.000 / 69.900 | 30.700 / 33.900 | +2.3% | pass |
| Paint/dense | 11.475 / 12.150 | 11.450 / 12.700 | -0.2% | pass |
| DOM/uhd | 109.150 / 154.100 | 114.300 / 169.400 | +4.7% | pass |
| Tail/uhd | 138.300 / 176.600 | 159.000 / 184.000 | +15.0% | pass |
| Paint/uhd | 16.725 / 20.000 | 19.425 / 21.900 | +16.1% | pass |

DOM/cold measures the first file selection after startup. Other DOM rows pool warm samples. Tail rows summarize block maxima and also require pooled DOM p95 growth. Paint rows summarize block medians of the wait from DOM to the second animation callback.

- mixed WASM capacity 7,864,320 → 7,864,320 bytes
- charts WASM capacity 3,473,408 → 3,473,408 bytes
- WASM file 1,079,013 → 1,079,013 bytes

### Instrumented WASM · exclusive ms per deck

| Stage | Calls | Median | p95 |
|---|---:|---:|---:|
| mixed/zip_read | 30 | 13.615 | 15.741 |
| mixed/xml_parse | 17 | 1.611 | 1.995 |
| mixed/text | 166 | 1.454 | 1.879 |
| mixed/shape_tree | 12 | 0.245 | 0.447 |
| mixed/svg_write | 4 | 0.291 | 0.485 |
| mixed/json_encode | 5 | 0.282 | 0.466 |
| charts/zip_read | 15 | 0.993 | 1.562 |
| charts/xml_parse | 15 | 5.087 | 8.007 |
| charts/chart_draw | 2 | 0.347 | 0.567 |
| charts/chart_parse | 2 | 0.380 | 0.718 |
| charts/chart_layout | 2 | 0.014 | 0.022 |
| charts/shape_tree | 6 | 0.089 | 0.137 |
| charts/svg_write | 2 | 2.490 | 3.671 |
| charts/json_encode | 3 | 0.454 | 0.801 |

### Chromium · current median ms (overlapping intervals)

| Scene | Worker round trip | JSON | SVG + layout | Images | DOM | 2 rAF |
|---|---:|---:|---:|---:|---:|---:|
| first | 23.10 | 0.10 | 3.55 | 0.00 | 61.35 | 76.95 |
| text | 0.80 | 0.10 | 2.15 | 0.00 | 3.50 | 28.85 |
| gallery | 4.80 | 0.00 | 1.30 | 75.90 | 84.30 | 112.05 |
| dense | 4.65 | 0.40 | 13.65 | 0.10 | 20.80 | 31.05 |
| uhd | 11.70 | 0.10 | 1.25 | 96.90 | 114.30 | 130.80 |

### Chromium · startup and later cycles (diagnostic only)

Median / p95 ms from request to DOM update and to the second animation callback. Each group has at most 16 samples per build, so nearest-rank p95 is the maximum. Cycle 1 includes screenshot collection after each timed scene. The release gates still use cycles 2 onward and the original open samples.

| Scene | Phase | n per build | Base DOM | Current DOM | Base 2 rAF | Current 2 rAF |
|---|---|---:|---:|---:|---:|---:|
| first | cold | 4 | 91.400 / 127.500 | 87.000 / 99.500 | 96.000 / 132.000 | 93.500 / 114.000 |
| first | reopen | 16 | 59.700 / 88.800 | 61.350 / 83.400 | 78.550 / 96.600 | 76.950 / 96.100 |
| text | cycle 1 | 4 | 4.150 / 4.300 | 5.550 / 9.600 | 22.500 / 28.600 | 30.000 / 33.000 |
| text | cycle 2 | 4 | 3.500 / 3.800 | 3.800 / 3.900 | 29.200 / 29.400 | 29.250 / 29.300 |
| text | cycle 3 | 4 | 3.550 / 3.700 | 3.600 / 4.300 | 29.250 / 29.500 | 28.450 / 28.700 |
| text | cycles 4+ | 16 | 3.400 / 11.200 | 3.500 / 4.900 | 29.400 / 30.800 | 29.050 / 29.900 |
| gallery | cycle 1 | 4 | 83.150 / 90.700 | 101.200 / 105.100 | 111.050 / 112.400 | 127.100 / 129.100 |
| gallery | cycle 2 | 4 | 77.250 / 89.900 | 98.450 / 180.000 | 106.250 / 114.500 | 127.600 / 199.600 |
| gallery | cycle 3 | 4 | 79.900 / 83.800 | 80.100 / 87.800 | 104.050 / 112.800 | 103.950 / 112.100 |
| gallery | cycles 4+ | 16 | 77.400 / 88.400 | 84.850 / 94.600 | 102.150 / 113.100 | 111.950 / 112.900 |
| dense | cycle 1 | 4 | 35.050 / 49.100 | 46.800 / 55.800 | 42.850 / 54.600 | 55.100 / 74.300 |
| dense | cycle 2 | 4 | 30.000 / 69.900 | 28.900 / 33.900 | 35.200 / 83.400 | 33.500 / 39.300 |
| dense | cycle 3 | 4 | 21.850 / 26.000 | 18.750 / 20.900 | 32.000 / 32.800 | 30.250 / 32.600 |
| dense | cycles 4+ | 16 | 18.600 / 25.400 | 20.600 / 32.700 | 30.300 / 39.400 | 30.800 / 55.000 |
| uhd | cycle 1 | 4 | 117.100 / 172.400 | 120.650 / 159.200 | 137.050 / 186.800 | 134.600 / 174.400 |
| uhd | cycle 2 | 4 | 110.700 / 176.600 | 114.500 / 147.200 | 132.250 / 188.100 | 137.900 / 168.700 |
| uhd | cycle 3 | 4 | 105.850 / 147.700 | 111.600 / 120.700 | 126.450 / 158.300 | 129.150 / 144.200 |
| uhd | cycles 4+ | 16 | 110.800 / 154.100 | 114.300 / 184.000 | 127.750 / 176.900 | 129.250 / 199.100 |

### Chromium · SVG stages (diagnostic only)

Median / p95 ms within SVG + layout. Transfer includes importing or adopting the validated root. Layout includes text measurement and placement. Stage quantiles are independent and cannot be added.

| Scene | Phase | Build | Samples | XML parse | Validate | Transfer | Fonts | Layout |
|---|---|---|---:|---:|---:|---:|---:|---:|
| first | cold | Base | 4 | 0.800 / 1.400 | 1.150 / 1.900 | 0.050 / 0.100 | 0.200 / 0.300 | 22.200 / 27.400 |
| first | cold | Current | 4 | 0.900 / 1.300 | 1.050 / 5.300 | 0.000 / 0.000 | 0.500 / 0.800 | 21.350 / 22.700 |
| first | reopen | Base | 16 | 0.950 / 2.900 | 0.300 / 5.000 | 0.000 / 0.100 | 0.000 / 0.100 | 2.250 / 3.100 |
| first | reopen | Current | 16 | 0.900 / 2.100 | 0.200 / 1.100 | 0.000 / 0.100 | 0.000 / 0.500 | 2.300 / 4.300 |
| text | cycle 1 | Base | 4 | 0.400 / 0.400 | 0.200 / 0.300 | 0.050 / 0.100 | 0.000 / 0.100 | 1.700 / 2.100 |
| text | cycle 1 | Current | 4 | 0.450 / 1.100 | 0.250 / 0.400 | 0.000 / 0.200 | 0.100 / 0.100 | 1.800 / 5.600 |
| text | cycle 2 | Base | 4 | 0.450 / 0.600 | 0.100 / 0.200 | 0.000 / 0.000 | 0.100 / 0.100 | 1.400 / 1.800 |
| text | cycle 2 | Current | 4 | 0.400 / 0.700 | 0.200 / 0.200 | 0.000 / 0.100 | 0.000 / 0.100 | 1.550 / 2.000 |
| text | cycle 3 | Base | 4 | 0.400 / 0.500 | 0.150 / 0.200 | 0.000 / 0.100 | 0.000 / 0.000 | 1.600 / 1.800 |
| text | cycle 3 | Current | 4 | 0.400 / 0.500 | 0.150 / 0.800 | 0.000 / 0.100 | 0.000 / 0.000 | 1.500 / 1.800 |
| text | cycles 4+ | Base | 16 | 0.400 / 3.100 | 0.200 / 0.600 | 0.000 / 0.100 | 0.000 / 0.100 | 1.500 / 2.300 |
| text | cycles 4+ | Current | 16 | 0.400 / 0.800 | 0.200 / 0.200 | 0.000 / 0.100 | 0.000 / 0.100 | 1.500 / 2.600 |
| gallery | cycle 1 | Base | 4 | 0.400 / 0.400 | 0.300 / 0.400 | 0.000 / 0.100 | 0.050 / 0.200 | 1.050 / 1.300 |
| gallery | cycle 1 | Current | 4 | 0.300 / 0.500 | 0.350 / 0.400 | 0.050 / 0.100 | 0.000 / 0.000 | 1.400 / 1.800 |
| gallery | cycle 2 | Base | 4 | 0.500 / 0.600 | 0.250 / 0.700 | 0.100 / 0.100 | 0.000 / 0.100 | 0.800 / 0.900 |
| gallery | cycle 2 | Current | 4 | 0.350 / 2.600 | 0.200 / 0.300 | 0.100 / 0.100 | 0.000 / 0.100 | 0.900 / 1.000 |
| gallery | cycle 3 | Base | 4 | 0.400 / 0.400 | 0.150 / 0.200 | 0.100 / 0.100 | 0.050 / 0.100 | 0.700 / 2.200 |
| gallery | cycle 3 | Current | 4 | 0.300 / 0.500 | 0.200 / 0.200 | 0.050 / 0.100 | 0.000 / 0.000 | 0.750 / 1.000 |
| gallery | cycles 4+ | Base | 16 | 0.350 / 1.200 | 0.100 / 0.300 | 0.100 / 0.100 | 0.000 / 0.100 | 0.600 / 1.100 |
| gallery | cycles 4+ | Current | 16 | 0.400 / 1.700 | 0.200 / 0.300 | 0.000 / 0.100 | 0.000 / 0.100 | 0.700 / 2.400 |
| dense | cycle 1 | Base | 4 | 5.650 / 8.000 | 3.150 / 4.200 | 0.100 / 0.100 | 0.100 / 0.200 | 15.650 / 18.300 |
| dense | cycle 1 | Current | 4 | 9.150 / 14.900 | 3.300 / 3.500 | 0.100 / 0.200 | 0.200 / 2.400 | 21.450 / 25.800 |
| dense | cycle 2 | Base | 4 | 9.950 / 11.700 | 2.500 / 9.200 | 0.100 / 0.200 | 0.050 / 0.100 | 9.850 / 36.800 |
| dense | cycle 2 | Current | 4 | 7.100 / 7.800 | 3.250 / 4.100 | 0.100 / 0.100 | 0.550 / 1.800 | 10.250 / 12.700 |
| dense | cycle 3 | Base | 4 | 3.200 / 4.200 | 1.500 / 1.500 | 0.100 / 0.200 | 0.100 / 0.100 | 11.200 / 16.000 |
| dense | cycle 3 | Current | 4 | 3.050 / 3.500 | 1.600 / 1.700 | 0.100 / 0.200 | 0.100 / 0.100 | 7.900 / 9.400 |
| dense | cycles 4+ | Base | 16 | 3.550 / 7.500 | 1.600 / 2.300 | 0.050 / 0.200 | 0.100 / 0.200 | 7.400 / 12.100 |
| dense | cycles 4+ | Current | 16 | 3.350 / 5.900 | 1.550 / 2.600 | 0.100 / 0.400 | 0.100 / 0.200 | 7.300 / 11.800 |
| uhd | cycle 1 | Base | 4 | 0.300 / 0.300 | 0.050 / 0.100 | 0.100 / 0.200 | 0.000 / 0.000 | 0.800 / 0.900 |
| uhd | cycle 1 | Current | 4 | 0.350 / 0.500 | 0.200 / 0.300 | 0.050 / 0.100 | 0.000 / 0.100 | 1.000 / 1.200 |
| uhd | cycle 2 | Base | 4 | 0.250 / 0.300 | 0.100 / 0.300 | 0.000 / 0.100 | 0.000 / 0.100 | 0.850 / 1.000 |
| uhd | cycle 2 | Current | 4 | 0.300 / 0.300 | 0.100 / 0.100 | 0.000 / 0.100 | 0.000 / 0.100 | 1.100 / 1.400 |
| uhd | cycle 3 | Base | 4 | 0.600 / 1.600 | 0.100 / 0.200 | 0.000 / 0.100 | 0.050 / 0.100 | 0.900 / 1.000 |
| uhd | cycle 3 | Current | 4 | 0.250 / 0.300 | 0.100 / 0.100 | 0.050 / 0.200 | 0.000 / 0.100 | 0.800 / 1.300 |
| uhd | cycles 4+ | Base | 16 | 0.200 / 0.400 | 0.100 / 0.300 | 0.100 / 0.200 | 0.000 / 0.100 | 0.800 / 1.100 |
| uhd | cycles 4+ | Current | 16 | 0.300 / 0.400 | 0.100 / 0.200 | 0.000 / 0.200 | 0.000 / 0.100 | 0.800 / 1.400 |

### Chromium · synchronous viewport reads (diagnostic only)

Calls per samples and median / p95 ms per publication, including skipped reads. N/A indicates a build with inline sizing. Resize callbacks are excluded.

| Scene | Base calls | Base ms | Current calls | Current ms |
|---|---:|---:|---:|---:|
| cold | 0/4 | 0.000 / 0.000 | 0/4 | 0.000 / 0.000 |
| first | 0/16 | 0.000 / 0.000 | 0/16 | 0.000 / 0.000 |
| text | 0/24 | 0.000 / 0.000 | 0/24 | 0.000 / 0.000 |
| gallery | 24/24 | 0.500 / 0.700 | 24/24 | 0.550 / 0.800 |
| dense | 0/24 | 0.000 / 0.000 | 0/24 | 0.000 / 0.000 |
| uhd | 24/24 | 0.100 / 0.600 | 24/24 | 0.100 / 0.600 |

**PASS**
