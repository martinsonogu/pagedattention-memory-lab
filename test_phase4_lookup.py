import csv
import hashlib
import json
import math
from pathlib import Path
import tempfile
import unittest

from phase3_workloads import GeneratorConfig, generate as original
from phase4_lookup import GRID, LookupCost
from phase4_pilot import COMPUTE
from phase4_simulator import Request, simulate
from phase4_synthetic import REGIMES, generate


class LookupTests(unittest.TestCase):
    def test_multilinear_and_ceiling(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "test.json"
            axes = [[1, 5], [0, 10], [2, 12]]

            def f(n, p, c):
                return 1 + n * p * c / 16

            values = [[[f(n, p, c) for c in axes[2]] for p in axes[1]] for n in axes[0]]
            path.write_text(json.dumps(dict(version=1, axes=axes, ms=values)))
            digest = hashlib.sha256(path.read_bytes()).hexdigest()
            Path(str(path) + ".sha256").write_text(digest)
            cost = LookupCost(path, ms_per_tick=1)
            for point in [(1, 0, 2), (5, 10, 12), (2, 3, 7)]:
                self.assertAlmostEqual(cost.predict_ms(*point), f(*point))
                self.assertEqual(cost.duration(*point), math.ceil(f(*point)))
            path.write_text("{}")
            with self.assertRaisesRegex(ValueError, "SHA-256"):
                LookupCost(path)

    def test_outside_grid_raises(self):
        cost = COMPUTE["batch"]
        for point in [(0, 0, 1), (257, 0, 1), (1, -1, 1), (1, 32769, 1),
                      (1, 0, -1), (1, 0, 500001)]:
            with self.assertRaisesRegex(ValueError, "outside Vidur grid"):
                cost.duration(*point)
        with self.assertRaisesRegex(ValueError, "n_decode=257"):
            simulate([Request(0, 1, 1)] * 257, "paged", step_cost=cost)

    def test_base_and_replay(self):
        cost = COMPUTE["batch"]
        self.assertEqual(cost.duration(1, 0, 512), 12342)
        self.assertEqual(cost.duration(1, 0, 2048), 12366)
        args = [Request(0, 510, 2)]
        result = simulate(args, "fixed", step_cost=cost)
        self.assertEqual(result["metrics"]["makespan"], cost.duration(1, 510, 1021) + 12342)
        self.assertEqual(result["config"]["step_cost"]["sha256"], cost.sha256)
        self.assertEqual(simulate(args, "fixed")["metrics"]["makespan"], 2)

    def test_held_out_predictions(self):
        cost = COMPUTE["batch"]
        counts = [0, 0, 0]
        seen = set()
        with GRID.with_name("phase4_heldout_v1.csv").open() as stream:
            for row in csv.DictReader(stream):
                point = tuple(int(row[k]) for k in ("n_decode", "prefill_tokens",
                                                    "total_context_tokens"))
                self.assertNotIn(point, seen)
                seen.add(point)
                self.assertFalse(all(x in axis for x, axis in zip(point, cost.axes)))
                counts[(point[0] > 8) + (point[0] > 64)] += 1
                self.assertEqual(cost.duration(*point), int(row["ticks"]))
                self.assertAlmostEqual(cost.predict_ms(*point), float(row["interpolated_ms"]))
                self.assertGreater(float(row["vidur_ms"]), 0)
        self.assertEqual(counts, [900] * 3)


class SyntheticTests(unittest.TestCase):
    def test_rates_and_length_pairing(self):
        config = dict(seed=42, length_regime="mixed", split_regime="generation-heavy",
                      request_count=34)
        base = original(GeneratorConfig(**config)).requests
        for regime, expected in {"dense": (7812, 250000), "moderate": (20000000, 640000000),
                                 "bursty": (3906, 16000000)}.items():
            requests = generate(**config, arrival_regime=regime, ms_per_tick=0.001)
            self.assertEqual(requests[0].arrival, 0)
            self.assertEqual((requests[1].arrival, requests[32].arrival), expected)
            self.assertEqual([(r.prompt, r.output) for r in requests],
                             [(r.prompt, r.output) for r in base])
            scaled = generate(**config, arrival_regime=regime, ms_per_tick=1)
            self.assertEqual([r.arrival for r in scaled], [r.arrival // 1000 for r in requests])

    def test_invalid_tick(self):
        for regime in REGIMES:
            with self.assertRaises(ValueError):
                generate(seed=1, length_regime="short", split_regime="prompt-heavy",
                         arrival_regime=regime, ms_per_tick=0)
