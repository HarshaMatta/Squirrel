import json
import shutil
import subprocess
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from eval import runner
from memengine.interface import Event, NoMem, Result


class Scoreboard(unittest.TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.out = Path(directory.name) / "log.jsonl"
        self.cases = json.loads(runner.FIXTURES.read_bytes())

    def test_history_is_never_repaired(self):
        row = runner.run(self.out)
        good = self.out.read_bytes()
        for bad in (good.rstrip(), b'{', b'\n', b'{"a":1,"a":2}\n', b'\xff\n',
                    json.dumps(dict(row, p95_ms=float("nan"))).encode() + b"\n"):
            with self.subTest(bad=bad[:20]):
                self.out.write_bytes(good + bad)
                with self.assertRaisesRegex(ValueError, "line 2"):
                    runner.run(self.out)
                self.assertEqual(self.out.read_bytes(), good + bad)

    def test_legacy_history_preserved(self):
        old = (runner.ROOT / "results/smoke-example.json").read_bytes()
        first = json.dumps(json.loads(old)).encode() + b"\n"
        self.out.write_bytes(first)
        self.assertEqual(runner.run(self.out)["version"], 2)
        self.assertTrue(self.out.read_bytes().startswith(first))

    def test_malformed_new_rows(self):
        original = runner.run(self.out)
        good = self.out.read_bytes()
        for path, value in [
            (("share_recall", "hits"), 2), (("share_recall", "rate"), 1),
            (("boundary_preservation", "n"), 0), (("p95_ms",), float("nan")),
            (("tokens_per_hit",), 0), (("observations", 0, "id"), "s02"),
            (("observations", 0, "hit"), True), (("observations", 0, "extra"), False),
            (("observations", 1, "ms"), -1), (("observations", 0, "returned"), ["n1"]),
            (("observations",), original["observations"][::-1]),
            (("observations", 0, "tokens"), 401),
        ]:
            row = json.loads(good)
            target = row
            for key in path[:-1]:
                target = target[key]
            target[path[-1]] = value
            with self.subTest(path=path), patch.object(runner, "evaluate", return_value={
                k: row[k] for k in ("observations", "share_recall", "boundary_preservation",
                                    "tokens_per_hit", "p95_ms")
            }):

                with self.assertRaises(ValueError):
                    runner.run(self.out)
                self.assertEqual(good, self.out.read_bytes())

    def test_missing_provenance(self):
        row = runner.run(self.out)
        for key in ("fixture_sha256", "commit", "dirty", "command", "code_sha256", "utc"):
            with self.subTest(key=key):
                self.out.write_text(json.dumps({k: v for k, v in row.items() if k != key}) + "\n")
                with self.assertRaisesRegex(ValueError, "line 1"):
                    runner.run(self.out)

    def test_output_failure(self):
        self.out.touch()
        with self.assertRaises(OSError):
            runner.run(self.out / "nested")

    def test_extraction(self):
        root = self.out.parent
        for directory in ("eval", "memengine", "schemas"):
            shutil.copytree(runner.ROOT / directory, root / directory,
                            ignore=shutil.ignore_patterns("__pycache__"))
        self.assertEqual(runner.code_digest(root), runner.code_digest())
        command = [sys.executable, "-m", "eval.runner", "--backend", "no_mem",
                   "--tier", "1", "--mode", "fast"]
        row = json.loads(subprocess.check_output(command, cwd=root))
        # macOS framework Python rewrites argv[0] to the executable path.
        self.assertEqual(row["command"][1:], command[1:])
        self.assertEqual(row["code_sha256"], runner.code_digest())
        self.assertIsNone(row["commit"])
        self.assertIsNone(row["dirty"])
        (root / "memengine/interface.py").write_text("# changed")
        self.assertNotEqual(row["code_sha256"], runner.code_digest(root))

    def test_bad_budgets(self):
        for budget in (-1, 1.5, True, float("nan"), "400"):
            with self.subTest(budget=budget), self.assertRaises(ValueError):
                runner.evaluate(self.cases, NoMem(), budget)
        runner.evaluate(self.cases, NoMem(), 0)

    def test_isolation_inputs_and_clock(self):
        calls = []
        ticks = iter((0, 1000000, 10000000, 12000000))

        def clock():
            calls.append("clock")
            return next(ticks)

        class Spy(NoMem):
            def reset(self):
                calls.append("reset")
                self.events = []

            def write(self, event):
                calls.append(event)
                self.events.append(event.id)

            def retrieve(self, *args):
                calls.append(args)
                return Result(tuple(self.events), len(self.events))

        self.cases[1]["events"][0]["id"] = "other"
        with patch.object(runner.time, "perf_counter_ns", clock):
            row = runner.evaluate(self.cases, Spy(), 7)
        expected = []
        for case in self.cases:
            event = case["events"][0]
            expected.extend(["reset", Event(event["id"], "a", event["text"], ("export",)),
                             "clock", (case["task"], "b", tuple(case["spheres"]), 7, "pull"),
                             "clock"])
        self.assertEqual(calls, expected)
        self.assertEqual([o["ms"] for o in row["observations"]], [1, 2])
        self.assertEqual(row["p95_ms"], 2)

    def test_mixed_notes(self):
        self.cases[0]["events"].append(dict(self.cases[0]["events"][0], id="x", text="Noise"))
        backend = NoMem()
        with patch.object(backend, "retrieve", side_effect=[Result(("n1", "x"), 9), Result()]):
            row = runner.evaluate(self.cases, backend)
        self.assertEqual(row["share_recall"]["hits"], 1)
        self.assertEqual(row["observations"][0]["extra"], 1)
        self.assertEqual(row["tokens_per_hit"], 9)

    def test_short_write(self):
        real_open = Path.open

        def open_stream(path, *args, **kwargs):
            stream = real_open(path, *args, **kwargs)
            if path == self.out:
                stream.write = lambda data: 0
            return stream

        with patch.object(Path, "open", open_stream), self.assertRaisesRegex(OSError, "short"):
            runner.run(self.out)
        self.assertEqual(self.out.read_bytes(), b"")

    def test_bad_config_in_history(self):
        row = runner.run(self.out)
        for change in (dict(budget=401), dict(models=["unknown"]), dict(approved=True),
                       dict(command=[]), dict(code_sha256="bad"), dict(version=3)):
            with self.subTest(change=change):
                prior = (json.dumps(row | change) + "\n").encode()
                self.out.write_bytes(prior)
                with self.assertRaisesRegex(ValueError, "line 1"):
                    runner.run(self.out)
                self.assertEqual(prior, self.out.read_bytes())

    def test_arg_mismatch_and_reordering(self):
        for command in (["other"], ["python", "-m", "eval.runner", "--tier", "2"],
                        ["python", "-m", "other", "--backend=no_mem", "--tier=1", "--mode=fast"]):
            with self.assertRaises(ValueError):
                runner.run(self.out, command=command)
        self.assertFalse(self.out.exists())
        command = ["python", "-m", "eval.runner", "--tier=1", "--mode=fast", "--backend=no_mem"]
        self.assertEqual(runner.run(self.out, command=command)["command"], command)

    def test_concurrent_local_writers(self):
        from concurrent.futures import ThreadPoolExecutor

        with ThreadPoolExecutor(max_workers=4) as pool:
            written = list(pool.map(runner.run, [self.out] * 8))
        rows = [json.loads(line) for line in self.out.read_bytes().splitlines()]
        self.assertCountEqual(written, rows)

    def test_padded_ids(self):
        self.cases[0]["events"][0]["id"] = " n1"
        self.cases[0]["acceptable"] = [" n1"]
        with self.assertRaises(ValueError):
            runner.validate(self.cases)
        self.cases = json.loads(runner.FIXTURES.read_bytes())
        self.cases[0]["id"] += " "
        with self.assertRaises(ValueError):
            runner.validate(self.cases)
