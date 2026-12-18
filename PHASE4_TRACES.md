# Phase 4 trace workloads

These workloads combine ShareGPT lengths with Azure arrival times. They preserve the two source distributions only to the extent allowed by filtering and sampling. They do not preserve a real association between request length and arrival time. No prompt or completion text is written to the workload.

## Local data and permissions

Keep inputs and generated workloads outside the repository. The builder reads local files without downloading anything. Use Python 3.11 or newer. For example, create a private directory with `mkdir -p "$HOME/phase4-data"`.

1. Open [ShareGPT Vicuna unfiltered, anon8231489123](https://huggingface.co/datasets/anon8231489123/ShareGPT_Vicuna_unfiltered). Under [Files](https://huggingface.co/datasets/anon8231489123/ShareGPT_Vicuna_unfiltered/tree/main), download `ShareGPT_V3_unfiltered_cleaned_split.json` into that directory. Use the JSON array, not a Git LFS pointer or the alternative filtered file. The uploader lists [Apache 2.0](https://www.apache.org/licenses/LICENSE-2.0). That metadata does not establish rights to all underlying conversations. Treat unfiltered content as potentially sensitive. Check applicable permissions before use or redistribution.
2. In [Azure Public Dataset, Azure LLM Inference Dataset 2023](https://github.com/Azure/AzurePublicDataset/blob/master/AzureLLMInferenceDataset2023.md), choose **Downloading → Conversation**, then download the [raw CSV](https://raw.githubusercontent.com/Azure/AzurePublicDataset/master/data/AzureLLMInferenceTrace_conv.csv) as `AzureLLMInferenceTrace_conv.csv`. Microsoft releases these data under [CC BY 4.0](https://github.com/Azure/AzurePublicDataset/blob/master/LICENSE). Retain attribution and identify transformations when sharing derivatives. Cite Pratyush Patel, Esha Choukse, Chaojie Zhang, Aashaka Shah, Íñigo Goiri, Saeed Maleki and Ricardo Bianchini, *Splitwise: Efficient generative LLM inference using phase splitting*, ISCA 2024. Here only the invocation timestamps are retained, sorted, sampled, rebased and quantized.
3. Prefer [Meta Llama 3 8B](https://huggingface.co/meta-llama/Meta-Llama-3-8B/tree/main). After obtaining authorized access under the Meta Llama 3 Community License, download only `tokenizer.json` into the same directory. Install the Hugging Face tokenizer library in your environment with `python3 -m pip install tokenizers`. Set the path below or pass `--tokenizer-json`. A specified but unreadable tokenizer fails the build. Padding, truncation and automatic special-token insertion are disabled. No chat template is applied.

If no tokenizer path is supplied by flag or environment, the dependency-free fallback is `unicode-word-punctuation-v1`. It counts each Python Unicode regex match of `\w+|[^\w\s]` as one token. This groups contiguous word characters and counts punctuation separately. These are proxy lengths, **not Llama-3 token counts**. Filtering, eligible samples and memory usage can change with tokenizer choice. Do not pool the two modes as equivalent.

## Build and replay

From the repository root, set the data directory and, when available, the tokenizer path.

```sh
DATA="$HOME/phase4-data"
export LLAMA3_TOKENIZER_JSON="$DATA/tokenizer.json"
```

For the fallback, omit the export and unset any existing LLAMA3_TOKENIZER_JSON. Set MS_PER_TICK to the chosen positive decimal or rational number of milliseconds per tick. There is no default or calibration-file lookup. The seed and count below are examples.

```sh
python3 phase4_traces.py "$DATA/ShareGPT_V3_unfiltered_cleaned_split.json" \
  "$DATA/AzureLLMInferenceTrace_conv.csv" "$DATA/workload-17.json" \
  --seed 17 --count 200 --ms-per-tick "${MS_PER_TICK:?set the tick duration}"
```

The builder loads the JSON array in memory. It tokenizes only the first human message and first gpt reply per row as separate strings. Invalid or blank pairs are counted separately. Prompt plus output above 2,048 is dropped before sampling. The printed and saved manifest reports full-corpus counts under `sharegpt`, including `dropped_over_limit`, `invalid` and `eligible`. No rows are truncated. Insufficient eligible rows or timestamps cause an error.

Independent Python random streams keyed by schema, stream name and seed select pairs without replacement and a uniformly chosen contiguous window in sorted Azure arrivals. Duplicate timestamps remain separate. The first arrival is zero. Arrival ticks are the floor of elapsed nanoseconds divided by the exact tick duration in nanoseconds. Ties retain input order. Azure token counts are ignored.

For reproducibility retain identical input bytes, Python and tokenizer versions, seed, count and tick duration. The manifest records input hashes, tokenizer identity, Python version, normalized duration and zero-based window start. As in Phase 3, SHA-256 covers the JSON payload excluding the checksum field, with sorted keys, compact separators, ASCII escaping and a final newline. A whole-file hash includes the embedded digest and will differ. Existing outputs are never overwritten.

```python
from pathlib import Path
from phase4_traces import load
from phase4_simulator import simulate

requests, manifest = load(Path.home() / "phase4-data" / "workload-17.json")
result = simulate(requests, "paged")
```

The tick duration scales arrivals only. It does not calibrate simulator service times. Tests use synthetic records and establish no empirical drop rate for the full dataset.

```sh
python3 -m unittest test_phase4_traces test_phase4_simulator test_phase3_simulator
```
