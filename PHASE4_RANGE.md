# Large-budget range finding

**Historical record at commit `17f7571d`.** The [capacity table](PHASE4_RATES.md) supersedes this design. Reproduction commands below require that historical checkout.

This exploratory run uses only fixed reservation on the excluded pilot seed 20261117. It contributes no observations to Study 2. The [frozen plan](PHASE4_ANALYSIS_PLAN.md) supersedes this historical draft.

**Proposed common grid in requests/s** — 128, 256, 512, 1,024, 2,048, 4,096, 8,192. The highest observed primary crossing was 4,096, so 8,192 is the smallest doubling endpoint allowed by the draft. Under the GPU-only sensitivity model the maximum was 2,048. Both settings use the same proposed rates for pairing.

## First crossings in requests/s

A dash means the rule never flagged a tested rate. Main includes the Llama-2-7B host proxy. The p95 columns use **1 request/s** as the baseline for this run only.

| Length | Split | Pattern | Main wait ≥ service | GPU wait ≥ service | Main p95 > 2× | GPU p95 > 2× |
|---|---|---|---:|---:|---:|---:|
| short | generation-heavy | poisson | — | — | 64 | 64 |
| short | generation-heavy | bursty | — | — | 64 | 64 |
| short | prompt-heavy | poisson | 4096 | 2048 | 64 | 64 |
| short | prompt-heavy | bursty | 4096 | 2048 | 64 | 64 |
| medium | generation-heavy | poisson | — | — | 8 | 16 |
| medium | generation-heavy | bursty | — | — | 8 | 16 |
| medium | prompt-heavy | poisson | 64 | 64 | 16 | 16 |
| medium | prompt-heavy | bursty | 64 | 64 | 16 | 16 |
| long | generation-heavy | poisson | — | — | 4 | 4 |
| long | generation-heavy | bursty | — | — | 4 | 4 |
| long | prompt-heavy | poisson | 16 | 16 | 4 | 4 |
| long | prompt-heavy | bursty | 16 | 16 | 8 | 8 |
| mixed | generation-heavy | poisson | — | — | 16 | 32 |
| mixed | generation-heavy | bursty | — | — | 16 | 32 |
| mixed | prompt-heavy | poisson | 128 | 128 | 16 | 16 |
| mixed | prompt-heavy | bursty | 128 | 128 | 32 | 32 |
| sharegpt | trace | azure | — | — | 16 | 32 |

The eight generation-heavy synthetic definitions and the real trace never reached the primary threshold. With 487,819 slots, fixed can admit 238 full reservations, below the sequence cap of 256. In a finite 600-request replay, even simultaneous arrivals need not produce average measured waiting as long as average service. A missing crossing gives no evidence that the server could sustain an unlimited stream.

**Coverage limitation.** The proposed grid satisfies the endpoint requirement but omits the observed 16 and 64 requests/s primary crossings. For those workloads the large-budget grid may have no below-saturation cells. All exploratory p95 crossings were at or below 64. Study 2 would re-establish its p95 baseline at 128 for this budget. Review the tradeoff before freezing. The primary small-budget grid is unchanged.

## Procedure

- All 17 definitions, 600 requests per definition, both compute settings, 487,819 slots, 4,096 prefill tokens per step, 256 resident sequences. The measurement window uses one-based ranks 100–500 inclusive, excluding 99 warm-up and 100 drain requests.
- Each rate doubles from 1. The run continued until all 34 streams had all 600 arrivals at tick zero, at 1,073,741,824 requests/s. Higher rates give exactly the same discrete arrivals. Those extreme points are a stopping check, not deployment scenarios.
- Poisson gaps reuse the same exponential draws across rates. The pilot’s 32-request bursts start every 32/rate seconds. To prevent overlap at high rates, the within-burst rate is max(256, 2 × rate). This preserves the previous small-budget schedules. Azure gaps use the elapsed time from the first to last event divided by 599 to set the mean gap, then floor absolute times to ticks.
- The primary comparison uses sums over the common window, equivalent to comparing means. Service includes all time after initial admission, including any pauses. The primary test is independent at each rate. The table reports its first true value. Only the p95 rule carries the first crossing forward.
- [All 1,054 fixed rows](phase4_range_results/fixed.csv) include raw ticks at 0.001 ms/tick, window sums and workload hashes. Divide window sums by 401,000 for means in milliseconds. [First crossings](phase4_range_results/crossings.csv) retain separate compute rows. Python verified both sides of the main 4,096 crossing for both patterns. The wait/service ratios at 2,048 and 4,096 were 0.9773 and 1.0038 for Poisson, 0.9755 and 1.0029 for bursts.

To reproduce with the windows described in [the trace instructions](PHASE4_TRACES.md), choose a new output directory and use a freshly compiled library.

```sh
c++ -std=c++17 -O3 -ffp-contract=off -shared -fPIC phase4_fast.cpp -o "$work/study.so"
python3 phase4_range.py "$work/windows" "$work/range" --native "$work/study.so"
```
