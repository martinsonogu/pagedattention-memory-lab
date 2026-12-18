"""Exploratory fixed-only range finding on the excluded pilot seed."""
import argparse
import csv
from itertools import product
from pathlib import Path

from phase4_design import (COMPUTE, DEFINITIONS, LARGE, PILOT, classify, record,
                           workload)


def find(folder, native, output):
    series = {k: {} for k in product(DEFINITIONS, COMPUTE)}
    rate = 1
    output.mkdir(exist_ok=False)
    with (output/"fixed.csv").open("w", newline="") as stream:
        writer = None
        while True:
            simultaneous = True
            for (definition, mode), fixed in series.items():
                job = (PILOT, *definition, LARGE, rate, mode, "fixed")
                row = record(job, folder, native)
                fixed[rate] = [row]
                if writer is None:
                    writer = csv.DictWriter(stream, list(row), lineterminator="\n")
                    writer.writeheader()
                writer.writerow(row)
                simultaneous &= workload(folder, PILOT, definition, rate)[0][-1].arrival == 0
            stream.flush()
            reached = sum(any(a for a,b in classify(f).values()) for f in series.values())
            print(rate, reached, flush=True)
            if simultaneous or reached == len(series):
                break
            rate *= 2
    with (output/"crossings.csv").open("w", newline="") as stream:
        writer = csv.writer(stream, lineterminator="\n")
        writer.writerow(["length", "split", "pattern", "compute", "wait_service_rps", "p95_rps"])
        for (definition, mode), fixed in series.items():
            flags = classify(fixed)
            writer.writerow([*definition, mode, *(next((r for r in flags if flags[r][i]),
                                                       "not reached") for i in (0, 1))])


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("windows")
    parser.add_argument("output", type=Path)
    parser.add_argument("--native")
    args = parser.parse_args()
    find(args.windows, args.native, args.output)
