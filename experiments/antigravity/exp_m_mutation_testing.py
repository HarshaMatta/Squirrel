"""Hardening 03 — Controlled mutation testing in disposable git-archive copies.

NEVER modifies either working repository. Each mutant is applied to a fresh
temporary export, verified to match its target snippet exactly once, and run
against the repository's unit test suite (with a per-mutant timeout).
"""
from __future__ import annotations

import argparse
import json
import subprocess
import sys
import tempfile
import time
from collections import defaultdict
from dataclasses import dataclass
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]


@dataclass(frozen=True)
class Mutant:
    id: str
    repo: str  # "squirel" or "review"
    subsystem: str
    file: str
    target: str
    replacement: str
    description: str
    test_target: str  # unittest module/discovery args


MUTANTS: list[Mutant] = [
    # --- Squirel (build/harness) ---
    Mutant(
        "M01_verification_gate", "squirel", "graph_verification",
        "memengine/graph.py",
        'if states[key] == "VERIFIED" and self.requires[key] <= deps_ok and key not in permanently_retired:',
        'if self.requires[key] <= deps_ok and key not in permanently_retired:',
        "Remove VERIFIED status gate in Graph.active()",
        "tests",
    ),
    Mutant(
        "M02_g2_fallback_broken", "squirel", "evolution_g2",
        "memengine/graph.py",
        "if any(child in usable or (child in replaced and child in deps_ok)",
        "if any(child in usable or (child in replaced) or (child in self.notes)",
        "Break G2 fallback so unusable IMPROVES_ON child retires predecessor",
        "tests",
    ),
    Mutant(
        "M03_condition_scope", "squirel", "applicability",
        "memengine/graph.py",
        "                if set(self.notes[key].conditions) <= conditions:\n                    usable.add(key)",
        "                if True:\n                    usable.add(key)",
        "Ignore applicability conditions in Graph.active()",
        "tests",
    ),
    Mutant(
        "M04_supersedes_precedence", "squirel", "evolution_g2",
        "memengine/graph.py",
        "            if any(states[child] == \"VERIFIED\" and set(self.notes[child].conditions) <= conditions\n                   for child in self.supersedes_by[key]):",
        "            if False:",
        "Disable SUPERSEDES permanent retirement in Graph.active()",
        "tests",
    ),
    Mutant(
        "M05_dep_bundle_closure", "squirel", "context_g3",
        "memengine/graph.py",
        "neighbors = (self.conflicts[cur] | self.requires[cur]) & active",
        "neighbors = self.conflicts[cur] & active",
        "Disable DEPENDS_ON closure in Graph.mandatory_bundle()",
        "tests",
    ),
    Mutant(
        "M06_duplicate_card_filter", "squirel", "retrieval",
        "memengine/retrieval.py",
        "missing = [member for member in group if member not in delivered]",
        "missing = list(group)",
        "Re-introduce duplicate card emission when prerequisite ranked before dependent",
        "tests",
    ),
    Mutant(
        "M07_g3_missing_prereqs", "squirel", "context_g3",
        "memengine/retrieval.py",
        "        if missing_prereqs:\n            skipped[key] = \"missing active dependency\"",
        "        if False:\n            skipped[key] = \"missing active dependency\"",
        "Disable G3 withholding when transitive prerequisite is outside active set",
        "tests",
    ),
    Mutant(
        "M08_g3_skipped_prereq_leak", "squirel", "context_g3",
        "memengine/retrieval.py",
        "        candidate = context + \"\".join(encode(c) + \"\\n\" for c in batch)\n        if len(cards) + len(batch) > 3 or count(candidate) > budget:",
        "        delivered.update(group)\n        candidate = context + \"\".join(encode(c) + \"\\n\" for c in batch)\n        if len(cards) + len(batch) > 3 or count(candidate) > budget:",
        "Mark bundle delivered before cap check (exact premature seen.update bug)",
        "tests",
    ),
    Mutant(
        "M09_b6_budget_overhead", "squirel", "budget_b6",
        "memengine/retrieval.py",
        "if len(cards) + len(batch) > 3 or count(candidate) > budget:",
        'if len(cards) + len(batch) > 3 or count("".join(c.get("body", "") for c in cards + batch)) > budget:',
        "Exclude JSON serialization overhead from B6 budget check",
        "tests",
    ),
    Mutant(
        "M10_s5_require_issued", "squirel", "outcomes_s5",
        "memengine/vault.py",
        "        if require_issued:\n            if requester is None or revision is None:",
        "        if False:\n            if requester is None or revision is None:",
        "Accept fabricated/unissued outcomes even when require_issued=True",
        "tests",
    ),
    Mutant(
        "M11_s5_advice_require_issued", "squirel", "outcomes_s5",
        "memengine/vault.py",
        "            if require_issued:\n                try:\n                    issued = self.read_retrieval(pair[1])",
        "            if False:\n                try:\n                    issued = self.read_retrieval(pair[1])",
        "Ignore require_issued=True in Vault.advice()",
        "tests",
    ),
    Mutant(
        "M12_s3_derived_content", "squirel", "storage_s3_s4",
        "memengine/vault.py",
        "            actual = {\n                row[0]: (row[1], row[2])\n                for row in db.execute(\"SELECT id,digest,content FROM notes\")\n            }",
        "            actual = {\n                row[0]: (row[1], expected[row[0]][1] if row[0] in expected else row[2])\n                for row in db.execute(\"SELECT id,digest,content FROM notes\")\n            }",
        "Disable S3 derived content tamper detection in Vault.lookup()",
        "tests",
    ),
    Mutant(
        "M13_s3_fts_parity", "squirel", "storage_s3_s4",
        "memengine/vault.py",
        "                if fts_rows != {k: v[1] for k, v in expected.items()}:",
        "                if False:",
        "Disable S3 FTS5 content parity check in Vault.lookup()",
        "tests",
    ),
    Mutant(
        "M14_s4_expected_digest", "squirel", "storage_s3_s4",
        "memengine/vault.py",
        "        if expected_digest is not None and digest != expected_digest:",
        "        if False:",
        "Disable S4 TOCTOU expected_digest guard in Vault.receipt()",
        "tests",
    ),
    # --- Squirel-review (review/fixtures) ---
    Mutant(
        "M15_b2_error_as_abstention", "review", "benchmark_b2",
        "benchmarks/tools/eval_contract_v2.py",
        "            else:\n                i_err += 1",
        "            else:\n                i_hit += 1\n                i_done += 1",
        "Credit exceptions on isolate cases as correct abstentions (B2)",
        "tests.test_review_hardening_02",
    ),
    Mutant(
        "M16_s1_sqlite_note_sha256", "review", "sqlite_s1_g2",
        "experiments/antigravity/exp_g4_sqlite_unified_engine.py",
        "sha_matches = (receipt_sha is None) or (note_sha256 is not None and receipt_sha == note_sha256)",
        "sha_matches = True",
        "Skip note_sha256 verification in SQLite _apply_receipt_overlay (S1)",
        "tests.test_review_hardening",
    ),
    Mutant(
        "M17_sql_retrieve_verified_leak", "review", "sqlite_s1_g2",
        "experiments/antigravity/exp_g4_sqlite_unified_engine.py",
        'if r["eff_status"] != "VERIFIED" or not r["deps_satisfied"] or not r["scope_match"]:',
        'if not r["deps_satisfied"] or not r["scope_match"]:',
        "Allow non-VERIFIED notes past post-CTE gate in retrieve_verified()",
        "tests.test_review_hardening_03",
    ),
    Mutant(
        "M18_g5_simultaneous_supersedes", "review", "evolution_g5",
        "experiments/antigravity/exp_d_evolution.py",
        "sup_dropped.add(tgt)",
        "dropped.add(tgt)",
        "Replace simultaneous SUPERSEDES retirement with loop-order mutation (G5)",
        "tests.test_review_hardening",
    ),
    Mutant(
        "M19_sql_g2_broken_deps_omitted", "review", "sqlite_s1_g2",
        "experiments/antigravity/exp_g4_sqlite_unified_engine.py",
        "                  AND s.id NOT IN (SELECT id FROM broken_deps)\n                  AND t.id NOT IN (SELECT id FROM cycle_nodes)\n                  AND t.id != s.id",
        "                  AND t.id NOT IN (SELECT id FROM cycle_nodes)\n                  AND t.id != s.id",
        "Drop broken_deps exclusion in SQLite improves_closure (breaks G2 fallback)",
        "tests.test_review_hardening_03",
    ),
    Mutant(
        "M20_sql_scope_match_bypass", "review", "sqlite_s1_g2",
        "experiments/antigravity/exp_g4_sqlite_unified_engine.py",
        "                en.ctx_match_all AS scope_match",
        "                1 AS scope_match",
        "Bypass exact subset scope_match in SQLite query()",
        "tests.test_review_hardening_03",
    ),
    Mutant(
        "M21_cli_width_dropped", "squirel", "cli_contract",
        "memengine/__main__.py",
        "                         width=args.width, channel=channel)",
        "                         channel=channel)",
        "Silently drop CLI --width argument before calling search()",
        "tests",
    ),
    Mutant(
        "M22_m2_str_tag_split", "squirel", "cli_contract",
        "memengine/retrieval.py",
        "    if isinstance(values, (str, bytes, bytearray)):",
        "    if False:",
        "Allow bare str/bytes in conditions/spheres so characters split into tags (M2)",
        "tests",
    ),
]


def _export(repo: Path, ref: str, dest: Path) -> None:
    dest.mkdir(parents=True, exist_ok=True)
    raw = subprocess.check_output(["git", "-C", str(repo), "archive", ref])
    subprocess.run(["tar", "-x", "-C", str(dest)], input=raw, check=True)


def run_mutations(squirel_repo: Path, squirel_ref: str, review_repo: Path, review_ref: str) -> dict:
    t0 = time.perf_counter()
    results = []
    by_sub = defaultdict(lambda: {"killed": 0, "survived": 0, "invalid": 0})
    with tempfile.TemporaryDirectory() as td:
        base_s = Path(td) / "base_squirel"
        base_r = Path(td) / "base_review"
        _export(squirel_repo, squirel_ref, base_s)
        _export(review_repo, review_ref, base_r)

        # Verify clean baselines pass before scoring any mutants
        chk_s = subprocess.run(
            [sys.executable, "-m", "unittest", "discover", "-s", "tests", "-q"],
            cwd=base_s, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, timeout=60,
        )
        if chk_s.returncode != 0:
            raise RuntimeError(f"Squirel baseline failed:\n{chk_s.stderr}")
        chk_r = subprocess.run(
            [sys.executable, "-m", "unittest", "tests.test_review_hardening", "tests.test_review_hardening_02", "tests.test_review_hardening_03", "-q"],
            cwd=base_r, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, timeout=60,
        )
        if chk_r.returncode != 0:
            raise RuntimeError(f"Review baseline failed:\n{chk_r.stderr}")

        for m in MUTANTS:
            src_repo = squirel_repo if m.repo == "squirel" else review_repo
            src_ref = squirel_ref if m.repo == "squirel" else review_ref
            work = Path(td) / m.id
            _export(src_repo, src_ref, work)
            fpath = work / m.file
            orig = fpath.read_text(encoding="utf-8")
            occ = orig.count(m.target)
            if occ != 1:
                status = "INVALID_TARGET"
                by_sub[m.subsystem]["invalid"] += 1
                results.append({
                    "id": m.id, "repo": m.repo, "subsystem": m.subsystem,
                    "file": m.file, "status": status, "occurrences": occ,
                    "description": m.description, "duration_s": 0.0,
                })
                continue
            fpath.write_text(orig.replace(m.target, m.replacement, 1), encoding="utf-8")
            mt0 = time.perf_counter()
            if m.test_target == "tests":
                cmd = [sys.executable, "-m", "unittest", "discover", "-s", "tests", "-q"]
            else:
                cmd = [sys.executable, "-m", "unittest", m.test_target, "-q"]
            try:
                proc = subprocess.run(
                    cmd, cwd=work, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, timeout=60,
                )
                dur = round(time.perf_counter() - mt0, 3)
                if proc.returncode != 0:
                    status = "KILLED"
                    by_sub[m.subsystem]["killed"] += 1
                    # Capture first FAIL/ERROR line as kill signal
                    lines = [ln.strip() for ln in (proc.stderr + "\n" + proc.stdout).splitlines()
                             if ln.startswith(("FAIL:", "ERROR:"))]
                    signal = lines[0] if lines else "nonzero exit"
                else:
                    status = "SURVIVED"
                    by_sub[m.subsystem]["survived"] += 1
                    signal = "all tests passed"
            except subprocess.TimeoutExpired:
                dur = round(time.perf_counter() - mt0, 3)
                status = "KILLED"
                by_sub[m.subsystem]["killed"] += 1
                signal = "timeout"
            results.append({
                "id": m.id, "repo": m.repo, "subsystem": m.subsystem,
                "file": m.file, "status": status, "signal": signal,
                "description": m.description, "duration_s": dur,
            })

    total_valid = sum(v["killed"] + v["survived"] for v in by_sub.values())
    total_killed = sum(v["killed"] for v in by_sub.values())
    return {
        "schema": "squirel.mutation_testing.v1",
        "squirel_ref": squirel_ref,
        "review_ref": review_ref,
        "total_mutants": len(MUTANTS),
        "valid_mutants": total_valid,
        "killed": total_killed,
        "survived": total_valid - total_killed,
        "kill_rate": round(total_killed / total_valid, 4) if total_valid else 0.0,
        "by_subsystem": {
            k: {
                **v,
                "kill_rate": round(v["killed"] / (v["killed"] + v["survived"]), 4)
                if (v["killed"] + v["survived"]) else 0.0,
            }
            for k, v in sorted(by_sub.items())
        },
        "elapsed_s": round(time.perf_counter() - t0, 3),
        "results": results,
    }


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--squirel-repo", default=str(REPO_ROOT.parent / "Squirel"))
    parser.add_argument("--squirel-ref", default="53d5f87")
    parser.add_argument("--review-repo", default=str(REPO_ROOT))
    parser.add_argument("--review-ref", default="30c593c")
    parser.add_argument(
        "--output",
        default=str(Path(__file__).resolve().parent / "out_exp_m_mutation_testing.json"),
    )
    args = parser.parse_args()
    out = run_mutations(
        Path(args.squirel_repo).resolve(),
        args.squirel_ref,
        Path(args.review_repo).resolve(),
        args.review_ref,
    )
    Path(args.output).write_text(json.dumps(out, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    summary = {k: v for k, v in out.items() if k != "results"}
    print(json.dumps(summary, indent=2))
    print("\nMutants:")
    for r in out["results"]:
        print(f"  {r['id']:34s} {r['status']:14s} {r.get('signal', '')}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
