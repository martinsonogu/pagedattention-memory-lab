"""Exploratory Phase 4 pilot: not part of any frozen plan; excluded from inference."""
import argparse
import csv
import itertools
from multiprocessing import Pool

from functools import lru_cache
from phase4_synthetic import sweep_requests, PATTERNS, RATES
from phase3_simulator import _p95
from phase4_lookup import GRID
from phase4_lookup import LookupCost, MS_PER_TICK
from phase4_simulator import StepCost, simulate

SEEDS = (20261117, 20261118, 20261119)
LENGTHS = ("short", "medium", "long", "mixed")
SPLITS = ("generation-heavy", "prompt-heavy")
BUDGETS = (8192, 32768)
# Vidur-derived GPU model proxy. See PHASE4_CALIBRATION.md for small-batch errors.
# Retained for historical calibration tests only.
BATCH_COST = StepCost(base=4184, decode_num=79574738468, decode_den=10**9,
                      prefill_num=91880521123, prefill_den=10**9,
                      context_num=80452574, context_den=10**9)
COMPUTE = {"batch": LookupCost(), "gpu": LookupCost(GRID.with_name("phase4_vidur_gpu_v1.json"))}
POLICIES = {
    "fixed": dict(strategy="fixed", block_size=0),
    "paged16": dict(strategy="paged", block_size=16),
    "paged16_preempt": dict(strategy="paged", block_size=16, preemption="recompute"),
    "paged16_preempt_wm1": dict(strategy="paged", block_size=16, preemption="recompute", watermark_frac=0.01),
}
FIELDS = ("seed", "length", "split", "budget", "arrival", "rate", "compute", "policy")
STATS = ("peak_active_requests", "growth_stall_request_ticks", "preemptions",
         "recomputed_tokens", "makespan")
workload = lru_cache(maxsize=64)(sweep_requests)


def jobs():
    return itertools.product(SEEDS, LENGTHS, SPLITS, BUDGETS, PATTERNS, RATES, COMPUTE, POLICIES)


def measure(times):
    # One-based inclusive arrival ranks 100 through 500. Ties keep input order.
    latency, ttft = zip(*times[99:500])
    return dict(warmup=99, measured=len(latency), drain=len(times)-500,
                mean_latency_ticks=sum(latency)/len(latency),
                p95_latency_ticks=_p95(latency), mean_ttft_ticks=sum(ttft)/len(ttft))


def execute(job, native=None):
    seed, length, split, budget, pattern, rate, compute, policy = job
    requests = workload(seed, length, split, pattern, rate, MS_PER_TICK)
    spec = dict(POLICIES[policy])
    watermark = int(spec.pop("watermark_frac", 0) * budget)
    cost = COMPUTE[compute]
    if native:
        from phase4_fast import replay
        return replay(native, requests, cost, budget, spec, watermark)
    result = simulate(requests, budget=budget, max_batched_tokens=4096, step_cost=cost,
                      watermark=watermark, **spec)
    return ([(r["latency_ticks"], r["first_token"]-r["arrival"]) for r in result["requests"]],
            tuple(result["metrics"][k] for k in STATS))


def run(job, native=None):
    times, stats = execute(job, native)
    return dict(zip(FIELDS, job), **measure(times), **dict(zip(STATS, stats)))


def main():
    from functools import partial
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", required=True)
    parser.add_argument("--workers", type=int, default=2)
    parser.add_argument("--native", help="optional compiled phase4_fast library path")
    args = parser.parse_args()
    grid = list(jobs())
    with Pool(args.workers) as pool, open(args.output, "x", newline="") as handle:
        for i, row in enumerate(pool.imap(partial(run, native=args.native), grid, 8), 1):
            if i == 1:
                writer = csv.DictWriter(handle, fieldnames=list(row), lineterminator="\n")
                writer.writeheader()
            writer.writerow(row)
            if i % 500 == 0:
                handle.flush()
                print(f"{i}/{len(grid)}", flush=True)


if __name__ == "__main__":
    main()
