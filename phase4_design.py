"""Shared design and replay primitives. Importing this module runs no conditions."""
import csv
import hashlib
import json
from functools import lru_cache
from itertools import product
from pathlib import Path

from phase3_simulator import _p95
from phase4_fast import replay
from phase4_pilot import COMPUTE, LENGTHS, SPLITS, STATS, MS_PER_TICK
from phase4_simulator import simulate
from phase4_synthetic import PATTERNS, sweep_requests
from phase4_traces import load, target_arrivals

SEEDS = tuple(range(20261219, 20261239))
PILOT = 20261117
LARGE = 487819
BUDGETS = (8192, 32768, LARGE)
REAL = ("sharegpt", "trace", "azure")
DEFINITIONS = (*product(LENGTHS, SPLITS, PATTERNS), REAL)
POLICIES = {"fixed": dict(strategy="fixed", block_size=0)}
for block in (8, 16, 32):
    POLICIES[f"paged{block}"] = dict(strategy="paged", block_size=block)
    POLICIES[f"paged{block}p"] = dict(strategy="paged", block_size=block, preemption="recompute")
POLICIES["paged16p_wm1"] = POLICIES["paged16p"]
COUNTERS = STATS + tuple(f"admission_blocked_{name}_ticks"
                         for name in ("sequence", "prefill", "physical", "protection"))
KEYS = ("seed", "length", "split", "pattern", "budget", "rho", "rate", "compute", "policy")


def digest(obj):
    return hashlib.sha256(json.dumps(obj, separators=(",", ":"), sort_keys=True).encode()).hexdigest()


RHOS = (0.25, 0.5, 0.75, 0.9, 1.1, 1.5, 2.0)


def window_path(folder, seed, count):
    return Path(folder) / ("3000" if count == 3000 else "") / f"{seed}.json"


def trace_inputs():
    return [(f"{count}/{s}", s, count) for count in (600, 3000) for s in SEEDS] + [
        (f"3000/{PILOT}", PILOT, 3000)]


def window_hashes(folder):
    return {key: file_hash(window_path(folder, s, count)) for key,s,count in trace_inputs()}


def count_for(budget):
    return 3000 if budget == LARGE else 600


def measured(count):
    return slice(count//6-1, 5*count//6)


@lru_cache(maxsize=64)
def window(folder, seed, count=600):
    rows, meta = load(window_path(folder, seed, count))
    if (meta["allow_fallback"] is not False or meta["tokenizer"]["name"] != "tokenizers-json"
            or meta["seed"] != seed or len(rows) != count or meta["ms_per_tick"] != "1/1000000"
            or meta["load_scale"] != "1" or "target_rate" in meta):
        raise ValueError("expected a raw Llama-3 trace window")
    return rows, meta


@lru_cache(maxsize=64)
def workload(folder, seed, definition, rate, count=600):
    if definition == REAL:
        rows = target_arrivals(window(folder, seed, count)[0], rate, MS_PER_TICK)
    else:
        rows = sweep_requests(seed, *definition, rate, MS_PER_TICK, count)
    if len(rows) != count or any(a.arrival > b.arrival for a,b in zip(rows, rows[1:])):
        raise ValueError("invalid workload")
    return rows, digest([(r.arrival, r.prompt, r.output) for r in rows])


def timing(rows, budget, mode, policy, native=None):
    spec = POLICIES[policy]
    wm = budget//100 if policy == "paged16p_wm1" else 0
    if native:
        return replay(native, rows, COMPUTE[mode], budget, spec, wm, 256, detailed=True)
    result = simulate(rows, budget=budget, **spec, max_num_seqs=256, max_batched_tokens=4096,
                      step_cost=COMPUTE[mode], watermark=wm)
    return ([(r["admission"], r["first_token"], r["completion"]) for r in result["requests"]],
            tuple(result["metrics"][k] for k in COUNTERS))


def record(job, folder, native, verify=False):
    seed, length, split, pattern, budget, rho, rate, mode, policy = job
    count = count_for(budget)
    middle = measured(count)
    rows, sha = workload(folder, seed, (length, split, pattern), rate, count)
    times, stats = timing(rows, budget, mode, policy, native)
    if verify and (times, stats) != timing(rows, budget, mode, policy):
        raise ValueError(f"native mismatch {job}")
    if len(times) != count or stats[0] > 256 or max(t[2] for t in times) != stats[4]:
        raise ValueError(f"invalid accounting {job}")
    wait, service, latency, ttft = [], [], [], []
    for r, (admit, first, end) in zip(rows[middle], times[middle]):
        wait.append(admit-r.arrival)
        service.append(end-admit)
        latency.append(end-r.arrival)
        ttft.append(first-r.arrival)
    return dict(zip(KEYS, job), workload_hash=sha, verified=verify,
                count=count, measured=len(latency),
                wait_sum=sum(wait), service_sum=sum(service), latency_sum=sum(latency),
                p95_ticks=_p95(latency), ttft_sum=sum(ttft),
                generated=sum(r.output for r in rows), **dict(zip(COUNTERS, stats)))


def classify(fixed):
    """Classify by design load and by the first fixed p95 doubling."""
    if not fixed or min(fixed) != 0.25:
        raise ValueError("missing rho=0.25 baseline")
    crossed = False
    result = {}
    for rho in sorted(fixed):
        rows = fixed[rho]
        if not rows or any(r["policy"] != "fixed" for r in rows):
            raise ValueError("only matched fixed rows can define saturation")
        p95 = sum(r["p95_ticks"] for r in rows)
        if not result:
            baseline, size = p95, len(rows)
        if len(rows) != size:
            raise ValueError("unequal seed counts")
        crossed |= p95 > 2*baseline
        result[rho] = (rho >= 1, crossed)
    return result


@lru_cache
def rates():
    table = {}
    with Path(__file__).with_name("phase4_rates.csv").open() as stream:
        for row in csv.DictReader(stream):
            key = ((row["length"], row["split"], row["pattern"]), int(row["budget"]))
            mu = int(row["completions"])*1e6/(int(row["t80_ticks"])-int(row["t20_ticks"]))
            values = {rho: float(row[f"rho_{rho:g}"]) for rho in RHOS}
            if key in table or any(values[r] != float(f"{mu*r:.3g}") for r in RHOS):
                raise ValueError("duplicate or inconsistent capacity row")
            table[key] = values
    if set(table) != set(product(DEFINITIONS, BUDGETS)):
        raise ValueError("missing or unexpected capacity rows")
    return table


def grid():
    for seed, definition, budget in product(SEEDS, DEFINITIONS, BUDGETS):
        for rho, mode, policy in product(RHOS, COMPUTE, POLICIES):
            yield seed, *definition, budget, rho, rates()[definition, budget][rho], mode, policy


def audit_sample(jobs):
    """Stratify the nearest integer to 2% across policy × budget × compute."""
    import random
    from collections import defaultdict

    rng = random.Random(20261240)
    groups = defaultdict(list)
    for job in jobs:
        groups[job[4], job[-2], job[-1]].append(job)
    count, extra = divmod(round(len(jobs)*0.02), len(groups))
    larger = set(rng.sample(list(groups), extra))
    return {j for k, group in groups.items() for j in rng.sample(group, count+(k in larger))}


def file_hash(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def sources():
    root = Path(__file__).resolve().parent
    names = ["phase4_rates.csv", "PHASE4_ANALYSIS_PLAN.md", "phase4_fast.cpp", "phase3_workloads.py",
             "phase3_simulator.py", "phase4_vidur_v1.json", "phase4_vidur_gpu_v1.json"]
    names.extend(p.name for p in root.glob("phase4_*.py"))
    return {name: file_hash(root/name) for name in sorted(names)}
