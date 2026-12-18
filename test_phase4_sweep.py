import itertools
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest

from phase4_pilot import COMPUTE, POLICIES, SEEDS, execute, jobs, measure
from phase4_summary import crossing
from phase4_synthetic import RATES, sweep_requests


class SweepTests(unittest.TestCase):
    def test_grid(self):
        self.assertEqual(len(set(jobs())), 5376)
        self.assertEqual(list(COMPUTE), ["batch", "gpu"])
        self.assertEqual(COMPUTE["gpu"].duration(1, 0, 512), 10766)
        self.assertEqual(COMPUTE["gpu"].axes, COMPUTE["batch"].axes)

    def test_paired_arrivals(self):
        def workload(pattern, rate):
            return sweep_requests(7, "mixed", "generation-heavy", pattern, rate, 0.001)
        slow = workload("poisson", 0.5)
        fast = workload("poisson", 32)
        self.assertEqual(len(slow), 600)
        self.assertEqual(slow[0].arrival, 0)
        self.assertEqual([r.arrival//64 for r in slow], [r.arrival for r in fast])
        self.assertGreater(len(set(b.arrival-a.arrival for a,b in zip(fast, fast[1:]))), 500)
        for rate in RATES:
            burst = workload("bursty", rate)
            self.assertEqual(burst[32].arrival, int(32e6/rate))
            self.assertEqual(burst[1].arrival, 3906)
            self.assertEqual([(r.prompt, r.output) for r in burst],
                             [(r.prompt, r.output) for r in slow])

    def test_window(self):
        result = measure([(i, 2*i) for i in range(1, 601)])
        self.assertEqual(result, dict(warmup=99, measured=401, drain=100,
                                     mean_latency_ticks=300, p95_latency_ticks=480,
                                     mean_ttft_ticks=600))

    def test_first_strict_crossing(self):
        p95 = dict.fromkeys(RATES, 20)
        p95[0.5] = 10
        self.assertEqual(crossing(p95), "not reached")
        p95[2] = p95[16] = 21
        self.assertEqual(crossing(p95), 2)

    @unittest.skipUnless(shutil.which("c++"), "optional native compiler unavailable")
    def test_native_matches_python(self):
        with tempfile.TemporaryDirectory() as tmp:
            library = str(Path(tmp)/"fast.so")
            subprocess.run(["c++", "-std=c++17", "-shared", "-fPIC", "-O3",
                            "-ffp-contract=off", str(Path(__file__).with_name("phase4_fast.cpp")),
                            "-o", library], check=True)
            for mode, policy in itertools.product(COMPUTE, POLICIES):
                job = (SEEDS[0], "mixed", "prompt-heavy", 8192, "poisson", 32, mode, policy)
                self.assertEqual(execute(job, library), execute(job))
