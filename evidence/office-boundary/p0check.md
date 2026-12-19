## Miruplex performance

Release timings in ms · median / p95

| Case | Base | Current | Median change | Gate |
|---|---:|---:|---:|---|
| mixed/copy | 1.100 / 3.176 | 1.062 / 2.967 | -3.5% | pass |
| mixed/open | 0.361 / 0.454 | 0.367 / 0.491 | +1.6% | pass |
| mixed/json_decode | 0.353 / 0.437 | 0.347 / 0.499 | -1.6% | pass |
| mixed/media | 12.994 / 15.691 | 12.886 / 15.757 | -0.8% | pass |
| mixed/text | 0.830 / 1.014 | 0.845 / 1.006 | +1.7% | pass |
| mixed/gallery | 0.263 / 0.323 | 0.263 / 0.299 | +0.0% | pass |
| mixed/dense | 3.066 / 3.417 | 3.088 / 3.370 | +0.7% | pass |
| mixed/uhd | 0.157 / 0.184 | 0.161 / 0.294 | +2.0% | pass |
| mixed/total | 19.309 / 22.528 | 19.079 / 25.002 | -1.2% | pass |
| charts/copy | 0.038 / 0.087 | 0.037 / 0.066 | -2.9% | pass |
| charts/open | 0.333 / 0.484 | 0.327 / 0.488 | -1.8% | pass |
| charts/json_decode | 0.589 / 3.308 | 0.590 / 1.475 | +0.2% | pass |
| charts/line32 | 8.658 / 11.005 | 8.653 / 13.711 | -0.1% | pass |
| charts/columns3d | 0.398 / 0.681 | 0.410 / 0.606 | +3.0% | pass |
| charts/total | 10.098 / 16.113 | 10.087 / 16.205 | -0.1% | pass |
| DOM/cold | 91.300 / 100.600 | 83.000 / 87.400 | -9.1% | pass |
| DOM/first | 59.550 / 69.500 | 60.200 / 108.800 | +1.1% | pass |
| Tail/first | 66.150 / 69.500 | 70.550 / 108.800 | +6.7% | pass |
| Paint/first | 9.375 / 12.600 | 16.550 / 21.850 | +76.5% | pass |
| DOM/text | 3.450 / 4.300 | 3.500 / 4.300 | +1.4% | pass |
| Tail/text | 4.250 / 4.900 | 4.250 / 4.300 | +0.0% | pass |
| Paint/text | 25.650 / 26.250 | 25.875 / 26.300 | +0.9% | pass |
| DOM/gallery | 75.700 / 102.900 | 73.500 / 84.800 | -2.9% | pass |
| Tail/gallery | 91.600 / 127.500 | 84.350 / 90.400 | -7.9% | pass |
| Paint/gallery | 25.175 / 25.300 | 26.225 / 28.450 | +4.2% | pass |
| DOM/dense | 18.700 / 35.000 | 18.700 / 28.800 | +0.0% | pass |
| Tail/dense | 33.000 / 42.500 | 27.900 / 29.500 | -15.5% | pass |
| Paint/dense | 10.875 / 12.400 | 11.325 / 12.100 | +4.1% | pass |
| DOM/uhd | 127.200 / 173.300 | 101.250 / 158.200 | -20.4% | pass |
| Tail/uhd | 169.350 / 177.000 | 136.900 / 176.700 | -19.2% | pass |
| Paint/uhd | 18.050 / 19.000 | 17.075 / 20.300 | -5.4% | pass |

DOM/cold measures the first file selection after startup. Other DOM rows pool warm samples. Tail rows summarize block maxima and also require pooled DOM p95 growth. Paint rows summarize block medians of the wait from DOM to the second animation callback.

- mixed WASM capacity 7,864,320 → 7,864,320 bytes
- charts WASM capacity 3,473,408 → 3,473,408 bytes
- WASM file 1,078,920 → 1,079,013 bytes

### Instrumented WASM · exclusive ms per deck

| Stage | Calls | Median | p95 |
|---|---:|---:|---:|
| mixed/zip_read | 30 | 14.447 | 35.827 |
| mixed/xml_parse | 17 | 1.662 | 4.672 |
| mixed/text | 166 | 1.454 | 2.835 |
| mixed/shape_tree | 12 | 0.292 | 0.564 |
| mixed/svg_write | 4 | 0.316 | 0.424 |
| mixed/json_encode | 5 | 0.307 | 0.882 |
| charts/zip_read | 15 | 0.953 | 1.396 |
| charts/xml_parse | 15 | 4.709 | 5.991 |
| charts/chart_draw | 2 | 0.310 | 0.508 |
| charts/chart_parse | 2 | 0.358 | 0.627 |
| charts/chart_layout | 2 | 0.011 | 0.019 |
| charts/shape_tree | 6 | 0.070 | 0.154 |
| charts/svg_write | 2 | 2.427 | 3.554 |
| charts/json_encode | 3 | 0.443 | 0.701 |

### Chromium · current median ms (overlapping intervals)

| Scene | Worker round trip | JSON | SVG + layout | Images | DOM | 2 rAF |
|---|---:|---:|---:|---:|---:|---:|
| first | 21.40 | 0.10 | 3.35 | 0.10 | 60.20 | 78.65 |
| text | 0.80 | 0.10 | 2.15 | 0.00 | 3.50 | 29.45 |
| gallery | 4.60 | 0.00 | 1.20 | 66.70 | 73.50 | 96.50 |
| dense | 4.80 | 0.30 | 12.45 | 0.00 | 18.70 | 29.95 |
| uhd | 10.90 | 0.00 | 1.20 | 85.90 | 101.25 | 118.35 |

### Chromium · startup and later cycles (diagnostic only)

Median / p95 ms from request to DOM update and to the second animation callback. Each group has at most 16 samples per build, so nearest-rank p95 is the maximum. Cycle 1 includes screenshot collection after each timed scene. The release gates still use cycles 2 onward and the original open samples.

| Scene | Phase | n per build | Base DOM | Current DOM | Base 2 rAF | Current 2 rAF |
|---|---|---:|---:|---:|---:|---:|
| first | cold | 4 | 91.300 / 100.600 | 83.000 / 87.400 | 97.550 / 109.100 | 90.650 / 94.100 |
| first | reopen | 16 | 59.550 / 69.500 | 60.200 / 108.800 | 71.800 / 94.700 | 78.650 / 116.100 |
| text | cycle 1 | 4 | 4.500 / 5.100 | 3.750 / 5.400 | 23.950 / 33.400 | 25.550 / 31.600 |
| text | cycle 2 | 4 | 3.600 / 4.300 | 3.500 / 4.100 | 28.850 / 30.600 | 29.700 / 29.900 |
| text | cycle 3 | 4 | 3.500 / 3.900 | 3.300 / 4.200 | 28.350 / 29.400 | 29.700 / 29.800 |
| text | cycles 4+ | 16 | 3.400 / 4.900 | 3.550 / 4.300 | 29.500 / 30.000 | 29.400 / 30.100 |
| gallery | cycle 1 | 4 | 84.900 / 89.600 | 86.350 / 87.900 | 112.150 / 113.000 | 112.350 / 113.000 |
| gallery | cycle 2 | 4 | 73.500 / 127.500 | 72.450 / 80.700 | 90.950 / 156.500 | 99.950 / 102.400 |
| gallery | cycle 3 | 4 | 91.600 / 102.900 | 74.500 / 82.200 | 119.650 / 129.800 | 96.550 / 110.800 |
| gallery | cycles 4+ | 16 | 74.700 / 93.800 | 74.050 / 90.400 | 96.400 / 113.500 | 96.500 / 113.700 |
| dense | cycle 1 | 4 | 38.250 / 49.100 | 37.600 / 50.800 | 44.150 / 65.600 | 43.700 / 57.800 |
| dense | cycle 2 | 4 | 31.350 / 35.000 | 27.900 / 29.500 | 37.100 / 40.900 | 32.800 / 34.400 |
| dense | cycle 3 | 4 | 18.600 / 42.500 | 17.900 / 19.700 | 29.500 / 51.000 | 29.850 / 31.400 |
| dense | cycles 4+ | 16 | 18.000 / 27.900 | 18.500 / 26.700 | 29.650 / 35.800 | 29.600 / 42.500 |
| uhd | cycle 1 | 4 | 105.200 / 115.100 | 108.200 / 190.300 | 128.250 / 139.500 | 132.500 / 206.900 |
| uhd | cycle 2 | 4 | 130.150 / 162.800 | 98.200 / 120.500 | 149.400 / 185.800 | 113.350 / 138.900 |
| uhd | cycle 3 | 4 | 142.750 / 173.300 | 100.200 / 158.200 | 156.300 / 194.800 | 119.500 / 178.900 |
| uhd | cycles 4+ | 16 | 127.200 / 177.000 | 104.400 / 176.700 | 146.450 / 196.100 | 122.250 / 191.300 |

### Chromium · SVG stages (diagnostic only)

Median / p95 ms within SVG + layout. Transfer includes importing or adopting the validated root. Layout includes text measurement and placement. Stage quantiles are independent and cannot be added.

| Scene | Phase | Build | Samples | XML parse | Validate | Transfer | Fonts | Layout |
|---|---|---|---:|---:|---:|---:|---:|---:|
| first | cold | Base | 4 | 0.800 / 0.900 | 1.150 / 4.000 | 0.000 / 0.000 | 0.200 / 7.500 | 21.600 / 26.400 |
| first | cold | Current | 4 | 1.200 / 1.500 | 1.250 / 1.500 | 0.000 / 0.100 | 0.100 / 0.200 | 22.000 / 24.100 |
| first | reopen | Base | 16 | 0.600 / 1.700 | 0.300 / 2.200 | 0.000 / 0.100 | 0.000 / 0.100 | 1.850 / 5.700 |
| first | reopen | Current | 16 | 0.600 / 1.700 | 0.200 / 1.500 | 0.000 / 0.100 | 0.000 / 0.200 | 2.400 / 6.600 |
| text | cycle 1 | Base | 4 | 0.400 / 0.400 | 0.200 / 0.300 | 0.000 / 0.100 | 0.000 / 0.100 | 1.650 / 2.500 |
| text | cycle 1 | Current | 4 | 0.350 / 0.400 | 0.200 / 0.300 | 0.000 / 0.000 | 0.000 / 0.100 | 1.550 / 2.700 |
| text | cycle 2 | Base | 4 | 0.400 / 0.500 | 0.150 / 0.200 | 0.050 / 0.100 | 0.000 / 0.000 | 1.400 / 1.500 |
| text | cycle 2 | Current | 4 | 0.500 / 1.200 | 0.200 / 0.200 | 0.000 / 0.100 | 0.000 / 0.100 | 1.450 / 1.600 |
| text | cycle 3 | Base | 4 | 0.350 / 0.500 | 0.200 / 0.300 | 0.000 / 0.000 | 0.050 / 0.100 | 1.450 / 1.600 |
| text | cycle 3 | Current | 4 | 0.350 / 0.400 | 0.200 / 0.200 | 0.000 / 0.000 | 0.000 / 0.000 | 1.500 / 1.600 |
| text | cycles 4+ | Base | 16 | 0.400 / 0.500 | 0.150 / 0.200 | 0.000 / 0.100 | 0.000 / 0.100 | 1.500 / 3.000 |
| text | cycles 4+ | Current | 16 | 0.400 / 0.600 | 0.200 / 0.300 | 0.000 / 0.100 | 0.000 / 0.100 | 1.600 / 2.400 |
| gallery | cycle 1 | Base | 4 | 0.350 / 0.400 | 0.300 / 0.400 | 0.050 / 0.100 | 0.000 / 0.100 | 0.900 / 1.200 |
| gallery | cycle 1 | Current | 4 | 0.300 / 0.400 | 0.350 / 0.400 | 0.000 / 0.000 | 0.000 / 0.100 | 0.900 / 1.200 |
| gallery | cycle 2 | Base | 4 | 0.300 / 0.300 | 0.200 / 0.200 | 0.000 / 0.100 | 0.100 / 0.200 | 0.700 / 1.300 |
| gallery | cycle 2 | Current | 4 | 0.300 / 0.300 | 0.250 / 0.400 | 0.050 / 0.100 | 0.000 / 0.100 | 0.700 / 1.400 |
| gallery | cycle 3 | Base | 4 | 0.300 / 0.500 | 0.150 / 0.200 | 0.000 / 0.100 | 0.050 / 0.100 | 0.750 / 4.600 |
| gallery | cycle 3 | Current | 4 | 0.300 / 0.400 | 0.150 / 0.200 | 0.000 / 0.000 | 0.050 / 0.100 | 0.600 / 0.700 |
| gallery | cycles 4+ | Base | 16 | 0.300 / 0.500 | 0.200 / 0.200 | 0.000 / 0.100 | 0.000 / 0.400 | 0.600 / 0.800 |
| gallery | cycles 4+ | Current | 16 | 0.300 / 0.500 | 0.100 / 0.200 | 0.000 / 0.100 | 0.100 / 0.100 | 0.600 / 1.000 |
| dense | cycle 1 | Base | 4 | 7.700 / 12.600 | 2.900 / 3.900 | 0.100 / 0.200 | 0.200 / 0.200 | 17.050 / 18.500 |
| dense | cycle 1 | Current | 4 | 8.100 / 10.600 | 2.250 / 3.700 | 0.100 / 0.100 | 0.450 / 0.700 | 16.600 / 24.200 |
| dense | cycle 2 | Base | 4 | 8.900 / 14.300 | 2.650 / 3.800 | 0.150 / 0.200 | 0.200 / 0.500 | 10.150 / 10.200 |
| dense | cycle 2 | Current | 4 | 7.800 / 10.600 | 2.400 / 2.700 | 0.100 / 0.100 | 0.150 / 0.200 | 7.950 / 9.800 |
| dense | cycle 3 | Base | 4 | 3.200 / 7.100 | 1.500 / 2.700 | 0.100 / 0.100 | 0.100 / 0.200 | 8.600 / 23.100 |
| dense | cycle 3 | Current | 4 | 3.050 / 3.600 | 1.400 / 1.400 | 0.100 / 0.100 | 0.050 / 0.100 | 7.900 / 9.100 |
| dense | cycles 4+ | Base | 16 | 3.100 / 4.200 | 1.500 / 4.300 | 0.100 / 0.200 | 0.100 / 2.900 | 7.250 / 11.800 |
| dense | cycles 4+ | Current | 16 | 3.500 / 4.400 | 1.500 / 1.800 | 0.100 / 0.200 | 0.100 / 4.400 | 7.000 / 8.900 |
| uhd | cycle 1 | Base | 4 | 0.300 / 0.400 | 0.100 / 0.200 | 0.000 / 0.100 | 0.050 / 0.100 | 1.000 / 1.500 |
| uhd | cycle 1 | Current | 4 | 0.300 / 0.300 | 0.100 / 0.200 | 0.000 / 0.100 | 0.000 / 0.100 | 1.000 / 1.100 |
| uhd | cycle 2 | Base | 4 | 0.350 / 0.900 | 0.150 / 0.200 | 0.000 / 0.100 | 0.000 / 0.100 | 0.800 / 1.100 |
| uhd | cycle 2 | Current | 4 | 0.250 / 0.400 | 0.100 / 0.200 | 0.050 / 0.200 | 0.000 / 0.000 | 0.800 / 1.000 |
| uhd | cycle 3 | Base | 4 | 0.300 / 0.300 | 0.100 / 0.100 | 0.000 / 0.100 | 0.100 / 0.100 | 0.850 / 1.100 |
| uhd | cycle 3 | Current | 4 | 0.200 / 0.200 | 0.100 / 0.200 | 0.000 / 0.100 | 0.000 / 0.100 | 0.750 / 0.900 |
| uhd | cycles 4+ | Base | 16 | 0.300 / 0.400 | 0.100 / 0.200 | 0.000 / 0.100 | 0.000 / 0.100 | 0.750 / 1.800 |
| uhd | cycles 4+ | Current | 16 | 0.250 / 0.600 | 0.100 / 0.200 | 0.050 / 0.100 | 0.000 / 0.200 | 0.700 / 1.300 |

### Chromium · synchronous viewport reads (diagnostic only)

Calls per samples and median / p95 ms per publication, including skipped reads. N/A indicates a build with inline sizing. Resize callbacks are excluded.

| Scene | Base calls | Base ms | Current calls | Current ms |
|---|---:|---:|---:|---:|
| cold | 0/4 | 0.000 / 0.000 | 0/4 | 0.000 / 0.000 |
| first | 0/16 | 0.000 / 0.000 | 0/16 | 0.000 / 0.000 |
| text | 0/24 | 0.000 / 0.000 | 0/24 | 0.000 / 0.000 |
| gallery | 24/24 | 0.500 / 0.800 | 24/24 | 0.450 / 0.700 |
| dense | 0/24 | 0.000 / 0.000 | 0/24 | 0.000 / 0.000 |
| uhd | 24/24 | 0.500 / 0.800 | 24/24 | 0.300 / 0.600 |

**PASS**
