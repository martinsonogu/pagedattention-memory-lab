"""Phase 4 synthetic requests with wall-clock arrival rates and Phase 3 lengths."""
from fractions import Fraction

from phase3_workloads import GeneratorConfig, generate as generate_lengths
from phase4_simulator import Request

# (long-run requests/s, requests per burst, within-burst requests/s)
REGIMES = {"dense": (128, 1, 128), "moderate": (0.05, 1, 0.05), "bursty": (2, 32, 256)}


def generate(*, seed, length_regime, split_regime, arrival_regime, ms_per_tick,
             request_count=200):
    tick = Fraction(str(ms_per_tick))
    if tick <= 0 or arrival_regime not in REGIMES:
        raise ValueError("positive ms_per_tick and a known arrival regime are required")
    rate, size, peak = REGIMES[arrival_regime]
    period = Fraction(size * 1000, 1) / Fraction(str(rate)) / tick
    gap = Fraction(1000, 1) / Fraction(str(peak)) / tick
    config = GeneratorConfig(seed=seed, length_regime=length_regime, split_regime=split_regime,
                             request_count=request_count)
    return [Request(int((i // size) * period + (i % size) * gap), r.prompt, r.output)
            for i, r in enumerate(generate_lengths(config).requests)]
