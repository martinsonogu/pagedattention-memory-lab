# Study 2 implementation notes

The [draft](PHASE4_ANALYSIS_PLAN_DRAFT.md) is still under review. Only the [excluded fixed-only range run](PHASE4_RANGE.md) has been executed for this design. No freeze, Study 2 simulations, hardware runs or study estimates are included here.

## Before a future run

Review the proposed rates and burst definition in the range report. The separate 487,819-slot grid starts at 128 requests/s. Cells with no primary crossing have no defined load ratio. They remain in all applicable effect estimates and in the regime CSV, with a missing ratio. Plots and trees omit those ratios. A whole stratum with no data yields a missing estimate and no decision.

After approval and the plan's freeze procedure, the runner expects the final plan at `PHASE4_ANALYSIS_PLAN.md`. A separate JSON freeze manifest binds the frozen commit to the source files and local window hashes. Create it outside the repository from the frozen checkout, with `work` set to the directory containing [the built windows](PHASE4_TRACES.md). The current draft alone cannot satisfy the source check.

```sh
export work
python3 - <<'PY'
import json, os, subprocess
from pathlib import Path
from phase4_design import SEEDS, file_hash, sources
work = Path(os.environ["work"])
freeze = dict(commit=subprocess.check_output(["git","rev-parse","HEAD"], text=True).strip(),
              sources=sources(),
              windows={str(s): file_hash(work/"windows"/f"{s}.json") for s in SEEDS})
with (work/"freeze.json").open("x") as out:
    json.dump(freeze, out, sort_keys=True, indent=2)
PY
```

## Future execution

Use Python 3.12 with numpy, pandas, matplotlib and scikit-learn. Compile the updated native library from the same checkout. The calling convention changed when the cap and detailed timing were added. Do not reuse a pilot binary.

```sh
c++ -std=c++17 -O3 -ffp-contract=off -shared -fPIC phase4_fast.cpp -o "$work/study.so"
python3 phase4_study.py "$work/freeze.json" "$work/windows" "$work/run" --workers 7 --native "$work/study.so"
python3 phase4_analysis.py "$work/run" "$work/analysis"
```

Omitting `--native` uses Python throughout. The runner uses new output directories. It checks an ample-memory control on the first study seed, long generation-heavy Poisson at 32 requests/s with 1,228,800 slots, comparing every admission, first token and completion. Its native audit selects 2,285 conditions (nearest integer to 2%) with seed 20261240, stratified over 48 policy, budget and compute combinations with 47 or 48 draws each. It compares all 600 timing triples, peak residency, growth stalls, evictions, recomputation, makespan and blocking counters exactly against Python. A pure Python run repeats that sample in Python. The completion manifest is written only after the checks succeed.

The full grid contains 114,240 rows. Each workload digest covers the ordered arrival, prompt and output triples. The analysis requires the complete grid in runner order, a matching fixed workload hash for each comparison, the expected verification sample, a complete manifest and valid accounting. The latency window excludes 99 warm-up and 100 drain requests. Initial admission wait plus service equals end-to-end latency. The four admission blocking counters count iterations stopped by the sequence cap, prefill cap, physical capacity or protected headroom. Throughput uses all generated tokens and the entire makespan.

## Outputs

- `outcomes.csv` includes raw counters, derived times in milliseconds and throughput in tokens/s. `classifications.csv` contains both fixed-only rules by definition, budget, rate and compute. Primary classification compares equal-sized seed totals for each rate independently. The p95 sensitivity compares sums of seed p95s to twice the lowest-rate sum and carries the first strict crossing forward.
- `estimates.csv` contains paired percentage changes against fixed unless a direct comparator is named. H4 is the difference in percentage points between the two split-specific changes. Cells receive equal weight inside each seed and then seeds receive equal weight. The shared `bootstrap.csv` holds 10,000 rows of 20 zero-based indices drawn with Python Random(20261239). Intervals use linear percentile interpolation. `decisions.json` applies the draft's strict H1 and joint H2 upper bounds. All other contrasts are exploratory.
- `regimes.csv`, plots and depth-three tree summaries use main-compute paged16p effects versus fixed. The two small budgets stay separate from the large budget. Trees use synthetic data, one-hot categorical predictors, numeric budget and the ratio to the first primary crossing.
- The optional analysis argument `--hardware measurements.csv` accepts columns `seed,rate,policy,mean_ms,p95_ms` from the four separately acquired A100 measurements in the draft. The analysis checks the matched rates straddle saturation and reports sign agreement and hardware-to-simulator ratios. Without measurements it records their absence. Document any actual deviation, reason and impact in a dated log at execution time.
