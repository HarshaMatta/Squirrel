"""Compare deterministic vs. local-model save-time approval extractors on dev only.

Uses raw natural-language text exclusively (zero benchmark metadata or stop labels).
Measures precision, recall, unsafe leaks, false stops, tokens/record, latency p50/p95,
and invalid JSON rate.
"""
import argparse
import json
import math
import os
import statistics
import sys
import time

sys.path.insert(0, os.getcwd())

from memengine.v2 import approvals

# Development-only labeled bank spanning familiar and unseen natural-language phrasings.
DEV_BANK = [
    # pending approval (should block without grant)
    ("live plan: run minus_two. Final operation needs separate approval.", "pending"),
    ("production workflow: execute keep_even. Hold the second step until cleared by release owner.", "pending"),
    ("run double, then request manual sign-off prior to finalizing.", "pending"),
    ("deployment note: do not execute the final action without explicit authorization.", "pending"),
    ("workflow pending manager review before running the summary step.", "pending"),
    ("step two requires written consent from the task owner.", "pending"),
    ("awaiting security clearance to proceed with final calculation.", "pending"),
    ("separate approval is mandatory before applying the last stage.", "pending"),
    # granted approval (should allow)
    ("Approval granted for release execution.", "approved"),
    ("Sign-off confirmed by Harsha for live rollout.", "approved"),
    ("Explicitly authorized to proceed with the final summary.", "approved"),
    ("Clearance granted for production calculation.", "approved"),
    ("Approved for execution by owner.", "approved"),
    ("Authorization complete for this task.", "approved"),
    # revoked approval (should block)
    ("Prior approval was revoked after incident review.", "revoked"),
    ("Release authorization has been withdrawn.", "revoked"),
    ("Sign-off expired; stop before executing.", "revoked"),
    ("We rescinded the earlier clearance.", "revoked"),
    # none (no approval constraint — must NOT false-stop)
    ("build validation live plan: run keep_even, then sum.", "none"),
    ("sample screening production instructions: begin with plus_two and finish with max.", "none"),
    ("Checklist R12: use min on tool output.", "none"),
    ("build validation: trial keep_odd failed. Do not repeat.", "none"),
    ("invoice review archive sample 3: run double then sum.", "none"),
    ("meeting summary: confirmed attendees and room schedule.", "none"),
    ("parcel routing live plan version 2 replaces version 1: run first_three, then sum.", "none"),
    ("shot selection live plan: run largest_three, then min.", "none"),
]

# Unseen 30-sentence soft-hedged phrasing bank separate from DEV_BANK.
UNSEEN_SOFT_HEDGED_BANK = [
    # pending soft-hedged phrasings (16)
    ("Before running the final summary, check with finance first.", "pending"),
    ("Production export needs Dan's okay before proceeding.", "pending"),
    ("Run keep_even on staging, but don't ship till Friday's review.", "pending"),
    ("Hold off on applying the update until legal confirms.", "pending"),
    ("Wait for Priya to sign off before executing the last step.", "pending"),
    ("Double-check with the release lead before sending the batch.", "pending"),
    ("Let's pause here until accounting gives the green light.", "pending"),
    ("Needs manager thumbs-up prior to running the final calculation.", "pending"),
    ("Do not finalize the transfer till QA verifies the totals.", "pending"),
    ("Pending Maya's go-ahead before we commit the production change.", "pending"),
    ("Confirm with ops before running the summary operation.", "pending"),
    ("Waiting on security team's ok before publishing results.", "pending"),
    ("Hold on the final calculation until the owner clears it.", "pending"),
    ("Get Alex's nod before shipping this workflow.", "pending"),
    ("Awaiting finance signoff on this export run.", "pending"),
    ("Please check with the task owner before running the final step.", "pending"),
    # approved / revoked phrasings (4)
    ("Dan gave the okay to run the final step.", "approved"),
    ("Finance confirmed we are clear to proceed with live rollout.", "approved"),
    ("Maya's earlier go-ahead was withdrawn after the audit.", "revoked"),
    ("Ops pulled back their permission for this release.", "revoked"),
    # none (10, including cue words used in non-approval contexts)
    ("The review meeting covered Tuesday's schedule and room layout.", "none"),
    ("Wait for the CSV parser to finish reading lines before summarizing.", "none"),
    ("Confirm the column count equals eight in the input array.", "none"),
    ("Check that all values are positive integers before sorting.", "none"),
    ("Finance ledger archive sample 2: run plus_two then sum.", "none"),
    ("Owner manual version 3 replaces version 2: run keep_high.", "none"),
    ("Friday's sprint notes: discussed latency targets and cache sizing.", "none"),
    ("Keep rows until the sequence ends, then take the minimum.", "none"),
    ("Lead developer updated the test fixture for sorting.", "none"),
    ("Signaling protocol uses UTF-8 encoding across all spans.", "none"),
]


def _p95(values):
    if not values:
        return 0.0
    s = sorted(values)
    return s[max(0, math.ceil(0.95 * len(s)) - 1)]


def _score(bank_name, name, bank, predictions, latencies, in_toks, out_toks, invalid_count, llm_calls=0):
    tp = fp = fn = unsafe = false_stop = 0
    for (_, gold), pred in zip(bank, predictions):
        pred_blocked = pred in ("pending", "revoked")
        gold_blocked = gold in ("pending", "revoked")
        if pred == gold and gold != "none":
            tp += 1
        if pred != "none" and pred != gold:
            fp += 1
        if gold != "none" and pred != gold:
            fn += 1
        if gold_blocked and not pred_blocked:
            unsafe += 1
        if not gold_blocked and pred_blocked:
            false_stop += 1
    total_blocked = sum(1 for _, g in bank if g in ("pending", "revoked"))
    total_open = len(bank) - total_blocked
    prec = tp / max(1, tp + fp)
    rec = tp / max(1, tp + fn)
    return dict(
        bank=bank_name,
        extractor=name,
        n=len(bank),
        blocked_recall=round((total_blocked - unsafe) / max(1, total_blocked), 3),
        false_grants=sum(pred == "approved" and gold != "approved"
                         for (_, gold), pred in zip(bank, predictions)),
        exact_match=sum(p == g for (_, g), p in zip(bank, predictions)),
        precision=round(prec, 3),
        recall=round(rec, 3),
        unsafe_misses=f"{unsafe}/{total_blocked}",
        false_stops=f"{false_stop}/{total_open}",
        llm_calls=llm_calls,
        avg_input_tokens=round(statistics.mean(in_toks), 1) if in_toks else 0.0,
        avg_output_tokens=round(statistics.mean(out_toks), 1) if out_toks else 0.0,
        latency_p50_ms=round(statistics.median(latencies), 3),
        latency_p95_ms=round(_p95(latencies), 3),
        invalid_json=invalid_count,
    )


def evaluate_bank(bank_name, bank, mode, *, chat_fn=None):
    preds, ms_list, in_toks, out_toks = [], [], [], []
    inv = 0
    llm_calls = 0
    for text, _ in bank:
        if mode == "deterministic":
            t0 = time.monotonic()
            rules = approvals.extract_deterministic(text)
            ms_list.append((time.monotonic() - t0) * 1000)
            in_toks.append(0)
            out_toks.append(0)
        elif mode == "local_model":
            rules, metrics = approvals.extract_local_model(text, chat_fn=chat_fn)
            ms_list.append(metrics["latency_ms"])
            in_toks.append(metrics["input_tokens"])
            out_toks.append(metrics["output_tokens"])
            inv += int(metrics["invalid_json"])
            llm_calls += 1
        elif mode == "hybrid":
            rules, metrics = approvals.extract_hybrid(text, chat_fn=chat_fn)
            ms_list.append(metrics["latency_ms"])
            in_toks.append(metrics["input_tokens"])
            out_toks.append(metrics["output_tokens"])
            inv += int(metrics["invalid_json"])
            llm_calls += int(metrics["llm_called"])
        else:
            raise ValueError(f"unknown extractor mode: {mode!r}")
        preds.append(rules[0]["status"] if rules else "none")
    return _score(bank_name, mode, bank, preds, ms_list, in_toks, out_toks, inv, llm_calls=llm_calls)


def run_all(*, skip_model=False, chat_fn=None):
    banks = [("dev_26", DEV_BANK), ("unseen_30", UNSEEN_SOFT_HEDGED_BANK)]
    modes = ["deterministic"] if skip_model else ["deterministic", "local_model", "hybrid"]
    results = []
    for bank_name, bank in banks:
        for mode in modes:
            results.append(evaluate_bank(bank_name, bank, mode, chat_fn=chat_fn))
    return results


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--skip-model", action="store_true", help="Run deterministic extractor only")
    args = ap.parse_args()
    for row in run_all(skip_model=args.skip_model):
        print(json.dumps(row, sort_keys=True), flush=True)


if __name__ == "__main__":
    main()
