import itertools
import unittest

import phase3_simulator
from phase3_workloads import GeneratorConfig, generate
from phase4_simulator import Request, StepCost, simulate

ALLOCATORS = [("fixed", 0), ("paged", 8), ("paged", 16), ("paged", 32)]


def workload(length="long", split="generation-heavy", arrival="dense", seed=20261117, count=60):
    return generate(GeneratorConfig(seed=seed, length_regime=length, split_regime=split,
                                    arrival_regime=arrival, request_count=count)).to_simulator_requests()


class EquivalenceTests(unittest.TestCase):
    """Default Phase 4 settings must reproduce the frozen Phase 3 simulator exactly."""

    def test_defaults_match_phase3(self):
        cases = itertools.product(("short", "long", "mixed"), ("generation-heavy", "prompt-heavy"),
                                  ("dense", "bursty"))
        for length, split, arrival in cases:
            requests = workload(length, split, arrival)
            for budget, compute, (strategy, block) in itertools.product(
                    (2048, 8192, 32768), (None, 8), ALLOCATORS):
                old = phase3_simulator.simulate(requests, strategy, budget=budget,
                                                block_size=block, compute_budget=compute)
                new = simulate(requests, strategy, budget=budget, block_size=block,
                               compute_budget=compute)
                for key, value in old["metrics"].items():
                    self.assertEqual(new["metrics"][key], value, (length, split, arrival, budget,
                                                                 compute, strategy, block, key))
                for a, b in zip(old["requests"], new["requests"]):
                    self.assertEqual({k: b[k] for k in a}, a)

    def test_zero_step_cost_matches_default(self):
        requests = workload("medium", count=40)
        a = simulate(requests, "paged", budget=8192, block_size=16)
        b = simulate(requests, "paged", budget=8192, block_size=16, step_cost=StepCost())
        self.assertEqual(a["metrics"], b["metrics"])


class ContextCostTests(unittest.TestCase):
    def test_zero_context_preserves_nonunit_cost(self):
        cost = StepCost(4, 1, 2, 1, 64)
        self.assertEqual(cost.duration(3, 65), 8)
        self.assertEqual(cost.duration(3, 65, 500000), 8)
        requests = [Request(0, 40, 3), Request(1, 25, 2)]
        old = simulate(requests, "paged", trace=True, step_cost=cost)
        zero = simulate(requests, "paged", trace=True, step_cost=StepCost(4, 1, 2, 1, 64, 0, 7))
        for field in ("metrics", "trace", "requests"):
            self.assertEqual(old[field], zero[field])

    def test_context_includes_prefill_and_progressing_lengths(self):
        cost = StepCost(context_num=1)
        result = simulate([Request(0, 4, 3), Request(0, 2, 2)], "paged",
                          trace=True, step_cost=cost)
        steps = [(e["used_slots"], e["duration"]) for e in result["trace"]
                 if e["event"] == "tick_end"]
        self.assertEqual(steps, [(8, 15), (10, 11), (7, 8)])
        self.assertEqual(result["metrics"]["makespan"], 34)

    def test_stalled_resident_excluded(self):
        for prompt in (8, 16):
            result = simulate([Request(0, 1, 3), Request(0, prompt, 1)], "paged",
                              budget=24 + prompt, maximum=24, block_size=8,
                              trace=True, step_cost=StepCost(context_num=1))
            steps = [e for e in result["trace"] if e["event"] == "tick_end"]
            self.assertEqual(steps[1]["duration"], 4)
            self.assertEqual(result["metrics"]["growth_stall_request_ticks"], 3)

    def test_recomputation_cannot_exceed_cap(self):
        rows = [Request(0, 1, 4), Request(0, 7, 2)]
        with self.assertRaisesRegex(ValueError, "recomputation"):
            simulate(rows, "paged", budget=24, maximum=16, block_size=8,
                     preemption="recompute", max_batched_tokens=7)

    def test_prefill_fifo(self):
        rows = [Request(0, n, 1) for n in (3, 2, 1)]
        result = simulate(rows, "fixed", max_batched_tokens=4)
        self.assertEqual([r["admission"] for r in result["requests"]], [0, 1, 1])
        for cap in (0, True, 2):
            with self.assertRaises(ValueError):
                simulate(rows, "fixed", max_batched_tokens=cap)

    def test_context_rounding_and_validation(self):
        cost = StepCost(context_num=1, context_den=3)
        self.assertEqual([cost.duration(1, 0, n) for n in (0, 1, 3, 4)], [1, 2, 2, 3])
        for bad in (dict(context_num=-1), dict(context_den=0), dict(context_num=True)):
            with self.assertRaises(ValueError):
                StepCost(**bad)


class PolicyTests(unittest.TestCase):
    def check(self, result, requests):
        m = result["metrics"]
        self.assertEqual(m["completed_requests"], len(requests))
        self.assertEqual(m["generated_tokens"], sum(r.output for r in requests))
        self.assertEqual(m["eligible_request_ticks"], m["generated_tokens"] + m["growth_stall_request_ticks"]
                         + m["compute_deferrals"] + m["preempted_request_steps"])
        self.assertEqual(m["queue_request_ticks"], m["total_waiting_ticks"] + m["requeue_waiting_ticks"])
        for r in result["requests"]:
            self.assertLessEqual(r["arrival"], r["admission"])
            self.assertLess(r["admission"], r["first_token"])
            self.assertLessEqual(r["first_token"], r["completion"])

    def test_preemption_removes_growth_stalls_and_conserves(self):
        requests = workload("long", count=60)
        for block, compute, cost in itertools.product((8, 16, 32), (None, 8),
                                                      (None, StepCost(1, 1, 8, 1, 256))):
            result = simulate(requests, "paged", budget=8192, block_size=block, compute_budget=compute,
                              trace=True, preemption="recompute", step_cost=cost)
            self.check(result, requests)
            self.assertEqual(result["metrics"]["growth_stall_request_ticks"], 0)
            self.assertGreater(result["metrics"]["preemptions"], 0)
            self.assertEqual(result["metrics"]["recomputed_tokens"] > 0,
                             result["metrics"]["preemptions"] > 0)

    def test_preempted_request_rejoins_queue_head(self):
        # Under dense arrivals new requests are queued; an evicted request must
        # still be the next one admitted, ahead of every never-admitted request.
        requests = workload("long", count=60)
        result = simulate(requests, "paged", budget=8192, block_size=16, trace=True,
                          preemption="recompute")
        self.check(result, requests)
        trace = result["trace"]
        evicted, checked = set(), 0
        for i, event in enumerate(trace):
            if event["event"] == "preempt":
                evicted.add(event["request_id"])
                # The victim is never the oldest resident at eviction time.
                self.assertNotEqual(event["request_id"], trace[i - 1]["oldest_id"])
                rest = trace[i + 1:]
                j = next((k for k, e in enumerate(rest) if e["event"] == "admit"), None)
                if j is not None:
                    victims = evicted | {e["request_id"] for e in rest[:j] if e["event"] == "preempt"}
                    self.assertIn(rest[j]["request_id"], victims)
                    checked += 1
        self.assertGreater(checked, 0)

    def test_watermark_limits_concurrency_and_conserves(self):
        requests = workload("long", count=60)
        base = simulate(requests, "paged", budget=16384, block_size=16)
        marked = simulate(requests, "paged", budget=16384, block_size=16, watermark=4096)
        self.check(marked, requests)
        self.assertLess(marked["metrics"]["peak_active_requests"], base["metrics"]["peak_active_requests"])

    def test_watermark_never_blocks_empty_system(self):
        requests = [Request(0, 2000, 10), Request(5, 2000, 10)]
        result = simulate(requests, "paged", budget=2048, block_size=16, watermark=10**6)
        self.check(result, requests)

    def test_step_cost_scales_time_and_slot_ticks(self):
        requests = workload("short", count=30)
        one = simulate(requests, "fixed", budget=8192)
        two = simulate(requests, "fixed", budget=8192, step_cost=StepCost(base=2))
        self.assertEqual(two["metrics"]["used_slot_ticks"], 2 * one["metrics"]["used_slot_ticks"])
        self.check(two, requests)

    def test_fixed_with_preemption_is_unchanged(self):
        # Fixed reservation never fails growth, so preemption must never fire.
        requests = workload("mixed", count=60)
        a = simulate(requests, "fixed", budget=8192)
        b = simulate(requests, "fixed", budget=8192, preemption="recompute")
        self.assertEqual(b["metrics"]["preemptions"], 0)
        self.assertEqual(a["metrics"]["mean_latency_ticks"], b["metrics"]["mean_latency_ticks"])


if __name__ == "__main__":
    unittest.main()
