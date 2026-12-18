# Phase 4 trace workloads

These workloads combine ShareGPT lengths with Azure arrival times. They preserve the two source distributions only to the extent allowed by filtering and sampling. They do not preserve a real association between request length and arrival time. No prompt or completion text is written to the workload.

## Local data and permissions

Keep inputs and generated workloads outside the repository. The builder reads local files without downloading anything. Use Python 3.11 or newer. For example, create a private directory with `mkdir -p "$HOME/phase4-data"`.

1. Open [ShareGPT Vicuna unfiltered, anon8231489123](https://huggingface.co/datasets/anon8231489123/ShareGPT_Vicuna_unfiltered). Under [Files](https://huggingface.co/datasets/anon8231489123/ShareGPT_Vicuna_unfiltered/tree/main), download `ShareGPT_V3_unfiltered_cleaned_split.json` into that directory. Use the JSON array, not a Git LFS pointer or the alternative filtered file. The uploader lists [Apache 2.0](https://www.apache.org/licenses/LICENSE-2.0). That metadata does not establish rights to all underlying conversations. Treat unfiltered content as potentially sensitive. Check applicable permissions before use or redistribution.
2. In [Azure Public Dataset, Azure LLM Inference Dataset 2023](https://github.com/Azure/AzurePublicDataset/blob/master/AzureLLMInferenceDataset2023.md), choose **Downloading → Conversation**, then download the [raw CSV](https://raw.githubusercontent.com/Azure/AzurePublicDataset/master/data/AzureLLMInferenceTrace_conv.csv) as `AzureLLMInferenceTrace_conv.csv`. Microsoft releases these data under [CC BY 4.0](https://github.com/Azure/AzurePublicDataset/blob/master/LICENSE). Retain attribution and identify transformations when sharing derivatives. Cite Pratyush Patel, Esha Choukse, Chaojie Zhang, Aashaka Shah, Íñigo Goiri, Saeed Maleki and Ricardo Bianchini, *Splitwise: Efficient generative LLM inference using phase splitting*, ISCA 2024. Here only the invocation timestamps are retained, sorted, sampled, rebased and quantized.
3. Use [Meta Llama 3 8B](https://huggingface.co/meta-llama/Meta-Llama-3-8B/tree/main). After obtaining authorized access under the Meta Llama 3 Community License, download only `tokenizer.json` into the same directory. Install the Hugging Face tokenizer library in your environment with `python3 -m pip install tokenizers==0.21.4`. Set the path below or pass `--tokenizer-json`. A specified but unreadable tokenizer fails the build. Padding, truncation and automatic special-token insertion are disabled. No chat template is applied.

The builder checks the 128,000-entry Llama-3 base vocabulary digest and begin-of-text ID. Without a path it refuses to build unless you explicitly pass `--allow-fallback`. The dependency-free fallback is `unicode-word-punctuation-v1`. It counts each Python Unicode regex match of `\w+|[^\w\s]` as one token. This groups contiguous word characters and counts punctuation separately. These are proxy lengths, **not Llama-3 token counts**. Filtering, eligible samples and memory usage can change with tokenizer choice. Do not pool the two modes as equivalent.

## Build and replay

From the repository root, set the data directory and, when available, the tokenizer path.

```sh
DATA="$HOME/phase4-data"
export LLAMA3_TOKENIZER_JSON="$DATA/tokenizer.json"
```

For the fallback, pass `--allow-fallback`, omit the export and unset any existing LLAMA3_TOKENIZER_JSON. Set MS_PER_TICK to the chosen positive decimal or rational number of milliseconds per tick. There is no default or calibration-file lookup. The seed and count below are examples.

```sh
python3 phase4_traces.py "$DATA/ShareGPT_V3_unfiltered_cleaned_split.json" \
  "$DATA/AzureLLMInferenceTrace_conv.csv" "$DATA/workload-17.json" \
  --seed 17 --count 200 --load-scale 1 --ms-per-tick "${MS_PER_TICK:?set the tick duration}"
```

The builder loads the JSON array in memory. It tokenizes only the first human message and first gpt reply per row as separate strings. Invalid or blank pairs are counted separately. Prompt plus output above 2,048 is dropped before sampling. The printed and saved manifest reports full-corpus counts under `sharegpt`, including `dropped_over_limit`, `invalid` and `eligible`. No rows are truncated. Insufficient eligible rows or timestamps cause an error.

Independent Python random streams keyed by schema, stream name and seed select pairs without replacement and a uniformly chosen contiguous window in sorted Azure arrivals. Duplicate timestamps remain separate. The first arrival is zero. Arrival ticks are the floor of elapsed nanoseconds divided by the product of the exact tick duration in nanoseconds and `--load-scale` (positive, default 1). Use the same seed and count with different output filenames. Scales 0.01, 1 and 10 stretch gaps 100-fold, preserve them and compress them tenfold respectively. Both the scale and fallback flag are recorded even when using the real tokenizer. Ties retain input order. Azure token counts are ignored.

For reproducibility retain identical input bytes, Python and tokenizer versions, seed, count and tick duration. The manifest records input hashes, tokenizer identity, Python version, normalized duration and zero-based window start. As in Phase 3, SHA-256 covers the JSON payload excluding the checksum field, with sorted keys, compact separators, ASCII escaping and a final newline. A whole-file hash includes the embedded digest and will differ. Existing outputs are never overwritten.

```python
from pathlib import Path
from phase4_traces import load
from phase4_simulator import simulate

requests, manifest = load(Path.home() / "phase4-data" / "workload-17.json")
from phase4_lookup import LookupCost
result = simulate(requests, "paged", step_cost=LookupCost(), max_batched_tokens=4096)
```

Use MS_PER_TICK=0.001 with the default lookup. The builder scales arrivals independently of service times.

```sh
python3 -m unittest test_phase4_traces test_phase4_simulator test_phase3_simulator
```

## Real trace build on 2026-12-18

Only the opening human/gpt pair is counted. Later turns are ignored even if the opening pair is invalid. Of 94,145 ShareGPT rows, 35,379 failed the opening-pair validity checks. Among 58,766 valid pairs, **1,968 exceeded 2,048 tokens (3.349%)**. That is **2.090% of all rows**, the denominator used by `sharegpt.dropped_share`. The remaining 56,798 pairs were eligible for sampling.

The run used Python 3.12.3, tokenizers 0.21.4 and the [NousResearch Meta-Llama-3-8B tokenizer](https://huggingface.co/NousResearch/Meta-Llama-3-8B/blob/main/tokenizer.json) with fallback disabled. Seed 17 selected 200 requests, starting at sorted index 12,206 of 19,366 Azure timestamps. Load scale was 1 and each tick was 0.001 ms. The following SHA-256 values identify the files.

| Input or output | SHA-256 |
|---|---|
| ShareGPT | `35f0e213ce091ed9b9af2a1f0755e9d39f9ccec34ab281cd4ca60d70f6479ba4` |
| Azure | `2f1e5b666d4e3055fdbba98598ce2ec307767b9064e03e2fa46676dbcc7d0bf8` |
| Tokenizer | `e134af98b985517b4f068e3755ae90d4e9cd2d45d328325dc503f1c6b2d06cc7` |
| Workload payload | `f8535d8157b4f1d6dd194928a3d9f13e14bf7d2b1f25193d144f8477603a6864` |

## Study 2 target rates and reusable windows

Use `--target-rate 16` in place of `--load-scale` for a 16 requests/s window. The options are mutually exclusive. For n events at target λ, elapsed time to the last event becomes (n − 1)/λ seconds. Every offset from the first event is multiplied by the same factor before flooring to ticks. This preserves ties and relative gaps up to tick resolution. A window with no elapsed time cannot be rescaled.

For Study 2, build the pilot and twenty study input windows once, outside the repository, with the same real tokenizer and source hashes listed above. The following command prepares only workload data. It never simulates conditions. It requires Python 3.12.3 and tokenizers 0.21.4 to reproduce the recorded file hashes.

```sh
export DATA work
python3 - <<'PY'
import os
from pathlib import Path
from phase4_traces import build_windows
data = Path(os.environ["DATA"])
windows = Path(os.environ["work"])/"windows"
for count, folder in [(600, windows), (3000, windows/"3000")]:
    build_windows(data/"ShareGPT_V3_unfiltered_cleaned_split.json",
                  data/"AzureLLMInferenceTrace_conv.csv", data/"tokenizer.json",
                  [20261117, *range(20261219, 20261239)], folder, count)
PY
```

[Window manifests](phase4_trace_manifests.json) record the input and output digests, Azure start indexes and tokenizer for all 42 files. Each contains 600 or 3,000 paired lengths and rebased nanosecond arrivals (`ms_per_tick=1/1000000`). All use `allow_fallback=false`. The runner uses 600-request windows for the two smaller budgets and 3,000-request windows for the largest. It verifies the file hashes and converts the original offsets directly to target-rate ticks at 0.001 ms/tick. Avoid applying `--target-rate` to these reusable source windows during building.
