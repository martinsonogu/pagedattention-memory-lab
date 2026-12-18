"""Versioned trilinear Vidur cost in milliseconds, rounded once at replay."""
from bisect import bisect_right
from functools import lru_cache
import hashlib
import json
from math import ceil, isfinite
from pathlib import Path

GRID = Path(__file__).with_name("phase4_vidur_v1.json")
MS_PER_TICK = 0.001


def _interval(axis, value, name):
    if not axis[0] <= value <= axis[-1]:
        raise ValueError(f"{name}={value} outside Vidur grid [{axis[0]}, {axis[-1]}]")
    i = min(bisect_right(axis, value) - 1, len(axis) - 2)
    return i, (value - axis[i]) / (axis[i + 1] - axis[i])


def _lerp(a, b, t):
    return b if t == 1 else a + (b - a) * t


class LookupCost:
    def __init__(self, path=GRID, ms_per_tick=MS_PER_TICK):
        if not isfinite(ms_per_tick) or ms_per_tick <= 0:
            raise ValueError("ms_per_tick must be finite and positive")
        path = Path(path)
        raw = path.read_bytes()
        self.sha256 = hashlib.sha256(raw).hexdigest()
        if self.sha256 != Path(str(path) + ".sha256").read_text().split()[0]:
            raise ValueError("Vidur grid SHA-256 mismatch")
        data = json.loads(raw)
        self.axes = data["axes"]
        self.values = data["ms"]
        if (data["version"] != 1 or len(self.axes) != 3 or
                any(len(a) < 2 or a != sorted(set(a)) for a in self.axes)):
            raise ValueError("invalid Vidur grid axes or version")
        n, p, c = map(len, self.axes)
        if (len(self.values) != n or any(len(plane) != p for plane in self.values)
                or any(len(row) != c or not all(isfinite(v) and v > 0 for v in row)
                       for plane in self.values for row in plane)):
            raise ValueError("invalid Vidur times")
        self.ms_per_tick = ms_per_tick

    def config(self):
        return dict(model="vidur-v1", sha256=self.sha256, ms_per_tick=self.ms_per_tick)

    def predict_ms(self, generated, prefill_tokens, total_context_tokens):
        a, b, c = self.axes
        i, x = _interval(a, generated, "n_decode")
        j, y = _interval(b, prefill_tokens, "prefill_tokens")
        k, z = _interval(c, total_context_tokens, "total_context_tokens")
        left, right = self.values[i], self.values[i + 1]

        def plane(rows):
            r, s = rows[j], rows[j + 1]
            return _lerp(_lerp(r[k], r[k + 1], z), _lerp(s[k], s[k + 1], z), y)

        return _lerp(plane(left), plane(right), x)

    @lru_cache(maxsize=65536)
    def duration(self, generated, prefill_tokens, total_context_tokens):
        return ceil(self.predict_ms(generated, prefill_tokens, total_context_tokens)
                    / self.ms_per_tick)
