"""Exploratory Phase 4 pilot: not part of any frozen plan; excluded from inference."""
import argparse
import csv
import itertools
from multiprocessing import Pool

from phase3_workloads import GeneratorConfig, generate
from phase4_simulator import StepCost, simulate

SEEDS = (20261117, 20261118, 20261119)
LENGTHS = ("short", "medium", "long", "mixed")
SPLITS = ("generation-heavy", "prompt-heavy")
BUDGETS = (4096, 8192, 16384, 32768)
# Vidur-derived GPU model proxy. See PHASE4_CALIBRATION.md for small-batch errors.
# The unit baseline continues to use abstract ticks.
MS_PER_TICK = 0.001
BATCH_COST = StepCost(base=4184, decode_num=79574738468, decode_den=10**9,
                      prefill_num=91880521123, prefill_den=10**9,
                      context_num=80452574, context_den=10**9)
COMPUTE = {"unit": None, "batch": BATCH_COST}
POLICIES = {
    "fixed": dict(strategy="fixed", block_size=0),
    "paged16": dict(strategy="paged", block_size=16),
    "paged16_wm10": dict(strategy="paged", block_size=16, watermark_frac=0.10),
    "paged16_preempt": dict(strategy="paged", block_size=16, preemption="recompute"),
    "paged16_preempt_wm1": dict(strategy="paged", block_size=16, preemption="recompute", watermark_frac=0.01),
}
METRICS = ("mean_latency_ticks", "p95_latency_ticks", "makespan", "mean_ttft_ticks",
           "peak_active_requests", "growth_stall_request_ticks", "preemptions", "recomputed_tokens")


def run(job):
    seed, length, split, budget, compute, policy = job
    requests = generate(GeneratorConfig(seed=seed, length_regime=length, split_regime=split,
                                        arrival_regime="dense")).to_simulator_requests()
    spec = dict(POLICIES[policy])
    frac = spec.pop("watermark_frac", 0)
    m = simulate(requests, budget=budget, step_cost=COMPUTE[compute],
                 watermark=int(frac * budget), **spec)["metrics"]
    return dict(seed=seed, length=length, split=split, budget=budget, compute=compute,
                policy=policy, **{k: m[k] for k in METRICS})


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", required=True)
    args = parser.parse_args()
    jobs = list(itertools.product(SEEDS, LENGTHS, SPLITS, BUDGETS, COMPUTE, POLICIES))
    # Slow (non-preempting paged) jobs first so the two workers finish together.
    jobs.sort(key=lambda j: j[-1] not in ("paged16", "paged16_wm10"))
    with Pool(2) as pool, open(args.output, "w", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=["seed", "length", "split", "budget", "compute",
                                                    "policy", *METRICS])
        writer.writeheader()
        for i, row in enumerate(pool.imap_unordered(run, jobs, chunksize=2), 1):
            writer.writerow(row)
            handle.flush()
            if i % 100 == 0:
                print(f"{i}/{len(jobs)}", flush=True)


if __name__ == "__main__":
    main()
