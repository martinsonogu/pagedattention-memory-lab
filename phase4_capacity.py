"""Excluded pilot calibration. Only main fixed times determine the rate table."""
import argparse
from bisect import bisect_right
import csv
from itertools import product
from pathlib import Path

from phase4_design import BUDGETS, DEFINITIONS, PILOT, RHOS, timing, workload
from phase4_simulator import Request


def capacity(completions):
    times = sorted(completions)
    if len(times) != 3000:
        raise ValueError("expected 3000 completions")
    low, high = times[599], times[2399]
    if high <= low:
        raise ValueError("zero capacity measurement interval")
    n = bisect_right(times, high)-bisect_right(times, low)
    return dict(t20_ticks=low, t80_ticks=high, completions=n, capacity_rps=n*1e6/(high-low))


def measure(folder, native, definition, budget, mode="batch"):
    requests, _ = workload(folder, PILOT, definition, 1, 3000)
    rows = [Request(0, r.prompt, r.output) for r in requests]
    times, _ = timing(rows, budget, mode, "fixed", native)
    return capacity(end for _, _, end in times)


def generate(folder, native, output):
    records = []
    for definition, budget in product(DEFINITIONS, BUDGETS):
        result = measure(folder, native, definition, budget)
        mu = result["capacity_rps"]
        rates = {f"rho_{r:g}": format(mu*r, "#.3g").rstrip(".") for r in RHOS}
        records.append(dict(zip(("length","split","pattern"), definition),
                            budget=budget, **result, **rates))
    with (output/"phase4_rates.csv").open("x", newline="") as stream:
        writer = csv.DictWriter(stream, list(records[0]), lineterminator="\n")
        writer.writeheader()
        writer.writerows(records)
    with (output/"PHASE4_RATES.md").open("x") as stream:
        print("# Fixed capacity and target arrival rates\n", file=stream)
        print("Excluded pilot seed 20261117, main compute with the CPU proxy, fixed only. "
              "All 3,000 requests arrive at tick zero. Nearest-rank completion times at ranks "
              "600 and 2,400 define the interval (t20, t80]. All completions tied at t80 count. "
              "The [CSV](phase4_rates.csv) records both endpoints in microsecond ticks and the count. "
              "All rates are requests/s. Multiply unrounded capacity by each ρ and round once "
              "to three significant figures. Both compute settings use these same targets. "
              "Paired synthetic patterns have identical lengths and simultaneous arrivals here.\n", file=stream)
        print("| Length | Split | Pattern | Slots | Capacity | " +
              " | ".join(f"ρ {r:g}" for r in RHOS)+" |", file=stream)
        print("|---|---|---|"+"---:|"*9, file=stream)
        for row in records:
            columns = list(row.values())
            print("| "+" | ".join(map(str, [*columns[:4], f"{columns[7]:.8g}", *columns[8:]]))+" |",
                  file=stream)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("windows")
    parser.add_argument("output", type=Path)
    parser.add_argument("--native")
    args = parser.parse_args()
    generate(args.windows, args.native, args.output)
