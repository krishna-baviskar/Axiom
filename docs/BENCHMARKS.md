# Synthetic benchmark and performance

[Documentation](README.md) · [HyperCore](HYPERCORE.md) · [Testing](TESTING.md)

## Reproduce

```powershell
& apps/api/.venv/Scripts/python.exe benchmarks/run_benchmark.py --suite quick --seeds 42 --repeats 1
```

The runner writes Markdown and JSON to the ignored generated directory. For the full suite, use `--suite all --seeds 42 101 --repeats 2`, or run `scripts/axiom.py benchmark` with the backend interpreter to use the runner defaults.

## Documentation-pass run

The observed run used Windows 11, Python 3.14.2, 12 reported logical processors, and approximately 1,079 MB of available RAM at the environment probe. The single seed generated one eight-artifact pack and paired ground truth. It used `rules_only`, zero AI calls and zero AI tokens, and reported two OCR pages per comparator. RapidOCR loaded bundled models. The reported peak RAM column is the benchmark instrument's measurement, not the process working-set requirement.

| System | Technical F1 | Quantity score | Amendment score | Measured latency | Reported peak RAM |
| --- | ---: | ---: | ---: | ---: | ---: |
| Baseline A, direct rules comparator | 0.727 | 0.000 | 0.000 | 10,759.5 ms | 0.02 MB |
| Baseline B, FTS5 comparator | 0.600 | 1.000 | 0.000 | 10,763.8 ms | 0.01 MB |
| AXIOM, full rules-only path | 0.345 | 1.000 | 1.000 | 13,881.0 ms | 4.89 MB |

AXIOM's current strict technical F1 was lower than the comparison paths on this fixture. Define primary and auxiliary labels before drawing recall conclusions.

| Cache or recovery measure | Observed outcome |
| --- | --- |
| Cold and warm execution | 7,619.01 ms and 1,361.60 ms |
| Full and incremental amendment recompilation | 7,541.11 ms and 544.48 ms; eight unchanged documents reused |
| Mutations | 21 of 21 named invariants passed |
| Injected Zero-Loss cases | Five omissions recovered, two unsupported claims rejected, one challenge flagged, zero unresolved within the injected scenarios |

The quick workload does not establish production latency, independent extraction accuracy or universal speedup. No independent OCR-duration result is asserted. Supplemental past measurements are in [implementation status](IMPLEMENTATION_STATUS.md). [Benchmark source](../benchmarks/run_benchmark.py) · [Synthetic generators](../benchmarks/generators).

## Hardening comparison

Both runs used the rules-only quick suite, seed 42, one repeat, and the same workstation. The final run used a separate output directory after overlapping runs collided in the benchmark's shared scratch directory. Use a distinct `--output-dir` for concurrent benchmark runs.

| Measure | Before | After |
| --- | ---: | ---: |
| Direct technical F1 | 0.727 | 0.727 |
| FTS5 technical F1 | 0.600 | 0.600 |
| AXIOM technical F1 | 0.345 | 0.345 |
| AXIOM quantity and amendment scores | 1.000 / 1.000 | 1.000 / 1.000 |
| Synthetic mutations | 21/21 | 21/21 |
| AXIOM comparator latency | 14,757.7 ms | 31,958.3 ms |
| Cold cache / warm cache | 7,824.15 / 1,260.25 ms | 10,041.77 / 1,247.38 ms |
| Full / incremental recompilation | 9,175.54 / 708.92 ms | 14,985.98 / 567.36 ms |

The final timings were collected while other verification processes were running. These observations do not isolate a performance change. Neither run used live inference, and the measured technical F1 remains below the two comparators on this fixture.
