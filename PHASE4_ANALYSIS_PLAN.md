# Study 2 analysis plan: paged KV allocation with preemption under load

Dec 18, 2026 · @Martins

## Status and provenance

**Frozen on 18 December 2026.** This plan governs Study 2. No Study 2 condition had been run at the time of freezing.

- **Study 1** (the submitted manuscript; frozen baseline `df794b67`) compared fixed reservation with paged allocation under a FIFO scheduler with oldest-request protection and no preemption. Its results stand unchanged and are reported as the no-load-control baseline.
- **Phase 4 pilots** (branch `phase-4-preemption`, commits `77f41a4` to `7c90044`) are exploratory. They informed the design below and are excluded from all Study 2 inference. Pilot seeds 20261117–20261119 are not reused.
- **Study 2** asks when paged allocation reduces latency once the scheduler can shed load, under a compute model calibrated to Llama-3-8B on one A100 80GB.

The pilot suggested that the benefit of paging with preemption depends on whether fixed reservation is memory-saturated. Study 2 is designed to test that pattern on new seeds, with the saturation rule fixed in advance.

## Frozen inputs

| File | SHA-256 |
|---|---|
| `phase4_simulator.py` | `69e7037d576d25a50329bd8785d63a9db2364addf399c4c0827ebe329a53e23b` |
| `phase4_fast.cpp` | `6c4dfe325ede28b69525b264d3954e317ba327f8c311add3b4b896ddb78a5b1c` |
| `phase4_fast.py` | `f694ec079bc33c00fa2855c1031da49e9fcfa27c2c7f12e506bbb145bdb97977` |
| `phase4_lookup.py` | `d6d4752966939a22538fe2bbe6301cf82406bb4e318b8395441b1edeb92cd99a` |
| `phase4_vidur_v1.json` | `812e38710c6e03bb5e3dc09eb7bab49fb4a1b8e535100064476140c6ff748c7d` |
| `phase4_vidur_gpu_v1.json` | `63dfae019ec8dae6f66286e8b9edb77d1491dbe66df520adaba4384a0ba4c1f9` |
| `phase4_rates.csv` | `a12e18885234c116ea118d4ed1deaf1f514f68f21cff33fd79ea1f2afae70cc7` |
| `phase4_synthetic.py` | `3b7b7a15b246d5cd9584d33db88544426705ab239528038e39b20293a05ef168` |
| `phase4_traces.py` | `e81c9efa5c96bd781ca44c76c115882470ba2ccf4a71f7dc556dab2aecf774bc` |
| `phase4_trace_manifests.json` | `4c72398ed2560f736b928390d86640cd6e1ee3873d4b1ada630cd2bebc2ea17a` |
| `phase4_study.py` | `34417f71a5718af6e6cf2909c8375d08183fd73d1637aa2bb8912fd1101eb97c` |
| `phase4_analysis.py` | `482420582bdbf0e563c2f3131ceeac9bd9b8a0b45b1e859ec09c3820f9e1ff41` |

## Research questions and hypotheses

The primary question is whether paged allocation with preemption changes request latency relative to fixed reservation, and how that change depends on load relative to fixed reservation’s memory saturation point.

- **RQ1.** Below fixed’s saturation point, does paged allocation with preemption change mean and p95 latency?
- **RQ2.** At or above it, how large is the reduction?
- **RQ3.** How do preemption, block size, a watermark, length regime and prompt/output split moderate the effect?

Directional expectations, from the pilot:

| ID | Expectation | Role |
| --- | --- | --- |
| H1 | Below saturation, paged16 with preemption is no more than 5% worse than fixed on mean latency | Primary (non-inferiority) |
| H2 | At or above saturation, paged16 with preemption reduces mean and p95 latency | Primary (superiority) |
| H3 | Paged16 without preemption is worse than fixed at or above saturation | Secondary (replicates Study 1) |
| H4 | Generation-heavy workloads gain more than prompt-heavy ones | Secondary (moderator) |

The 5% margin is a judgement about practical relevance, not a statistical quantity. All estimates are reported whatever their direction.

## Simulator, policies and compute model

All runs use `phase4_simulator.py` at the commit recorded when this plan is frozen. Every policy shares FIFO admission without bypass, oldest-request protection, `max_batched_tokens = 4096` and a new cap of 256 concurrent decoding requests (vLLM’s default `max_num_seqs`), which keeps every batch inside the Vidur lookup table.

| Policy | Allocation | Preemption | Watermark |
| --- | --- | --- | --- |
| fixed | Reserve 2,048 slots per request | None (never needed) | 0 |
| paged8, paged16, paged32 | Blocks of 8, 16, 32 slots | None | 0 |
| paged8p, paged16p, paged32p | Blocks of 8, 16, 32 slots | Recompute: evict youngest, requeue at head | 0 |
| paged16p\_wm1 | Blocks of 16 slots | Recompute | 1% of budget |

**Compute model (main).** Iteration time comes from the Vidur lookup table for Llama-3-8B FP16 on one A100 (`phase4_vidur_v1.json`, SHA-256 recorded at freeze), interpolated trilinearly and rounded up to whole ticks of 0.001 ms. Host overhead uses Vidur’s Llama-2-7B CPU profiles as a labelled proxy. Prefill and recomputation are charged through the prefill axis; context cost counts only requests that ran in the iteration.

**Compute model (sensitivity).** The same table with GPU times only (`phase4_vidur_gpu_v1.json`). Both settings are run on every condition.

The native C++ replay may be used for speed. It is accepted only if it matches the Python simulator exactly on a pre-specified random 2% of conditions (section on integrity checks).

## Workloads, load and memory grid, seeds

The design crosses 17 workload definitions, 3 memory budgets, 7 load levels, 8 policies and 2 compute settings over 20 new seeds: 114,240 conditions in all. Load is set relative to fixed reservation’s measured capacity, so every definition is observed both below and above saturation.

| Factor | Levels |
| --- | --- |
| Synthetic workloads | 16 definitions: length (short, medium, long, mixed) × split (generation-heavy, prompt-heavy) × arrival pattern (Poisson, bursty), using Phase 3 length draws |
| Real-trace workload | 1 definition: first-turn ShareGPT lengths, Llama-3 tokenizer (no fallback), Azure LLM inference 2023 arrival shape |
| Memory budgets | 8,192 and 32,768 slots (memory-constrained), and 487,819 slots (weights-only A100 ceiling) |
| Requests per workload | 600 at 8,192 and 32,768 slots; 3,000 at 487,819 slots |
| Measured window | Middle two-thirds by arrival order: ranks 100–500 of 600, 500–2,500 of 3,000 |
| Load levels | ρ = 0.25, 0.5, 0.75, 0.9, 1.1, 1.5, 2.0 times fixed’s measured capacity for that definition and budget |
| Policies | The 8 in the policy table |
| Compute settings | Main (CPU proxy) and GPU-only sensitivity |
| Seeds | 20 consecutive integers, 20261219–20261238 |

**Real trace at a target rate.** Inter-arrival times from a seeded contiguous Azure window are rescaled so the window’s mean rate equals each target rate. Burst shape is kept; only the time scale changes.

**Capacity measurement run.** Before freezing, fixed reservation is replayed under the main compute model on pilot seed 20261117 for every definition and budget, with 3,000 requests all arriving at tick 0. Capacity μ is the number of completions per second between the 20th and 80th percentile completion times, which excludes the start-up and drain. Each Study 2 arrival rate is ρ × μ, rounded to three significant figures, and the full rate table is appended to this plan before it is frozen. The GPU-only setting reuses the same rates so that arrivals stay paired; its own ρ is reported alongside. The run is excluded from inference.

**Budget interpretation.** 8,192 and 32,768 slots stand for a memory-constrained server (1 GiB and 4 GiB of KV cache: a smaller GPU, a larger model or a shared deployment). 487,819 slots is a weights-only ceiling, not a measured runtime capacity; the paper states both.

## Outcomes and saturation definition

The primary outcomes are mean and p95 end-to-end latency over the measured window. Saturation is classified from fixed reservation alone, so the classification never depends on the outcome being compared.

| Outcome | Definition | Role |
| --- | --- | --- |
| Mean latency | Mean of completion − arrival over the measured window | Primary |
| p95 latency | Nearest-rank 95th percentile over the measured window | Primary |
| Time to first token | Mean of first token − arrival over the measured window | Secondary |
| Makespan | Last completion over all requests | Secondary |
| Throughput | Generated tokens ÷ makespan | Secondary |
| Diagnostics | Peak residency, growth stalls, preemptions, recomputed tokens, admission blocking | Descriptive |

Times are reported in milliseconds (ticks × 0.001). Relative effects use the matched fixed condition as denominator.

**Saturation rule (primary).** A condition is *at or above saturation* when its load ratio ρ is at least 1, meaning requests arrive at least as fast as fixed reservation can complete them; otherwise it is *below saturation*. Because the load grid skips ρ = 1, each definition and budget has four levels below saturation (0.25–0.9) and three above (1.1–2.0).

**Saturation rule (sensitivity).** The lowest load level at which fixed’s seed-averaged p95 exceeds twice its value at ρ = 0.25; that level and all higher levels count as saturated. This rule reacts to queueing that builds before capacity is reached, so it usually flags saturation earlier than the primary rule.

Each rule assigns each condition to one stratum. Both classifications are published with the results.

## Estimands and statistical analysis

Four primary estimates carry the paper’s claims: paged16p versus fixed, on mean and p95 latency, below and at or above saturation, for the synthetic workloads at the 8,192- and 32,768-slot budgets under the main compute model. Everything else is secondary or descriptive.

**Pairing and weighting.** Each paged condition is paired with fixed on seed, workload definition, budget, rate and compute setting. For each stratum, the relative difference is averaged with equal weight over cells (definition × budget × rate) within each seed, then over the 20 seeds, as in Study 1.

**Intervals.** 10,000 bootstrap resamples of the 20 seeds, each carrying its full matched grid, with analysis seed 20261239 and the same index matrix shared across all contrasts. Percentile intervals as in Study 1.

**Decision rules for the primary claims** (Bonferroni over the four, α = 0.0125 each):

| Hypothesis | Supported when |
| --- | --- |
| H1, below saturation | The upper limit of the 97.5% interval for the mean-latency difference is below +5% (one-sided non-inferiority test at 0.0125) |
| H2, at or above saturation | The 98.75% intervals for mean and p95 differences both lie below 0 |

The p95 estimate below saturation is reported with its 98.75% interval but makes no claim.

**Secondary analyses** (95% intervals, no adjustment, described as exploratory):

1. Every other policy versus fixed in each stratum, including paged16 without preemption (H3).
2. Block size (8, 16, 32) with and without preemption.
3. Moderators: split (H4), length regime, arrival pattern and budget, each within stratum.
4. Real-trace workload analysed separately, as a replication of the primary contrasts.
5. GPU-only compute setting, repeating the four primary estimates.
6. The sensitivity saturation rule, repeating the four primary estimates.
7. The 487,819-slot budget, repeating the four primary estimates as a separate realism check; it is never pooled with the primary budgets.
8. paged16p\_wm1 versus paged16p, showing whether a 1% watermark changes the primary result.
9. Hardware check (protocol in the next paragraph), reported as agreement with the simulator, not as an effect estimate.

**Hardware check protocol.** On one A100 80GB with vLLM (version pinned at freeze), Llama-3-8B FP16, run the long generation-heavy Poisson workload at 32,768 slots, at ρ = 0.5 and ρ = 1.5, under fixed and paged16p: four conditions, one seed. The KV budget is set with `--num-gpu-blocks-override` (2,048 blocks of 16). Fixed reservation is emulated by capping concurrency at budget ÷ 2,048 = 16 requests; paged16p uses vLLM’s default recompute preemption with a 256-request cap. Agreement means the sign of the paged-versus-fixed latency difference matches the simulator in each condition; measured-to-simulated latency ratios are also reported. The concurrency cap approximates fixed reservation rather than reproducing it. If no GPU is available, this check is logged as a deviation and stated as a limitation.

**Regime map.** For each workload definition and budget, the paged16p effect is plotted against load ratio ρ. A depth-3 regression tree on cell-level effects, with ρ, split, length, pattern and budget as inputs, summarises where paging wins; it is descriptive and its splits make no claim.

## Integrity checks, deviations and freezing procedure

The run is valid only if every check below passes; a failed check stops analysis until it is fixed and the fix is logged.

**Before running**

- [ ] All tests pass, including the Phase 3 equivalence tests with default Phase 4 settings.
- [ ] Tests cover the new 256-request concurrency cap, including that it never changes results when fewer than 256 requests are resident.
- [ ] The real-trace workload is built with the Llama-3 tokenizer; its manifest shows no fallback.
- [ ] The capacity measurement run is complete and its rate table is appended to this plan.

**During and after running**

- [ ] Native and Python replays agree exactly on a seeded random 2% of conditions (selection seed 20261240), drawn across every policy, budget and compute setting.
- [ ] **Ample-memory control.** Use 600 short generation-heavy requests with Poisson arrivals, seed 20261219, a budget of 524,288 slots and `max_num_seqs = 256`. Use the 487,819-slot rate at ρ = 0.5 (30.8 requests/s). Under the main compute model, `fixed` and `paged16p` must give identical admission, first-token and completion times for every request.
- [ ] Every condition drains completely; no batch falls outside the lookup table; the accounting invariants in the simulator hold.
- [ ] Every paged condition has exactly one matched fixed condition with the same workload hash.

**Deviations.** Any change after freezing (a bug fix, a dropped condition, a changed rule) is recorded in a dated deviations log with its reason and its effect on the primary estimates. Results are reported both with and without the deviation where that is possible.

**Freezing.** This plan, the simulator commit, both lookup tables, the workload generator and the analysis script are committed together. The commit hash and each file’s SHA-256 are recorded in the plan’s header before the first Study 2 condition runs. Raw per-condition records and manifests are archived on Zenodo with the published results.

## Design decisions and rationale

Five design choices are fixed here, each with the reason it was preferred over the alternative.

1. **H1 is a non-inferiority test, not equivalence.** The claim of interest is that paging with preemption does not hurt below saturation. An equivalence test could fail because paging is substantially *better*, as the pilot showed at 8,192 slots, which would misstate a favourable result as a failure.
2. **Saturation is defined by load relative to fixed’s measured capacity.** An earlier draft classified saturation by whether waiting exceeded service time. The large-budget range-finding run (commit `17f7571`) showed that rule fails in finite replays: at 487,819 slots fixed admits 238 requests at once, so 9 of 17 definitions never crossed it even with all 600 arrivals simultaneous. Load ratio ρ is the standard queueing definition, does not depend on the length of the run, and places every definition on both sides of saturation by design.
3. **paged16p is the primary policy.** It isolates preemption as the single change from Study 1’s paged16. The 1% watermark (vLLM’s default) differed by under 3 percentage points in the pilot and is reported as secondary analysis 8.
4. **The 487,819-slot budget is a separate realism check.** It runs 3,000 requests so that the measured window reaches steady state with up to 238 requests in service, and it is never pooled with the primary budgets. At this budget fixed already admits 238 requests against a 256-request cap, so a small paging effect is expected there; reporting it shows when paging stops mattering.
5. **A hardware check is pre-specified but not required.** It costs a few GPU-hours and answers the reviewers’ main objection to Study 1. Running it is planned; if no GPU is available, its absence is logged as a deviation rather than silently dropped.

## Appendix A. Capacity measurement

Excluded pilot seed 20261117, main compute with the CPU proxy, fixed only. All 3,000 requests arrive at tick zero. Nearest-rank completion times at ranks 600 and 2,400 define the interval (t20, t80]. All completions tied at t80 count. The [CSV](phase4_rates.csv) records both endpoints in microsecond ticks and the count. All rates are requests/s. Multiply unrounded capacity by each ρ and round once to three significant figures. Both compute settings use these same targets. Paired synthetic patterns have identical lengths and simultaneous arrivals here.

| Length | Split | Pattern | Slots | Capacity | ρ 0.25 | ρ 0.5 | ρ 0.75 | ρ 0.9 | ρ 1.1 | ρ 1.5 | ρ 2 |
|---|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| short | generation-heavy | poisson | 8192 | 3.7125659 | 0.928 | 1.86 | 2.78 | 3.34 | 4.08 | 5.57 | 7.43 |
| short | generation-heavy | poisson | 32768 | 13.730806 | 3.43 | 6.87 | 10.3 | 12.4 | 15.1 | 20.6 | 27.5 |
| short | generation-heavy | poisson | 487819 | 61.622754 | 15.4 | 30.8 | 46.2 | 55.5 | 67.8 | 92.4 | 123 |
| short | generation-heavy | bursty | 8192 | 3.7125659 | 0.928 | 1.86 | 2.78 | 3.34 | 4.08 | 5.57 | 7.43 |
| short | generation-heavy | bursty | 32768 | 13.730806 | 3.43 | 6.87 | 10.3 | 12.4 | 15.1 | 20.6 | 27.5 |
| short | generation-heavy | bursty | 487819 | 61.622754 | 15.4 | 30.8 | 46.2 | 55.5 | 67.8 | 92.4 | 123 |
| short | prompt-heavy | poisson | 8192 | 6.0414551 | 1.51 | 3.02 | 4.53 | 5.44 | 6.65 | 9.06 | 12.1 |
| short | prompt-heavy | poisson | 32768 | 21.31262 | 5.33 | 10.7 | 16.0 | 19.2 | 23.4 | 32.0 | 42.6 |
| short | prompt-heavy | poisson | 487819 | 65.447323 | 16.4 | 32.7 | 49.1 | 58.9 | 72.0 | 98.2 | 131 |
| short | prompt-heavy | bursty | 8192 | 6.0414551 | 1.51 | 3.02 | 4.53 | 5.44 | 6.65 | 9.06 | 12.1 |
| short | prompt-heavy | bursty | 32768 | 21.31262 | 5.33 | 10.7 | 16.0 | 19.2 | 23.4 | 32.0 | 42.6 |
| short | prompt-heavy | bursty | 487819 | 65.447323 | 16.4 | 32.7 | 49.1 | 58.9 | 72.0 | 98.2 | 131 |
| medium | generation-heavy | poisson | 8192 | 0.5740009 | 0.144 | 0.287 | 0.431 | 0.517 | 0.631 | 0.861 | 1.15 |
| medium | generation-heavy | poisson | 32768 | 2.1641393 | 0.541 | 1.08 | 1.62 | 1.95 | 2.38 | 3.25 | 4.33 |
| medium | generation-heavy | poisson | 487819 | 10.931124 | 2.73 | 5.47 | 8.20 | 9.84 | 12.0 | 16.4 | 21.9 |
| medium | generation-heavy | bursty | 8192 | 0.5740009 | 0.144 | 0.287 | 0.431 | 0.517 | 0.631 | 0.861 | 1.15 |
| medium | generation-heavy | bursty | 32768 | 2.1641393 | 0.541 | 1.08 | 1.62 | 1.95 | 2.38 | 3.25 | 4.33 |
| medium | generation-heavy | bursty | 487819 | 10.931124 | 2.73 | 5.47 | 8.20 | 9.84 | 12.0 | 16.4 | 21.9 |
| medium | prompt-heavy | poisson | 8192 | 4.0515118 | 1.01 | 2.03 | 3.04 | 3.65 | 4.46 | 6.08 | 8.10 |
| medium | prompt-heavy | poisson | 32768 | 10.049414 | 2.51 | 5.02 | 7.54 | 9.04 | 11.1 | 15.1 | 20.1 |
| medium | prompt-heavy | poisson | 487819 | 15.885255 | 3.97 | 7.94 | 11.9 | 14.3 | 17.5 | 23.8 | 31.8 |
| medium | prompt-heavy | bursty | 8192 | 4.0515118 | 1.01 | 2.03 | 3.04 | 3.65 | 4.46 | 6.08 | 8.10 |
| medium | prompt-heavy | bursty | 32768 | 10.049414 | 2.51 | 5.02 | 7.54 | 9.04 | 11.1 | 15.1 | 20.1 |
| medium | prompt-heavy | bursty | 487819 | 15.885255 | 3.97 | 7.94 | 11.9 | 14.3 | 17.5 | 23.8 | 31.8 |
| long | generation-heavy | poisson | 8192 | 0.21844743 | 0.0546 | 0.109 | 0.164 | 0.197 | 0.240 | 0.328 | 0.437 |
| long | generation-heavy | poisson | 32768 | 0.78333892 | 0.196 | 0.392 | 0.588 | 0.705 | 0.862 | 1.18 | 1.57 |
| long | generation-heavy | poisson | 487819 | 3.6186534 | 0.905 | 1.81 | 2.71 | 3.26 | 3.98 | 5.43 | 7.24 |
| long | generation-heavy | bursty | 8192 | 0.21844743 | 0.0546 | 0.109 | 0.164 | 0.197 | 0.240 | 0.328 | 0.437 |
| long | generation-heavy | bursty | 32768 | 0.78333892 | 0.196 | 0.392 | 0.588 | 0.705 | 0.862 | 1.18 | 1.57 |
| long | generation-heavy | bursty | 487819 | 3.6186534 | 0.905 | 1.81 | 2.71 | 3.26 | 3.98 | 5.43 | 7.24 |
| long | prompt-heavy | poisson | 8192 | 3.0001345 | 0.750 | 1.50 | 2.25 | 2.70 | 3.30 | 4.50 | 6.00 |
| long | prompt-heavy | poisson | 32768 | 5.2887456 | 1.32 | 2.64 | 3.97 | 4.76 | 5.82 | 7.93 | 10.6 |
| long | prompt-heavy | poisson | 487819 | 6.6527002 | 1.66 | 3.33 | 4.99 | 5.99 | 7.32 | 9.98 | 13.3 |
| long | prompt-heavy | bursty | 8192 | 3.0001345 | 0.750 | 1.50 | 2.25 | 2.70 | 3.30 | 4.50 | 6.00 |
| long | prompt-heavy | bursty | 32768 | 5.2887456 | 1.32 | 2.64 | 3.97 | 4.76 | 5.82 | 7.93 | 10.6 |
| long | prompt-heavy | bursty | 487819 | 6.6527002 | 1.66 | 3.33 | 4.99 | 5.99 | 7.32 | 9.98 | 13.3 |
| mixed | generation-heavy | poisson | 8192 | 0.84868557 | 0.212 | 0.424 | 0.637 | 0.764 | 0.934 | 1.27 | 1.70 |
| mixed | generation-heavy | poisson | 32768 | 3.126483 | 0.782 | 1.56 | 2.34 | 2.81 | 3.44 | 4.69 | 6.25 |
| mixed | generation-heavy | poisson | 487819 | 14.743375 | 3.69 | 7.37 | 11.1 | 13.3 | 16.2 | 22.1 | 29.5 |
| mixed | generation-heavy | bursty | 8192 | 0.84868557 | 0.212 | 0.424 | 0.637 | 0.764 | 0.934 | 1.27 | 1.70 |
| mixed | generation-heavy | bursty | 32768 | 3.126483 | 0.782 | 1.56 | 2.34 | 2.81 | 3.44 | 4.69 | 6.25 |
| mixed | generation-heavy | bursty | 487819 | 14.743375 | 3.69 | 7.37 | 11.1 | 13.3 | 16.2 | 22.1 | 29.5 |
| mixed | prompt-heavy | poisson | 8192 | 4.8087376 | 1.20 | 2.40 | 3.61 | 4.33 | 5.29 | 7.21 | 9.62 |
| mixed | prompt-heavy | poisson | 32768 | 12.846706 | 3.21 | 6.42 | 9.64 | 11.6 | 14.1 | 19.3 | 25.7 |
| mixed | prompt-heavy | poisson | 487819 | 22.320734 | 5.58 | 11.2 | 16.7 | 20.1 | 24.6 | 33.5 | 44.6 |
| mixed | prompt-heavy | bursty | 8192 | 4.8087376 | 1.20 | 2.40 | 3.61 | 4.33 | 5.29 | 7.21 | 9.62 |
| mixed | prompt-heavy | bursty | 32768 | 12.846706 | 3.21 | 6.42 | 9.64 | 11.6 | 14.1 | 19.3 | 25.7 |
| mixed | prompt-heavy | bursty | 487819 | 22.320734 | 5.58 | 11.2 | 16.7 | 20.1 | 24.6 | 33.5 | 44.6 |
| sharegpt | trace | azure | 8192 | 1.2058248 | 0.301 | 0.603 | 0.904 | 1.09 | 1.33 | 1.81 | 2.41 |
| sharegpt | trace | azure | 32768 | 4.3831114 | 1.10 | 2.19 | 3.29 | 3.94 | 4.82 | 6.57 | 8.77 |
| sharegpt | trace | azure | 487819 | 18.066124 | 4.52 | 9.03 | 13.5 | 16.3 | 19.9 | 27.1 | 36.1 |
