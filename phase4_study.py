"""Study 2 grid runner. Requires a separately frozen plan and source hash manifest."""
import argparse
import csv
from functools import partial
import json
from multiprocessing import Pool
from pathlib import Path
import subprocess

from phase4_design import (SEEDS, audit_sample, digest, file_hash, grid,
                           record, sources, timing, window, workload)


def check_control(folder, native):
    rows, sha = workload(folder, SEEDS[0], ("long", "generation-heavy", "poisson"), 32)
    fixed, _ = timing(rows, 600*2048, "batch", "fixed", native)
    paged, _ = timing(rows, 600*2048, "batch", "paged16p", native)
    if fixed != paged:
        raise ValueError("ample memory timing mismatch")
    return dict(workload_hash=sha, timing_hash=digest(fixed))


def run_job(job, folder, native, selected):
    return record(job, folder, native, job in selected)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("freeze", type=Path)
    parser.add_argument("windows", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--workers", type=int, default=1)
    parser.add_argument("--native", help="compiled phase4_fast shared library")
    args = parser.parse_args()
    freeze = json.loads(args.freeze.read_text())
    root = Path(__file__).resolve().parent
    head = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=root, text=True).strip()
    if freeze["commit"] != head or freeze["sources"] != sources():
        raise ValueError("frozen commit or source hashes differ")
    windows = {str(s): window(args.windows, s)[1] for s in SEEDS}
    if freeze["windows"] != {str(s): file_hash(args.windows/f"{s}.json") for s in SEEDS}:
        raise ValueError("trace input mismatch")
    jobs = list(grid())
    selected = audit_sample(jobs)
    out = args.output
    out.mkdir(parents=True, exist_ok=False)
    control = check_control(args.windows, args.native)
    task = partial(run_job, folder=args.windows, native=args.native, selected=selected)
    path = out/"conditions.csv"
    with path.open("x", newline="") as stream, Pool(args.workers) as pool:
        for i, row in enumerate(pool.imap(task, jobs, chunksize=16)):
            if i == 0:
                writer = csv.DictWriter(stream, list(row), lineterminator="\n")
                writer.writeheader()
            writer.writerow(row)
    manifest = dict(freeze=freeze, windows=windows, control=control,
                    native_sha256=file_hash(args.native) if args.native else None,
                    audit_hash=digest(sorted(selected)), conditions=file_hash(path))
    (out/"manifest.json").write_text(json.dumps(manifest, sort_keys=True, indent=2)+"\n")


if __name__ == "__main__":
    main()
