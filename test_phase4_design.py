import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

from phase4_design import COMPUTE, POLICIES, classify, timing
from phase4_simulator import Request, simulate
from phase4_traces import target_arrivals


class DesignTests(unittest.TestCase):
    def test_inactive_and_binding_caps(self):
        rows = [Request(0, 1, 2)]*257
        for cap in (0, True, -1, 1.5):
            with self.assertRaises(ValueError):
                simulate(rows, "paged", max_num_seqs=cap)
        plain = simulate(rows[:255], "paged", trace=True)
        capped = simulate(rows[:255], "paged", max_num_seqs=256, trace=True)
        for k in ("metrics", "requests", "trace"):
            self.assertEqual(plain[k], capped[k])
        result = simulate(rows, "paged", max_num_seqs=256, step_cost=COMPUTE["batch"])
        self.assertEqual(result["metrics"]["peak_active_requests"], 256)
        self.assertEqual(result["requests"][-1]["admission"], result["requests"][0]["completion"])

    @unittest.skipUnless(shutil.which("c++"), "optional native compiler unavailable")
    def test_detailed_native(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = str(Path(tmp)/"fast.so")
            subprocess.run(["c++", "-std=c++17", "-shared", "-fPIC", "-O3",
                            "-ffp-contract=off", str(Path(__file__).with_name("phase4_fast.cpp")),
                            "-o", path], check=True)
            for policy in POLICIES:
                for budget, rows in [(600000, [Request(0, 1, 2)]*260),
                                     (4096, [Request(0, 40, 55)]*70)]:
                    self.assertEqual(timing(rows, budget, "batch", policy, path),
                                     timing(rows, budget, "batch", policy))

    def test_fixed_seed_average_rules(self):
        def pair(wait, p95):
            return [dict(policy="fixed", wait_sum=w, service_sum=10, p95_ticks=t)
                    for w,t in zip(wait, p95)]
        fixed = {1: pair([1,19], [5,15]), 2: pair([9,10], [12,28]),
                 4: pair([11,11], [12,29]), 8: pair([0,0], [5,5])}
        self.assertEqual(classify(fixed), {1:(True,False), 2:(False,False),
                                           4:(True,True), 8:(False,True)})
        fixed[1][0]["policy"] = "paged16p"
        with self.assertRaises(ValueError):
            classify(fixed)

    def test_target_rate(self):
        rows = [Request(t, 3, 4) for t in (5,5,6,9)]
        self.assertEqual([r.arrival for r in target_arrivals(rows, 2, 0.001)],
                         [0,0,375000,1500000])
        for rate in (0,-2):
            with self.assertRaises(ValueError):
                target_arrivals(rows, rate, 1)
        with self.assertRaises(ValueError):
            target_arrivals(rows[:2], 2, 1)

    def test_grid_and_sample_design(self):
        from phase4_design import audit_sample, grid
        jobs = list(grid())
        self.assertEqual(len(set(jobs)), 114240)
        sample = audit_sample(jobs)
        self.assertEqual(len(sample), 2285)
        self.assertEqual(len({(job[4],job[-2],job[-1]) for job in sample}), 48)
        self.assertEqual(sample, audit_sample(jobs))

    def test_fixture_contrasts(self):
        import pandas as pd
        import numpy as np
        from phase4_analysis import prepare, estimates, decisions
        from phase4_design import SEEDS
        rows = []
        for seed in SEEDS:
            for rate in (1, 2):
                for policy in POLICIES:
                    total = (100 if policy == "fixed" else 80)*rate
                    rows.append(dict(seed=seed, length="toy", split="generation-heavy",
                                     pattern="toy", budget=8192, rate=rate, compute="batch",
                                     policy=policy, wait_sum=0 if rate == 1 else total//2,
                                     service_sum=total if rate == 1 else total//2,
                                     latency_sum=total, p95_ticks=total, ttft_sum=1,
                                     makespan=total, generated=10))
        data, flags = prepare(pd.DataFrame(rows))
        self.assertEqual(list(flags.primary), [False,True])
        self.assertFalse(flags.doubling.any())
        est = estimates(data, np.array([np.arange(20)]))
        self.assertEqual(decisions(est), {"H1":True, "H2":True})
        self.assertAlmostEqual(est.iloc[0].change_pct, -20)
