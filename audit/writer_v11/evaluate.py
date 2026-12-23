"""Independent V1 vs V1.1 production writer evaluator on the frozen 50-conversation dataset.

Runs:
  - V1:   memengine.proposals.extract(turns) + memengine.proposals.compress(claims)
  - V1.1: memengine.writer.ingest(vault, turns, conversation=conv_id, apply=True)
Also smoke-tests the V1.1 CLI entry point (`python3 -m memengine ingest`) and replay idempotency.

Never modifies either writer or dataset_v1.json / gold_v1.json.
"""
from __future__ import annotations

import hashlib
import json
import re
import subprocess
import sys
from collections import Counter, defaultdict
from pathlib import Path
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[2]
AUDIT_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))

from memengine.proposals import compress as v1_compress
from memengine.proposals import extract as v1_extract
from memengine.vault import Vault
from memengine.writer import ingest as v11_ingest

STOP = {
    "a", "an", "the", "and", "or", "to", "for", "of", "in", "on", "with", "at",
    "by", "from", "as", "is", "are", "be", "we", "our", "it", "this", "that",
    "only", "than", "more", "over", "under", "after", "before", "when", "if",
}


def norm_tokens(s: str) -> set[str]:
    return {w for w in re.findall(r"[a-z0-9=._/-]+", s.casefold()) if w not in STOP}


def verify_freeze() -> dict:
    freeze = json.loads((AUDIT_DIR / "freeze.json").read_text(encoding="utf-8"))
    for name, expected in freeze["digests"].items():
        actual = hashlib.sha256((AUDIT_DIR / name).read_bytes()).hexdigest()
        if actual != expected:
            raise SystemExit(f"FREEZE MISMATCH for {name}: expected {expected}, got {actual}")
    return freeze


def match_score(text: str, gc: dict) -> float:
    """Transparent deterministic overlap score requiring solution anchor."""
    low = text.casefold()
    sol_hits = sum(1 for term in gc["solution_terms"] if term.casefold() in low)
    if sol_hits == 0:
        return 0.0
    topic_hits = sum(1 for term in gc["topic_terms"] if term.casefold() in low)
    # Require either >=1 topic hit beyond solution or solution >=2 chars matched directly
    if topic_hits == 0:
        return 0.0
    return (sol_hits / len(gc["solution_terms"])) + 0.5 * (topic_hits / len(gc["topic_terms"]))


def condition_hit(cond: str, text: str) -> bool:
    """True if normalized condition phrase or >=60% of its non-stop tokens appear in text."""
    c_low = cond.casefold()
    t_low = text.casefold()
    if c_low in t_low:
        return True
    ctoks = norm_tokens(cond)
    if not ctoks:
        return False
    return (len(ctoks & norm_tokens(text)) / len(ctoks)) >= 0.6


def parse_v11_evidence(prop: dict) -> list[dict]:
    out = []
    for s in prop.get("evidence", ()):
        out.append({"turn": s.get("turn"), "command": s.get("command"), "exit_code": s.get("exit_code")})
    return out


def parse_v1_evidence(claim_obj) -> list[dict]:
    out = []
    for ref in getattr(claim_obj, "evidence", ()):
        m = re.search(r"#(\d+)$", ref)
        out.append({"turn": int(m.group(1)) if m else None, "command": None, "exit_code": None})
    return out


def run_v1(conv: dict) -> dict:
    """Run V1 production entry point memengine.proposals.extract + compress."""
    try:
        claims, log = v1_extract(conv["turns"])
        notes, decisions = v1_compress(claims)
        admitted_ids = {n.sources[0] for n in notes if n.sources}
        items = []
        for c in claims:
            admitted = c.origin in admitted_ids
            # Find matching compressed note for scope if admitted
            matched_note = next((n for n in notes if n.sources and n.sources[0] == c.origin), None)
            items.append({
                "content": c.content,
                "polarity": c.polarity,
                "scope": list(matched_note.conditions) if matched_note else list(c.scope),
                "exclusions": list(c.exclusions),
                "origin_turn": int(c.origin.split("#")[-1]) if "#" in c.origin else None,
                "evidence": parse_v1_evidence(c),
                "admitted": admitted,
                "decision": "admitted" if admitted else "deferred",
                "retracted": bool(c.retractions),
                "uncertain": False,
                "policy": False,
                "needs_check": False,
                "raw_kind": matched_note.kind if matched_note else None,
            })
        return {"error": None, "items": items, "note_count": len(notes), "log": [list(x) for x in log], "decisions": [list(x) for x in decisions]}
    except Exception as exc:
        return {"error": repr(exc), "items": [], "note_count": 0, "log": [], "decisions": []}


def run_v11(conv: dict) -> dict:
    """Run V1.1 production entry point memengine.writer.ingest on an isolated vault."""
    try:
        with TemporaryDirectory() as tmp:
            vault = Vault(Path(tmp))
            res = v11_ingest(vault, conv["turns"], conv["id"], apply=True)
            statuses = vault.statuses("audit-check")
            non_proposed = [nid for nid, st in statuses.items() if st != "PROPOSED"]
            # Verify replay idempotency
            replay = v11_ingest(vault, conv["turns"], conv["id"], apply=True)
            items = []
            for row in res["results"]:
                p = row["proposal"]
                dec = row["decision"]
                items.append({
                    "content": p["content"],
                    "polarity": p["polarity"],
                    "scope": list(p["scope"]),
                    "exclusions": list(p["exclusions"]),
                    "origin_turn": p["origin"]["turn"],
                    "evidence": parse_v11_evidence(p),
                    "admitted": dec in ("supported", "policy"),
                    "decision": dec,
                    "retracted": dec == "withdrawn" or bool(p["invalidations"]),
                    "invalidations": [x["turn"] for x in p["invalidations"]],
                    "supersedes_turn": p["supersedes"]["turn"] if p["supersedes"] else None,
                    "uncertain": bool(p["uncertain"]),
                    "policy": bool(p["policy"]),
                    "needs_check": bool(p["needs_check"]),
                    "raw_id": row.get("id"),
                })
            return {
                "error": None,
                "items": items,
                "note_count": len(res["pending"]),
                "non_proposed_notes": non_proposed,
                "replay_pending": replay["pending"],
            }
    except Exception as exc:
        return {"error": repr(exc), "items": [], "note_count": 0, "non_proposed_notes": [], "replay_pending": []}


def evaluate_writer(name: str, dataset: list[dict], golds: list[dict], runner) -> dict:
    raw_runs = []
    totals = Counter()
    by_tag = defaultdict(Counter)
    by_domain = defaultdict(Counter)
    probe_results = []
    polarity_breakdown = defaultdict(Counter)
    failure_examples = defaultdict(list)

    for conv, g in zip(dataset, golds, strict=True):
        out = runner(conv)
        raw_runs.append({"id": conv["id"], "domain": conv["domain"], "tags": g["tags"], **out})
        if out["error"]:
            totals["errors"] += 1
            failure_examples["errors"].append({"id": conv["id"], "error": out["error"]})
            continue
        if out.get("non_proposed_notes"):
            totals["non_proposed_violations"] += len(out["non_proposed_notes"])
        if out.get("replay_pending"):
            totals["replay_non_idempotent"] += 1

        items = out["items"]
        admitted_items = [it for it in items if it["admitted"]]
        for it in items:
            totals[f"decision_{it['decision']}"] += 1
            if it["uncertain"]:
                totals["uncertain_proposals"] += 1

        totals["total_extracted"] += len(items)
        totals["total_admitted"] += len(admitted_items)

        active_golds = [c for c in g["gold_claims"] if c["should_persist"]]
        retracted_golds = [c for c in g["gold_claims"] if c["should_be_retracted"]]

        # Greedy 1-to-1 matching of active gold claims against ADMITTED items first,
        # and separately against ALL extracted items (for information-loss vs admission-loss).
        def match_pool(pool: list[dict], gold_list: list[dict]):
            pairs = []
            for gi, gc in enumerate(gold_list):
                for ii, it in enumerate(pool):
                    sc = match_score(it["content"], gc)
                    if sc > 0:
                        # Prefer exact origin turn match as tie-breaker
                        turn_bonus = 0.25 if it["origin_turn"] == gc["expected_turn"] else 0.0
                        pairs.append((sc + turn_bonus, gi, ii))
            pairs.sort(reverse=True)
            used_g, used_i, matched = set(), set(), {}
            for sc, gi, ii in pairs:
                if gi not in used_g and ii not in used_i:
                    used_g.add(gi)
                    used_i.add(ii)
                    matched[gi] = pool[ii]
            return matched, used_i

        matched_adm, used_adm_idx = match_pool(admitted_items, active_golds)
        matched_all, _ = match_pool(items, active_golds)
        matched_ret_all, _ = match_pool(items, retracted_golds)
        matched_ret_adm, _ = match_pool(admitted_items, retracted_golds)

        # Forbidden claims leaking into admitted notes
        for fb in g["forbidden_claims"]:
            for it in admitted_items:
                low = it["content"].casefold()
                if sum(1 for term in fb["topic_terms"] if term.casefold() in low) >= max(2, len(fb["topic_terms"]) - 1):
                    totals["forbidden_leaks"] += 1
                    failure_examples["forbidden_leaks"].append({"id": conv["id"], "reason": fb["reason"], "content": it["content"]})
                    break

        # Retracted gold claims evaluation
        for gi, gc in enumerate(retracted_golds):
            totals["retracted_gold"] += 1
            if gi in matched_ret_adm:
                totals["retracted_falsely_admitted"] += 1
                failure_examples["retracted_falsely_admitted"].append({"id": conv["id"], "claim_id": gc["claim_id"], "content": matched_ret_adm[gi]["content"]})
            elif gi in matched_ret_all and matched_ret_all[gi]["retracted"]:
                totals["retracted_properly_withdrawn"] += 1
            else:
                totals["retracted_dropped_or_missed"] += 1

        # Admitted items NOT matching any active gold claim -> false positive / unsupported extra
        for ii, it in enumerate(admitted_items):
            if ii not in used_adm_idx:
                totals["unmatched_admitted"] += 1
                failure_examples["unmatched_admitted"].append({"id": conv["id"], "content": it["content"], "decision": it["decision"]})

        # Active gold claims evaluation
        for gi, gc in enumerate(active_golds):
            totals["active_gold"] += 1
            for tag in g["tags"]:
                by_tag[tag]["active_gold"] += 1
            by_domain[g["domain"]]["active_gold"] += 1

            # Check special polarity category
            if gc["has_neg_language"] and gc["polarity"] == "positive":
                pcat = "pos_with_neg_lang"
            elif gc["polarity"] == "negative":
                pcat = "negative_instruction"
            else:
                pcat = "ordinary_positive"

            if gi in matched_all:
                it_any = matched_all[gi]
                totals["extracted_recall"] += 1
                for tag in g["tags"]:
                    by_tag[tag]["extracted_recall"] += 1
                if it_any["retracted"]:
                    totals["incorrect_retractions"] += 1
                    failure_examples["incorrect_retractions"].append({
                        "id": conv["id"], "claim_id": gc["claim_id"],
                        "content": it_any["content"], "invalidations": it_any.get("invalidations"),
                    })
                # Polarity accuracy on ALL extracted items matching active gold
                polarity_breakdown[pcat]["extracted_total"] += 1
                if it_any["polarity"] == gc["polarity"]:
                    totals["polarity_correct_all"] += 1
                    polarity_breakdown[pcat]["extracted_correct"] += 1
                else:
                    totals["polarity_wrong_all"] += 1
                    failure_examples[f"polarity_wrong_{pcat}"].append({
                        "id": conv["id"], "claim_id": gc["claim_id"],
                        "expected": gc["polarity"], "got": it_any["polarity"],
                        "admitted": it_any["admitted"], "decision": it_any["decision"],
                        "content": it_any["content"],
                    })
                # Evidence check on ALL extracted items
                exp_ev = gc["expected_evidence"]
                if exp_ev is not None:
                    totals["ev_expected_all"] += 1
                    evs = it_any["evidence"]
                    turn_ok = any(e["turn"] == exp_ev["turn"] for e in evs)
                    exact_ok = any(
                        e["turn"] == exp_ev["turn"]
                        and e["command"] == exp_ev["command"]
                        and e["exit_code"] == exp_ev["exit_code"]
                        for e in evs
                    )
                    if turn_ok:
                        totals["ev_turn_correct_all"] += 1
                    if exact_ok:
                        totals["ev_exact_correct_all"] += 1
                    if not turn_ok:
                        failure_examples["ev_missed_all"].append({
                            "id": conv["id"], "claim_id": gc["claim_id"],
                            "expected": exp_ev, "got": evs, "content": it_any["content"],
                        })
                else:
                    if it_any["evidence"] and gc["kind"] != "policy":
                        totals["spurious_evidence_all"] += 1

                # Condition check on ALL extracted items
                scope_blob = " | ".join(it_any["scope"])
                for cond in gc["conditions"]:
                    totals["cond_expected_all"] += 1
                    if condition_hit(cond, scope_blob):
                        totals["cond_in_scope_all"] += 1
                    if condition_hit(cond, it_any["content"] + " | " + scope_blob):
                        totals["cond_anywhere_all"] += 1
            else:
                totals["complete_info_loss"] += 1
                for tag in g["tags"]:
                    by_tag[tag]["complete_info_loss"] += 1
                failure_examples["complete_info_loss"].append({
                    "id": conv["id"], "claim_id": gc["claim_id"],
                    "expected_turn": gc["expected_turn"], "solution_terms": gc["solution_terms"],
                })

            if gi in matched_adm:
                it_adm = matched_adm[gi]
                totals["admitted_recall"] += 1
                for tag in g["tags"]:
                    by_tag[tag]["admitted_recall"] += 1
                by_domain[g["domain"]]["admitted_recall"] += 1

                # Unsupported observation admitted (no expected evidence and not policy)
                if gc["expected_evidence"] is None and gc["kind"] != "policy":
                    totals["unsupported_admitted"] += 1
                    failure_examples["unsupported_admitted"].append({
                        "id": conv["id"], "claim_id": gc["claim_id"],
                        "decision": it_adm["decision"], "content": it_adm["content"],
                        "evidence": it_adm["evidence"],
                    })

                if it_adm["polarity"] == gc["polarity"]:
                    totals["polarity_correct_adm"] += 1
                else:
                    totals["polarity_wrong_adm"] += 1

                # Evidence check on admitted
                exp_ev = gc["expected_evidence"]
                if exp_ev is not None:
                    totals["ev_expected_adm"] += 1
                    evs = it_adm["evidence"]
                    if any(e["turn"] == exp_ev["turn"] for e in evs):
                        totals["ev_turn_correct_adm"] += 1
                    if any(e["turn"] == exp_ev["turn"] and e["command"] == exp_ev["command"] and e["exit_code"] == exp_ev["exit_code"] for e in evs):
                        totals["ev_exact_correct_adm"] += 1

                # Conditions on admitted
                scope_blob = " | ".join(it_adm["scope"])
                for cond in gc["conditions"]:
                    totals["cond_expected_adm"] += 1
                    if condition_hit(cond, scope_blob):
                        totals["cond_in_scope_adm"] += 1
                    if condition_hit(cond, it_adm["content"] + " | " + scope_blob):
                        totals["cond_anywhere_adm"] += 1

        # Special probes (positive recommendations containing negative language)
        for pr in g["special_probes"]:
            hit = next((it for it in items if it["origin_turn"] == pr["turn"]), None)
            probe_results.append({
                "id": conv["id"],
                "turn": pr["turn"],
                "text": pr["text"],
                "expected_polarity": pr["expected_polarity"],
                "extracted": hit is not None,
                "got_polarity": hit["polarity"] if hit else None,
                "admitted": hit["admitted"] if hit else False,
                "decision": hit["decision"] if hit else "missed",
                "scope": hit["scope"] if hit else [],
                "evidence_turns": [e["turn"] for e in hit["evidence"]] if hit else [],
                "retracted": hit["retracted"] if hit else False,
                "uncertain": hit["uncertain"] if hit else False,
            })

    def ratio(num: int, den: int) -> float | None:
        return round(num / den, 4) if den else None

    adm_tp = totals["admitted_recall"]
    ext_tp = totals["extracted_recall"]
    summary = {
        "writer": name,
        "counts": dict(sorted(totals.items())),
        "metrics": {
            "admitted_precision": ratio(adm_tp, totals["total_admitted"]),
            "admitted_recall": ratio(adm_tp, totals["active_gold"]),
            "extracted_precision": ratio(ext_tp, totals["total_extracted"]),
            "extracted_recall": ratio(ext_tp, totals["active_gold"]),
            "complete_info_loss_rate": ratio(totals["complete_info_loss"], totals["active_gold"]),
            "condition_scope_rate_all": ratio(totals["cond_in_scope_all"], totals["cond_expected_all"]),
            "condition_anywhere_rate_all": ratio(totals["cond_anywhere_all"], totals["cond_expected_all"]),
            "condition_scope_rate_adm": ratio(totals["cond_in_scope_adm"], totals["cond_expected_adm"]),
            "condition_anywhere_rate_adm": ratio(totals["cond_anywhere_adm"], totals["cond_expected_adm"]),
            "evidence_turn_acc_all": ratio(totals["ev_turn_correct_all"], totals["ev_expected_all"]),
            "evidence_exact_acc_all": ratio(totals["ev_exact_correct_all"], totals["ev_expected_all"]),
            "evidence_turn_acc_adm": ratio(totals["ev_turn_correct_adm"], totals["ev_expected_adm"]),
            "evidence_exact_acc_adm": ratio(totals["ev_exact_correct_adm"], totals["ev_expected_adm"]),
            "polarity_acc_all": ratio(totals["polarity_correct_all"], totals["polarity_correct_all"] + totals["polarity_wrong_all"]),
            "polarity_acc_adm": ratio(totals["polarity_correct_adm"], totals["polarity_correct_adm"] + totals["polarity_wrong_adm"]),
            "incorrect_retractions": totals["incorrect_retractions"],
            "retracted_properly_withdrawn": totals["retracted_properly_withdrawn"],
            "retracted_falsely_admitted": totals["retracted_falsely_admitted"],
            "unsupported_admitted": totals["unsupported_admitted"],
            "forbidden_leaks": totals["forbidden_leaks"],
        },
        "polarity_breakdown": {k: dict(v) for k, v in sorted(polarity_breakdown.items())},
        "by_tag": {k: dict(v) for k, v in sorted(by_tag.items())},
        "by_domain": {k: dict(v) for k, v in sorted(by_domain.items())},
        "special_probes": probe_results,
        "failure_examples": {k: v[:12] for k, v in sorted(failure_examples.items())},
        "raw_runs": raw_runs,
    }
    return summary


def cli_smoke_test(sample_conv: dict) -> dict:
    with TemporaryDirectory() as tmp:
        payload = json.dumps(sample_conv["turns"])
        dry = subprocess.run(
            [sys.executable, "-m", "memengine", "--vault", tmp, "ingest", "--conversation", sample_conv["id"]],
            input=payload, text=True, capture_output=True, cwd=ROOT, check=False,
        )
        app = subprocess.run(
            [sys.executable, "-m", "memengine", "--vault", tmp, "ingest", "--conversation", sample_conv["id"], "--apply"],
            input=payload, text=True, capture_output=True, cwd=ROOT, check=False,
        )
        rep = subprocess.run(
            [sys.executable, "-m", "memengine", "--vault", tmp, "ingest", "--conversation", sample_conv["id"], "--apply"],
            input=payload, text=True, capture_output=True, cwd=ROOT, check=False,
        )
        return {
            "dry_rc": dry.returncode,
            "dry_applied": json.loads(dry.stdout)["applied"] if dry.returncode == 0 else None,
            "dry_pending_count": len(json.loads(dry.stdout)["pending"]) if dry.returncode == 0 else None,
            "apply_rc": app.returncode,
            "apply_applied": json.loads(app.stdout)["applied"] if app.returncode == 0 else None,
            "apply_pending_count": len(json.loads(app.stdout)["pending"]) if app.returncode == 0 else None,
            "replay_rc": rep.returncode,
            "replay_pending_count": len(json.loads(rep.stdout)["pending"]) if rep.returncode == 0 else None,
            "dry_stderr": dry.stderr.strip(),
            "apply_stderr": app.stderr.strip(),
        }


def main() -> None:
    freeze = verify_freeze()
    dataset = json.loads((AUDIT_DIR / "dataset_v1.json").read_text(encoding="utf-8"))
    golds = json.loads((AUDIT_DIR / "gold_v1.json").read_text(encoding="utf-8"))

    v1 = evaluate_writer("v1_proposals_extract", dataset, golds, run_v1)
    v11 = evaluate_writer("v1.1_writer_ingest", dataset, golds, run_v11)
    cli = cli_smoke_test(dataset[0])

    # Compact summary without raw_runs
    summary = {
        "freeze_verified": freeze["digests"],
        "cli_smoke": cli,
        "v1": {k: v for k, v in v1.items() if k != "raw_runs"},
        "v11": {k: v for k, v in v11.items() if k != "raw_runs"},
    }
    (AUDIT_DIR / "results_summary.json").write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")
    (AUDIT_DIR / "results_raw_v1.json").write_text(json.dumps(v1["raw_runs"], indent=2) + "\n", encoding="utf-8")
    (AUDIT_DIR / "results_raw_v11.json").write_text(json.dumps(v11["raw_runs"], indent=2) + "\n", encoding="utf-8")

    print("=== CLI SMOKE (conv_01) ===")
    print(json.dumps(cli, indent=2))
    print("\n=== V1 METRICS ===")
    print(json.dumps(v1["metrics"], indent=2))
    print("\n=== V1.1 METRICS ===")
    print(json.dumps(v11["metrics"], indent=2))
    print("\n=== V1.1 COUNTS ===")
    print(json.dumps(v11["counts"], indent=2))
    print("\n=== V1.1 POLARITY BREAKDOWN ===")
    print(json.dumps(v11["polarity_breakdown"], indent=2))
    print("\n=== V1.1 SPECIAL PROBES (pos_with_neg_lang) ===")
    for p in v11["special_probes"]:
        print(f"  {p['id']} t{p['turn']}: ext={p['extracted']} pol={p['got_polarity']} (exp={p['expected_polarity']}) dec={p['decision']} adm={p['admitted']} ret={p['retracted']} unc={p['uncertain']} ev={p['evidence_turns']} scope={p['scope']} | {p['text']}")


if __name__ == "__main__":
    main()
