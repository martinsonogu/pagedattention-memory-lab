"""Phase 4 replay: the Phase 3 scheduler plus optional serving policies.

With default arguments (watermark=0, preemption=None, step_cost=None) this
module reproduces phase3_simulator.simulate exactly; the Phase 3 file is left
unchanged so the frozen Study 1 remains reproducible.

Additions, all opt-in:
  watermark   Admission requires `watermark` free slots beyond allocation and
              oldest-request protection (waived when nothing is resident, so a
              lone request can always be admitted). Models vLLM-style
              admission control.
  preemption  "recompute": when a non-oldest resident cannot grow, evict the
              youngest resident (possibly itself) until the growth fits.
              Evicted requests rejoin the HEAD of the queue, oldest first, and
              are re-admitted with their current length as a new prompt, so
              recomputation is charged through step_cost's prefill term.
  max_num_seqs caps resident requests before FIFO admission.
  max_batched_tokens limits FIFO prefill work including recomputation.
  step_cost   LookupCost interpolates the versioned Vidur grid. Alternatively,
              StepCost(base, decode_num, decode_den, prefill_num, prefill_den,
                       context_num=0, context_den=1):
              an iteration takes base + ceil(n_generated*decode_num/decode_den)
              + ceil(prefill_tokens*prefill_num/prefill_den)
              + ceil(total_context_tokens*context_num/context_den) ticks.
              Context sums post-growth lengths of successful decoders plus prefill.
              prefill_tokens counts tokens admitted (including recomputation)
              at the start of that iteration. None means every iteration takes
              one tick and prefill is free, as in Phase 3.

Ticks remain abstract simulator time, not GPU execution time.
"""

from collections import deque
from dataclasses import dataclass

from phase4_lookup import LookupCost
from phase3_simulator import Request, _Execution, _PublicRequest, _Resident, _failure, _integer, _p95, rounded

__all__ = ["Request", "StepCost", "LookupCost", "rounded", "simulate"]


@dataclass(frozen=True)
class StepCost:
    base: int = 1
    decode_num: int = 0
    decode_den: int = 1
    prefill_num: int = 0
    prefill_den: int = 1
    context_num: int = 0
    context_den: int = 1

    def __post_init__(self):
        _integer("base", self.base, 1)
        _integer("decode_num", self.decode_num)
        _integer("decode_den", self.decode_den, 1)
        _integer("prefill_num", self.prefill_num)
        _integer("prefill_den", self.prefill_den, 1)
        _integer("context_num", self.context_num)
        _integer("context_den", self.context_den, 1)

    def duration(self, generated, prefill_tokens, total_context_tokens=0):
        ceil = lambda a, b: -(-a // b)
        return (self.base + ceil(generated * self.decode_num, self.decode_den)
                + ceil(prefill_tokens * self.prefill_num, self.prefill_den)
                + ceil(total_context_tokens * self.context_num, self.context_den))


def simulate(requests, strategy, budget=32768, maximum=2048,
             block_size=16, compute_budget=None, trace=False, *,
             watermark=0, preemption=None, step_cost=None, max_batched_tokens=None,
             max_num_seqs=None):
    if strategy not in ("fixed", "paged"):
        raise ValueError("strategy must be fixed or paged")
    _integer("budget", budget, 1)
    _integer("maximum", maximum, 1)
    _integer("block_size", block_size)
    if strategy == "paged" and block_size not in (8, 16, 32):
        raise ValueError("paged block_size must be 8, 16, or 32")
    if max_num_seqs is not None:
        _integer("max_num_seqs", max_num_seqs, 1)
    if max_batched_tokens is not None:
        _integer("max_batched_tokens", max_batched_tokens, 1)
    if compute_budget is not None:
        _integer("compute_budget", compute_budget, 1)
    if type(trace) is not bool:
        raise ValueError("trace must be bool")
    _integer("watermark", watermark)
    if preemption not in (None, "recompute"):
        raise ValueError("preemption must be None or 'recompute'")
    if step_cost is not None and not isinstance(step_cost, (StepCost, LookupCost)):
        raise ValueError("step_cost must be a StepCost, LookupCost or None")
    reserve = maximum if strategy == "fixed" else rounded(maximum, block_size)
    if budget < reserve:
        raise ValueError("budget cannot protect one worst-case request")
    requests = tuple(requests)
    for request in requests:
        if not isinstance(request, Request):
            raise ValueError("requests must contain Request instances")
        _integer("arrival", request.arrival)
        _integer("prompt", request.prompt, 1)
        _integer("output", request.output)
        if request.prompt + request.output > maximum:
            raise ValueError("request exceeds maximum")
    public = [_PublicRequest(i, r.arrival, r.prompt) for i, r in enumerate(requests)]
    return _replay(public, _Execution(requests), strategy, budget, maximum, block_size,
                   compute_budget, reserve, trace, watermark, preemption, step_cost, max_batched_tokens, max_num_seqs)


def _replay(public, execution, strategy, budget, maximum, block_size,
            compute_budget, reserve, tracing, watermark, preemption, step_cost, max_batched_tokens, max_num_seqs):
    pending = deque(sorted(public, key=lambda r: (r.arrival, r.request_id)))
    queue = deque()
    active = {}  # Insertion order is admission order.
    records = [dict(request_id=r.request_id, arrival=r.arrival, prompt=r.prompt,
                    admission=None, completion=None, first_token=None,
                    generated_tokens=0, physical_capacity_stalls=0,
                    protected_headroom_stalls=0, compute_deferrals=0,
                    preemptions=0, recomputed_tokens=0, requeue_waiting_ticks=0)
               for r in public]
    requeued_at = {}
    events = []
    total_allocated = total_used = 0
    tick = peak_allocated = peak_used = peak_active = 0
    allocated_ticks = used_ticks = headroom_ticks = eligible_ticks = queue_ticks = 0
    steps = prefill_tokens_total = preempted_ticks = 0
    sequence_blocks = prefill_blocks = 0
    blocked = {"physical_capacity": 0, "protected_headroom": 0}

    def allocation(length):
        return maximum if strategy == "fixed" else rounded(length, block_size)

    def memory():
        oldest = next(iter(active), None)
        headroom = reserve - active[oldest].allocated if oldest is not None else 0
        return total_allocated, total_used, headroom, oldest

    def snapshot(event, request_id=None, **details):
        nonlocal peak_allocated, peak_used, peak_active
        allocated, used, headroom, oldest = memory()
        if not (0 <= used <= allocated and 0 <= headroom and allocated + headroom <= budget):
            raise RuntimeError("memory/protection invariant violated")
        if event in ("admit", "generate"):
            state = active[request_id]
            if not 1 <= state.length <= maximum or state.allocated != allocation(state.length):
                raise RuntimeError("resident allocation invariant violated")
        peak_allocated = max(peak_allocated, allocated)
        peak_used = max(peak_used, used)
        peak_active = max(peak_active, len(active))
        if tracing:
            if (allocated != sum(s.allocated for s in active.values()) or
                    used != sum(s.length for s in active.values())):
                raise RuntimeError("incremental memory totals disagree with residents")
            events.append(dict(tick=tick, event=event, request_id=request_id,
                               allocated_slots=allocated, used_slots=used,
                               protected_headroom=headroom, oldest_id=oldest,
                               active_ids=tuple(active), queued_ids=tuple(r.request_id for r in queue),
                               residents=tuple((i, s.length, s.allocated) for i, s in active.items()),
                               **details))

    def release(request_id, prompt_only=False):
        nonlocal total_allocated, total_used
        state = active.pop(request_id)
        total_allocated -= state.allocated
        total_used -= state.length
        records[request_id]["completion"] = tick
        snapshot("complete", request_id, released_slots=state.allocated, prompt_only=prompt_only)

    def preempt(victim, evicted):
        nonlocal total_allocated, total_used
        state = active.pop(victim)
        total_allocated -= state.allocated
        total_used -= state.length
        records[victim]["preemptions"] += 1
        evicted.append((victim, state.length))
        snapshot("preempt", victim, released_slots=state.allocated)

    while pending or queue or active:
        if not active and not queue and pending:
            tick = max(tick, pending[0].arrival)
        while pending and pending[0].arrival <= tick:
            request = pending.popleft()
            queue.append(request)
            queue_ticks += tick - request.arrival  # Nonzero only with multi-tick steps.
            if tracing:
                snapshot("arrival", request.request_id)
        prefill_tokens = 0
        while queue:
            if max_num_seqs is not None and len(active) >= max_num_seqs:
                sequence_blocks += 1
                if tracing:
                    snapshot("admission_blocked", queue[0].request_id, reason="max_num_seqs")
                break
            candidate = queue[0]
            if max_batched_tokens is not None:
                if candidate.prompt > max_batched_tokens:
                    raise ValueError("prompt or recomputation exceeds max_batched_tokens")
                if prefill_tokens + candidate.prompt > max_batched_tokens:
                    prefill_blocks += 1
                    break
            required = allocation(candidate.prompt)
            allocated, _, headroom, oldest = memory()
            prospective_headroom = headroom if oldest is not None else reserve - required
            margin = watermark if oldest is not None else 0
            reason = _failure(allocated + required, prospective_headroom + margin, budget)
            if reason:
                blocked[reason] += 1
                if tracing:
                    snapshot("admission_blocked", candidate.request_id, reason=reason)
                break
            queue.popleft()
            active[candidate.request_id] = _Resident(candidate.prompt, required)
            total_allocated += required
            total_used += candidate.prompt
            prefill_tokens += candidate.prompt
            record = records[candidate.request_id]
            if candidate.request_id in requeued_at:
                record["requeue_waiting_ticks"] += tick - requeued_at.pop(candidate.request_id)
                record["recomputed_tokens"] += candidate.prompt
            else:
                record["admission"] = tick
            snapshot("admit", candidate.request_id)
            if execution.prefill(candidate.request_id):
                release(candidate.request_id, prompt_only=True)

        eligible = tuple(active)
        if not eligible and (not queue or not prefill_tokens):
            if queue:
                raise RuntimeError("feasible queue cannot remain blocked with no active request")
            continue
        if tracing:
            snapshot("tick_begin", eligible_ids=eligible)
        generated = 0
        context = prefill_tokens
        finished = []
        outcomes = {}
        evicted = []
        for request_id in eligible:
            record = records[request_id]
            if request_id not in active:  # Evicted earlier in this iteration.
                outcomes[request_id] = "preempted"
                continue
            if compute_budget is not None and generated == compute_budget:
                record["compute_deferrals"] += 1
                outcomes[request_id] = "compute_deferred"
                continue
            state = active[request_id]
            required = (maximum if strategy == "fixed" else
                        state.allocated + (block_size if state.length == state.allocated else 0))
            delta = required - state.allocated
            while True:
                allocated, _, headroom, oldest = memory()
                prospective_headroom = reserve - required if request_id == oldest else headroom
                reason = _failure(allocated + delta, prospective_headroom, budget)
                if not reason or preemption is None or request_id == oldest:
                    break
                victim = next(reversed(active))  # Youngest resident, possibly the requester.
                preempt(victim, evicted)
                if victim == request_id:
                    break
            if request_id not in active:
                outcomes[request_id] = "preempted"
                continue
            if reason:
                record[f"{reason}_stalls"] += 1
                outcomes[request_id] = reason
                if tracing:
                    snapshot("growth_stalled", request_id, reason=reason)
                continue
            state.length += 1
            state.allocated = required
            total_allocated += delta
            total_used += 1
            generated += 1
            context += state.length
            record["generated_tokens"] += 1
            outcomes[request_id] = "generated"
            snapshot("generate", request_id)
            if execution.generate(request_id):
                finished.append(request_id)

        if (eligible and outcomes[eligible[0]] != "generated") or len(outcomes) != len(eligible):
            raise RuntimeError("progress/accounting invariant violated")
        duration = 1 if step_cost is None else step_cost.duration(
            generated, prefill_tokens, context)
        steps += 1
        prefill_tokens_total += prefill_tokens
        preempted_ticks += sum(v == "preempted" for v in outcomes.values())
        eligible_ticks += len(eligible)
        queue_ticks += len(queue) * duration
        allocated, used, headroom, _ = memory()
        allocated_ticks += allocated * duration
        used_ticks += used * duration
        headroom_ticks += headroom * duration
        for request_id, outcome in outcomes.items():
            if outcome == "generated" and records[request_id]["first_token"] is None:
                records[request_id]["first_token"] = tick + duration
        if tracing:
            snapshot("tick_end", eligible_ids=eligible, outcomes=tuple(outcomes.items()),
                     duration=duration)
        tick += duration
        # Evicted requests rejoin the queue head, oldest first, at the step end.
        for victim, length in sorted(evicted, key=lambda item: list(eligible).index(item[0]),
                                     reverse=True):
            queue.appendleft(_PublicRequest(victim, records[victim]["arrival"], length))
            requeued_at[victim] = tick
        for request_id in finished:
            release(request_id)

    waits, latencies = [], []
    for record in records:
        if record["admission"] is None or record["completion"] is None:
            raise RuntimeError("request was not drained")
        record["waiting_ticks"] = record["admission"] - record["arrival"]
        record["latency_ticks"] = record["completion"] - record["arrival"]
        waits.append(record["waiting_ticks"])
        latencies.append(record["latency_ticks"])
    total = lambda name: sum(r[name] for r in records)
    generated = total("generated_tokens")
    physical = total("physical_capacity_stalls")
    protected = total("protected_headroom_stalls")
    deferred = total("compute_deferrals")
    requeue_wait = total("requeue_waiting_ticks")
    if (eligible_ticks != generated + physical + protected + deferred + preempted_ticks or
            queue_ticks != sum(waits) + requeue_wait):
        raise RuntimeError("aggregate accounting invariant violated")
    metrics = dict(admitted_requests=len(records), completed_requests=len(records), makespan=tick,
                   mean_latency_ticks=sum(latencies) / len(records) if records else 0,
                   p95_latency_ticks=_p95(latencies),
                   mean_progressing_requests=generated / tick if tick else 0,
                   total_waiting_ticks=sum(waits),
                   mean_waiting_ticks=sum(waits) / len(records) if records else 0,
                   p95_waiting_ticks=_p95(waits), generated_tokens=generated,
                   eligible_request_ticks=eligible_ticks,
                   physical_capacity_stalls=physical, protected_headroom_stalls=protected,
                   growth_stall_request_ticks=physical + protected, compute_deferrals=deferred,
                   admission_blocked_sequence_ticks=sequence_blocks,
                   admission_blocked_prefill_ticks=prefill_blocks,
                   admission_blocked_physical_ticks=blocked["physical_capacity"],
                   admission_blocked_protection_ticks=blocked["protected_headroom"],
                   queue_request_ticks=queue_ticks, peak_active_requests=peak_active,
                   allocated_slot_ticks=allocated_ticks, used_slot_ticks=used_ticks,
                   protected_headroom_slot_ticks=headroom_ticks,
                   unused_allocated_slot_ticks=allocated_ticks - used_ticks,
                   peak_allocated_slots=peak_allocated, peak_used_slots=peak_used,
                   peak_occupancy=peak_allocated / budget, peak_live_occupancy=peak_used / budget,
                   final_allocated_slots=0, final_used_slots=0, final_protected_headroom=0,
                   steps=steps, preemptions=total("preemptions"), preempted_request_steps=preempted_ticks,
                   recomputed_tokens=total("recomputed_tokens"), prefill_tokens=prefill_tokens_total,
                   requeue_waiting_ticks=requeue_wait,
                   mean_ttft_ticks=sum(r["first_token"] - r["arrival"] for r in records
                                       if r["first_token"] is not None) /
                                   max(1, sum(r["first_token"] is not None for r in records)))
    return dict(config=dict(strategy=strategy, budget=budget, maximum=maximum,
                            block_size=block_size if strategy == "paged" else 0,
                            compute_budget=compute_budget, watermark=watermark,
                            preemption=preemption, max_batched_tokens=max_batched_tokens,
                            max_num_seqs=max_num_seqs,
                            step_cost=(step_cost.config() if isinstance(step_cost, LookupCost) else
                                       None if step_cost is None else vars(step_cost).copy())),
                metrics=metrics, requests=records, trace=events)
