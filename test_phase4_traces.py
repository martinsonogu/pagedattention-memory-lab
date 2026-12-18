import hashlib
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from phase4_simulator import Request, simulate
from phase4_traces import build, load, save


def pair(prompt, output):
    return {"conversations": [{"from": "human", "value": prompt},
                              {"from": "gpt", "value": output}]}


class TraceTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.share = self.root / "share.json"
        self.azure = self.root / "azure.csv"
        self.share.write_text(json.dumps([pair("private!", "ok"), pair("a", "b c"),
                                          pair("a b c", "d")]))
        self.azure.write_text("TIMESTAMP,ContextTokens,GeneratedTokens\n"
                              "2023-11-16 18:15:47.0001000,99,99\n"
                              "2023-11-16 18:15:46.9999999,99,99\n"
                              "2023-11-16 18:15:47.0000998,99,99\n")
        env = patch.dict(os.environ, {"LLAMA3_TOKENIZER_JSON": ""})
        env.start()
        self.addCleanup(env.stop)

    def make(self, seed=1, count=3, tick="0.1", scale=1):
        return build(self.share, self.azure, seed=seed, count=count, ms_per_tick=tick,
                     allow_fallback=True, load_scale=scale)

    def test_required_tokenizer_and_scale(self):
        with self.assertRaisesRegex(ValueError, "allow-fallback"):
            build(self.share, self.azure, seed=1, count=3, ms_per_tick=1)
        requests, meta = self.make(tick="0.0001", scale=2)
        self.assertEqual([r.arrival for r in requests], [0, 499, 500])
        self.assertTrue(meta["allow_fallback"])
        self.assertEqual(meta["load_scale"], "2")
        with self.assertRaises(ValueError):
            self.make(scale=0)

    def test_precision_and_replay(self):
        requests, meta = self.make()
        self.assertEqual([r.arrival for r in requests], [0, 0, 1])
        self.assertEqual([r.arrival for r in self.make(tick="0.0001")[0]], [0, 999, 1001])
        self.assertCountEqual([(r.prompt, r.output) for r in requests], [(2, 1), (1, 2), (3, 1)])
        self.assertEqual(meta["tokenizer"]["name"], "unicode-word-punctuation-v1")
        simulate(requests, "paged")

    def test_seed_and_window(self):
        self.assertEqual(self.make(count=2), self.make(count=2))
        samples = [self.make(seed=i, count=2) for i in range(20)]
        self.assertEqual({m["azure"]["start"] for _, m in samples}, {0, 1})
        self.assertGreater(len({tuple(r) for r, _ in samples}), 1)
        for rows, manifest in samples:
            self.assertEqual(rows[0].arrival, 0)
            self.assertEqual(len(set((r.prompt, r.output) for r in rows)), 2)

    def test_boundaries_and_exclusions(self):
        self.share.write_text(json.dumps([pair("a " * 2047, "b"), pair("a", "b " * 2048),
                                          {}, pair("", "b"), None]))
        requests, meta = self.make(count=1)
        self.assertEqual(requests, [Request(0, 2047, 1)])
        self.assertEqual(meta["sharegpt"]["dropped_over_limit"], 1)
        self.assertEqual(meta["sharegpt"]["invalid"], 3)
        with self.assertRaisesRegex(ValueError, "dropped_over_limit"):
            self.make(count=2)

    def test_canonical_roundtrip(self):
        path = self.root / "workload.json"
        result = self.make()
        checksum = save(path, *result)
        self.assertEqual(load(path), result)
        self.assertNotIn(b"private", path.read_bytes())
        data = json.loads(path.read_bytes())
        self.assertEqual(data.pop("sha256"), checksum)
        canonical = json.dumps(data, sort_keys=True, separators=(",", ":")) + "\n"
        self.assertEqual(hashlib.sha256(canonical.encode()).hexdigest(), checksum)
        with self.assertRaises(FileExistsError):
            save(path, *result)
        path.write_bytes(path.read_bytes().replace(b'"seed":1', b'"seed":2'))
        with self.assertRaisesRegex(ValueError, "SHA-256"):
            load(path)

    def test_local_tokenizer(self):
        path = self.root / "tokenizer.json"
        path.write_text("{}")
        library = Mock(__version__="fixture")
        tokenizer = library.Tokenizer.from_file.return_value
        tokenizer.encode.return_value.ids = [4, 7]
        with patch.dict("sys.modules", tokenizers=library), patch.dict(
                os.environ, LLAMA3_TOKENIZER_JSON=str(path)):
            tokenizer.get_vocab.return_value = {}
            with self.assertRaisesRegex(ValueError, "vocabulary"):
                self.make()
            library.Tokenizer.from_file.reset_mock()
            tokenizer.token_to_id.return_value = 128000
            with patch("phase4_traces.LLAMA3_VOCAB_SHA256", hashlib.sha256(b"{}").hexdigest()):
                requests, meta = self.make()
        library.Tokenizer.from_file.assert_called_once_with(str(path))
        tokenizer.no_padding.assert_called_once()
        tokenizer.no_truncation.assert_called_once()
        tokenizer.encode.assert_any_call("private!", add_special_tokens=False)
        self.assertTrue(all((r.prompt, r.output) == (2, 2) for r in requests))
        self.assertEqual(meta["tokenizer"]["sha256"], hashlib.sha256(b"{}").hexdigest())

    def test_invalid_inputs(self):
        for tick in (0, -1, "nan", "inf"):
            with self.assertRaises(ValueError):
                self.make(tick=tick)
        self.azure.write_text("TIMESTAMP\n")
        with self.assertRaisesRegex(ValueError, "Azure arrivals"):
            self.make()
        self.azure.write_text("time\nwrong\n")
        with self.assertRaisesRegex(ValueError, "TIMESTAMP"):
            self.make()
