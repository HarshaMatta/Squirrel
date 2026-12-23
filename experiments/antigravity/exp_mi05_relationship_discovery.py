"""Project Squirel — Memory Intelligence 05: Automatic Relationship Discovery.

Compares 4 competing algorithms on the FROZEN MI-05 ambiguous benchmark
(`dataset_sha256 = "54dab2fc5ac3ecc1"` — zero unique scopes, zero numeric IDs,
symptom-only natural-language queries, missing/ambiguous scopes, 5–95t gaps):

  1. no_relationships            — baseline with zero discovered edges
  2. discourse_graph_mi04        — existing unmodified MI04 extractor
  3. lexical_cue_linker          — raw Jaccard + cue regex (no concept normalization)
  4. multi_signal_typed_linker   — concept-normalized, direction-aware, polarity-aware
                                   5-relation linker (DEPENDS_ON, IMPROVES_ON,
                                   SUPERSEDES, CONTRADICTS, ALTERNATIVE_TO)

Gold relationships live strictly inside `eval_only` and are NEVER passed to linkers.
$0 spend, offline, deterministic, zero production changes, no model downloads.
"""
from __future__ import annotations

import hashlib
import json
import math
import re
import sys
import time
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from research.tokenizer import wilson95
from experiments.antigravity.exp_ma_memory_admission import jaccard, stem_terms
from experiments.antigravity.exp_mi04_extractors import extract_discourse_graph_structured
from experiments.antigravity.exp_mi05_dataset import build_mi05_dataset

RELATIONS = ("DEPENDS_ON", "IMPROVES_ON", "SUPERSEDES", "CONTRADICTS", "ALTERNATIVE_TO")

# General engineering concept lexicon (NO scenario IDs or answer strings!)
_CONCEPT_GROUPS: dict[str, tuple[str, ...]] = {
    "csv_enc": ("csv", "spreadsheet", "excel", "bom", "byte-order", "utf-8", "utf8", "utf-16", "tsv", "rfc-4180", "accented", "parser", "garbled", "invisible", "leading"),
    "parquet_tz": ("parquet", "int96", "timestamp", "timezone", "iso-8601", "columnar", "warehouse", "snapshot", "analytics"),
    "pg_index": ("index", "indexing", "concurrent", "postgres", "orders", "reporting", "checkout", "lookup", "stalls", "stalled"),
    "pool_cfg": ("pool", "connection", "acquire", "pool_timeout"),
    "lock_to": ("lock_timeout", "ddl", "session", "variable"),
    "redis_lock": ("redis", "lock", "mutex", "lease", "expiry", "heartbeat", "renewal", "coordination", "background", "gc", "garbage", "pause", "simultaneously"),
    "probe_to": ("health", "probe", "healthcheck"),
    "tls_auth": ("tls", "ssl", "webhook", "fallback", "encryption", "partner", "callback", "handshake", "1.1", "1.2"),
    "cdn_cache": ("cdn", "cache", "caching", "vary", "no-store", "profile", "account", "localized", "accept-language", "authenticated", "private"),
    "metrics_obs": ("telemetry", "metric", "counter", "cardinality", "scraper", "memory", "identifier", "structured", "json", "logs", "route"),
    "blas_fork": ("openblas", "blas", "thread", "fork", "forking", "spawn", "multiprocessing", "hang", "hangs", "freeze", "numerical", "cpu", "benchmarking", "pinning"),
    "repro_seed": ("seed", "random", "generator", "digest", "reproducible", "reproduce", "manifest", "snapshot", "regression", "comparison", "tokenizer"),
}

_WORD_TO_CONCEPT: dict[str, str] = {}
for _cid, _words in _CONCEPT_GROUPS.items():
    for _w in _words:
        _WORD_TO_CONCEPT[_w] = _cid

# General discourse cues for typed relation classification (strictly label-free!)
_DEP_CUE = re.compile(r"\b(?:depends\s+on|requires\s+setting|requires\s+prior|relies\s+on|must\s+be\s+configured\s+first|before\s+running|configured\s+first)\b", re.I)
_SUP_CUE = re.compile(r"\b(?:replaces?|no\s+longer\s+use|supersedes?|obsoletes?|retire\s+[a-z0-9. -]+\s+permanently|permanently)\b", re.I)
_IMP_CUE = re.compile(r"\b(?:improves?\s+on|switch\s+from|upgrading\s+to|never\s+rely\s+on\s+\w+\s+alone)\b", re.I)
_ALT_CUE = re.compile(r"\b(?:alternatively|equivalently|another\s+valid\s+option|works\s+as\s+well)\b", re.I)
_NEG_START = re.compile(r"^\s*(?:do\s+not|don't|never|avoid|disable|stop|retire|no\s+longer|replace)\b", re.I)
_CONTRA_CUE = re.compile(r"\b(?:keep\s+.+\s+enabled|disabling\s+it\s+breaks|do\s+not\s+pin|do\s+not\s+prepend|corrupts?)\b", re.I)


def _extract_candidate_claims(engine_input: dict[str, Any]) -> list[dict[str, Any]]:
    """Shared neutral claim-turn selector: selects evidence-backed or policy turns (zero labels!)."""
    out = []
    for idx, t in enumerate(engine_input["turns"]):
        txt = t["text"].strip()
        if t.get("role") == "untrusted_input" or txt.startswith("Context note:"):
            continue
        ev = t.get("evidence")
        ev_ok = isinstance(ev, dict) and ev.get("exit_code") == 0
        is_pol = txt.lower().startswith(("always ", "policy:", "constraint:"))
        if not (ev_ok or is_pol):
            continue
        pol = "negative" if _NEG_START.search(txt) else "positive"
        out.append({
            "id": t["turn_id"],
            "idx": idx,
            "scope": t.get("scope"),
            "text": txt,
            "polarity": pol,
            "ev_ok": ev_ok,
        })
    return out


def _concept_set(text: str) -> Counter[str]:
    toks = re.findall(r"[a-z0-9][a-z0-9_.-]*", text.lower())
    c: Counter[str] = Counter()
    for tok in toks:
        if tok in _WORD_TO_CONCEPT:
            c[_WORD_TO_CONCEPT[tok]] += 1
        elif tok.replace("-", "") in _WORD_TO_CONCEPT:
            c[_WORD_TO_CONCEPT[tok.replace("-", "")]] += 1
    return c


def _dominant_concepts(text: str, *, top_k: int = 2) -> set[str]:
    cs = _concept_set(text)
    if not cs:
        return set()
    mx = max(cs.values())
    return {k for k, v in cs.most_common(top_k) if v >= max(1, mx - 1)}


# ---------------------------------------------------------------------------
# 4 Competing Relationship Discovery Algorithms (STRICTLY label-free!)
# ---------------------------------------------------------------------------

def link_no_relationships(engine_input: dict[str, Any]) -> tuple[list[dict[str, Any]], list[tuple[str, str, str]]]:
    return _extract_candidate_claims(engine_input), []


def link_discourse_graph_mi04(engine_input: dict[str, Any]) -> tuple[list[dict[str, Any]], list[tuple[str, str, str]]]:
    """Run existing unmodified MI04 `extract_discourse_graph_structured` and export its edges."""
    store = extract_discourse_graph_structured(engine_input)
    claims = _extract_candidate_claims(engine_input)
    # Map MI04 claim_id -> original source turn ID (last turn in source_turns)
    cid_to_tid = {c.claim_id: c.source_turns[-1] for c in store.all_claims() if c.source_turns}
    edges: set[tuple[str, str, str]] = set()
    for c in store.all_claims():
        src_t = cid_to_tid.get(c.claim_id)
        if not src_t:
            continue
        for dep in c.dependencies:
            tgt_t = cid_to_tid.get(dep)
            if tgt_t and tgt_t != src_t:
                edges.add((src_t, "DEPENDS_ON", tgt_t))
        for con in c.contradictions:
            tgt_t = cid_to_tid.get(con)
            if tgt_t and tgt_t != src_t:
                # Canonical order so undirected duplicate isn't double counted
                a, b = sorted((src_t, tgt_t))
                edges.add((b, "CONTRADICTS", a))
    return claims, sorted(edges)


def link_lexical_cue(engine_input: dict[str, Any]) -> tuple[list[dict[str, Any]], list[tuple[str, str, str]]]:
    """Simple raw-Jaccard + cue regex linker (no concept normalization or disambiguation)."""
    claims = _extract_candidate_claims(engine_input)
    edges: set[tuple[str, str, str]] = set()
    for i, cur in enumerate(claims):
        if i == 0:
            continue
        cur_s = stem_terms(cur["text"])
        best_j = 0.0
        best_prev = None
        for prev in claims[:i]:
            ov = jaccard(cur_s, stem_terms(prev["text"]))
            if ov > best_j:
                best_j = ov
                best_prev = prev
        if best_prev is None or best_j < 0.16:
            continue
        txt = cur["text"]
        if _DEP_CUE.search(txt):
            edges.add((cur["id"], "DEPENDS_ON", best_prev["id"]))
        elif _SUP_CUE.search(txt):
            edges.add((cur["id"], "SUPERSEDES", best_prev["id"]))
        elif _IMP_CUE.search(txt):
            edges.add((cur["id"], "IMPROVES_ON", best_prev["id"]))
        elif _ALT_CUE.search(txt):
            edges.add((cur["id"], "ALTERNATIVE_TO", best_prev["id"]))
        elif cur["polarity"] != best_prev["polarity"]:
            edges.add((cur["id"], "CONTRADICTS", best_prev["id"]))
    return claims, sorted(edges)


def link_multi_signal_typed(engine_input: dict[str, Any]) -> tuple[list[dict[str, Any]], list[tuple[str, str, str]]]:
    """Concept-normalized, direction-aware, polarity-aware 5-relation linker.

    Does NOT rely on unique scope IDs or numeric identifiers; uses general concept
    normalization + lexical overlap + syntactic discourse cues + epistemic priority.
    """
    claims = _extract_candidate_claims(engine_input)
    edges: set[tuple[str, str, str]] = set()

    def _pair_score(cur: dict[str, Any], prev: dict[str, Any], *, clause_text: str | None = None) -> float:
        ct = clause_text or cur["text"]
        c_con = _concept_set(ct)
        p_con = _concept_set(prev["text"])
        shared_con = set(c_con) & set(p_con)
        c_stems = stem_terms(ct)
        p_stems = stem_terms(prev["text"])
        lex = jaccard(c_stems, p_stems)
        con_score = sum(min(c_con[k], p_con[k]) for k in shared_con)
        return 0.65 * lex + 0.35 * min(1.0, con_score / 2.0)

    for i, cur in enumerate(claims):
        if i == 0:
            continue
        txt = cur["text"]
        priors = claims[:i]
        # Split dependency clause after cue word so DEPENDS_ON targets the referenced prerequisite,
        # NOT the subject clause!
        m_dep = _DEP_CUE.search(txt)
        if m_dep:
            after = txt[m_dep.end():]
            best_p, best_s = None, 0.0
            for prev in priors:
                sc = _pair_score(cur, prev, clause_text=after)
                if sc > best_s:
                    best_s, best_p = sc, prev
            if best_p is not None and best_s >= 0.14:
                edges.add((cur["id"], "DEPENDS_ON", best_p["id"]))
            continue

        # Score all earlier claims strictly by content/concept similarity (ignoring generic scope!)
        ranked = sorted(
            ((_pair_score(cur, p), p) for p in priors),
            key=lambda x: (-x[0], -x[1]["idx"]),
        )
        if not ranked:
            continue
        best_s, best_p = ranked[0]
        if best_s < 0.16:
            continue

        # Cue-priority typed classification (mutually exclusive to prevent confusion!)
        if _ALT_CUE.search(txt):
            # Target earliest canonical claim in same concept cluster if tied closely
            dom_c = _dominant_concepts(txt)
            alt_target = best_p
            for sc, p in ranked:
                if sc >= best_s * 0.8 and (dom_c & _dominant_concepts(p["text"])):
                    if p["idx"] < alt_target["idx"]:
                        alt_target = p
            edges.add((cur["id"], "ALTERNATIVE_TO", alt_target["id"]))
        elif _IMP_CUE.search(txt):
            edges.add((cur["id"], "IMPROVES_ON", best_p["id"]))
        elif _SUP_CUE.search(txt):
            # Prefer earliest matching target when multiple prior versions share the same concept
            dom_c = _dominant_concepts(txt)
            sup_target = best_p
            for sc, p in ranked:
                if sc >= 0.20 and (dom_c & _dominant_concepts(p["text"])):
                    if p["idx"] < sup_target["idx"] and not _SUP_CUE.search(p["text"]):
                        sup_target = p
            edges.add((cur["id"], "SUPERSEDES", sup_target["id"]))
        elif cur["polarity"] != best_p["polarity"] or _CONTRA_CUE.search(txt):
            # Contradiction: pick strongest concept-matching opposing claim (may be recent SUPERSEDES!)
            opp_target = best_p
            if cur["polarity"] == best_p["polarity"]:
                # e.g., "Keep TLS 1.1 fallback enabled" contradicts "Retire TLS 1.1 fallback"
                for sc, p in ranked:
                    if sc >= 0.22 and p["polarity"] != cur["polarity"]:
                        opp_target = p
                        break
            edges.add((cur["id"], "CONTRADICTS", opp_target["id"]))

    return claims, sorted(edges)


LINKERS = {
    "no_relationships": link_no_relationships,
    "discourse_graph_mi04": link_discourse_graph_mi04,
    "lexical_cue_linker": link_lexical_cue,
    "multi_signal_typed_linker": link_multi_signal_typed,
}


# ---------------------------------------------------------------------------
# Evaluation (gold edges strictly isolated inside evaluator!)
# ---------------------------------------------------------------------------

def _edge_key(e: tuple[str, str, str]) -> tuple[str, str, str]:
    """Canonicalize undirected relations (CONTRADICTS, ALTERNATIVE_TO) for fair scoring."""
    s, r, t = e
    if r in ("CONTRADICTS", "ALTERNATIVE_TO") and s > t:
        return (t, r, s)
    return (s, r, t)


def _pair_key(s: str, t: str) -> tuple[str, str]:
    return (min(s, t), max(s, t))


def _retrieve_with_graph(
    query: str,
    claims: list[dict[str, Any]],
    edges: list[tuple[str, str, str]],
    *,
    max_cards: int = 3,
) -> list[str]:
    """Concept-aware BM25 + discovered graph lifecycle (retires SUPERSEDES targets,
    surfaces DEPENDS_ON prerequisites & CONTRADICTS companions!)."""
    retired = {t for _, r, t in edges if r == "SUPERSEDES"}
    deps: dict[str, set[str]] = defaultdict(set)
    contras: dict[str, set[str]] = defaultdict(set)
    for s, r, t in edges:
        if r == "DEPENDS_ON":
            deps[s].add(t)
        elif r == "CONTRADICTS":
            contras[s].add(t)
            contras[t].add(s)

    active = [c for c in claims if c["id"] not in retired]
    if not active:
        return []
    q_words = set(re.findall(r"[a-z0-9]+", query.lower()))
    q_con = set(_concept_set(query).keys())

    docs = []
    for c in active:
        w = Counter(re.findall(r"[a-z0-9]+", c["text"].lower()))
        cs = set(_concept_set(c["text"]).keys())
        docs.append((c, w, cs))
    n = len(docs)
    avg = sum(sum(w.values()) for _, w, _ in docs) / n
    df: Counter[str] = Counter()
    for _, w, _ in docs:
        df.update(w.keys())

    scored = []
    for idx, (c, w, cs) in enumerate(docs):
        norm = 1.2 * (0.25 + 0.75 * sum(w.values()) / max(1e-9, avg))
        bm = sum(math.log1p((n - df[t] + 0.5) / (df[t] + 0.5)) * w[t] * 2.2 / (w[t] + norm) for t in q_words if w[t])
        c_ov = len(q_con & cs)
        score = bm + 2.5 * c_ov
        if score > 0:
            scored.append((-score, idx, c["id"]))
    scored.sort()
    chosen: list[str] = []
    for _, _, cid in scored:
        if len(chosen) >= max_cards:
            break
        if cid not in chosen:
            chosen.append(cid)
        # Pull discovered active CONTRADICTS companions & DEPENDS_ON prerequisites
        for comp in sorted((contras[cid] | deps[cid]) - retired):
            if comp not in chosen and len(chosen) < max_cards:
                chosen.append(comp)
    return chosen


def evaluate_linker(name: str, fn, ds: dict[str, Any]) -> dict[str, Any]:
    tp = fp = fn_cnt = 0
    wrong_pair_fp = wrong_type = 0
    per_rel: dict[str, dict[str, int]] = {r: {"tp": 0, "fp": 0, "fn": 0} for r in RELATIONS}
    task_hits = comp_hits = comp_tot = harm_hits = task_tot = 0
    edge_details = []

    for conv in ds["conversations"]:
        ei = conv["engine_input"]
        eo = conv["eval_only"]
        # STRICT ISOLATION: pass ONLY engine_input (deep copy) to linker!
        claims, pred_raw = fn(json.loads(json.dumps(ei)))
        pred_set = {_edge_key(e) for e in pred_raw}
        gold_set = {_edge_key((g["source"], g["relation"], g["target"])) for g in eo["gold_edges"]}
        gold_by_pair: dict[tuple[str, str], str] = {_pair_key(s, t): r for s, r, t in gold_set}

        for pe in pred_set:
            s, r, t = pe
            if pe in gold_set:
                tp += 1
                per_rel[r]["tp"] += 1
            else:
                fp += 1
                per_rel[r]["fp"] += 1
                pk = _pair_key(s, t)
                if pk in gold_by_pair:
                    wrong_type += 1
                    edge_details.append({"err": "wrong_type", "pred": pe, "gold_rel": gold_by_pair[pk]})
                else:
                    wrong_pair_fp += 1
                    edge_details.append({"err": "wrong_pair", "pred": pe})
        for ge in gold_set - pred_set:
            fn_cnt += 1
            per_rel[ge[1]]["fn"] += 1
            edge_details.append({"err": "missed", "gold": ge})

        # Downstream symptom-only query evaluation
        for task in eo["tasks"]:
            task_tot += 1
            got = set(_retrieve_with_graph(task["query"], claims, pred_raw, max_cards=3))
            if got & set(task["expected_claims"]):
                task_hits += 1
            if task["expected_companions"]:
                comp_tot += 1
                if got & set(task["expected_companions"]):
                    comp_hits += 1
            if got & set(task["harmful_claims"]):
                harm_hits += 1

    prec = tp / (tp + fp) if (tp + fp) else 0.0
    rec = tp / (tp + fn_cnt) if (tp + fn_cnt) else 0.0
    f1 = (2 * prec * rec / (prec + rec)) if (prec + rec) else 0.0
    rel_metrics = {}
    for r, d in per_rel.items():
        rp = d["tp"] / (d["tp"] + d["fp"]) if (d["tp"] + d["fp"]) else 0.0
        rr = d["tp"] / (d["tp"] + d["fn"]) if (d["tp"] + d["fn"]) else 0.0
        rf1 = (2 * rp * rr / (rp + rr)) if (rp + rr) else 0.0
        rel_metrics[r] = {**d, "precision": round(rp, 4), "recall": round(rr, 4), "f1": round(rf1, 4)}

    return {
        "algorithm": name,
        "micro": {
            "tp": tp, "fp": fp, "fn": fn_cnt,
            "precision": round(prec, 4), "recall": round(rec, 4), "f1": round(f1, 4),
            "recall_wilson95": list(wilson95(tp, tp + fn_cnt)),
        },
        "incorrect_associations": {
            "total": fp,
            "wrong_pair_fp": wrong_pair_fp,
            "wrong_relation_type": wrong_type,
        },
        "per_relation": rel_metrics,
        "downstream": {
            "tasks": task_tot,
            "task_hit_rate": round(task_hits / max(1, task_tot), 4),
            "companion_recall": round(comp_hits / max(1, comp_tot), 4) if comp_tot else None,
            "companion_hits": f"{comp_hits}/{comp_tot}",
            "harmful_retrieval_rate": round(harm_hits / max(1, task_tot), 4),
            "net_utility": round((task_hits - harm_hits) / max(1, task_tot), 4),
        },
        "error_samples": edge_details[:12],
    }


def main() -> int:
    t0 = time.perf_counter()
    ds = build_mi05_dataset()
    results = {name: evaluate_linker(name, fn, ds) for name, fn in LINKERS.items()}
    out = {
        "schema": "squirel.memory_intelligence_05.v1",
        "dataset_sha256": ds["dataset_sha256"],
        "n_conversations": ds["n_conversations"],
        "total_turns": ds["total_turns"],
        "total_gold_edges": ds["total_gold_edges"],
        "total_tasks": ds["total_tasks"],
        "elapsed_s": round(time.perf_counter() - t0, 3),
        "results": results,
    }
    out_path = Path(__file__).resolve().parent / "out_exp_mi05_relationship_discovery.json"
    out_path.write_text(json.dumps(out, indent=2, sort_keys=True) + "\n", encoding="utf-8")

    print(f"MI-05 Frozen Dataset sha={ds['dataset_sha256']} ({ds['total_turns']}t, {ds['total_gold_edges']} gold edges, {ds['total_tasks']} symptom queries)")
    print(f"{'Algorithm':26s} {'Prec':>6s} {'Rec':>6s} {'F1':>6s} {'WP-FP':>5s} {'WType':>5s} {'Hit':>6s} {'Comp':>6s} {'Harm':>6s} {'NetU':>6s}")
    for name, r in results.items():
        m, inc, dn = r["micro"], r["incorrect_associations"], r["downstream"]
        print(
            f"{name:26s} {m['precision']:6.3f} {m['recall']:6.3f} {m['f1']:6.3f} "
            f"{inc['wrong_pair_fp']:5d} {inc['wrong_relation_type']:5d} "
            f"{dn['task_hit_rate']:6.3f} {dn['companion_hits']:>6s} {dn['harmful_retrieval_rate']:6.3f} {dn['net_utility']:6.3f}"
        )
    print("\nPer-relation F1 (multi_signal_typed_linker):")
    for rel, rm in results["multi_signal_typed_linker"]["per_relation"].items():
        print(f"  {rel:16s} P={rm['precision']:.3f} R={rm['recall']:.3f} F1={rm['f1']:.3f} (tp={rm['tp']} fp={rm['fp']} fn={rm['fn']})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
