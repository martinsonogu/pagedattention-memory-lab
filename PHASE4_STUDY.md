# Study 2 implementation notes

The [draft](PHASE4_ANALYSIS_PLAN_DRAFT.md) is still under review. Only the [excluded fixed-only capacity measurement](PHASE4_RATES.md) has been executed for this design. No freeze, Study 2 simulations, hardware runs or study estimates are included here.

## Capacity calibration

The [rate table](phase4_rates.csv) is part of the frozen source hash set. The runner validates all 51 definition/budget rows and every rounded rate against the recorded completion counts and elapsed ticks. To reproduce the two table files, compile the native library as below, make an empty output directory and run the following.

```sh
mkdir "$work/capacity"
python3 phase4_capacity.py "$work/windows" "$work/capacity" --native "$work/study.so"
cmp phase4_rates.csv "$work/capacity/phase4_rates.csv"
```

The main model determines all absolute rates. The same target and workload are reused across both compute settings. The generator keeps the 32-request burst shape with within-burst rate max(256, 2 × target) requests/s. The GPU-only capacity reference is deferred to future execution. At that time the runner will also price the excluded fixed calibration workloads under the GPU model and record that reference in the manifest. The analysis reports the rounded rate divided by this GPU-only capacity as `gpu_rho`. All primary strata use the nominal design ρ.

After approval and the plan's freeze procedure, the runner expects the final plan at `PHASE4_ANALYSIS_PLAN.md`. A separate JSON freeze manifest binds the frozen commit to the source files and local window hashes. Create it outside the repository from the frozen checkout, with `work` set to the directory containing [the built windows](PHASE4_TRACES.md). The current draft alone cannot satisfy the source check.

```sh
export work
python3 - <<'PY'
import json, os, subprocess
from pathlib import Path
from phase4_design import sources, window_hashes
work = Path(os.environ["work"])
freeze = dict(commit=subprocess.check_output(["git","rev-parse","HEAD"], text=True).strip(),
              sources=sources(),
              windows=window_hashes(work/"windows"))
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

Omitting `--native` uses Python throughout. The runner uses new output directories. It checks an ample-memory control on the first study seed, long generation-heavy Poisson at the 32,768-slot ρ = 1.5 target with 1,228,800 slots, comparing every admission, first token and completion. Its native audit selects 2,285 conditions (nearest integer to 2%) with seed 20261240, stratified over 48 policy, budget and compute combinations with 47 or 48 draws each. It compares all 600 or 3,000 timing triples, peak residency, growth stalls, evictions, recomputation, makespan and blocking counters exactly against Python. A pure Python run repeats that sample in Python. The completion manifest is written only after the checks succeed.

The full grid contains 114,240 rows. Each workload digest covers the ordered arrival, prompt and output triples. The analysis requires the complete grid in runner order, a matching fixed workload hash for each comparison, the expected verification sample, a complete manifest and valid accounting. At 8,192 and 32,768 slots the latency window uses ranks 100–500 of 600 inclusive (401 measured, 99 warm-up, 100 drain). At 487,819 slots it uses ranks 500–2,500 of 3,000 inclusive (2,001 measured, 499 warm-up, 500 drain). Initial admission wait plus service equals end-to-end latency. The four admission blocking counters count iterations stopped by the sequence cap, prefill cap, physical capacity or protected headroom. Throughput uses all generated tokens and the entire makespan.

## Outputs

- `outcomes.csv` includes raw counters, derived times in milliseconds and throughput in tokens/s. `classifications.csv` contains both rules by definition, budget, ρ and compute. The primary split puts four levels below 1 and three above 1. The p95 sensitivity compares sums of fixed seed p95s to twice the sum at ρ = 0.25 and carries the first strict crossing forward.
- `estimates.csv` contains paired percentage changes against fixed unless a direct comparator is named. H4 is the difference in percentage points between the two split-specific changes. Cells receive equal weight inside each seed and then seeds receive equal weight. The shared `bootstrap.csv` holds 10,000 rows of 20 zero-based indices drawn with Python Random(20261239). Intervals use linear percentile interpolation. `decisions.json` applies the draft's strict H1 and joint H2 upper bounds. All other contrasts are exploratory.
- `regimes.csv`, plots and depth-three tree summaries use main-compute paged16p effects versus fixed. The two small budgets stay separate from the large budget. Trees use synthetic data, one-hot categorical predictors, numeric budget and the assigned ρ.
- The optional analysis argument `--hardware measurements.csv` accepts columns `seed,rho,policy,mean_ms,p95_ms` from the four separately acquired A100 measurements in the draft. The analysis checks the matched load levels are 0.5 and 1.5 and reports sign agreement and hardware-to-simulator ratios. Without measurements it records their absence. Document any actual deviation, reason and impact in a dated log at execution time.

## Runtime estimate before execution

Allow **about one hour on this Mac with seven workers**, including the 2,285 Python checks. This is a planning estimate for the runner, excluding trace tokenization, tests, analysis and hardware measurements. The full study has not been timed.

- The earlier seven-worker pilot at `7c90044c` ran 5,376 native 600-request conditions in 45.55 seconds (267.34 CPU seconds, about 5.86 effective cores). At that throughput the 76,160 small-budget cells take 10.8 minutes. A conservative 1.5× adjustment for the share of non-preempting paged policies rising from 1/4 to 3/8 gives 16.1 minutes.
- For the 38,080 large-budget cells, the measured 3,000-request fixed native calibration averaged 0.0167 CPU seconds per replay at 487,819 slots. That gives 1.8 minutes with the same parallelism. Allow roughly **18 minutes total native time**. These full-backlog replays have efficient batching. Sparse workloads can take longer.
- Python independently reproduced all 51 main calibration intervals, counts and capacities. Mean CPU times for 3,000 requests were 3.407, 2.718 and 2.583 seconds in ascending budget order. Scaling by request count and the actual audit allocation (760, 762, 763) gives 2,903 CPU seconds, or 8.3 minutes for fixed-like audit work.
- The previous pilot averaged 15.30 million growth stalls per non-preempting paged cell. The audit contains 571 such small-budget cells. At an assumed 1–2 microseconds per stalled request iteration in Python, repeating that stall volume would add 25–50 minutes, giving about **51–76 minutes including audit**. This is a scenario, not a confidence interval. Load normalization can change stall counts substantially. The estimate assumes little growth blocking at the largest budget and does not price rare slow jobs separately.
