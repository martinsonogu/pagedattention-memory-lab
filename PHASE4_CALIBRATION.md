# Phase 4 calibration from Vidur operator profiles

**The constants are derived from Vidur's profiled operator times, not from end-to-end measurements.** They approximate a synthetic GPU model-time target. Phase 4 remains exploratory and excluded from inference. The largest relative errors occur in small decode-only batches.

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
- Starting cached length per decoder is 32, 64, 128, 256, 512, 1024, 1536 or 2047. Post-growth context C = min(500000, n × (cached + 1) + p). Distribute C − n − p prior tokens as evenly as possible among decoders. C matches the simulator's used-slot snapshot before completed sequences are released. The separate p and n terms account for new work conditional on C.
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

For the batch model choose 1 tick = 0.001 ms. Round the intercept to 4184 ticks. Express slopes in ticks with common denominator 1,000,000,000 and numerators 79,574,738,468 (decode), 91,880,521,123 (prefill) and 80,452,574 (context). Ceil each contribution independently as in StepCost. The maximum absolute difference from the line is 0.002776 ms. The unit baseline retains abstract time. Use the batch tick duration explicitly for trace arrivals when appropriate. Historical pilot results used different constants and have not been regenerated.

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

Saved CSV SHA-256 is `3b5d0a38def0f72ba534c90ca95c36ed0c24647cfc74f5b9e974d03666ba01dc`. Different numerical libraries or platforms may affect last digits. The script refuses to overwrite an existing grid.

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

Source: [phase4_pilot.py, BUDGETS at 77f41a45](phase4_pilot.py#L13). Multiply slots by 131,072 bytes, using 1 GiB = 2³⁰ bytes.

| Aggregate slots | FP16 KV payload (GiB) |
|---:|---:|
| 4,096 | 0.5 |
| 8,192 | 1 |
| 16,384 | 2 |
| 32,768 | 4 |

Even the largest pilot budget is under 7% of the decimal weights-only ceiling. These are constrained aggregate slot budgets across requests. They cannot establish typical full-device memory pressure, a per-request context limit or measured GPU performance.
