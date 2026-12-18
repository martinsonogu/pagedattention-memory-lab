# Phase 4 lookup calibration v1

**Exploratory simulation, excluded from inference.** The batch pilot combines Llama-3-8B GPU operator predictions with five **Llama-2-7B host overhead proxies**. Neither the grid nor the held-out targets are measured end-to-end latencies. The previous linear GPU-only option is retained below for reproducibility.

## Sources and scope

The GPU source remains [Vidur at abae7f63aa857300f5cdc6f5e0d27860cd24721b](https://github.com/microsoft/vidur/tree/abae7f63aa857300f5cdc6f5e0d27860cd24721b). The FP16 model, A100, GPU profile digests, layer composition, seed and forest settings are documented in the linear section. The new build uses the same settings, with additional CPU training before attention training. This changes the seeded forest sequence slightly. The GPU-only values here use the new fit.

Vidur implements scheduling, end-to-end sampling, input preparation, output processing and Ray communication in `vidur/execution_time_predictor/sklearn_execution_time_predictor.py` and sums them in `vidur/entities/execution_time.py::total_time`. The pinned tree has no CPU CSVs. The [historical A100 CPU table](https://github.com/microsoft/vidur/blob/6d98aa8f71696520acc603d87439e77cc78160a7/data/profiling/a100/cpu_overheads.csv) has no Llama-3-8B rows. Its SHA-256 is `79694db647120090f96192625c70d74dc79bd3c7e0bfcb053726413e2a25c548`.

The calibration uses the historical meta-llama/Llama-2-7b-hf rows with tensor parallel degree 1 **for host work only**. Vidur fits the four median columns and ray_comm_time_mean by batch size (decode sequences plus prefill chunks). The 13 source rows span sizes 8–128. Smaller and larger batches use forest predictions beyond observed host support, including both single-request checks. This proxy cannot isolate the true Llama-3 scheduler, vocabulary, sampling or host-stack costs. There is no added constant CPU penalty beyond these terms.

| Single decoder, no prefill, context | GPU ms | Llama-2 host proxy ms | Total ms | Rounded ticks |
|---:|---:|---:|---:|---:|
| 512 | 10.765449 | 1.576444 | 12.341892 | 12,342 |
| 2,048 | 10.789289 | 1.576444 | 12.365732 | 12,366 |

These are Vidur calls at grid nodes. The 64-token cache rounding yields the same key whether these two context lengths are read immediately before or after one decode increment. A single-decode time differs from the old fitted intercept, which represents a hypothetical zero-work batch.

## Grid and interpolation

[phase4_vidur_v1.json](phase4_vidur_v1.json) contains 50,864 total-time predictions (34 × 44 × 34) in milliseconds. [SHA-256 sidecar](phase4_vidur_v1.json.sha256) records `812e38710c6e03bb5e3dc09eb7bab49fb4a1b8e535100064476140c6ff748c7d`. Loading verifies the digest. Axes are ordered by successful decodes (1–256), new or recomputed prefill tokens (0–32,768), then total context tokens (0–500,000). The axis lists are explicit in the JSON and builder. Spacing is dense near small batches and approximately geometric for larger prefill and context sizes.

At each node distribute max(0, context − prefill − decode) prior tokens evenly over decoders. Use fresh prefill chunks of at most 2,048 tokens, filling each before starting the next. Vidur combines chunk lengths through the rounded root sum of squares and applies the configured batching surcharge. For speed the builder asks Vidur for only the required attention feature keys. Vidur still trains the models and composes the batch time. The dense compute and batch prediction bounds are 33,024 tokens and 272 sequences.

The rectangular grid needs padding where context is smaller than the new work. Such nodes use zero prior KV. Large-context, low-decode corners can exceed the profile's per-sequence cache range. Large chunks, small prefill sizes, extreme totals and some compute-token sums can also be outside the measured operator support. They are synthetic evaluations of the forests, not assertions of feasible GPU batches. Replay sums the post-growth lengths of successful decoders and adds all prefill tokens admitted this step. A request admitted and decoded in the same step contributes to both terms. Stalled, deferred and evicted residents contribute no decode context. Memory occupancy still counts all residents.

The optional `max_batched_tokens` defaults to None. The pilot sets it to 4,096 for every policy and timing mode. Fresh and recomputed prompts share the same allowance. Admissions stop at the first prompt that would exceed the remaining allowance. A single prompt larger than the whole allowance raises an error because it could never advance in FIFO order. The simulator does not clamp or extrapolate beyond any lookup axis. A violating batch raises ValueError with the offending coordinate and limits.

[LookupCost](phase4_lookup.py) uses linear distances in each enclosing cell, interpolating context, prefill, then decode. It takes one ceiling after dividing by 0.001 ms per tick. The simulator still defaults to one abstract tick when no cost is supplied. The pilot runs two lookup settings. The main setting (`batch`) uses total time with host overheads. The sensitivity setting (`gpu`) uses [GPU-only times](phase4_vidur_gpu_v1.json) from `model_time_ms` on the same Vidur calls. Both share all fitted GPU models and grid nodes. The [GPU sidecar](phase4_vidur_gpu_v1.json.sha256) records SHA-256 `63dfae019ec8dae6f66286e8b9edb77d1491dbe66df520adaba4384a0ba4c1f9`. The regenerated main table matched the previous file byte for byte. The linear StepCost remains available for direct simulation.

## Held-out interpolation errors

[phase4_heldout_v1.csv](phase4_heldout_v1.csv) contains 2,700 unique off-grid triples, generated independently of lookup values with seed 20261218. Each decode stratum has 300 decode-only points, 300 with 1–4,096 prefill tokens and 300 with 4,097–32,768. Integer counts are uniform within each band. Context is uniform from 33n + p through min(2048n + p, 500000). Duplicate points and complete grid nodes are rejected. These checks measure interpolation against direct predictions from the same trained Vidur instance. They do not validate the host proxy or hardware performance.

Absolute relative errors use Vidur total time as the denominator. Percentiles use linear interpolation. The final column includes integer tick rounding.

| Decoders | Points | Mean | Median | p95 | Worst | Rounded worst |
|---|---:|---:|---:|---:|---:|---:|
| 1–8 | 900 | 0.920% | 0.449% | 3.646% | 17.207% | 17.210% |
| 9–64 | 900 | 1.121% | 0.761% | 3.450% | 10.002% | 9.998% |
| 65–256 | 900 | 1.127% | 0.714% | 3.434% | 12.412% | 12.413% |

Worst triples in order are (2, 367, 4291), (59, 72, 44738) and (156, 346, 299694). At the first, interpolation gives 36.670 ms versus Vidur's 31.287 ms. Sparse interpolation across operator timing jumps still matters. These errors and the old linear in-sample errors use different targets and designs.

## Load sweep

The [raw results](phase4_pilot_results.csv) contain 5,376 cells. Each combination of seeds 20261117–20261119, four length regimes, two splits, budgets 8,192 and 32,768, and two patterns runs at seven rates with both timing settings and four policies. The policies are fixed, paged16, paged16 with recomputation, and recomputation with a 1% watermark. All three seeds fit comfortably within the runtime limit. The seven-worker native sweep took about 46 seconds on this machine.

[phase4_synthetic.py](phase4_synthetic.py) retains the three legacy regimes for direct use. The sweep pairs Phase 3 length draws across rates, patterns, budgets, policies and compute settings. Each stream starts at zero. Rates double from 0.5 through 32 requests/s. Poisson gaps use independent unit exponential draws from a seed-specific stream divided by the rate, reusing draws across rates. Bursts contain 32 requests at 256 requests/s, with starts every 32/rate seconds. This targets the specified long-run rate. The last burst contains 24 requests. Absolute times are floored to ticks once.

For scale, 16 concurrent decoders at 512 tokens each give about 1,206 tokens/s in the main lookup before prefill or stalls. At 1,472 outputs per request that implies roughly 0.82 requests/s, versus 18.8 requests/s at 64 outputs. The sweep spans both estimates. Even 0.5 requests/s can overload long generations at the smaller budget.

Each cell runs 600 requests to completion. Latencies and time to first token use **one-based arrival ranks 100–500 inclusive** with stable input order for tied arrivals. The window contains 401 observations, excluding 99 warm-up and 100 drain requests. The nearest-rank p95 is the 381st sorted latency. Makespan and scheduler diagnostics cover the entire run.

The [side-by-side summary](phase4_pilot_summary.txt) shows mean and p95 latency by pattern and rate. Fixed columns average the 48 cell metrics in seconds. Each other entry averages 48 paired percentage changes against the corresponding fixed cell. At 32 Poisson requests/s, preemption with the 1% watermark reduced mean and p95 latency by 58.42% and 57.15% with the host proxy, and by 58.47% and 57.10% with GPU time alone.

[Per-workload saturation](phase4_saturation.csv) reports the first tested rate where fixed p95 strictly exceeds twice its own 0.5 requests/s value, separately for each seed, length, split, budget, pattern and timing setting. There is no interpolation between tested rates.

| Pattern and compute | 1 | 2 | 4 | 8 | 16 | 32 | Not reached |
|---|---:|---:|---:|---:|---:|---:|---:|
| Poisson main | 9 | 0 | 18 | 6 | 9 | 3 | 3 |
| Poisson GPU | 9 | 0 | 12 | 12 | 7 | 5 | 3 |
| Bursty main | 9 | 0 | 8 | 16 | 9 | 3 | 3 |
| Bursty GPU | 6 | 3 | 6 | 18 | 5 | 7 | 3 |

All uncrossed cases were long generation-heavy workloads at 8,192 slots. Their main baseline p95 already exceeded 1,200 seconds. A missing crossing therefore gives no assurance of spare capacity.

## Rebuild and rerun

Use the Python environment and pinned checkout in the linear reproduction section. From that checkout with repo and work set as below, run:

```sh
curl -fL https://raw.githubusercontent.com/microsoft/vidur/6d98aa8f71696520acc603d87439e77cc78160a7/data/profiling/a100/cpu_overheads.csv -o "$work/cpu.csv"
PYTHONPATH=. "$work/env/bin/python" "$repo/phase4_build_lookup.py" "$work" --cpu-profile "$work/cpu.csv"
cd "$work"
shasum -a 256 -c phase4_vidur_v1.json.sha256
cmp phase4_vidur_v1.json "$repo/phase4_vidur_v1.json"
shasum -a 256 -c phase4_vidur_gpu_v1.json.sha256
cmp phase4_vidur_gpu_v1.json "$repo/phase4_vidur_gpu_v1.json"
cd "$repo"
c++ -std=c++17 -O3 -ffp-contract=off -shared -fPIC phase4_fast.cpp -o "$work/fast.so"
python3 phase4_pilot.py --workers 7 --native "$work/fast.so" --output "$work/pilot.csv"
python3 phase4_summary.py "$work/pilot.csv" "$work/saturation.csv" > "$work/summary.txt"
```

Omit the compile command and `--native` argument for the Python simulator. The optional [C++ implementation](phase4_fast.cpp) specializes the pilot for ordered arrivals, positive outputs, a 2,048-token maximum, a 4,096-token admission cap and 16-token pages. It returns per-request timing and full-run counters to the same Python aggregation code. The equivalence test compares these outputs across all policies and both compute settings.

## Previous linear calibration from Vidur operator profiles

**The constants are derived from Vidur's profiled operator times, not from end-to-end measurements.** They approximate a synthetic GPU model-time target. Phase 4 remains exploratory and excluded from inference. The largest linear relative errors occur in small decode-only batches.

## Inputs and prediction

The [Microsoft Vidur checkout](https://github.com/microsoft/vidur/tree/abae7f63aa857300f5cdc6f5e0d27860cd24721b) was unmodified at commit `abae7f63aa857300f5cdc6f5e0d27860cd24721b` (MIT). All Vidur paths below refer to that revision. The README supported-device table lists Meta-Llama-3-8B on A100 80 GB DGX. We selected one A100, tensor and pipeline parallelism both 1, block size 16. The profiling code sets FP16 in `vidur/profiling/attention/main.py` and `vidur/profiling/mlp/mlp_wrapper.py`. The CSVs alone do not certify dtype, physical device memory or driver configuration.

Inputs under [data/profiling/compute/a100/meta-llama/Meta-Llama-3-8B](https://github.com/microsoft/vidur/tree/abae7f63aa857300f5cdc6f5e0d27860cd24721b/data/profiling/compute/a100/meta-llama/Meta-Llama-3-8B):

| File | SHA-256 |
|---|---|
| attention.csv | `9d57142a293156a15e14fdf69a597fdaa7ff2b478baf4c431b20a9491a19a87a` |
| mlp.csv | `98c26488298e324e89db7349e213f75c856ae83dc6b17548a68636d2cb5efff0` |

[phase4_calibrate.py](phase4_calibrate.py) calls Vidur's own predictor on CPU. The following files define the calculation.

- `vidur/config/config.py`, `model_config.py`, `device_sku_config.py` and `node_sku_config.py` supply model, device and prediction settings.
- `vidur/execution_time_predictor/random_forrest_execution_time_predictor.py` and `sklearn_execution_time_predictor.py` train forests on operator medians. To make retraining practical, the search is restricted to one combination from Vidur's defaults (250 trees, depth 16, minimum split 2), two folds, one training job, NumPy seed 17 and an empty cache. This is not a reproduction of the paper's full hyperparameter search.
- `vidur/entities/request.py` and `batch.py` represent synthetic batches. Vidur rounds compute tokens up to multiples of 8 and uses exact token count for KV saves. It floors the mean decode cache length and rounds that up to a multiple of 64. Prefill attention uses prior cache and squared chunk size. Vidur applies its default 10% GQA decode attention overhead for multiple decoders. A single fresh prefill has no multi-prefill surcharge.
- `vidur/execution_time_predictor/base_execution_time_predictor.py::get_execution_time` and `vidur/entities/execution_time.py::model_time_ms` compose 32 identical blocks. Each sums attention projections, RoPE, KV save, decode and prefill attention, attention normalization, MLP up/down projections, activation, MLP normalization and residual add as implemented by Vidur. Single-device communication is zero. CPU overhead is disabled. Embedding and final softmax are excluded.

## Synthetic design

The 1,600 equally weighted rows in [phase4_calibration_grid.csv](phase4_calibration_grid.csv) use the following design choices.

- Decode count n is 1, 2, 4, 8 and every multiple of 16 through 256. Each decoder processes one token.
- Prefill p is 0, 32, 64, 128, 256, 512, 1024, 2048, 3072 or 4096. Nonzero p represents one new chunk with no previous KV. This isolates a particular layout. Multiple smaller chunks with the same sum can have different costs.
- Starting cached length per decoder is 32, 64, 128, 256, 512, 1024, 1536 or 2047. Post-growth context C = min(500000, n × (cached + 1) + p). Distribute C − n − p prior tokens as evenly as possible among decoders. C was the original residency proxy before the active-context change. The separate p and n terms account for new work conditional on C.
- The single-worker, block-16 FlashInfer profiles include all rounded decode feature pairs and all nonzero fresh prefill chunk sizes used here. Single-worker compute measurements span 1–32768 tokens. Forest predictions remain estimates even at measured feature locations. A mixed iteration is a composition of separate operator predictions.
- The upper context limit is a stress case. It can exceed usable A100 memory. Individual synthetic prefill chunks above the pilot's maximum are outside its single-request domain. In replay, multiple admissions, recomputation, stalled or deferred residents and skewed contexts can break the calibration layout. In particular, resident KV is a proxy for KV reads. The pilot can exceed the fitted ranges and does not clip costs.

## Fit and diagnostics

Ordinary least squares with an intercept, using all grid rows. With t in milliseconds the fit is
`t = 4.18386502759021 + 0.07957473846841107 n + 0.09188052112326503 p + 0.00008045257362149227 C`.

| In-sample statistic against Vidur | Continuous fit | Integer StepCost |
|---|---:|---:|
| R² | 0.999233405 | 0.999233418 |
| RMSE (ms) | 3.549515 | 3.549484 |
| Maximum absolute relative error | 60.0155% | 60.0036% |

Relative error is absolute prediction error divided by Vidur time. At (n, p, C) = (1, 0, 513), Vidur predicts 10.765961 ms and the line gives 4.304712 ms (4.306 ms after conversion). All 32 decode-only cases with at most 8 decoders have errors of 49.13–60.02%. Overall 413 rows exceed 10% and 154 exceed 20%. The maximum for p ≥ 1024 is 4.24% (rounded). Large prefills dominate the variance and mask the small-batch error. These statistics describe approximation of Vidur on the fitting grid, with no independent GPU validation. Vidur itself logged 109.35% in-sample mean absolute percentage error for its KV-save component, another source of uncertainty distinct from the linear fit.

For the previous linear model choose 1 tick = 0.001 ms. Round the intercept to 4184 ticks. Express slopes in ticks with common denominator 1,000,000,000 and numerators 79,574,738,468 (decode), 91,880,521,123 (prefill) and 80,452,574 (context). Ceil each contribution independently as in StepCost. The maximum absolute difference from the line is 0.002776 ms. The current lookup pilot supersedes the earlier illustrative results.

## Reproduction

Use Python 3.12.3. From this repository, refit the saved grid with `python3 phase4_calibrate.py phase4_calibration_grid.csv`. To regenerate independently, use a fresh directory and an isolated environment.

```sh
repo="$PWD"
work=$(mktemp -d)
git clone --filter=blob:none --sparse https://github.com/microsoft/vidur.git "$work/vidur"
cd "$work/vidur"
git checkout --detach abae7f63aa857300f5cdc6f5e0d27860cd24721b
git sparse-checkout set vidur data/profiling/compute/a100/meta-llama/Meta-Llama-3-8B
python3 -m venv "$work/env"
"$work/env/bin/python" -m pip install numpy==1.26.4 pandas==2.2.2 scipy==1.13.1 scikit-learn==1.5.2 fasteners==0.20
PYTHONPATH=. "$work/env/bin/python" "$repo/phase4_calibrate.py" "$work/grid.csv" --generate
shasum -a 256 "$work/grid.csv"
```

Saved CSV SHA-256 is `3b5d0a38def0f72ba534c90ca95c36ed0c24647cfc74f5b9e974d03666ba01dc`. Different numerical libraries or platforms may affect last digits. The linear generator refuses to overwrite an existing grid.

## Earlier search for direct measurements

| Primary source and location | Finding |
|---|---|
| [Vidur, supported model/device table](https://github.com/microsoft/vidur#readme), [A100 Meta-Llama-3-8B profile directory](https://github.com/microsoft/vidur/tree/main/data/profiling/compute/a100/meta-llama/Meta-Llama-3-8B), [execution predictor, compute and attention loaders](https://github.com/microsoft/vidur/blob/main/vidur/execution_time_predictor/sklearn_execution_time_predictor.py) | The repository supports this pairing. The directory lists attention.csv and mlp.csv. These are component profiles. I could not verify a measured full iteration with all predictors and FP16 provenance. Summing modeled component times would produce a synthetic target. |
| [Vidur: A Large-Scale Simulation Framework for LLM Inference](https://arxiv.org/pdf/2405.05465#page=9), evaluation model list, page 9 | The paper evaluates other models, including LLaMA2. The repository's later model support does not establish a measured target in the paper. |
| [Taming Throughput-Latency Tradeoff in LLM Inference with Sarathi-Serve](https://arxiv.org/pdf/2403.02310#page=10), Table 1 | The single-A100 configuration is Mistral-7B. Substituting it would change the model. |
| [vLLM, vllm.benchmarks.latency](https://docs.vllm.ai/en/v0.9.0/api/vllm/benchmarks/latency.html), module description and generation timing loop | Measures processing a batch of requests. A multi-step batch latency alone cannot identify individual step durations and residency. |

## Independent memory accounting

Inputs and provenance:

- [Vidur model configuration, Llama3_8BModelConfig, lines 97–109](https://github.com/microsoft/vidur/blob/abae7f63aa857300f5cdc6f5e0d27860cd24721b/vidur/config/model_config.py#L97-L109) gives 32 layers, 32 query heads, 8 KV heads, hidden width H = 4,096, intermediate width F = 14,336 and vocabulary V = 128,256.
- [Meta Llama 3 reference implementation, Attention, FeedForward, TransformerBlock and Transformer](https://github.com/meta-llama/llama3/blob/main/llama/model.py) defines head width H / query heads, separate key and value caches, bias-free projections, three MLP matrices, two per-block RMSNorm vectors, final RMSNorm and separate embedding and output matrices.
- [NVIDIA CUDA Math API, __half description](https://docs.nvidia.com/cuda/cuda-math-api/cuda_math_api/struct____half.html) specifies 16 bits per FP16 scalar, hence 2 bytes. Assume both weights and KV use this storage format as requested.
- [NVIDIA A100 Tensor Core GPU, specifications](https://www.nvidia.com/en-us/data-center/a100/) gives the nominal 80 GB SKU. [vLLM Engine Arguments, --kv-cache-memory-bytes](https://docs.vllm.ai/en/latest/configuration/engine_args/#kv-cache-memory-bytes) describes runtime cache sizing. No measured cache allocation was verified for the target deployment.

Head width = 4,096 / 32 = 128. KV width K = 8 × 128 = 1,024.
Each resident token stores 2 (key and value) × 32 layers × 1,024 scalars × 2 bytes = **131,072 bytes (128 KiB)** across all layers.

The dense weight count is
`2VH + 32 × (2H² + 2HK + 3HF + 2H) + H = 8,030,261,248`.
FP16 storage is **16,060,522,496 bytes** before runtime allocations.

Using the decimal label convention only, floor((80,000,000,000 − 16,060,522,496) / 131,072) = **487,819 slots**. If the starting amount were exactly 80 GiB instead, the same calculation gives **532,827 slots**. These are conditional weights-only ceilings. Neither establishes physical usable bytes or **real KV capacity**, which remains unknown. A measured engine cache block count and block size, or usable KV bytes after runtime reservations, are required. CUDA state, activation peaks, workspaces, graph capture, allocator overhead and block rounding can all reduce capacity.

### Pilot budgets

Source: [phase4_pilot.py, BUDGETS](phase4_pilot.py). Multiply slots by 131,072 bytes, using 1 GiB = 2³⁰ bytes.

| Aggregate slots | FP16 KV payload (GiB) |
|---:|---:|
| 8,192 | 1 |
| 32,768 | 4 |

Even the largest pilot budget is under 7% of the decimal weights-only ceiling. These are constrained aggregate slot budgets across requests. They cannot establish typical full-device memory pressure, a per-request context limit or measured GPU performance.
