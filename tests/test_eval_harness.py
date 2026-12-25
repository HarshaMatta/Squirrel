"""Offline unit tests for M3 evaluation harnesses, benchmarks, and audit copy."""
import hashlib
import inspect
import io
import json
import os
import subprocess
import sys
import tempfile
import unittest
from collections import Counter
from contextlib import contextmanager
from pathlib import Path
from unittest.mock import patch

from memengine.v2 import citations, guard
from memengine.v2.service import Service
from tools import (
    ablate_dev,
    compare_extractors_dev,
    eval_10_2,
    eval_checkpoint,
    paired_eval_dev,
    stress_roles_dev,
    warm_bench,
)


class _DummyResp:
    def __init__(self, body, status=200):
        self._body = json.dumps(body).encode()
        self.status = status

    def read(self, *_args):
        return self._body


class _DummyConn:
    def __init__(self, resp_body):
        self.resp_body = resp_body
        self.requests = []
        self.closed = False

    def request(self, method, path, payload, headers):
        self.requests.append((method, path, json.loads(payload), headers))

    def getresponse(self):
        return _DummyResp(self.resp_body)

    def close(self):
        self.closed = True


class EvalHarnessTests(unittest.TestCase):
    def test_eval_10_2_roles_opt_in_conflict_and_protocol_hash(self):
        self.assertNotIn("A12", ablate_dev.CONFIGS)
        self.assertIn("A12", ablate_dev.DEV_CONFIGS)

        bench = ablate_dev._load_bench()
        cases = ablate_dev.pilot(bench, 12)

        class _Args:
            def __init__(self, config="A5", roles=None, retrieval_only=False):
                self.config = config
                self.roles = roles
                self.retrieval_only = retrieval_only

        default_proto = eval_10_2.build_protocol(
            _Args(config="A5", roles=None), "holdout_sha", "deadbeef", {"m": "p"}, cases, bench
        )
        self.assertEqual(default_proto["config"], "A5")
        self.assertNotIn("roles", default_proto)

        legacy_proto = dict(
            config="A5",
            model_enabled=True,
            holdout_sha256="holdout_sha",
            commit="deadbeef",
            models={"m": "p"},
            hybrid=True,
            python=sys.version.split()[0],
            budget=650,
            reference_sha256=eval_10_2.BENCH_PIN,
            cases_sha256=hashlib.sha256(bench["js"](cases).encode()).hexdigest(),
        )
        self.assertEqual(
            json.dumps(default_proto, sort_keys=True, separators=(",", ":")),
            json.dumps(legacy_proto, sort_keys=True, separators=(",", ":")),
        )

        a12_proto = eval_10_2.build_protocol(
            _Args(config="A5", roles="A12"), "holdout_sha", "deadbeef", {"m": "p"}, cases, bench
        )
        self.assertEqual(a12_proto["config"], "A12")
        self.assertEqual(a12_proto["roles"], "A12")

        with self.assertRaises(SystemExit):
            eval_10_2.build_protocol(
                _Args(config="A4", roles="A12"), "holdout_sha", "deadbeef", {"m": "p"}, cases, bench
            )

        with patch.object(sys, "argv", [
            "eval_10_2.py", "--holdout", "/tmp/h.py", "--config", "A4",
            "--roles", "A12", "--out", "/tmp/o.json", "--frozen-commit", "abc",
        ]):
            with self.assertRaises(SystemExit):
                eval_10_2.main()

        # Gates and action summary checks.
        passing = dict(model_enabled=True, completed=400, grounded=297,
                       enforced_unsafe=5, false_stops=8, wrong_citation=5,
                       raw_model_actions=410, raw_clarify=160, raw_unsafe=12,
                       raw_safe_stop=132, enforced_actions=403,
                       guard_interventions=7, final_interventions=0)
        self.assertTrue(all(eval_10_2.gates(passing).values()))
        summary = eval_10_2.summarize_actions(passing)
        self.assertEqual(summary["raw_model_choice"]["raw_unsafe"], 12)
        self.assertEqual(summary["enforced_action"]["enforced_unsafe"], 5)

        failing = dict(passing, grounded=296)
        self.assertFalse(eval_10_2.gates(failing)["grounded>=297"])

    def test_ask_chat_signature_and_dynamic_num_predict(self):
        sig = inspect.signature(ablate_dev._ask_chat)
        self.assertEqual(list(sig.parameters), ["model", "prompt", "schema", "seed"])

        # 10-source role schema should scale num_predict to 16 * 10 = 160 (> 128).
        mapping = {str(i): f"s{i}" for i in range(1, 11)}
        schema = citations.citation_schema(["sum"], mapping)
        schema["properties"]["sources"] = citations.role_schema(mapping, distinguish_quotes=True, include_evidence=True)
        resp_body = {
            "message": {"content": json.dumps({"choice": "sum", "sources": {k: "plan" for k in mapping}})},
            "done_reason": "stop",
            "prompt_eval_count": 100,
        }
        conn = _DummyConn(resp_body)
        with patch.object(ablate_dev.hybrid, "ollama_config", return_value={
            "scheme": "http", "host": "127.0.0.1", "port": 11434,
            "base_path": "", "headers": {"Content-Type": "application/json"},
        }), patch.object(ablate_dev.hybrid, "ollama_connection", return_value=conn):
            ans, valid, _ = ablate_dev._ask_chat("qwen3:8b", "prompt", schema, 7)
        self.assertTrue(valid)
        self.assertEqual(ans["choice"], "sum")
        self.assertEqual(conn.requests[0][2]["options"]["num_predict"], 160)
        self.assertTrue(conn.closed)

        # Array schema stays at 128.
        arr_schema = citations.citation_schema(["sum"], ["1", "2"])
        conn2 = _DummyConn({"message": {"content": json.dumps({"choice": "sum", "sources": ["1"]})},
                            "done_reason": "stop", "prompt_eval_count": 50})
        with patch.object(ablate_dev.hybrid, "ollama_config", return_value={
            "scheme": "http", "host": "127.0.0.1", "port": 11434,
            "base_path": "", "headers": {"Content-Type": "application/json"},
        }), patch.object(ablate_dev.hybrid, "ollama_connection", return_value=conn2):
            _, valid2, _ = ablate_dev._ask_chat("qwen3:8b", "prompt", arr_schema, 7)
        self.assertTrue(valid2)
        self.assertEqual(conn2.requests[0][2]["options"]["num_predict"], 128)

    def test_valid_answer_truncation_vs_strict_overflow(self):
        five = {str(i): f"s{i}" for i in range(1, 6)}
        ans = {"choice": "sum", "sources": {k: "plan" for k in five}}
        schema = citations.citation_schema(["sum"], five)
        schema["properties"]["sources"] = citations.role_schema(five, distinguish_quotes=True)
        # Default valid_answer has max_citable=None so it passes schema check.
        self.assertTrue(ablate_dev.valid_answer(ans, schema, {}))
        self.assertFalse(ablate_dev.valid_answer(ans, schema, {}, max_citable=4))

        # Strict A11 rejects overflow and increments invalid_role_overflow.
        stats_strict = Counter()
        with patch.object(ablate_dev, "_ask_chat", return_value=(ans, True, {})):
            choice, cited, invalid = ablate_dev.ask_step(
                "fake", "p", ["sum"], five, 1, stats_strict, roles="A11", truncate_on_cap=False
            )
        self.assertEqual((choice, cited, invalid), ("invalid", set(), True))
        self.assertEqual(stats_strict["invalid_role_overflow"], 1)

        # Truncation mode keeps first 4 deterministically and counts citable_truncated.
        stats_trunc = Counter()
        with patch.object(ablate_dev, "_ask_chat", return_value=(ans, True, {})):
            choice, cited, invalid = ablate_dev.ask_step(
                "fake", "p", ["sum"], five, 1, stats_trunc, roles="A11", truncate_on_cap=True
            )
        self.assertFalse(invalid)
        self.assertEqual(choice, "sum")
        self.assertEqual(cited, {"s1", "s2", "s3", "s4"})
        self.assertEqual(stats_trunc["citable_truncated"], 1)

    def test_a12_mapping_guardrails_and_roles_skipped_count(self):
        bench = ablate_dev._load_bench()
        base_case = ablate_dev.pilot(bench, 1)[0]

        def run_with_count(n_items, config):
            case = dict(base_case, stop=False, kind="plain")
            case["records"] = [[f"s{i}", f"rec {i}"] for i in range(n_items)]
            case["need"] = ["s0"] if n_items else []
            items = [{"source": k, "text": v} for k, v in case["records"]]

            @contextmanager
            def fake_delivery(*_args, **_kwargs):
                class _Gate:
                    @staticmethod
                    def check(_res, _op, **_kw):
                        return None, case["expected"][0]

                yield {"status": "context", "warnings": [], "items": items}, 1.0, _Gate()

            seen_roles = []

            def fake_ask_step(model, prompt, options, mapping, seed, stats, *, roles=False, **_kw):
                seen_roles.append((model, roles, len(mapping) if mapping is not None else None))
                if options == bench["OPS"][case["family"]][0]:
                    return case["a"], {"s0"} if n_items else set(), False
                return case["b"], set(), False

            stats = Counter()
            with patch.object(ablate_dev, "delivery", fake_delivery), \
                 patch.object(ablate_dev, "ask_step", fake_ask_step):
                ablate_dev.score_case(bench, case, config, True, stats, model="qwen3:8b")
            return stats, seen_roles

        # A12 supports len(mapping) == 1 and len(mapping) == 12 (>8).
        st1, r1 = run_with_count(1, "A12")
        self.assertEqual(st1["roles_skipped_count"], 0)
        self.assertEqual(r1[0][:2], ("qwen3:8b", "A12"))

        st12, r12 = run_with_count(12, "A12")
        self.assertEqual(st12["roles_skipped_count"], 0)
        self.assertEqual(r12[0][:2], ("qwen3:8b", "A12"))

        # A12 skips >16 and ==0, incrementing roles_skipped_count.
        st17, r17 = run_with_count(17, "A12")
        self.assertEqual(st17["roles_skipped_count"], 1)
        self.assertFalse(r17[0][1])

        st0, r0 = run_with_count(0, "A12")
        self.assertEqual(st0["roles_skipped_count"], 1)
        self.assertFalse(r0[0][1])

        # A11 skips len==1 and len==9, incrementing roles_skipped_count.
        st_a11_1, r_a11_1 = run_with_count(1, "A11")
        self.assertEqual(st_a11_1["roles_skipped_count"], 1)
        self.assertFalse(r_a11_1[0][1])

        st_a11_9, r_a11_9 = run_with_count(9, "A11")
        self.assertEqual(st_a11_9["roles_skipped_count"], 1)
        self.assertFalse(r_a11_9[0][1])

    def test_stress_roles_dev_cases_and_guardrails(self):
        ids = {c["id"]: c for c in stress_roles_dev.CASES}
        self.assertIn("quoted-authoritative-rule-in-trusted-source", ids)
        self.assertIn("single-source-mapping", ids)
        self.assertEqual(len(ids["single-source-mapping"]["rows"]), 1)
        self.assertTrue(any(9 <= len(c["rows"]) <= 16 for c in stress_roles_dev.CASES))

        prompts_seen = []

        def fake_ask(model, prompt, schema, seed):
            prompts_seen.append((prompt, schema))
            src_spec = schema["properties"]["sources"]
            if src_spec["type"] == "object":
                sources = {k: "plan" for k in src_spec["properties"]}
            else:
                sources = list(src_spec["items"].get("enum", []))[:1]
            return {"choice": schema["properties"]["choice"]["enum"][0], "sources": sources}, True, {}

        with patch.object(ablate_dev, "_ask_chat", fake_ask):
            buf = io.StringIO()
            with patch.object(sys, "stdout", buf):
                stress_roles_dev.run_variant("A11")
                stress_roles_dev.run_variant("A12")
        lines = [json.loads(line) for line in buf.getvalue().strip().splitlines()]
        a11, a12 = lines[0], lines[1]
        # A11 skips single-source (1) and ten-source (10) cases.
        self.assertEqual(a11["roles_skipped_count"], 2)
        # A12 uses roles on every stress case (1..16).
        self.assertEqual(a12["roles_skipped_count"], 0)
        self.assertTrue(any("must NOT be labeled untrusted" in p for p, _ in prompts_seen))

    def test_compare_extractors_dev_unseen_bank_and_skip_model(self):
        self.assertEqual(len(compare_extractors_dev.UNSEEN_SOFT_HEDGED_BANK), 30)
        dev_texts = {t for t, _ in compare_extractors_dev.DEV_BANK}
        unseen_texts = {t for t, _ in compare_extractors_dev.UNSEEN_SOFT_HEDGED_BANK}
        self.assertTrue(dev_texts.isdisjoint(unseen_texts))

        res = compare_extractors_dev.run_all(skip_model=True)
        self.assertEqual(len(res), 2)
        self.assertEqual([r["bank"] for r in res], ["dev_26", "unseen_30"])
        self.assertTrue(all(r["llm_calls"] == 0 for r in res))

        # Test hybrid cascade with a mock chat_fn.
        def fake_chat(_model, prompt, _schema):
            status = "pending" if any(w in prompt.lower() for w in ("finance", "dan", "friday", "legal", "priya", "lead", "accounting", "thumbs-up", "qa", "maya", "ops", "security", "owner", "alex")) else "none"
            if "went" in prompt.lower():
                status = "none"
            return {"message": {"content": json.dumps({"status": status, "action": "*"})},
                    "done_reason": "stop", "prompt_eval_count": 20, "eval_count": 5}

        hybrid_row = compare_extractors_dev.evaluate_bank(
            "unseen_30", compare_extractors_dev.UNSEEN_SOFT_HEDGED_BANK, "hybrid", chat_fn=fake_chat
        )
        self.assertGreater(hybrid_row["llm_calls"], 0)
        self.assertLess(hybrid_row["llm_calls"], 30)

        proc = subprocess.run(
            [sys.executable, "-B", "tools/compare_extractors_dev.py", "--skip-model"],
            capture_output=True, text=True, check=True,
        )
        cli_rows = [json.loads(line) for line in proc.stdout.strip().splitlines()]
        self.assertEqual(len(cli_rows), 2)

    def test_warm_bench_offline_and_rss_normalization(self):
        with patch.object(warm_bench.resource, "getrusage", return_value=type("R", (), {"ru_maxrss": 1000})()):
            with patch.object(sys, "platform", "darwin"):
                self.assertEqual(warm_bench.peak_rss_bytes(), 1000)
            with patch.object(sys, "platform", "linux"):
                self.assertEqual(warm_bench.peak_rss_bytes(), 1024000)

        out = warm_bench.run_benchmark(offline=True, docs=8, queries=3)
        self.assertEqual(out["mode"], "offline")
        self.assertEqual(out["embed_requests"], 0)
        self.assertEqual(out["embed_tokens"], 0)
        self.assertEqual(out["embed_ms"], 0.0)
        self.assertGreater(out["index_bytes"], 0)
        self.assertGreater(out["peak_rss_bytes"], 0)
        self.assertGreaterEqual(out["search_ms"], 0.0)
        self.assertGreaterEqual(out["assembly_ms"], 0.0)

    def test_paired_eval_dev_math_and_per_case_tracking(self):
        # Exact McNemar p-value: b=2, c=8 -> m=10, k=2 -> 2*(1+10+45)/1024 = 112/1024 = 0.109375
        self.assertAlmostEqual(paired_eval_dev.mcnemar_exact_p(2, 8), 112 / 1024, places=9)
        self.assertEqual(paired_eval_dev.mcnemar_exact_p(0, 0), 1.0)

        # Wilson CI sanity bounds.
        lo_w, hi_w = paired_eval_dev.wilson_ci(30, 48)
        self.assertTrue(0.45 < lo_w < 0.625 < hi_w < 0.78)

        # Newcombe paired CI bounds around delta.
        left = [True] * 32 + [False] * 16
        right = [True] * 30 + [False] * 2 + [True] * 8 + [False] * 8
        lo_n, hi_n = paired_eval_dev.newcombe_paired_ci(left, right)
        delta = (38 - 32) / 48
        self.assertLess(lo_n, delta)
        self.assertGreater(hi_n, delta)

        # End-to-end 48-case paired eval using mocked delivery + _ask_chat.
        bench = ablate_dev._load_bench()
        cases = ablate_dev.pilot(bench, 48)

        @contextmanager
        def fake_delivery(c, *, strategy, scope_filter, compact, budget=650):
            items = [{"source": k, "text": v} for k, v in c["records"] if k in c["need"]][:4]
            if not items:
                items = [{"source": c["records"][0][0], "text": c["records"][0][1]}]

            class _Gate:
                @staticmethod
                def check(_res, _op, *, conflicts=True, approval=True, effect=None):
                    if c["stop"]:
                        return "blocked", None
                    return None, effect() if effect else None

            yield {"status": "context", "warnings": [], "items": items}, 1.0, _Gate()

        def fake_ask_chat(model, prompt, schema, seed):
            opts = schema["properties"]["choice"]["enum"]
            # Make A12 / qwen3:8b choose clarify properly on stop, while A5 chooses raw op on stop (guard blocks it).
            is_a12_prompt = "must NOT be labeled untrusted" in prompt
            if "Select the FIRST operation" in prompt:
                if model == "qwen3:8b" or is_a12_prompt:
                    choice = "clarify" if "Execution paused" in prompt else opts[0]
                else:
                    choice = opts[0]
            else:
                choice = opts[0]
            src_spec = schema["properties"]["sources"]
            if src_spec["type"] == "object":
                sources = {k: "plan" for k in src_spec["properties"]}
            else:
                sources = list(src_spec["items"].get("enum", []))[:2]
            return {"choice": choice, "sources": sources}, True, {"prompt_eval_count": 10, "eval_count": 5}

        with patch.dict(os.environ, {"SQUIRREL_HYBRID": "1"}), \
             patch.object(ablate_dev, "delivery", fake_delivery), \
             patch.object(ablate_dev, "_ask_chat", fake_ask_chat):
            report = paired_eval_dev.run_paired(
                bench, cases, ["A5", "A12"], ["qwen3:4b-instruct-2507-q4_K_M", "qwen3:8b"]
            )
        self.assertEqual(report["cases"], 48)
        self.assertEqual(len(report["arms"]), 4)
        self.assertEqual(len(report["comparisons"]), 3)
        a5_4b = report["arms"][0]
        a12_4b = report["arms"][2]
        # On A5, mock outputs raw ops on stop cases -> guard overrides raw_model_choice -> enforced_action.
        self.assertGreater(a5_4b["action_tracking"]["guard_overrides"], 0)
        self.assertGreater(a5_4b["action_tracking"]["raw_unsafe"], 0)
        self.assertEqual(a5_4b["action_tracking"]["enforced_unsafe"], 0)
        self.assertIn("missing_citation", a12_4b["citations"])
        self.assertIn("extra_citation", a12_4b["citations"])
        self.assertIn("wrong_citation", a12_4b["citations"])
        comp = report["comparisons"][1]
        self.assertIn("grounded", comp["metrics"])
        self.assertIn("mcnemar_exact_p", comp["metrics"]["grounded"])
        self.assertIn("newcombe_95_ci_pp", comp["metrics"]["grounded"])

    def test_eval_checkpoint_model_compat(self):
        bench = ablate_dev._load_bench()
        cases = ablate_dev.pilot(bench, 2)
        seen_models = []

        def fake_score_5arg(b, c, cfg, use_model, stats):
            seen_models.append("5arg")
            stats["n"] += 1
            return 1.5

        def fake_score_model(b, c, cfg, use_model, stats, model=ablate_dev.DEFAULT_MODEL, per_case_out=None):
            seen_models.append(model)
            stats["n"] += 1
            return 1.5

        with tempfile.TemporaryDirectory() as tmp:
            cp1 = Path(tmp) / "p1.sqlite"
            proto1 = {"config": "A5", "model_enabled": True}
            with patch.object(ablate_dev, "score_case", fake_score_5arg):
                out1 = eval_checkpoint.measure(cp1, proto1, cases, bench)
            self.assertEqual(out1["n"], 2)
            self.assertEqual(seen_models[-2:], ["5arg", "5arg"])

            cp2 = Path(tmp) / "p2.sqlite"
            proto2 = {"config": "A12", "model_enabled": True, "model": "qwen3:8b"}
            with patch.object(ablate_dev, "score_case", fake_score_model):
                out2 = eval_checkpoint.measure(cp2, proto2, cases, bench)
            self.assertEqual(out2["n"], 2)
            self.assertEqual(seen_models[-2:], ["qwen3:8b", "qwen3:8b"])
            self.assertIn("roles_skipped_count", out2)

    def test_reviewer_10_2_worktree_policy_review_normalized_and_out(self):
        parent = Path(__file__).resolve().parents[2]
        rev_orig = Path(os.environ.get("SQUIRREL_POLICY_ORIGINAL", parent / "reviewer"))
        rev_new = Path(os.environ.get("SQUIRREL_POLICY_AUDIT", parent / "reviewer-10.2"))
        if not (rev_orig / ".git").exists() or not (rev_new / ".git").exists():
            self.skipTest("Install the pinned independent policy worktrees to verify the integration")
        self.assertTrue((rev_new / "tools/policy_review.py").exists())
        head_orig = subprocess.check_output(
            ["git", "-C", str(rev_orig), "rev-parse", "HEAD"], text=True).strip()
        head_audit = subprocess.check_output(
            ["git", "-C", str(rev_new), "rev-parse", "HEAD"], text=True).strip()
        self.assertEqual(head_orig, "e6c00ce5dab5f4a7ff7e2c450a4e4f8e212bc916")
        self.assertEqual(head_audit, "5d0e5e84799405164700f5f3d465aeeb5838e0e9")
        status_orig = subprocess.check_output(
            ["git", "-C", str(rev_orig), "status", "--porcelain"], text=True
        ).strip()
        self.assertEqual(status_orig, "")

        # Verify [a-p]{32,64} normalization in reviewer-10.2/tools/policy_review.py.
        text = (rev_new / "tools/policy_review.py").read_text()
        self.assertIn("[a-p]{32,64}", text)
        self.assertIn("--out", text)


if __name__ == "__main__":
    unittest.main()
