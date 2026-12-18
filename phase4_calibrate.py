"""Generate the synthetic Vidur grid and fit the Phase 4 timing surrogate."""
import argparse
import csv
import hashlib
from pathlib import Path
from tempfile import TemporaryDirectory

import numpy as np

MODEL = "meta-llama/Meta-Llama-3-8B"
PROFILES = {
    "attention.csv": "9d57142a293156a15e14fdf69a597fdaa7ff2b478baf4c431b20a9491a19a87a",
    "mlp.csv": "98c26488298e324e89db7349e213f75c856ae83dc6b17548a68636d2cb5efff0",
}
COLUMNS = ("n_decode", "prefill_tokens", "total_context_tokens", "vidur_ms")


def grid():
    for n in (1, 2, 4, 8, *range(16, 257, 16)):
        for p in (0, 32, 64, 128, 256, 512, 1024, 2048, 3072, 4096):
            for cached in (32, 64, 128, 256, 512, 1024, 1536, 2047):
                # Post-step used slots, including the new decode and prefill tokens.
                yield n, p, min(500000, n * (cached + 1) + p)


def generate():
    from vidur.config import (MetricsConfig, RandomForrestExecutionTimePredictorConfig,
                              ReplicaConfig, VllmSchedulerConfig)
    from vidur.entities import Batch, Request
    from vidur.execution_time_predictor.random_forrest_execution_time_predictor import (
        RandomForrestExecutionTimePredictor)

    for name, digest in PROFILES.items():
        path = Path("data/profiling/compute/a100") / MODEL / name
        if hashlib.sha256(path.read_bytes()).hexdigest() != digest:
            raise ValueError(f"unexpected profile: {path}")

    np.random.seed(17)
    with TemporaryDirectory() as tmp:
        predictor = RandomForrestExecutionTimePredictor(
            RandomForrestExecutionTimePredictorConfig(
                prediction_max_tokens_per_request=4352, prediction_max_batch_size=256,
                num_estimators=[250], max_depth=[16], min_samples_split=[2],
                k_fold_cv_splits=2, num_training_job_threads=1,
                skip_cpu_overhead_modeling=True),
            ReplicaConfig(model_name=MODEL, device="a100"),
            VllmSchedulerConfig(batch_size_cap=257, max_tokens_in_batch=4352),
            MetricsConfig(cache_dir=tmp, output_dir=tmp))
        for n, p, total in grid():
            length, remainder = divmod(total - p - n, n)
            requests = []
            for i in range(n):
                cached = length + int(i < remainder)
                request = Request(0, cached, 1, num_processed_tokens=cached)
                request._is_prefill_complete = True
                requests.append(request)
            tokens = [1] * n
            if p:
                requests.append(Request(0, p, 1))
                tokens.append(p)
            batch = Batch(0, requests, tokens)
            yield n, p, total, predictor.get_execution_time(batch, 0).model_time_ms


def fit(path):
    data = np.loadtxt(path, delimiter=",", skiprows=1)
    if not np.array_equal(data[:, :3], list(grid())) or not np.all(data[:, 3] > 0):
        raise ValueError("invalid calibration grid")
    x = np.column_stack((np.ones(len(data)), data[:, :3]))
    y = data[:, 3]
    beta = np.linalg.lstsq(x, y, rcond=None)[0]
    print("ms coefficients", beta.tolist())
    report(y, x @ beta, data)
    from phase4_pilot import BATCH_COST, MS_PER_TICK

    ticks = np.array([BATCH_COST.duration(*batch) for batch in grid()])
    print("Deployed integer StepCost, maximum rounding difference in ms",
          np.max(np.abs(ticks * MS_PER_TICK - x @ beta)))
    report(y, ticks * MS_PER_TICK, data)
    return beta


def report(y, prediction, data):
    errors = prediction - y
    relative = np.abs(errors) / y
    worst = relative.argmax()
    print("R2", 1 - errors @ errors / np.sum((y - y.mean()) ** 2),
          "RMSE ms", np.sqrt(np.mean(errors ** 2)), "max relative", relative[worst],
          "at", data[worst], "predicted", prediction[worst])
    for p in np.unique(data[:, 1]):
        mask = data[:, 1] == p
        print(int(p), "median/max relative", np.median(relative[mask]), max(relative[mask]))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("csv", type=Path)
    parser.add_argument("--generate", action="store_true")
    args = parser.parse_args()
    if args.generate:
        rows = list(generate())
        with args.csv.open("x", newline="") as stream:
            writer = csv.writer(stream, lineterminator="\n")
            writer.writerow(COLUMNS)
            writer.writerows(rows)
    fit(args.csv)
