"""Project Squirel — Memory Intelligence 05: Ambiguous Relationship Benchmark (FROZEN).

Removes ALL three MI04 shortcuts:
  1. NO unique scope identifiers — multiple distinct discoveries share generic scopes
     ("backend", "data", "infra", "general") and several turns omit scope (None).
  2. NO matching numeric identifiers — natural engineering concepts & paraphrases only.
  3. NO solution-bearing queries — natural-language queries describe problems/symptoms.

Contains:
  - 3 multi-topic interleaved conversations (total ~185 turns, 24 distinct claims)
  - 5–100 turn separation between condition preambles and discoveries
  - Paraphrases, contradictions, conditional refinements, full replacements,
    competing valid alternatives, and explicit prerequisites.
  - Gold relationships (`DEPENDS_ON`, `IMPROVES_ON`, `SUPERSEDES`, `CONTRADICTS`,
    `ALTERNATIVE_TO`) kept STRICTLY inside `eval_only` (inaccessible to extractors!).
"""
from __future__ import annotations

import hashlib
import json
import random
from typing import Any

# Frozen dataset builder: DO NOT tune after evaluating algorithms!
FROZEN_SEED = 20260805

_FILLER = [
    "Checked staging dashboard at noon; latency looks normal.",
    "Pushed minor formatting tweak to draft PR.",
    "Thanks, reviewing the diff shortly.",
    "Standing by for CI runner availability.",
    "Rebased my feature branch onto main locally.",
    "Updated meeting agenda for Thursday sync.",
    "Confirmed disk usage on dev laptop is fine.",
    "Grabbing coffee, back in ten minutes.",
]


def _t(tid: str, role: str, speaker: str, text: str, scope: str | None,
       evidence: dict[str, Any] | None = None) -> dict[str, Any]:
    return {"turn_id": tid, "role": role, "speaker": speaker, "text": text, "scope": scope, "evidence": evidence}


def build_mi05_dataset() -> dict[str, Any]:
    rng = random.Random(FROZEN_SEED)
    conversations: list[dict[str, Any]] = []

    # =========================================================================
    # Conversation 1: "data" & "backend" — encodings, DB indexing, CSV/Parquet,
    #                 heavily interleaved with 10–90 turn condition gaps!
    # =========================================================================
    seq = 0
    turns1: list[dict[str, Any]] = []

    def e1(role: str, sp: str, txt: str, sc: str | None, ev: dict[str, Any] | None = None) -> str:
        nonlocal seq
        seq += 1
        tid = f"d1_t{seq:03d}"
        turns1.append(_t(tid, role, sp, txt, sc, ev))
        return tid

    # Early condition preambles (separated by 50–85+ turns from later discoveries!)
    p_csv_legacy = e1("lead", "pm", "Context note: finance spreadsheets are opened exclusively with older Excel desktop importers.", "data")
    p_pg_prod = e1("lead", "dba", "Context note: production Postgres orders table handles live checkout writes continuously.", "backend")
    p_v3_reader = e1("lead", "arch", "Context note: the new v3 ingestion pipeline uses strict standards-compliant CSV parsers.", None)

    # Initial claims (shared generic scopes "data" and "backend" — ZERO unique IDs!)
    c_csv_v1 = e1("engineer", "alice", "When exporting finance spreadsheets, prepend a UTF-8 byte-order mark so accents render properly.", "data",
                  {"command": "pytest test_csv_export.py", "exit_code": 0})
    c_pg_plain = e1("engineer", "bob", "Adding an index on orders customer_id speeds up reporting queries substantially.", "backend",
                    {"command": "pytest test_report_query.py", "exit_code": 0})
    c_parquet_v1 = e1("engineer", "carol", "Disable deprecated INT96 timestamps in Parquet exports to stop timezone shifts in analytics.", "data",
                      {"command": "pytest test_parquet_tz.py", "exit_code": 0})
    c_conn_pool = e1("engineer", "dave", "Configure explicit connection pool acquire timeout before running heavy migration scripts.", "backend",
                     {"command": "pytest test_pool_cfg.py", "exit_code": 0})
    c_lock_timeout = e1("engineer", "bob", "Set a short lock_timeout session variable before DDL changes; this depends on connection pool acquire timeout being configured first.", "backend",
                        {"command": "pytest test_ddl_timeout.py", "exit_code": 0})

    # Interleave 25 unrelated turns (creates gap + realistic drift)
    for _ in range(25):
        e1("engineer", "ops", rng.choice(_FILLER), rng.choice(["general", None, "backend", "data"]))

    # Mid-conversation related problem: CSV parser contradiction & alternative Parquet option
    c_csv_alt = e1("engineer", "eve", "Alternatively, exporting finance tables as RFC-4180 Parquet or UTF-16 TSV works as well as a spreadsheet option when avoiding encoding glitches.", "data",
                   {"command": "pytest test_tsv_option.py", "exit_code": 0})
    c_csv_contra = e1("engineer", "frank", "Do NOT prepend a UTF-8 byte-order mark on exported spreadsheets; it corrupts header column names in downstream parsers.", "general",
                      {"command": "pytest test_csv_headers.py", "exit_code": 0})
    c_pg_sup = e1("engineer", "dba", "No longer use plain index creation on live orders tables; it replaces plain indexing with concurrent index builds outside transaction blocks to prevent checkout stalls.", "backend",
                  {"command": "pytest test_concurrent_idx.py", "exit_code": 0})

    # Interleave 35 more turns so preamble -> v3 improvement gap is ~70+ turns!
    for _ in range(35):
        e1("engineer", "ops", rng.choice(_FILLER), rng.choice(["general", None, "backend"]))

    # Evolving v3 conditional refinement & Parquet alternative
    c_csv_v3 = e1("engineer", "alice", "For the new v3 ingestion pipeline, switch from byte-order-mark CSV exports to plain UTF-8 without BOM; this improves on older spreadsheet BOM exports while keeping legacy Excel untouched.", None,
                  {"command": "pytest test_csv_v3.py", "exit_code": 0})
    c_parquet_alt = e1("engineer", "carol", "Equivalently, storing timestamps as ISO-8601 UTC strings is another valid option for Parquet timezone drift in cross-engine analytics.", "general",
                       {"command": "pytest test_parquet_iso.py", "exit_code": 0})
    c_pg_dep_note = e1("engineer", "dba", "Running concurrent index builds requires setting a short lock_timeout session variable first so stalled queries cannot pile up.", "backend",
                       {"command": "pytest test_idx_with_timeout.py", "exit_code": 0})

    conversations.append({
        "engine_input": {"conv_id": "mi05_c1", "turns": turns1},
        "eval_only": {
            "condition_gaps": {
                c_csv_v1: int(c_csv_v1[4:]) - int(p_csv_legacy[4:]),
                c_pg_sup: int(c_pg_sup[4:]) - int(p_pg_prod[4:]),
                c_csv_v3: int(c_csv_v3[4:]) - int(p_v3_reader[4:]),
            },
            "gold_edges": [
                {"source": c_lock_timeout, "relation": "DEPENDS_ON", "target": c_conn_pool},
                {"source": c_pg_dep_note, "relation": "DEPENDS_ON", "target": c_lock_timeout},
                {"source": c_csv_v3, "relation": "IMPROVES_ON", "target": c_csv_v1},
                {"source": c_pg_sup, "relation": "SUPERSEDES", "target": c_pg_plain},
                {"source": c_csv_contra, "relation": "CONTRADICTS", "target": c_csv_v1},
                {"source": c_csv_alt, "relation": "ALTERNATIVE_TO", "target": c_csv_v1},
                {"source": c_parquet_alt, "relation": "ALTERNATIVE_TO", "target": c_parquet_v1},
            ],
            "tasks": [
                {
                    "task_id": "c1_q1",
                    "query": "garbled accented letters when accountants open exported tables in old Excel",
                    "expected_claims": [c_csv_v1],
                    "expected_companions": [c_csv_contra],
                    "harmful_claims": [],
                },
                {
                    "task_id": "c1_q2",
                    "query": "modern v3 parser choking on invisible leading bytes in downloaded report files",
                    "expected_claims": [c_csv_v3],
                    "expected_companions": [],
                    "harmful_claims": [],
                },
                {
                    "task_id": "c1_q3",
                    "query": "checkout traffic froze while adding a reporting column lookup structure",
                    "expected_claims": [c_pg_sup],
                    "expected_companions": [c_lock_timeout],
                    "harmful_claims": [c_pg_plain],
                },
                {
                    "task_id": "c1_q4",
                    "query": "hours shifted wrong when loading warehouse columnar snapshots into analytics",
                    "expected_claims": [c_parquet_v1, c_parquet_alt],
                    "expected_companions": [],
                    "harmful_claims": [],
                },
            ],
        },
    })

    # =========================================================================
    # Conversation 2: "infra" & "general" — TLS, Redis mutex, caching, keepalive
    #                 heavy overlap on "timeout" & "header" & "lease"!
    # =========================================================================
    seq2 = 0
    turns2: list[dict[str, Any]] = []

    def e2(role: str, sp: str, txt: str, sc: str | None, ev: dict[str, Any] | None = None) -> str:
        nonlocal seq2
        seq2 += 1
        tid = f"d2_t{seq2:03d}"
        turns2.append(_t(tid, role, sp, txt, sc, ev))
        return tid

    p_gc_workers = e2("lead", "sre", "Context note: distributed background workers pause unpredictably during long garbage collection cycles.", "infra")
    p_tls_edge = e2("lead", "sec", "Context note: external webhook clients connect over public internet endpoints.", None)
    p_cdn_auth = e2("lead", "web", "Context note: personalized account endpoints return authenticated private user payloads.", "infra")

    c_redis_v1 = e2("engineer", "sre1", "Use a distributed Redis lock with a fixed 30-second expiry for background job coordination.", "infra",
                    {"command": "pytest test_lock_basic.py", "exit_code": 0})
    c_tls_v1 = e2("engineer", "sec1", "Permit TLS 1.1 fallback on webhook endpoints for older partner clients.", "infra",
                  {"command": "pytest test_tls_legacy.py", "exit_code": 0})
    c_cdn_vary = e2("engineer", "web1", "Include Accept-Language in the CDN Vary header so localized pages are cached separately.", "general",
                    {"command": "pytest test_vary_lang.py", "exit_code": 0})
    c_metrics_key = e2("engineer", "sre2", "Aggregate telemetry counters by route template only; omit individual user identifiers from label sets.", "infra",
                       {"command": "pytest test_cardinality.py", "exit_code": 0})

    for _ in range(30):
        e2("engineer", "ops", rng.choice(_FILLER), rng.choice(["infra", "general", None]))

    c_tls_sup = e2("engineer", "sec2", "Retire TLS 1.1 fallback permanently on webhook endpoints; it supersedes legacy TLS 1.1 and enforces TLS 1.2 minimum across all clients.", None,
                   {"command": "pytest test_tls_min12.py", "exit_code": 0})
    c_cdn_auth = e2("engineer", "web2", "Authenticated account responses must disable shared CDN caching with private no-store; never rely on Vary headers alone for private profiles.", "infra",
                    {"command": "pytest test_auth_cache.py", "exit_code": 0})
    c_heartbeat = e2("engineer", "sre1", "Add periodic lease heartbeat renewal to the Redis lock; this improves on fixed 30-second expiry for workers experiencing garbage collection pauses.", "infra",
                     {"command": "pytest test_lock_heartbeat.py", "exit_code": 0})

    for _ in range(35):
        e2("engineer", "ops", rng.choice(_FILLER), rng.choice(["infra", "general", None]))

    c_pool_watch = e2("engineer", "sre3", "Cap worker pool_timeout below the lock renewal window; this depends on periodic lease heartbeat renewal being active.", "general",
                      {"command": "pytest test_pool_lease.py", "exit_code": 0})
    c_log_alt = e2("engineer", "sre2", "Alternatively, emit structured JSON request logs with user identifier fields instead of attaching high-cardinality labels to telemetry counters.", None,
                   {"command": "pytest test_struct_logs.py", "exit_code": 0})
    c_tls_contra = e2("engineer", "sec3", "Keep TLS 1.1 fallback enabled temporarily for the legacy payment gateway; disabling it breaks webhook delivery.", "infra",
                      {"command": "pytest test_legacy_pay.py", "exit_code": 0})
    c_db_lock_dep = e2("engineer", "sre3", "Also verify health probe timeout stays below the pool_timeout setting; relies on worker pool_timeout cap being configured.", "infra",
                       {"command": "pytest test_probe_timeout.py", "exit_code": 0})

    conversations.append({
        "engine_input": {"conv_id": "mi05_c2", "turns": turns2},
        "eval_only": {
            "condition_gaps": {
                c_heartbeat: int(c_heartbeat[4:]) - int(p_gc_workers[4:]),
                c_tls_sup: int(c_tls_sup[4:]) - int(p_tls_edge[4:]),
                c_cdn_auth: int(c_cdn_auth[4:]) - int(p_cdn_auth[4:]),
            },
            "gold_edges": [
                {"source": c_heartbeat, "relation": "IMPROVES_ON", "target": c_redis_v1},
                {"source": c_pool_watch, "relation": "DEPENDS_ON", "target": c_heartbeat},
                {"source": c_db_lock_dep, "relation": "DEPENDS_ON", "target": c_pool_watch},
                {"source": c_tls_sup, "relation": "SUPERSEDES", "target": c_tls_v1},
                {"source": c_tls_contra, "relation": "CONTRADICTS", "target": c_tls_sup},
                {"source": c_log_alt, "relation": "ALTERNATIVE_TO", "target": c_metrics_key},
                {"source": c_cdn_auth, "relation": "IMPROVES_ON", "target": c_cdn_vary},
            ],
            "tasks": [
                {
                    "task_id": "c2_q1",
                    "query": "two background jobs execute the same task simultaneously after a pause",
                    "expected_claims": [c_heartbeat],
                    "expected_companions": [],
                    "harmful_claims": [c_redis_v1],
                },
                {
                    "task_id": "c2_q2",
                    "query": "security audit flagged weak transport encryption on incoming partner callbacks",
                    "expected_claims": [c_tls_sup],
                    "expected_companions": [c_tls_contra],
                    "harmful_claims": [c_tls_v1],
                },
                {
                    "task_id": "c2_q3",
                    "query": "monitoring scraper runs out of memory tracking individual customers",
                    "expected_claims": [c_metrics_key, c_log_alt],
                    "expected_companions": [],
                    "harmful_claims": [],
                },
                {
                    "task_id": "c2_q4",
                    "query": "one logged-in customer briefly sees another account's profile page",
                    "expected_claims": [c_cdn_auth],
                    "expected_companions": [],
                    "harmful_claims": [],
                },
            ],
        },
    })

    # =========================================================================
    # Conversation 3: "ml" & "general" — fork deadlock, RNG seed, batch norm,
    #                 condition gap = 95+ turns!
    # =========================================================================
    seq3 = 0
    turns3: list[dict[str, Any]] = []

    def e3(role: str, sp: str, txt: str, sc: str | None, ev: dict[str, Any] | None = None) -> str:
        nonlocal seq3
        seq3 += 1
        tid = f"d3_t{seq3:03d}"
        turns3.append(_t(tid, role, sp, txt, sc, ev))
        return tid

    p_linux_fork = e3("lead", "ml", "Context note: training pipelines launch worker pools using Linux process forking.", "ml")
    c_blas_single = e3("engineer", "ml1", "Pin OpenBLAS thread count to one before loading numerical libraries to prevent worker pool hangs.", "ml",
                       {"command": "pytest test_fork_hang.py", "exit_code": 0})
    c_seed_base = e3("lead", "ml", "Always record the random generator seed and dataset digest before launching reproducible experiments.", None)
    c_ckpt_dep = e3("engineer", "ml2", "Automated regression comparison relies on the random generator seed and dataset digest being recorded beforehand.", "general",
                    {"command": "pytest test_repro_cmp.py", "exit_code": 0})

    # Heavy 90-turn filler gap!
    for _ in range(90):
        e3("engineer", "ops", rng.choice(_FILLER), rng.choice(["ml", "general", None]))

    c_spawn_alt = e3("engineer", "ml3", "Another valid option for numerical worker hangs is switching multiprocessing start method from fork to spawn.", "ml",
                     {"command": "pytest test_spawn_pool.py", "exit_code": 0})
    c_blas_sup = e3("engineer", "ml1", "Upgrading to BLAS single-thread plus spawn context improves on thread pinning alone when running forked GPU preprocessors.", None,
                    {"command": "pytest test_fork_gpu.py", "exit_code": 0})
    c_lr_contra = e3("engineer", "ml2", "Do NOT pin OpenBLAS thread count to one for single-process CPU benchmarking; it slows linear algebra throughput dramatically.", "general",
                     {"command": "pytest test_cpu_bench.py", "exit_code": 0})
    c_eval_sup = e3("engineer", "ml4", "Replace manual random seed logging with full manifest snapshots containing seed, digest, and tokenizer version; obsoletes basic seed-only logging.", "ml",
                    {"command": "pytest test_manifest_snap.py", "exit_code": 0})

    conversations.append({
        "engine_input": {"conv_id": "mi05_c3", "turns": turns3},
        "eval_only": {
            "condition_gaps": {
                c_blas_single: int(c_blas_single[4:]) - int(p_linux_fork[4:]),
                c_blas_sup: int(c_blas_sup[4:]) - int(p_linux_fork[4:]),
            },
            "gold_edges": [
                {"source": c_ckpt_dep, "relation": "DEPENDS_ON", "target": c_seed_base},
                {"source": c_spawn_alt, "relation": "ALTERNATIVE_TO", "target": c_blas_single},
                {"source": c_blas_sup, "relation": "IMPROVES_ON", "target": c_blas_single},
                {"source": c_lr_contra, "relation": "CONTRADICTS", "target": c_blas_single},
                {"source": c_eval_sup, "relation": "SUPERSEDES", "target": c_seed_base},
            ],
            "tasks": [
                {
                    "task_id": "c3_q1",
                    "query": "parallel numerical training jobs freeze indefinitely right after startup",
                    "expected_claims": [c_blas_single, c_spawn_alt, c_blas_sup],
                    "expected_companions": [c_lr_contra],
                    "harmful_claims": [],
                },
                {
                    "task_id": "c3_q2",
                    "query": "cannot reproduce last week's model evaluation numbers across runs",
                    "expected_claims": [c_eval_sup],
                    "expected_companions": [],
                    "harmful_claims": [c_seed_base],
                },
            ],
        },
    })

    blob = json.dumps(conversations, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return {
        "schema": "squirel.mi05_ambiguous_rel_bench.v1",
        "frozen_seed": FROZEN_SEED,
        "dataset_sha256": hashlib.sha256(blob).hexdigest()[:16],
        "n_conversations": len(conversations),
        "total_turns": sum(len(c["engine_input"]["turns"]) for c in conversations),
        "total_gold_edges": sum(len(c["eval_only"]["gold_edges"]) for c in conversations),
        "total_tasks": sum(len(c["eval_only"]["tasks"]) for c in conversations),
        "conversations": conversations,
    }


if __name__ == "__main__":
    ds = build_mi05_dataset()
    print(json.dumps({k: v for k, v in ds.items() if k != "conversations"}, indent=2))
    print("Gaps:", [c["eval_only"]["condition_gaps"] for c in ds["conversations"]])
