"""Build length-only Phase 4 workloads from local ShareGPT and Azure files."""

import argparse
import csv
import hashlib
import json
import os
import random
import re
import sys
from dataclasses import asdict
from datetime import datetime
from fractions import Fraction
from pathlib import Path

from phase4_simulator import Request

MAXIMUM = 2048
SCHEMA = "phase4-traces-v1"


def _canonical(value):
    return (json.dumps(value, sort_keys=True, separators=(",", ":"),
                       ensure_ascii=True, allow_nan=False) + "\n").encode()


def _digest(path):
    with Path(path).open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


LLAMA3_VOCAB_SHA256 = "81829a645c7a8bc93954b59ad94b6da0a0213b231d17846dd991cff80efdc09a"


def _counter(tokenizer_json, allow_fallback):
    path = tokenizer_json or os.environ.get("LLAMA3_TOKENIZER_JSON")
    if not path:
        if not allow_fallback:
            raise ValueError("Llama-3 tokenizer required unless --allow-fallback is passed")
        pattern = re.compile(r"\w+|[^\w\s]")
        return lambda text: len(pattern.findall(text)), {"name": "unicode-word-punctuation-v1"}
    import tokenizers

    tokenizer = tokenizers.Tokenizer.from_file(str(path))
    vocab = tokenizer.get_vocab(with_added_tokens=False)
    digest = hashlib.sha256(json.dumps(vocab, sort_keys=True).encode()).hexdigest()
    if digest != LLAMA3_VOCAB_SHA256 or tokenizer.token_to_id("<|begin_of_text|>") != 128000:
        raise ValueError("expected Llama-3 tokenizer vocabulary")
    tokenizer.no_padding()
    tokenizer.no_truncation()

    def count(text):
        return len(tokenizer.encode(text, add_special_tokens=False).ids)

    return count, {"name": "tokenizers-json", "version": tokenizers.__version__,
                   "sha256": _digest(path)}


def _lengths(path, count_tokens):
    with Path(path).open(encoding="utf-8-sig") as stream:
        rows = json.load(stream)
    if not isinstance(rows, list):
        raise ValueError("expected a ShareGPT JSON array")
    pairs = []
    dropped = invalid = 0
    for row in rows:
        turns = row.get("conversations") if isinstance(row, dict) else None
        if (not isinstance(turns, list) or len(turns) < 2 or
                not all(isinstance(turn, dict) and turn.get("from") == role
                        and isinstance(turn.get("value"), str) and turn["value"].strip()
                        for turn, role in zip(turns, ("human", "gpt")))):
            invalid += 1
            continue
        prompt, output = (count_tokens(turn["value"]) for turn in turns[:2])
        if min(prompt, output) < 1:
            invalid += 1
        elif prompt + output > MAXIMUM:
            dropped += 1
        else:
            pairs.append((prompt, output))
    return pairs, dict(rows=len(rows), eligible=len(pairs), dropped_over_limit=dropped,
                       dropped_share=dropped / len(rows) if rows else 0,
                       invalid=invalid)


def _timestamp_ns(value):
    # datetime.fromisoformat alone would discard Azure's seventh fractional digit.
    whole, _, fraction = value.strip().partition(".")
    if not re.fullmatch(r"[0-9]{0,9}", fraction):
        raise ValueError("invalid Azure fractional seconds")
    delta = datetime.strptime(whole, "%Y-%m-%d %H:%M:%S") - datetime(1970, 1, 1)
    return (delta.days * 86400 + delta.seconds) * 10**9 + int(fraction.ljust(9, "0"))


def _arrivals(path):
    with Path(path).open(encoding="utf-8-sig", newline="") as stream:
        rows = csv.DictReader(stream)
        if "TIMESTAMP" not in (rows.fieldnames or []):
            raise ValueError("missing Azure TIMESTAMP column")
        return sorted(_timestamp_ns(row["TIMESTAMP"] or "") for row in rows)


def build(sharegpt, azure, *, seed, count, ms_per_tick, tokenizer_json=None,
          allow_fallback=False, load_scale=1):
    """Return a simulator Request list and its reproducibility manifest."""
    if type(seed) is not int or type(count) is not int or count < 1:
        raise ValueError("expected an integer seed and a positive integer count")
    tick = Fraction(str(ms_per_tick))
    if tick <= 0:
        raise ValueError("ms_per_tick must be positive")
    scale = Fraction(str(load_scale))
    if scale <= 0:
        raise ValueError("load_scale must be positive")
    counter, tokenizer = _counter(tokenizer_json, allow_fallback)
    pairs, stats = _lengths(sharegpt, counter)
    if len(pairs) < count:
        raise ValueError(f"insufficient ShareGPT requests for count={count}: {stats}")
    times = _arrivals(azure)
    if len(times) < count:
        raise ValueError(f"only {len(times)} Azure arrivals for count={count}")
    sample = random.Random(f"{SCHEMA}:lengths:{seed}").sample(pairs, count)
    start = random.Random(f"{SCHEMA}:arrivals:{seed}").randrange(len(times) - count + 1)
    requests = []
    for i, (prompt, output) in enumerate(sample):
        elapsed = times[start + i] - times[start]
        arrival = elapsed // (10**6 * tick * scale)
        requests.append(Request(arrival, prompt, output))
    manifest = dict(seed=seed, count=count, maximum=MAXIMUM, ms_per_tick=str(tick),
                    allow_fallback=allow_fallback, load_scale=str(scale),
                    tokenizer=tokenizer, python=sys.version.split()[0],
                    sharegpt=dict(stats, sha256=_digest(sharegpt)),
                    azure=dict(rows=len(times), start=start, sha256=_digest(azure)))
    return requests, manifest


def save(path, requests, manifest):
    payload = dict(schema_version=SCHEMA, manifest=manifest,
                   requests=[asdict(r) for r in requests])
    checksum = hashlib.sha256(_canonical(payload)).hexdigest()
    with Path(path).open("xb") as stream:
        stream.write(_canonical(dict(payload, sha256=checksum)))
    return checksum


def load(path):
    """Verify the embedded Phase 3-style digest before constructing requests."""
    payload = json.loads(Path(path).read_bytes())
    checksum = payload.pop("sha256", None)
    if checksum != hashlib.sha256(_canonical(payload)).hexdigest():
        raise ValueError("workload SHA-256 mismatch")
    if payload.get("schema_version") != SCHEMA:
        raise ValueError("unsupported workload schema")
    return [Request(**row) for row in payload["requests"]], payload["manifest"]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("sharegpt")
    parser.add_argument("azure")
    parser.add_argument("output")
    parser.add_argument("--seed", required=True, type=int)
    parser.add_argument("--count", required=True, type=int)
    parser.add_argument("--ms-per-tick", required=True)
    parser.add_argument("--tokenizer-json", help="local Llama-3 tokenizer.json")
    parser.add_argument("--allow-fallback", action="store_true")
    parser.add_argument("--load-scale", default="1", help="positive arrival rate multiplier")
    args = parser.parse_args()
    requests, manifest = build(args.sharegpt, args.azure, seed=args.seed, count=args.count,
                               ms_per_tick=args.ms_per_tick, tokenizer_json=args.tokenizer_json,
                               allow_fallback=args.allow_fallback, load_scale=args.load_scale)
    checksum = save(args.output, requests, manifest)
    print(json.dumps(dict(manifest, sha256=checksum), sort_keys=True))


if __name__ == "__main__":
    main()
