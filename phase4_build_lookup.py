"""Run from the pinned Vidur checkout. See PHASE4_CALIBRATION.md."""
import argparse
import csv
import hashlib
import json
import math
from pathlib import Path
import random
import tempfile

from phase4_calibrate import MODEL, PROFILES
from phase4_lookup import LookupCost

VIDUR = "abae7f63aa857300f5cdc6f5e0d27860cd24721b"
HOST = "meta-llama/Llama-2-7b-hf"
HOST_HASH = "79694db647120090f96192625c70d74dc79bd3c7e0bfcb053726413e2a25c548"
DECODE = [1, 2, 3, 4, 5, 6, 7, 8, 12, 16, 20, 24, 28, *range(32, 129, 8), *range(144, 257, 16)]
PREFILL = [0, 1, 2, 4, 8, 16, 24, 32, 48, 64, 96, 128, 160, 192, 224, 256,
           320, 384, 448, 512, 640, 768, 896, 1024, 1280, 1536, 1792, 2048,
           2560, 3072, 3584, 4096, 5120, 6144, 7168, 8192, 10240, 12288, 14336,
           16384, 20480, 24576, 28672, 32768]
CONTEXT = [0, 1, 2, 4, 8, 16, 32, 64, 96, 128, 192, 256, 384, 512, 768, 1024,
           1536, 2048, 3072, 4096, 6144, 8192, 12288, 16384, 24576, 32768,
           49152, 65536, 98304, 131072, 196608, 262144, 393216, 500000]


def held_out():
    rng = random.Random(20261218)
    seen = set()
    for low, high in [(1, 8), (9, 64), (65, 256)]:
        for kind in range(3):
            for _ in range(300):
                while True:
                    n = rng.randint(low, high)
                    p = [0, rng.randint(1, 4096), rng.randint(4097, 32768)][kind]
                    c = rng.randint(33 * n + p, min(2048 * n + p, 500000))
                    if (n, p, c) not in seen and not (n in DECODE and p in PREFILL and c in CONTEXT):
                        seen.add((n, p, c))
                        yield n, p, c
                        break


def chunks(p):
    return [2048] * (p // 2048) + ([p % 2048] if p % 2048 else [])


def make_batch(n, p, c):
    from vidur.entities import Batch, Request
    # Cartesian padding where new work alone exceeds the context coordinate.
    cached, extra = divmod(max(0, c - n - p), n)
    reqs = []
    for i in range(n):
        length = cached + int(i < extra)
        req = Request(0, length, 1, num_processed_tokens=length)
        req._is_prefill_complete = True
        reqs.append(req)
    parts = chunks(p)
    reqs.extend(Request(0, size, 1) for size in parts)
    return Batch(0, reqs, [1] * n + parts)


def train(cache, cpu_path, points):
    import numpy as np
    import pandas as pd
    from vidur.config import (MetricsConfig, RandomForrestExecutionTimePredictorConfig,
                              ReplicaConfig, VllmSchedulerConfig)
    from vidur.execution_time_predictor.random_forrest_execution_time_predictor import (
        RandomForrestExecutionTimePredictor)

    class SparsePredictor(RandomForrestExecutionTimePredictor):
        def _predict_for_attention_layer_models(self):
            # Materialize only keys requested by the grid, rather than the full
            # Cartesian product of every possible cache size and prefill length.
            decode, prefill = set(), set()
            for n, p, c in points:
                avg = max(0, c - n - p) // n
                decode.add((n, ((avg + 63) // 64) * 64))
                if p:
                    prefill.add((0, round(math.sqrt(sum(t*t for t in chunks(p)))) ** 2))
            result = {}
            for name, keys, columns in [
                ("attn_decode", decode, ["batch_size", "kv_cache_size"]),
                ("attn_prefill", prefill, ["kv_cache_size", "prefill_chunk_size_squared"]),
            ]:
                result[name] = self._get_model_prediction(
                    name, self._models[name], pd.DataFrame(sorted(keys), columns=columns))
            return result

        def _load_cpu_overhead_df(self, file_path):
            # Explicit cross-model proxy for host work only. Keep GPU inputs intact.
            df = self._read_input_file(file_path)
            return df[(df.model_name == HOST) & (df.tensor_parallel_degree == 1)]

    for name, digest in PROFILES.items():
        path = Path("data/profiling/compute/a100") / MODEL / name
        if hashlib.sha256(path.read_bytes()).hexdigest() != digest:
            raise ValueError(path)
    if cpu_path and hashlib.sha256(cpu_path.read_bytes()).hexdigest() != HOST_HASH:
        raise ValueError("CPU profile digest mismatch")
    np.random.seed(17)
    return SparsePredictor(
        RandomForrestExecutionTimePredictorConfig(
            prediction_max_tokens_per_request=33024, prediction_max_batch_size=272,
            num_estimators=[250], max_depth=[16], min_samples_split=[2],
            k_fold_cv_splits=2, num_training_job_threads=1,
            skip_cpu_overhead_modeling=cpu_path is None, cpu_overhead_input_file=str(cpu_path)),
        ReplicaConfig(model_name=MODEL, device="a100"),
        VllmSchedulerConfig(batch_size_cap=272, max_tokens_in_batch=33024),
        MetricsConfig(cache_dir=cache, output_dir=cache))


def generate(folder, cpu_path):
    from itertools import product
    axes = [DECODE, PREFILL, CONTEXT]
    validation = list(held_out())
    points = list(product(*axes)) + validation
    with tempfile.TemporaryDirectory() as cache:
        predictor = train(cache, cpu_path, points)

        def times(n, p, c):
            return predictor.get_execution_time(make_batch(n, p, c), 0)

        for c in (512, 2048):
            t = times(1, 0, c)
            print(c, t.model_time_ms, t.total_time * 1000)
        def predict(n, p, c):
            t = times(n, p, c)
            return t.total_time * 1000, t.model_time_ms

        predictions = {point: predict(*point) for point in product(*axes)}
        def grid(index):
            return [[[predictions[n, p, c][index] for c in CONTEXT]
                     for p in PREFILL] for n in DECODE]
        values = grid(0)
        data = dict(version=1, vidur=VIDUR, gpu_model=MODEL, cpu_proxy=HOST if cpu_path else None,
                    axes=axes, ms=values)
        path = folder / "phase4_vidur_v1.json"
        raw = (json.dumps(data, separators=(",", ":")) + "\n").encode()
        path.write_bytes(raw)
        Path(str(path) + ".sha256").write_text(hashlib.sha256(raw).hexdigest() + "  " + path.name + "\n")
        gpu_path = folder / "phase4_vidur_gpu_v1.json"
        gpu_raw = (json.dumps(dict(data, ms=grid(1), cpu_proxy=None),
                              separators=(",", ":")) + "\n").encode()
        gpu_path.write_bytes(gpu_raw)
        Path(str(gpu_path) + ".sha256").write_text(
            hashlib.sha256(gpu_raw).hexdigest() + "  " + gpu_path.name + "\n")
        cost = LookupCost(path)
        with (folder / "phase4_heldout_v1.csv").open("w", newline="") as f:
            writer = csv.writer(f, lineterminator="\n")
            writer.writerow(["n_decode", "prefill_tokens", "total_context_tokens", "vidur_ms",
                             "interpolated_ms", "ticks"])
            for point in validation:
                writer.writerow([*point, times(*point).total_time * 1000,
                                 cost.predict_ms(*point), cost.duration(*point)])


if __name__ == "__main__":
    cli = argparse.ArgumentParser()
    cli.add_argument("output_dir", type=Path)
    cli.add_argument("--cpu-profile", type=Path, required=True)
    args = cli.parse_args()
    generate(args.output_dir, args.cpu_profile)
