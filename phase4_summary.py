"""Paired changes and first fixed-reservation p95 crossing for the load sweep."""
import csv
from itertools import product
from statistics import fmean
import sys

from phase4_pilot import (SEEDS, LENGTHS, SPLITS, BUDGETS, PATTERNS, RATES,
                          COMPUTE, POLICIES, jobs, MS_PER_TICK)

METRICS = ("mean_latency_ticks", "p95_latency_ticks")


def read(path):
    with open(path, newline="") as stream:
        rows = list(csv.DictReader(stream))
    data = {(int(r["seed"]), r["length"], r["split"], int(r["budget"]), r["arrival"],
             float(r["rate"]), r["compute"], r["policy"]):
            tuple(float(r[m]) for m in METRICS) for r in rows}
    if len(data) != len(rows) or set(data) != set(jobs()):
        raise ValueError("incomplete, duplicate or unexpected pilot cells")
    if any((r["warmup"], r["measured"], r["drain"]) != ("99", "401", "100") for r in rows):
        raise ValueError("unexpected latency window")
    return data


def crossing(p95):
    return next((rate for rate in RATES[1:] if p95[rate] > 2*p95[RATES[0]]), "not reached")


def summarize(data):
    print("Exploratory Phase 4 load sweep, excluded from inference")
    print("600 requests per cell. Latency ranks 100–500 inclusive (401), excluding 99 warm-up and 100 drain.")
    print("Makespan in the raw CSV covers all 600. Each row below pairs 48 cells within pattern and rate.")
    print("Fixed shows average seconds. Other policies show average paired % change versus fixed.")
    print("Main includes the Llama-2 CPU proxy. Sensitivity uses the same GPU predictions alone.")
    keys = list(product(SEEDS, LENGTHS, SPLITS, BUDGETS))
    for pattern in PATTERNS:
        print(f"\n{pattern} (requests/s)                  Main                 GPU only")
        print("Rate  Policy                    Mean        p95        Mean        p95")
        for rate, policy in product(RATES, POLICIES):
            values = []
            for compute in COMPUTE:
                pairs = [(data[*key, pattern, rate, compute, policy],
                          data[*key, pattern, rate, compute, "fixed"]) for key in keys]
                for i in range(2):
                    if policy == "fixed":
                        seconds = fmean(a[i] for a, _ in pairs)*MS_PER_TICK/1000
                        values.append(f"{seconds:10.3f}s")
                    else:
                        delta = fmean(100*(a[i]/b[i]-1) for a, b in pairs)
                        values.append(f"{delta:+10.2f}%")
            print(f"{rate:4}  {policy:21}" + "".join(values))


def saturation(data, path):
    with open(path, "w", newline="") as stream:
        writer = csv.writer(stream, lineterminator="\n")
        writer.writerow(["seed", "length", "split", "budget", "arrival",
                         "main_baseline_p95_ticks", "main_saturation_rps",
                         "gpu_baseline_p95_ticks", "gpu_saturation_rps"])
        for key in product(SEEDS, LENGTHS, SPLITS, BUDGETS, PATTERNS):
            row = list(key)
            for compute in COMPUTE:
                p95 = {r: int(data[*key, r, compute, "fixed"][1]) for r in RATES}
                row.extend([p95[RATES[0]], crossing(p95)])
            writer.writerow(row)


if __name__ == "__main__":
    results = read(sys.argv[1])
    summarize(results)
    saturation(results, sys.argv[2])
