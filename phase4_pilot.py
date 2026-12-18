"""Exploratory Phase 4 pilot: not part of any frozen plan; excluded from inference."""
import argparse
import csv
import itertools
from multiprocessing import Pool

from phase4_synthetic import generate, REGIMES
from phase4_lookup import LookupCost, MS_PER_TICK
from phase4_simulator import StepCost, simulate

SEEDS = (20261117, 20261118, 20261119)
LENGTHS = ("short", "medium", "long", "mixed")
SPLITS = ("generation-heavy", "prompt-heavy")
BUDGETS = (4096, 8192, 16384, 32768)
# Vidur-derived GPU model proxy. See PHASE4_CALIBRATION.md for small-batch errors.
# The unit baseline continues to use abstract ticks.
BATCH_COST = StepCost(base=4184, decode_num=79574738468, decode_den=10**9,
                      prefill_num=91880521123, prefill_den=10**9,
                      context_num=80452574, context_den=10**9)
COMPUTE = {"unit": None, "batch": LookupCost(), "linear": BATCH_COST}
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
    seed, length, split, budget, compute, policy, arrival = job
    requests = generate(seed=seed, length_regime=length, split_regime=split,
                        arrival_regime=arrival, ms_per_tick=MS_PER_TICK)
    spec = dict(POLICIES[policy])
    frac = spec.pop("watermark_frac", 0)
    m = simulate(requests, budget=budget, max_batched_tokens=4096, step_cost=COMPUTE[compute],
                 watermark=int(frac * budget), **spec)["metrics"]
    return dict(seed=seed, arrival=arrival, length=length, split=split, budget=budget, compute=compute,
                policy=policy, **{k: m[k] for k in METRICS})


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", required=True)
    parser.add_argument("--workers", type=int, default=2)
    parser.add_argument("--compute", nargs="+", choices=COMPUTE, default=["unit", "batch"])
    parser.add_argument("--arrival", nargs="+", choices=REGIMES, default=list(REGIMES))
    args = parser.parse_args()
    jobs = list(itertools.product(SEEDS, LENGTHS, SPLITS, BUDGETS, args.compute, POLICIES,
                                  args.arrival))
    jobs.sort(key=lambda j: (j[4] != "batch", j[6] == "moderate",
                             j[5] not in ("paged16", "paged16_wm10"), j[1] != "long"))
    with Pool(args.workers) as pool, open(args.output, "x", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=["seed", "arrival", "length", "split",
                                "budget", "compute", "policy", *METRICS], lineterminator="\n")
        writer.writeheader()
        for i, row in enumerate(pool.imap(run, jobs), 1):
            writer.writerow(row)
            if i % 50 == 0:
                handle.flush()
                print(f"{i}/{len(jobs)}", flush=True)


if __name__ == "__main__":
    main()
