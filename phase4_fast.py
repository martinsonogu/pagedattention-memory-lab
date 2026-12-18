"""Optional native implementation of the fixed Phase 4 pilot grid."""
import ctypes as ct
from functools import lru_cache

I, L, D = ct.c_int, ct.c_longlong, ct.c_double


class Row(ct.Structure):
    _fields_ = [("arrival", L), ("first", L), ("end", L),
                ("length", I), ("remaining", I), ("admitted", I)]


@lru_cache
def setup(path, cost):
    fn = ct.CDLL(path).replay
    fn.argtypes = [I, ct.POINTER(Row), I, I, I, I, ct.POINTER(I), ct.POINTER(I),
                   ct.POINTER(D), D, ct.POINTER(L)]
    axes = sum(cost.axes, [])
    values = [v for plane in cost.values for row in plane for v in row]
    return (fn, (I * 3)(*map(len, cost.axes)), (I * len(axes))(*axes),
            (D * len(values))(*values))


def replay(path, requests, cost, budget, spec, watermark):
    if budget < 2048 or any(r.output <= 0 or r.prompt < 1 or r.prompt+r.output > 2048
                            for r in requests):
        raise ValueError("unsupported pilot workload")
    fn, shape, axes, grid = setup(path, cost)
    rows = (Row * len(requests))(*(Row(r.arrival, 0, 0, r.prompt, r.output, 0)
                                   for r in requests))
    stats = (L * 5)()
    status = fn(len(rows), rows, budget, spec["strategy"] == "fixed",
                spec.get("preemption") == "recompute", watermark,
                shape, axes, grid, cost.ms_per_tick, stats)
    if status:
        raise ValueError("batch outside Vidur grid" if status == 2 else "no progress")
    return ([(r.end-r.arrival, r.first-r.arrival) for r in rows], tuple(stats))
