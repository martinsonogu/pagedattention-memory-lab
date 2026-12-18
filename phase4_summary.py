"""Summarize paired pilot outcomes, rejecting incomplete or duplicated cells."""
import csv
from itertools import product
from statistics import fmean
import sys

from phase4_pilot import SEEDS, LENGTHS, SPLITS, BUDGETS, POLICIES, REGIMES

TIMES = ("mean_latency_ticks", "p95_latency_ticks", "makespan")
DIAGNOSTICS = dict(peak="peak_active_requests", growth="growth_stall_request_ticks",
                   preemptions="preemptions", recomputed="recomputed_tokens")


def summarize(path):
    with open(path, newline="") as stream:
        rows = list(csv.DictReader(stream))
    data = {(r["arrival"], r["compute"], r["policy"], int(r["seed"]),
             r["length"], r["split"], int(r["budget"])): r for r in rows}
    axes = (SEEDS, LENGTHS, SPLITS, BUDGETS)
    modes = ("unit", "batch")
    if len(data) != len(rows) or set(data) != set(product(REGIMES, modes, POLICIES, *axes)):
        raise ValueError("incomplete, duplicate or unexpected pilot cells")
    print("Exploratory Phase 4 pilot, excluded from inference")
    print("batch = Llama-3-8B GPU + Llama-2-7B CPU proxy, unit = abstract one-tick control")
    print("Equal weight per paired cell. A win is strictly lower than fixed.")
    for arrival in REGIMES:
        for mode in modes:
            print(f"\n== arrival={arrival} compute={mode}: mean % change vs fixed (wins/total) ==")
            print(f"{'policy':22}{'mean lat':>17}{'p95 lat':>17}{'makespan':>17}")
            changes = {}
            for policy in POLICIES:
                if policy == "fixed":
                    continue
                by_cell = {}
                for key in product(*axes):
                    row = data[arrival, mode, policy, *key]
                    base = data[arrival, mode, "fixed", *key]
                    by_cell[key] = [100 * (float(row[m]) / float(base[m]) - 1) for m in TIMES]
                changes[policy] = by_cell
                print(f"{policy:22}" + "".join(
                    f"{fmean(vals):+9.1f}% {sum(x < 0 for x in vals):3}/{len(vals)}"
                    for vals in zip(*by_cell.values())))
            for i, label in enumerate(("length", "split", "budget"), 1):
                print(f"  mean-latency % by {label}:")
                for policy, by_cell in changes.items():
                    print(f"    {policy:22}" + "".join(
                        f" {v} {fmean(m[0] for key,m in by_cell.items() if key[i] == v):+7.1f}%"
                        for v in axes[i]))
        print(f"\n== arrival={arrival} diagnostics (means) ==")
        for mode, policy in product(modes, POLICIES):
            group = [data[arrival, mode, policy, *key] for key in product(*axes)]
            print(f"{mode:6}{policy:22}" + " ".join(
                f"{label}={fmean(float(r[m]) for r in group):12,.0f}"
                for label, m in DIAGNOSTICS.items()))


if __name__ == "__main__":
    summarize(sys.argv[1])
