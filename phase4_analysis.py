"""Study 2 analysis for a complete, verified frozen run. No simulations."""
import argparse
import csv
import json
from pathlib import Path
import random

import numpy as np

from phase4_design import (COUNTERS, KEYS, LARGE, POLICIES, SEEDS, audit_sample,
                           classify, count_for, digest, file_hash, grid, measured, sources, trace_inputs)

CELL = ["length", "split", "pattern", "budget", "compute"]
PAIR = ["seed", *CELL, "rho", "rate"]
METRICS = ["mean_ms", "p95_ms", "ttft_ms", "makespan_ms", "tokens_per_s"]
FACTORS = ["split", "length", "pattern", "budget"]


def checked_rows(folder):
    manifest = json.loads((folder/"manifest.json").read_text())
    path = folder/"conditions.csv"
    jobs = list(grid())
    audit = audit_sample(jobs)
    if (manifest["freeze"]["sources"] != sources() or manifest["conditions"] != file_hash(path)
            or manifest["audit_hash"] != digest(sorted(audit)) or not manifest["control"]["timing_hash"]
            or set(manifest["windows"]) != {k for k,_,_ in trace_inputs()}
            or any(m["allow_fallback"] or m["tokenizer"]["name"] != "tokenizers-json"
                   for m in manifest["windows"].values())):
        raise ValueError("invalid provenance")
    with path.open(newline="") as stream:
        fixed_hash = None
        for job, row in zip(jobs, csv.DictReader(stream), strict=True):
            if tuple(row[k] for k in KEYS) != tuple(map(str, job)):
                raise ValueError("missing, duplicate or unexpected condition")
            if row["verified"] != str(job in audit):
                raise ValueError("incorrect verification sample")
            for name in ("seed", "budget", "count", "measured", "wait_sum", "service_sum", "latency_sum",
                         "p95_ticks", "ttft_sum", "generated", *COUNTERS):
                row[name] = int(row[name])
            row["rate"] = float(row["rate"])
            row["rho"] = float(row["rho"])
            count = count_for(row["budget"])
            if row["count"] != count or row["measured"] != len(range(count)[measured(count)]):
                raise ValueError("incorrect measurement window")
            if row["policy"] == "fixed":
                fixed_hash = row["workload_hash"]
            if (len(fixed_hash) != 64 or row["workload_hash"] != fixed_hash or
                    row["wait_sum"]+row["service_sum"] != row["latency_sum"] or
                    not 1 <= row["peak_active_requests"] <= 256 or
                    min(row["service_sum"], row["p95_ticks"], row["ttft_sum"],
                        row["makespan"], row["generated"]) <= 0 or row["wait_sum"] < 0):
                raise ValueError("invalid pairing or accounting")
            yield row


def prepare(df):
    import pandas as pd
    df["mean_ms"] = df.latency_sum/(1000*df.measured)
    df["p95_ms"] = df.p95_ticks/1000
    df["ttft_ms"] = df.ttft_sum/(1000*df.measured)
    df["makespan_ms"] = df.makespan/1000
    df["tokens_per_s"] = df.generated*1e6/df.makespan
    df["wait_ms"] = df.wait_sum/(1000*df.measured)
    df["service_ms"] = df.service_sum/(1000*df.measured)
    flags = []
    for key, group in df[df.policy == "fixed"].groupby(CELL):
        series = {r: part.to_dict("records") for r,part in group.groupby("rho")}
        classes = classify(series)
        for rho, (primary, sensitivity) in classes.items():
            flags.append((*key, rho, primary, sensitivity))
    labels = pd.DataFrame(flags, columns=[*CELL, "rho", "primary", "doubling"])
    return df.merge(labels, on=[*CELL,"rho"], validate="many_to_one"), labels


def indices():
    rng = random.Random(20261239)
    return np.array([[rng.randrange(len(SEEDS)) for _ in SEEDS] for _ in range(10000)])


def interval(values, draws, level):
    values = np.asarray(values)
    if values.shape != (len(SEEDS),) or not np.isfinite(values).all():
        raise ValueError("missing seed estimate")
    tail = (100-level)/2
    low, high = np.percentile(values[draws].mean(axis=1), [tail, 100-tail], method="linear")
    return float(values.mean()), float(low), float(high)


def effects(df, baseline="fixed"):
    base = df[df.policy == baseline][PAIR+METRICS]
    compared = df[df.policy != baseline].merge(base, on=PAIR, suffixes=("", "_base"),
                                               validate="many_to_one")
    for name in METRICS:
        compared[name] = 100*(compared[name]/compared[name+"_base"]-1)
    return compared


def estimates(df, draws):
    """Use one seed vector per contrast. Empty strata remain explicitly unestimated."""
    import pandas as pd
    rows = []

    def emit(scope, sat, policy, metric, values, level=95, cells=0):
        point, low, high = interval(values, draws, level) if cells else (None, None, None)
        rows.append(dict(scope=scope, saturated=sat, contrast=policy, metric=metric,
                         cells_per_seed=cells, change_pct=point, level=level, low=low, high=high))

    def vector(part):
        return part.groupby("seed")[METRICS].mean().reindex(SEEDS)

    delta = effects(df)
    main = delta[delta.compute == "batch"]
    small = main[(main.pattern != "azure") & (main.budget != LARGE)]
    scopes = [
        ("primary", small, "primary"),
        ("gpu", delta[(delta.compute == "gpu") & (delta.pattern != "azure") &
                      (delta.budget != LARGE)], "primary"),
        ("doubling", small, "doubling"),
        ("large", main[(main.pattern != "azure") & (main.budget == LARGE)], "primary"),
        ("trace", main[(main.pattern == "azure") & (main.budget != LARGE)], "primary"),
        ("trace_large", main[(main.pattern == "azure") & (main.budget == LARGE)], "primary")]
    for scope, data, rule in scopes:
        for sat in (False, True):
            group = data[data[rule] == sat]
            for policy in POLICIES:
                if policy == "fixed" or (scope != "primary" and policy != "paged16p"):
                    continue
                subset = group[group.policy == policy]
                means = vector(subset)
                for metric in METRICS:
                    level = 95
                    if scope == "primary" and policy == "paged16p" and metric in METRICS[:2]:
                        level = 97.5 if not sat and metric == "mean_ms" else 98.75
                    emit(scope, sat, policy, metric, means[metric], level, len(subset)//len(SEEDS))

    for sat in (False, True):
        group = small[small.primary == sat]
        for factor in FACTORS:
            by_level = {}
            primary = group[group.policy == "paged16p"]
            for level, part in primary.groupby(factor):
                by_level[level] = vector(part)
                for metric in METRICS[:2]:
                    emit(f"{factor}={level}", sat, "paged16p", metric, by_level[level][metric],
                         cells=len(part)//len(SEEDS))
            if factor == "split" and len(by_level) == 2:
                diff = by_level["generation-heavy"]-by_level["prompt-heavy"]
                for metric in METRICS[:2]:
                    emit("H4 difference in percentage points", sat, "generation minus prompt",
                         metric, diff[metric], cells=len(primary)//len(SEEDS))

    paired = df[(df.pattern != "azure") & (df.budget != LARGE) & (df.compute == "batch")]
    for reference, alternatives in [("paged16p", ["paged16p_wm1","paged8p","paged32p"]),
                                    ("paged16", ["paged8","paged32","paged16p"])]:
        extra = effects(paired[paired.policy.isin([reference,*alternatives])], reference)
        for (sat, policy), part in extra.groupby(["primary","policy"]):
            means = vector(part)
            for metric in METRICS[:2]:
                emit("direct", sat, f"{policy} vs {reference}", metric, means[metric],
                     cells=len(part)//len(SEEDS))
    return pd.DataFrame(rows)


def decisions(est):
    subset = est[(est.scope == "primary") & (est.contrast == "paged16p")]
    def upper(sat, metric):
        return subset[(subset.saturated == sat) & (subset.metric == metric)].high.item()
    h1 = upper(False, "mean_ms")
    h2 = [upper(True, m) for m in METRICS[:2]]
    return {"H1": bool(h1 < 5) if np.isfinite(h1) else None,
            "H2": bool(max(h2) < 0) if np.isfinite(h2).all() else None}


def regime_map(df, out):
    import pandas as pd
    from sklearn.tree import DecisionTreeRegressor, export_text
    from matplotlib.figure import Figure
    data = effects(df[df.policy.isin(["fixed", "paged16p"]) & (df.compute == "batch")])
    cells = data.groupby([*CELL, "rho", "rate"], as_index=False)[METRICS[:2]].mean()
    cells.to_csv(out/"regimes.csv", index=False)
    for scope, part in cells.groupby(cells.budget == LARGE):
        label = "large" if scope else "small"
        valid = part.dropna(subset=["rho"])
        for metric in METRICS[:2]:
            if valid.empty:
                continue
            fig = Figure(figsize=(11, 8), layout="constrained")
            axes = fig.subplots(3, 2, squeeze=False)
            for ax, ((budget, pattern), panel) in zip(axes.flat, valid.groupby(["budget","pattern"])):
                for key, line in panel.groupby(["length","split"]):
                    ax.plot(line.rho, line[metric], ".-", label="/".join(key))
                ax.set_xscale("log", base=2)
                ax.axhline(0, color="gray")
                ax.axvline(1, color="gray", linestyle=":")
                ax.set(title=f"{budget} {pattern}", xlabel="Design load ratio ρ",
                       ylabel="Change vs fixed (%)")
                ax.legend(fontsize=6)
            for ax in list(axes.flat)[valid.groupby(["budget","pattern"]).ngroups:]:
                ax.remove()
            fig.savefig(out/f"{label}_{metric}.png")
            synth = valid[valid.pattern != "azure"]
            if len(synth):
                x = pd.get_dummies(synth[["rho", *FACTORS]], dtype=float)
                tree = DecisionTreeRegressor(max_depth=3, random_state=20261239).fit(x,synth[metric])
                (out/f"{label}_{metric}_tree.txt").write_text(export_text(tree, feature_names=list(x)))


def hardware(df, path):
    """Compare the four separately collected hardware observations to matched simulations."""
    import pandas as pd
    measured = pd.read_csv(path)
    keys = ["seed", "rho", "policy"]
    if (len(measured) != 4 or measured.seed.nunique() != 1 or set(measured.rho) != {0.5, 1.5}
            or set(measured.policy) != {"fixed", "paged16p"} or measured.duplicated(keys).any()
            or not np.isfinite(measured[METRICS[:2]]).all().all()
            or (measured[METRICS[:2]] <= 0).any().any()):
        raise ValueError("expected paired measurements at two rates on one seed")
    sim = df[(df.length == "long") & (df.split == "generation-heavy") &
             (df.pattern == "poisson") & (df.budget == 32768) & (df.compute == "batch")]
    paired = measured[keys+METRICS[:2]].merge(sim[keys+["primary"]+METRICS[:2]], on=keys,
                                                suffixes=("_hardware", "_sim"), validate="one_to_one")
    if len(paired) != 4 or paired.primary.nunique() != 2:
        raise ValueError("hardware rates must straddle primary saturation")
    for name in METRICS[:2]:
        measured_col, simulated_col = name+"_hardware", name+"_sim"
        paired[name+"_ratio"] = paired[measured_col]/paired[simulated_col]
        for _, group in paired.groupby("rho"):
            diff = group.set_index("policy").loc[["fixed","paged16p"],
                                                  [measured_col, simulated_col]].diff().iloc[1]
            paired.loc[group.index, name+"_agreement"] = np.sign(diff.iloc[0]) == np.sign(diff.iloc[1])
    return paired


def main():
    import pandas as pd
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("run", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--hardware", type=Path, help="optional four measured hardware rows")
    args = parser.parse_args()
    df, flags = prepare(pd.DataFrame(checked_rows(args.run)))
    gpu = pd.DataFrame(json.loads((args.run/"manifest.json").read_text())["gpu_capacity"])
    gpu_keys = ["length", "split", "pattern", "budget"]
    df = df.merge(gpu[gpu_keys+["capacity_rps"]], on=gpu_keys, how="left", validate="many_to_one")
    if not (df.capacity_rps > 0).all():
        raise ValueError("invalid GPU capacity reference")
    df["gpu_rho"] = df.rate/df.pop("capacity_rps")
    draws = indices()
    est = estimates(df, draws)
    out = args.output
    out.mkdir(parents=True, exist_ok=False)
    flags.to_csv(out/"classifications.csv", index=False)
    df.to_csv(out/"outcomes.csv", index=False)
    np.savetxt(out/"bootstrap.csv", draws, fmt="%d", delimiter=",")
    est.to_csv(out/"estimates.csv", index=False)
    if args.hardware:
        hardware(df, args.hardware).to_csv(out/"hardware.csv", index=False)
    else:
        (out/"hardware_status.txt").write_text("No measurements supplied. Record the reason in the deviations log.\n")
    regime_map(df, out)
    (out/"decisions.json").write_text(json.dumps(decisions(est))+"\n")


if __name__ == "__main__":
    main()
