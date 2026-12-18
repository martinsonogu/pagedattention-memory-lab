# Study 2 analysis plan (draft): paged KV allocation with preemption under load

Dec 18, 2026 · @Martins

## Status and provenance

This is a **draft for review, not a frozen plan**. It becomes binding only when committed as `PHASE4_ANALYSIS_PLAN.md` with its SHA-256 recorded, before any Study 2 condition is run.

- **Study 1** (the submitted manuscript; frozen baseline `df794b67`) compared fixed reservation with paged allocation under a FIFO scheduler with oldest-request protection and no preemption. Its results stand unchanged and are reported as the no-load-control baseline.
- **Phase 4 pilots** (branch `phase-4-preemption`, commits `77f41a4` to `7c90044`) are exploratory. They informed the design below and are excluded from all Study 2 inference. Pilot seeds 20261117–20261119 are not reused.
- **Study 2** asks when paged allocation reduces latency once the scheduler can shed load, under a compute model calibrated to Llama-3-8B on one A100 80GB.

The pilot suggested that the benefit of paging with preemption depends on whether fixed reservation is memory-saturated. Study 2 is designed to test that pattern on new seeds, with the saturation rule fixed in advance.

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

The design crosses 17 workload definitions, 3 memory budgets, 7 arrival rates, 8 policies and 2 compute settings over 20 new seeds: 114,240 conditions in all.

| Factor | Levels |
| --- | --- |
| Synthetic workloads | 16 definitions: length (short, medium, long, mixed) × split (generation-heavy, prompt-heavy) × arrival pattern (Poisson, bursty), using Phase 3 length draws |
| Real-trace workload | 1 definition: first-turn ShareGPT lengths, Llama-3 tokenizer (no fallback), Azure LLM inference 2023 arrival shape |
| Requests per workload | 600; latency measured over requests 100–500 by arrival order |
| Memory budgets | 8,192 and 32,768 slots (memory-constrained), and 487,819 slots (weights-only A100 ceiling) |
| Arrival rates, small budgets | 0.5, 1, 2, 4, 8, 16, 32 requests/s |
| Arrival rates, 487,819 slots | Proposed 128, 256, 512, 1,024, 2,048, 4,096, 8,192 requests/s (see range findings below) |
| Policies | The 8 in the policy table |
| Compute settings | Main (CPU proxy) and GPU-only sensitivity |
| Seeds | 20 consecutive integers, 20261219–20261238 |

**Real trace at a target rate.** Inter-arrival times from a seeded contiguous Azure window are rescaled so the window’s mean rate equals each target rate. Burst shape is kept; only the time scale changes.

**Range-finding run for the large budget.** Before freezing, fixed reservation alone is run on seed 20261117 for all 17 definitions over rates doubling from 1 request/s. The seven Study 2 rates are the doubling sequence whose top rate is at least twice the highest saturation rate found. That run uses a pilot seed, is excluded from inference, and its chosen rates are written into this plan before it is frozen.

**Range findings for review (2026-12-18).** The [fixed-only run](PHASE4_RANGE.md) on seed 20261117 found a maximum observed primary crossing of 4,096 requests/s with the CPU proxy and 2,048 with GPU time alone. The proposed common seven-rate sequence is **128, 256, 512, 1,024, 2,048, 4,096, 8,192 requests/s**. Nine definitions never crossed under either setting, even at simultaneous arrival. The proposed grid starts above several primary crossings and all range-run p95 crossings. Review this coverage before freezing. The sensitivity baseline for the actual analysis remains the lowest rate in each budget’s own grid.

**Budget interpretation.** 8,192 and 32,768 slots stand for a memory-constrained server (1 GiB and 4 GiB of KV cache: a smaller GPU, a larger model or a shared deployment). 487,819 slots is a weights-only ceiling, not a measured runtime capacity; the paper states both.

## Outcomes and saturation definition

The primary outcomes are mean and p95 end-to-end latency over the measured window. Saturation is classified from fixed reservation alone, so the classification never depends on the outcome being compared.

| Outcome | Definition | Role |
| --- | --- | --- |
| Mean latency | Mean of completion − arrival over requests 100–500 | Primary |
| p95 latency | Nearest-rank 95th percentile over the same requests | Primary |
| Time to first token | Mean of first token − arrival, same requests | Secondary |
| Makespan | Last completion over all 600 requests | Secondary |
| Throughput | Generated tokens ÷ makespan | Secondary |
| Diagnostics | Peak residency, growth stalls, preemptions, recomputed tokens, admission blocking | Descriptive |

Times are reported in milliseconds (ticks × 0.001). Relative effects use the matched fixed condition as denominator.

**Saturation rule (primary).** A condition is *at or above saturation* when, under fixed reservation, the seed-averaged mean admission wait in the measured window is at least the seed-averaged mean in-service time (completion − admission). Otherwise it is *below saturation*. The rule is applied per workload definition, budget, rate and compute setting, using all 20 seeds.

**Saturation rule (sensitivity).** The pilot’s rule: the lowest rate at which fixed’s seed-averaged p95 exceeds twice its value at the lowest rate in the grid; that rate and all higher rates count as saturated. Unlike the primary rule, this one cannot flag a condition that is already saturated at the lowest rate, which happened in 6 of 96 pilot workloads.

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

**Hardware check protocol.** On one A100 80GB with vLLM (version pinned at freeze), Llama-3-8B FP16, run the long generation-heavy Poisson workload at 32,768 slots, at one rate below and one at or above saturation, under fixed and paged16p: four conditions, one seed. The KV budget is set with `--num-gpu-blocks-override` (2,048 blocks of 16). Fixed reservation is emulated by capping concurrency at budget ÷ 2,048 = 16 requests; paged16p uses vLLM’s default recompute preemption with a 256-request cap. Agreement means the sign of the paged-versus-fixed latency difference matches the simulator in each condition; measured-to-simulated latency ratios are also reported. The concurrency cap approximates fixed reservation rather than reproducing it. If no GPU is available, this check is logged as a deviation and stated as a limitation.

**Regime map.** For each workload definition and budget, the paged16p effect is plotted against load ratio ρ = rate ÷ fixed’s primary-rule saturation rate. A depth-3 regression tree on cell-level effects, with ρ, split, length, pattern and budget as inputs, summarises where paging wins; it is descriptive and its splits make no claim.

## Integrity checks, deviations and freezing procedure

The run is valid only if every check below passes; a failed check stops analysis until it is fixed and the fix is logged.

**Before running**

- [ ] All tests pass, including the Phase 3 equivalence tests with default Phase 4 settings.
- [ ] Tests cover the new 256-request concurrency cap, including that it never changes results when fewer than 256 requests are resident.
- [ ] The real-trace workload is built with the Llama-3 tokenizer; its manifest shows no fallback.
- [ ] The range-finding run is complete and its chosen large-budget rates are written into this plan.

**During and after running**

- [ ] Native and Python replays agree exactly on a seeded random 2% of conditions (selection seed 20261240), drawn across every policy, budget and compute setting.
- [ ] Ample-memory control: at a budget where all 600 requests fit at full length, fixed and paged16p give identical request timing.
- [ ] Every condition drains completely; no batch falls outside the lookup table; the accounting invariants in the simulator hold.
- [ ] Every paged condition has exactly one matched fixed condition with the same workload hash.

**Deviations.** Any change after freezing (a bug fix, a dropped condition, a changed rule) is recorded in a dated deviations log with its reason and its effect on the primary estimates. Results are reported both with and without the deviation where that is possible.

**Freezing.** This plan, the simulator commit, both lookup tables, the workload generator and the analysis script are committed together. The commit hash and each file’s SHA-256 are recorded in the plan’s header before the first Study 2 condition runs. Raw per-condition records and manifests are archived on Zenodo with the published results.

## Design decisions and rationale

Five design choices are fixed here, each with the reason it was preferred over the alternative.

1. **H1 is a non-inferiority test, not equivalence.** The claim of interest is that paging with preemption does not hurt below saturation. An equivalence test could fail because paging is substantially *better*, as the pilot showed at 8,192 slots, which would misstate a favourable result as a failure.
2. **The waiting-versus-service rule is the primary saturation rule.** It classifies each condition on its own, including workloads already saturated at the lowest rate (6 of 96 in the pilot), which the p95-doubling rule cannot flag. The p95-doubling rule is kept as a sensitivity analysis.
3. **paged16p is the primary policy.** It isolates preemption as the single change from Study 1’s paged16. The 1% watermark (vLLM’s default) differed by under 3 percentage points in the pilot and is reported as secondary analysis 8.
4. **The 487,819-slot budget is a separate realism check.** Its rates are on a different scale, so pooling it would change what the primary estimate means. It is reported on its own as secondary analysis 7.
5. **A hardware check is pre-specified but not required.** It costs a few GPU-hours and answers the reviewers’ main objection to Study 1. Running it is planned; if no GPU is available, its absence is logged as a deviation rather than silently dropped.
