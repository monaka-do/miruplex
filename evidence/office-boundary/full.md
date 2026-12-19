## Miruplex performance

Release timings in ms · median / p95

| Case | Base | Current | Median change | Gate |
|---|---:|---:|---:|---|
| mixed/copy | 1.319 / 8.612 | 1.214 / 7.664 | -7.9% | pass |
| mixed/open | 0.387 / 0.584 | 0.382 / 0.704 | -1.5% | pass |
| mixed/json_decode | 0.383 / 0.666 | 0.378 / 0.553 | -1.3% | pass |
| mixed/media | 14.960 / 25.929 | 13.998 / 28.310 | -6.4% | pass |
| mixed/text | 0.846 / 1.598 | 0.869 / 2.439 | +2.7% | pass |
| mixed/gallery | 0.291 / 0.576 | 0.268 / 0.436 | -7.7% | pass |
| mixed/dense | 3.399 / 10.572 | 3.286 / 5.798 | -3.3% | pass |
| mixed/uhd | 0.170 / 0.255 | 0.166 / 0.253 | -2.4% | pass |
| mixed/total | 24.275 / 36.594 | 21.234 / 37.157 | -12.5% | pass |
| charts/copy | 0.041 / 0.183 | 0.038 / 0.083 | -8.4% | pass |
| charts/open | 0.339 / 0.653 | 0.347 / 2.864 | +2.4% | pass |
| charts/json_decode | 0.596 / 3.001 | 0.658 / 1.674 | +10.4% | pass |
| charts/line32 | 10.399 / 19.516 | 9.816 / 17.818 | -5.6% | pass |
| charts/columns3d | 0.420 / 0.629 | 0.417 / 1.222 | -0.8% | pass |
| charts/total | 12.149 / 22.261 | 11.626 / 22.041 | -4.3% | pass |
| DOM/cold | 96.600 / 126.900 | 83.650 / 91.000 | -13.4% | pass |
| DOM/first | 63.050 / 90.200 | 57.650 / 72.700 | -8.6% | pass |
| Tail/first | 78.900 / 90.200 | 64.100 / 72.700 | -18.8% | pass |
| Paint/first | 9.725 / 14.850 | 11.475 / 17.750 | +18.0% | pass |
| DOM/text | 3.500 / 8.700 | 3.400 / 5.200 | -2.9% | pass |
| Tail/text | 5.950 / 11.100 | 4.200 / 34.800 | -29.4% | pass |
| Paint/text | 24.925 / 25.450 | 26.075 / 26.150 | +4.6% | pass |
| DOM/gallery | 77.850 / 105.600 | 77.050 / 108.100 | -1.0% | pass |
| Tail/gallery | 93.300 / 111.500 | 86.200 / 108.300 | -7.6% | pass |
| Paint/gallery | 23.450 / 28.000 | 21.700 / 26.850 | -7.5% | pass |
| DOM/dense | 19.050 / 31.400 | 18.750 / 27.800 | -1.6% | pass |
| Tail/dense | 29.200 / 35.100 | 27.600 / 35.000 | -5.5% | pass |
| Paint/dense | 10.925 / 12.300 | 11.500 / 12.550 | +5.3% | pass |
| DOM/uhd | 119.300 / 165.900 | 111.000 / 182.300 | -7.0% | pass |
| Tail/uhd | 157.200 / 166.000 | 164.250 / 189.700 | +4.5% | pass |
| Paint/uhd | 20.425 / 22.750 | 15.300 / 21.150 | -25.1% | pass |

DOM/cold measures the first file selection after startup. Other DOM rows pool warm samples. Tail rows summarize block maxima and also require pooled DOM p95 growth. Paint rows summarize block medians of the wait from DOM to the second animation callback.

- mixed WASM capacity 7,864,320 → 7,864,320 bytes
- charts WASM capacity 3,473,408 → 3,473,408 bytes
- WASM file 1,078,920 → 1,079,013 bytes

### Instrumented WASM · exclusive ms per deck

| Stage | Calls | Median | p95 |
|---|---:|---:|---:|
| mixed/zip_read | 30 | 15.930 | 66.098 |
| mixed/xml_parse | 17 | 1.805 | 2.278 |
| mixed/text | 166 | 1.562 | 3.664 |
| mixed/shape_tree | 12 | 0.273 | 0.674 |
| mixed/svg_write | 4 | 0.342 | 0.484 |
| mixed/json_encode | 5 | 0.289 | 0.432 |
| charts/zip_read | 15 | 0.994 | 1.419 |
| charts/xml_parse | 15 | 5.110 | 7.944 |
| charts/chart_draw | 2 | 0.339 | 0.459 |
| charts/chart_parse | 2 | 0.381 | 2.611 |
| charts/chart_layout | 2 | 0.011 | 0.014 |
| charts/shape_tree | 6 | 0.075 | 0.126 |
| charts/svg_write | 2 | 2.487 | 8.364 |
| charts/json_encode | 3 | 0.440 | 4.508 |

### Chromium · current median ms (overlapping intervals)

| Scene | Worker round trip | JSON | SVG + layout | Images | DOM | 2 rAF |
|---|---:|---:|---:|---:|---:|---:|
| first | 21.75 | 0.10 | 3.05 | 0.00 | 57.65 | 70.75 |
| text | 0.80 | 0.10 | 2.15 | 0.00 | 3.40 | 29.45 |
| gallery | 4.70 | 0.10 | 1.20 | 69.65 | 77.05 | 99.40 |
| dense | 4.35 | 0.35 | 12.70 | 0.10 | 18.75 | 29.85 |
| uhd | 12.35 | 0.00 | 1.10 | 95.10 | 111.00 | 129.05 |

### Chromium · startup and later cycles (diagnostic only)

Median / p95 ms from request to DOM update and to the second animation callback. Each group has at most 16 samples per build, so nearest-rank p95 is the maximum. Cycle 1 includes screenshot collection after each timed scene. The release gates still use cycles 2 onward and the original open samples.

| Scene | Phase | n per build | Base DOM | Current DOM | Base 2 rAF | Current 2 rAF |
|---|---|---:|---:|---:|---:|---:|
| first | cold | 4 | 96.600 / 126.900 | 83.650 / 91.000 | 104.200 / 132.900 | 88.550 / 95.100 |
| first | reopen | 16 | 63.050 / 90.200 | 57.650 / 72.700 | 77.350 / 91.700 | 70.750 / 92.200 |
| text | cycle 1 | 4 | 3.900 / 5.300 | 3.900 / 4.800 | 23.700 / 33.300 | 28.200 / 30.400 |
| text | cycle 2 | 4 | 4.250 / 5.200 | 3.750 / 34.800 | 28.850 / 29.500 | 29.500 / 43.800 |
| text | cycle 3 | 4 | 3.750 / 5.400 | 3.200 / 4.200 | 28.800 / 29.300 | 29.100 / 29.800 |
| text | cycles 4+ | 16 | 3.400 / 11.100 | 3.400 / 5.200 | 28.850 / 30.100 | 29.550 / 32.000 |
| gallery | cycle 1 | 4 | 85.850 / 108.700 | 80.850 / 92.900 | 111.950 / 141.400 | 112.750 / 113.200 |
| gallery | cycle 2 | 4 | 88.550 / 100.800 | 74.150 / 75.600 | 111.300 / 123.200 | 102.250 / 103.300 |
| gallery | cycle 3 | 4 | 74.850 / 97.700 | 76.500 / 98.600 | 96.650 / 130.300 | 99.500 / 128.400 |
| gallery | cycles 4+ | 16 | 77.200 / 111.500 | 78.450 / 108.300 | 96.450 / 129.600 | 96.500 / 129.900 |
| dense | cycle 1 | 4 | 34.500 / 45.600 | 34.350 / 44.000 | 41.150 / 50.600 | 45.100 / 75.800 |
| dense | cycle 2 | 4 | 29.200 / 31.400 | 25.650 / 27.800 | 35.100 / 37.400 | 30.900 / 33.400 |
| dense | cycle 3 | 4 | 18.850 / 23.800 | 18.700 / 35.000 | 32.800 / 37.500 | 30.150 / 45.200 |
| dense | cycles 4+ | 16 | 18.850 / 35.100 | 18.150 / 25.600 | 30.050 / 48.100 | 29.850 / 36.400 |
| uhd | cycle 1 | 4 | 130.200 / 168.900 | 104.150 / 110.200 | 148.250 / 189.100 | 124.150 / 126.200 |
| uhd | cycle 2 | 4 | 123.900 / 159.500 | 104.650 / 118.100 | 142.650 / 175.600 | 124.550 / 129.700 |
| uhd | cycle 3 | 4 | 142.500 / 166.000 | 118.950 / 138.900 | 162.100 / 191.400 | 134.950 / 146.900 |
| uhd | cycles 4+ | 16 | 117.550 / 139.300 | 111.000 / 189.700 | 135.100 / 156.700 | 132.700 / 211.400 |

### Chromium · SVG stages (diagnostic only)

Median / p95 ms within SVG + layout. Transfer includes importing or adopting the validated root. Layout includes text measurement and placement. Stage quantiles are independent and cannot be added.

| Scene | Phase | Build | Samples | XML parse | Validate | Transfer | Fonts | Layout |
|---|---|---|---:|---:|---:|---:|---:|---:|
| first | cold | Base | 4 | 1.150 / 2.200 | 1.100 / 1.300 | 0.050 / 0.100 | 0.200 / 0.200 | 20.750 / 21.900 |
| first | cold | Current | 4 | 0.750 / 1.200 | 1.000 / 1.200 | 0.050 / 0.100 | 0.150 / 0.300 | 20.450 / 23.100 |
| first | reopen | Base | 16 | 0.600 / 1.300 | 0.200 / 0.700 | 0.000 / 0.100 | 0.000 / 0.100 | 2.000 / 16.400 |
| first | reopen | Current | 16 | 0.600 / 2.900 | 0.250 / 0.400 | 0.000 / 0.100 | 0.000 / 0.100 | 1.800 / 4.500 |
| text | cycle 1 | Base | 4 | 0.350 / 0.500 | 0.150 / 0.200 | 0.000 / 0.100 | 0.050 / 0.100 | 1.550 / 3.000 |
| text | cycle 1 | Current | 4 | 0.400 / 0.700 | 0.200 / 0.200 | 0.000 / 0.100 | 0.000 / 0.100 | 1.400 / 1.800 |
| text | cycle 2 | Base | 4 | 0.500 / 0.600 | 0.200 / 0.400 | 0.000 / 0.100 | 0.050 / 0.100 | 1.550 / 3.300 |
| text | cycle 2 | Current | 4 | 0.500 / 1.900 | 0.200 / 0.200 | 0.000 / 0.100 | 0.000 / 0.100 | 1.700 / 2.500 |
| text | cycle 3 | Base | 4 | 0.400 / 0.500 | 0.100 / 0.200 | 0.000 / 0.100 | 0.100 / 0.100 | 1.550 / 1.700 |
| text | cycle 3 | Current | 4 | 0.400 / 0.500 | 0.200 / 0.300 | 0.000 / 0.000 | 0.000 / 0.100 | 1.450 / 1.600 |
| text | cycles 4+ | Base | 16 | 0.400 / 0.500 | 0.100 / 0.200 | 0.000 / 0.100 | 0.000 / 0.100 | 1.500 / 8.000 |
| text | cycles 4+ | Current | 16 | 0.400 / 0.800 | 0.200 / 0.300 | 0.000 / 0.100 | 0.000 / 0.100 | 1.450 / 2.200 |
| gallery | cycle 1 | Base | 4 | 0.300 / 0.400 | 0.300 / 0.300 | 0.100 / 0.200 | 0.000 / 0.000 | 1.300 / 1.300 |
| gallery | cycle 1 | Current | 4 | 0.300 / 0.400 | 0.250 / 0.300 | 0.000 / 0.100 | 0.050 / 0.100 | 0.800 / 0.900 |
| gallery | cycle 2 | Base | 4 | 0.400 / 0.500 | 0.250 / 1.400 | 0.150 / 0.200 | 0.050 / 0.100 | 0.800 / 9.500 |
| gallery | cycle 2 | Current | 4 | 0.300 / 0.400 | 0.250 / 0.300 | 0.050 / 0.100 | 0.000 / 0.100 | 0.700 / 2.600 |
| gallery | cycle 3 | Base | 4 | 0.300 / 0.400 | 0.200 / 0.300 | 0.050 / 0.100 | 0.000 / 0.100 | 0.650 / 0.700 |
| gallery | cycle 3 | Current | 4 | 0.350 / 0.400 | 0.100 / 0.200 | 0.050 / 0.100 | 0.000 / 0.000 | 0.800 / 0.800 |
| gallery | cycles 4+ | Base | 16 | 0.350 / 0.400 | 0.150 / 0.300 | 0.100 / 0.100 | 0.000 / 0.100 | 0.650 / 0.900 |
| gallery | cycles 4+ | Current | 16 | 0.300 / 0.400 | 0.200 / 0.200 | 0.000 / 0.100 | 0.050 / 0.100 | 0.600 / 18.500 |
| dense | cycle 1 | Base | 4 | 6.050 / 7.800 | 3.300 / 3.600 | 0.100 / 0.200 | 0.100 / 0.100 | 15.250 / 22.200 |
| dense | cycle 1 | Current | 4 | 6.600 / 8.400 | 2.150 / 3.600 | 0.150 / 0.200 | 0.200 / 0.900 | 17.200 / 20.400 |
| dense | cycle 2 | Base | 4 | 9.350 / 10.500 | 2.100 / 2.600 | 0.000 / 0.100 | 0.200 / 0.200 | 10.800 / 12.000 |
| dense | cycle 2 | Current | 4 | 6.650 / 10.700 | 2.350 / 3.000 | 0.000 / 0.200 | 0.150 / 0.200 | 8.450 / 11.000 |
| dense | cycle 3 | Base | 4 | 3.200 / 8.900 | 1.450 / 1.600 | 0.100 / 0.100 | 0.100 / 0.200 | 7.500 / 9.100 |
| dense | cycle 3 | Current | 4 | 3.300 / 4.800 | 1.400 / 2.700 | 0.150 / 0.200 | 0.050 / 0.100 | 8.750 / 16.500 |
| dense | cycles 4+ | Base | 16 | 3.200 / 12.000 | 1.550 / 8.200 | 0.100 / 0.200 | 0.100 / 0.900 | 7.150 / 11.200 |
| dense | cycles 4+ | Current | 16 | 3.450 / 6.000 | 1.550 / 3.000 | 0.100 / 0.200 | 0.100 / 0.200 | 7.050 / 10.800 |
| uhd | cycle 1 | Base | 4 | 0.300 / 0.300 | 0.100 / 0.200 | 0.100 / 0.100 | 0.000 / 0.000 | 1.050 / 1.900 |
| uhd | cycle 1 | Current | 4 | 0.200 / 0.300 | 0.100 / 0.200 | 0.050 / 0.100 | 0.000 / 0.100 | 0.850 / 1.000 |
| uhd | cycle 2 | Base | 4 | 0.300 / 0.400 | 0.150 / 0.200 | 0.000 / 0.100 | 0.000 / 0.000 | 0.850 / 1.200 |
| uhd | cycle 2 | Current | 4 | 0.250 / 0.300 | 0.050 / 0.100 | 0.000 / 0.000 | 0.050 / 0.100 | 0.700 / 1.900 |
| uhd | cycle 3 | Base | 4 | 0.300 / 0.400 | 0.100 / 0.100 | 0.050 / 0.100 | 0.050 / 0.100 | 0.700 / 1.100 |
| uhd | cycle 3 | Current | 4 | 0.300 / 0.300 | 0.100 / 0.100 | 0.100 / 0.200 | 0.000 / 0.000 | 0.800 / 0.900 |
| uhd | cycles 4+ | Base | 16 | 0.300 / 0.900 | 0.100 / 0.300 | 0.000 / 0.200 | 0.000 / 0.400 | 1.050 / 10.500 |
| uhd | cycles 4+ | Current | 16 | 0.300 / 3.100 | 0.100 / 0.300 | 0.000 / 0.100 | 0.000 / 0.100 | 0.700 / 2.500 |

### Chromium · synchronous viewport reads (diagnostic only)

Calls per samples and median / p95 ms per publication, including skipped reads. N/A indicates a build with inline sizing. Resize callbacks are excluded.

| Scene | Base calls | Base ms | Current calls | Current ms |
|---|---:|---:|---:|---:|
| cold | 0/4 | 0.000 / 0.000 | 0/4 | 0.000 / 0.000 |
| first | 0/16 | 0.000 / 0.000 | 0/16 | 0.000 / 0.000 |
| text | 0/24 | 0.000 / 0.000 | 0/24 | 0.000 / 0.000 |
| gallery | 24/24 | 0.500 / 0.700 | 24/24 | 0.500 / 0.700 |
| dense | 0/24 | 0.000 / 0.000 | 0/24 | 0.000 / 0.000 |
| uhd | 24/24 | 0.100 / 0.900 | 24/24 | 0.100 / 0.600 |

**PASS**
