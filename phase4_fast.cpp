// Optional Phase 4 replay for sorted requests with positive outputs.
// Compile with -ffp-contract=off to match Python's interpolation arithmetic.
#include <algorithm>
#include <cmath>
#include <deque>
#include <vector>

struct Interval { int index; double weight; };

static Interval locate(const int *axis, int size, int x) {
    int i = std::min<int>(size-2, std::upper_bound(axis, axis+size, x)-axis-1);
    return {i, double(x-axis[i]) / (axis[i+1]-axis[i])};
}

static double mix(double a, double b, double t) {
    return t == 1 ? b : a + (b-a)*t;
}

struct Request {
    long long arrival, first, end, admission;
    int length, remaining, admitted;
};

extern "C" int replay(int count, Request *rows, int budget, int fixed, int preempt,
                      int watermark, int block, int cap, const int *shape, const int *axes, const double *grid,
                      double tick_ms, long long *stats) {
    const int *n = axes, *p = n+shape[0], *c = p+shape[1];
    auto allocation = [=](int length) { return fixed ? 2048 : (length+block-1)/block*block; };
    std::deque<int> queue;
    std::vector<int> active, evicted;
    int next = 0, allocated = 0;
    long long tick = 0;
    while (next < count || !queue.empty() || !active.empty()) {
        if (active.empty() && queue.empty())
            tick = std::max(tick, rows[next].arrival);
        while (next < count && rows[next].arrival <= tick)
            queue.push_back(next++);
        int prefill = 0;
        while (!queue.empty()) {
            if (cap && (int)active.size() >= cap) { ++stats[5]; break; }
            int id = queue.front(), length = rows[id].length;
            int need = allocation(length);
            int reserve = active.empty() ? 2048-need :
                          2048-allocation(rows[active.front()].length)+watermark;
            if (prefill+length > 4096) { ++stats[6]; break; }
            if (allocated+need+reserve > budget) {
                ++stats[allocated+need > budget ? 7 : 8];
                break;
            }
            queue.pop_front();
            if (rows[id].admitted++) stats[3] += length;
            else rows[id].admission = tick;
            prefill += length;
            allocated += need;
            active.push_back(id);
        }
        if (active.empty()) return 1;
        stats[0] = std::max(stats[0], (long long)active.size());
        int generated = 0, context = prefill;
        const int eligible = active.size();
        const long long stalls = stats[1];
        evicted.clear();
        for (int i=0; i<(int)active.size(); ++i) {
            auto &r = rows[active[i]];
            int delta = allocation(r.length+1)-allocation(r.length);
            int headroom = 2048-allocation(rows[active.front()].length);
            if (i && allocated+delta+headroom > budget) {
                if (!preempt) {
                    ++stats[1];
                    continue;
                }
                // A single block eviction always covers the growth delta.
                int victim = active.back();
                active.pop_back();
                allocated -= allocation(rows[victim].length);
                evicted.push_back(victim);
                ++stats[2];
                if (i == (int)active.size()) break;
            }
            allocated += delta;
            context += ++r.length;
            if (!r.first) r.first = -1;
            --r.remaining;
            ++generated;
        }
        if (!generated || generated+(int)evicted.size()+stats[1]-stalls != eligible ||
            allocated+2048-allocation(rows[active.front()].length) > budget) return 1;
        if (generated<n[0] || generated>n[shape[0]-1] || prefill<p[0] ||
            prefill>p[shape[1]-1] || context<c[0] || context>c[shape[2]-1]) return 2;
        auto x = locate(n,shape[0],generated), y = locate(p,shape[1],prefill);
        auto z = locate(c,shape[2],context);
        auto plane = [&](int i) {
            auto a = grid + (i*shape[1]+y.index)*shape[2]+z.index;
            auto b = a+shape[2];
            return mix(mix(a[0],a[1],z.weight), mix(b[0],b[1],z.weight), y.weight);
        };
        tick += (long long)std::ceil(mix(plane(x.index),plane(x.index+1),x.weight)/tick_ms);
        for (int id : evicted) queue.push_front(id);
        int kept = 0;
        for (int id : active) {
            auto &r = rows[id];
            if (r.first == -1) r.first = tick;
            if (!r.remaining) {
                r.end = tick;
                allocated -= allocation(r.length);
            } else active[kept++] = id;
        }
        active.resize(kept);
    }
    stats[4] = tick;
    return 0;
}
