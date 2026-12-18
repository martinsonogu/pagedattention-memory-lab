# Study 2 results · 18 December 2026

The [frozen plan](../PHASE4_ANALYSIS_PLAN.md) and [execution procedure](../PHASE4_STUDY.md) were run from commit `663305aad2dcf19fc21fcdffcd5fa0a9c0689f59` (tag `study2-frozen`). The frozen inputs were unchanged.

## Primary results

Percentage changes in latency for 16-token paging with recompute preemption versus fixed reservation. Negative changes favor paging. These estimates cover synthetic workloads at 8,192 and 32,768 slots using the main Vidur model with a Llama-2 CPU overhead proxy. The 487,819-slot and real-trace results are separate.

| Design load | Outcome | Change | Interval level | Seed-bootstrap interval |
|---|---|---:|---:|---:|
| ρ < 1 | Mean | −21.17% | 97.5% | [−21.93%, −20.48%] |
| ρ < 1 | p95 | −21.84% | 98.75% | [−22.80%, −20.99%] |
| ρ > 1 | Mean | −70.08% | 98.75% | [−70.76%, −69.37%] |
| ρ > 1 | p95 | −65.44% | 98.75% | [−66.20%, −64.67%] |

**H1 supported.** The below-saturation mean upper limit was below the +5% non-inferiority margin. No superiority claim was specified below saturation. **H2 supported.** Above saturation both upper limits were below zero. The design omits ρ = 1.

The [estimates](analysis/estimates.csv) use 128 matched cells per seed below saturation and 96 above, averaged equally within seed and then over 20 seeds. All contrasts share [10,000 seed resamples](analysis/bootstrap.csv) generated with seed 20261239. Independent recalculation from the raw sums and p95s reproduced all four estimates and endpoints.

**Exploratory results.** H3 and H4 were directionally supported. Above saturation plain paged16 increased mean latency by 131.84% and p95 by 161.75%. The mean-latency reduction with paged16p was larger for generation-heavy workloads by 12.63 percentage points below saturation and 27.75 points above. The corresponding p95 differences favored generation-heavy workloads by 9.38 and 26.20 points. These secondary comparisons use unadjusted 95% intervals.

## Integrity and reproduction

- Verified every SHA-256 in the frozen input table, the plan checksum and the additional source hashes. All 41 required input windows matched their recorded hashes and Llama-3 manifests with fallback disabled. Both calibration files reproduced byte for byte.
- All [239 tests](tests.log) passed before execution. The native library was freshly compiled with the frozen flags. Python 3.12.3, NumPy 1.26.4, pandas 2.2.2, scikit-learn 1.5.2 and matplotlib 3.9.4 were used. The seven-worker runner took 47 minutes 33 seconds.
- The ample-memory control passed for all 600 requests on seed 20261219. Admission, first-token and completion times matched exactly at 524,288 slots, 256 sequences and 30.8 requests/s.
- All [114,240 conditions](run/conditions.csv) drained without lookup or accounting failures. Each of 99,960 paged conditions had one matched fixed baseline. Workload hashes also agreed across compute settings for all 7,140 distinct seed, workload, budget and load combinations.
- All 2,285 selected native replays matched Python exactly, with 47 or 48 selections in each of 48 policy, budget and compute groups (seed 20261240). The [manifest](run/manifest.json) records the source, trace, native library, control, sample and raw output hashes. The verified column identifies the sample.
- No simulator integrity check failed. The [hardware deviation](../PHASE4_DEVIATIONS.md) records the unavailable A100 and vLLM comparison. This study provides simulator evidence only. Hardware agreement remains unknown.

See [outcomes](analysis/outcomes.csv), [both classifications](analysis/classifications.csv), [primary decisions](analysis/decisions.json) and [regime map data](analysis/regimes.csv). From this directory run `shasum -a 256 -c SHA256SUMS` to verify the result files.
