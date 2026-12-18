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
        def pair(a, b):
            return [dict(policy="fixed", p95_ticks=t) for t in (a,b)]
        fixed = {0.25: pair(5,15), 0.5: pair(12,28), 0.75: pair(12,29), 1.1: pair(5,5)}
        self.assertEqual(classify(fixed), {0.25:(False,False), 0.5:(False,False),
                                           0.75:(False,True), 1.1:(True,True)})
        fixed[0.5][0]["policy"] = "paged16p"
        with self.assertRaises(ValueError):
            classify(fixed)
        with self.assertRaises(ValueError):
            classify({0.5: pair(2,3)})

    def test_capacity_and_window(self):
        from phase4_capacity import capacity
        from phase4_design import measured, rates, RHOS
        result = capacity([i//7 for i in reversed(range(3000))])
        self.assertEqual(result["t20_ticks"], 85)
        self.assertEqual(result["t80_ticks"], 342)
        self.assertEqual(result["completions"], 257*7)
        self.assertEqual(result["capacity_rps"], 7e6)
        for count, low, high in [(600,100,500), (3000,500,2500)]:
            self.assertEqual(range(1,count+1)[measured(count)], range(low,high+1))
        self.assertEqual(len(rates()), 51)
        self.assertTrue(all(tuple(r)==RHOS for r in rates().values()))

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
                                     measured=401, rho=0.25 if rate==1 else 1.5,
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

    def test_table_drives_both_compute_settings(self):
        from phase4_design import grid, rates, count_for, LARGE
        for job in grid():
            seed, length, split, pattern, budget, rho, rate, mode, policy = job
            self.assertEqual(rate, rates()[(length, split, pattern), budget][rho])
            self.assertEqual(count_for(budget), 3000 if budget == LARGE else 600)

    def test_long_window_normalization(self):
        import pandas as pd
        from phase4_analysis import prepare
        rows = [dict(seed=1, length="toy", split="toy", pattern="toy", budget=budget,
                     compute="gpu", policy="fixed", rate=13, rho=0.25, measured=n,
                     latency_sum=n*3000, p95_ticks=4000, ttft_sum=n*500, makespan=100000,
                     generated=40, wait_sum=n*1000, service_sum=n*2000)
                for budget,n in [(8192,401),(487819,2001)]]
        df, _ = prepare(pd.DataFrame(rows))
        self.assertEqual(list(df.mean_ms), [3,3])
        self.assertEqual(list(df.ttft_ms), [0.5,0.5])

    def test_frozen_control_configuration_without_replay(self):
        from unittest.mock import call, patch
        from phase4_study import check_control
        with patch("phase4_study.workload", return_value=([], "fixture")) as load, \
                patch("phase4_study.timing", return_value=([], ())) as replay:
            check_control("windows", None)
            load.assert_called_once_with("windows", 20261219,
                                         ("short", "generation-heavy", "poisson"),
                                         30.8, count=600)
            self.assertEqual(replay.call_args_list, [
                call([], 524288, "batch", policy, None) for policy in ("fixed", "paged16p")])
            replay.side_effect = [([(0, 1, 3)], ()), ([(0, 2, 3)], ())]
            with self.assertRaisesRegex(ValueError, "timing mismatch"):
                check_control("windows", None)
