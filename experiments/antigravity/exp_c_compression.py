"""Track C: Shootout of 7 deterministic compression algorithms on 8 Tier 2 logs
plus lengthened noisy 75-turn stress variants.
"""
from __future__ import annotations

import copy
import json
import random
import re
from pathlib import Path

from research.tokenizer import count_tokens

RE_REJECT = re.compile(
    r"\b(failed|rejected|dropped|dropping|reverting|not viable|ruled out|ineffective|disallowed|persisted|stuck|broke|worsened|caused|didn't|won't|does not prevent|does not coordinate|did not touch|not safe|absolutely not|no\. unit tests)\b",
    re.IGNORECASE,
)
RE_PIVOT = re.compile(r"\b(pivot|aha|two separate bugs|root cause|actually)\b", re.IGNORECASE)
RE_EVIDENCE = re.compile(r"\b(exit code 0|exit 0|verified|passed|converged|matched \d|identical bit|succeeded|dropped to zero)\b", re.IGNORECASE)
RE_COND = re.compile(r"\b(only|requires|must|unsafe on|does not apply|applies|caveat|edge case|unless|same .* cluster|strictly positive|host-only|domain unset|exclude suspend|allowlist|ttl >=|ttl>=|not nfs|cross-origin|cross-cluster|single-node|architecture|dst|ambiguous)\b", re.IGNORECASE)
RE_HYPOTH = re.compile(r"\b(first hypothesis|second hypothesis|third hypothesis|fourth check|option \d|proposed)\b", re.IGNORECASE)
RE_CMD = re.compile(r"\b(running:|pytest |python3 |unittest )\b", re.IGNORECASE)
RE_KEYWORD = re.compile(r"\b(fix|fixed|exit|test|verified|passed|pivot|ttl|wal|utf-8|log-space|dual-write|parity|mutex|fsum|threads|csrf|monotonic|vary: origin)\b", re.IGNORECASE)

NOISE_LINES = [
    "Checking CI queue status; nothing relevant changed.",
    "Updated meeting invite title for tomorrow's standup.",
    "Unrelated styling note: bumped button border radius to 6px.",
    "Re-ran linter check on unrelated markdown docs.",
    "Confirmed staging dashboard banner text looks fine.",
    "Side chatter: coffee break before checking next hypothesis.",
    "Archived unrelated Q2 spreadsheet snapshot.",
    "Reminder: rotate old sandbox demo screenshot later.",
]


def _make_comp(strategy: str, kept: list[int], rejected: list[int], lines: list[str], extra: dict | None = None) -> dict:
    return {
        "strategy": strategy,
        "kept_turns": sorted(set(kept)),
        "rejected_turns": sorted(set(rejected)),
        "text": "\n".join(lines),
        **(extra or {}),
    }


def c_tail_window(turns: list[dict], k: int = 8) -> dict:
    picked = turns[-k:]
    return _make_comp(f"TailWindow({k})", [t["turn"] for t in picked], [], [f"[t{t['turn']}] {t['text']}" for t in picked])


def c_keyword_receipt(turns: list[dict]) -> dict:
    picked = [t for t in turns if RE_KEYWORD.search(t["text"])]
    return _make_comp("KeywordReceipt", [t["turn"] for t in picked], [], [f"[t{t['turn']}] {t['text']}" for t in picked])


def c_structured_pivot_v2(turns: list[dict]) -> dict:
    kept, rej, lines = [], [], []
    for t in turns:
        txt, tn = t["text"], t["turn"]
        if RE_PIVOT.search(txt) or RE_EVIDENCE.search(txt):
            kept.append(tn)
            lines.append(f"[CORE t{tn}] {txt}")
        elif RE_REJECT.search(txt):
            rej.append(tn)
            lines.append(f"[REJECTED t{tn}] {txt}")
        elif RE_COND.search(txt):
            kept.append(tn)
            lines.append(f"[COND t{tn}] {txt}")
    return _make_comp("StructuredPivotV2", kept, rej, lines)


def c_evidence_first_backward(turns: list[dict]) -> dict:
    """Finds exit-0/verified evidence turns, then walks backward for pivot, fix, and conditions."""
    ev_idxs = [i for i, t in enumerate(turns) if RE_EVIDENCE.search(t["text"]) and not RE_REJECT.search(t["text"])]
    piv_idxs = [i for i, t in enumerate(turns) if RE_PIVOT.search(t["text"])]
    last_ev = ev_idxs[-1] if ev_idxs else len(turns) - 1
    first_piv = piv_idxs[0] if piv_idxs else max(0, last_ev - 6)

    kept, rej, lines = [], [], []
    for i, t in enumerate(turns):
        txt, tn = t["text"], t["turn"]
        if RE_REJECT.search(txt) and not RE_EVIDENCE.search(txt):
            rej.append(tn)
            lines.append(f"[NEGATIVE t{tn}] {txt}")
        elif i in ev_idxs or i in piv_idxs or (first_piv <= i <= last_ev and (RE_COND.search(txt) or RE_CMD.search(txt))):
            kept.append(tn)
            lines.append(f"[CHAIN t{tn}] {txt}")
        elif i > last_ev and RE_COND.search(txt):
            kept.append(tn)
            lines.append(f"[CAVEAT t{tn}] {txt}")
    return _make_comp("EvidenceFirstBackward", kept, rej, lines)


def c_state_machine(turns: list[dict]) -> dict:
    """Tracks state: EXPLORE -> HYPOTHESIS -> TESTED_FAIL | VERIFIED -> CONDITIONS."""
    state = "EXPLORE"
    kept, rej, lines = [], [], []
    for t in turns:
        txt, tn = t["text"], t["turn"]
        if RE_PIVOT.search(txt):
            state = "FIX"
            kept.append(tn)
            lines.append(f"[PIVOT t{tn}] {txt}")
        elif RE_EVIDENCE.search(txt) and RE_CMD.search(txt) or ("exit code 0" in txt.lower()):
            state = "VERIFIED"
            kept.append(tn)
            lines.append(f"[VERIFIED t{tn}] {txt}")
        elif RE_REJECT.search(txt):
            rej.append(tn)
            lines.append(f"[FAILED t{tn}] {txt}")
            if state != "VERIFIED":
                state = "EXPLORE"
        elif RE_HYPOTH.search(txt):
            state = "HYPOTHESIS"
            # Do NOT keep raw unverified hypothesis unless verified
        elif state in ("FIX", "VERIFIED") and (RE_COND.search(txt) or RE_CMD.search(txt) or RE_EVIDENCE.search(txt)):
            kept.append(tn)
            lines.append(f"[{state} t{tn}] {txt}")
        elif RE_COND.search(txt) and any(k in txt.lower() for k in ("only", "must", "requires", "unless", "caveat", "unsafe on", "host-only")):
            kept.append(tn)
            lines.append(f"[COND t{tn}] {txt}")
    return _make_comp("StateMachineExtractor", kept, rej, lines)


def c_hierarchical_two_tier(turns: list[dict]) -> dict:
    """Produces L1 (2-line card) + L2 (verified + conditions + negative knowledge)."""
    pivot_lines = [t for t in turns if RE_PIVOT.search(t["text"])]
    ev_lines = [t for t in turns if "exit code 0" in t["text"].lower() or (RE_EVIDENCE.search(t["text"]) and not RE_REJECT.search(t["text"]))]
    cond_lines = [t for t in turns if RE_COND.search(t["text"]) and not RE_REJECT.search(t["text"])]
    neg_lines = [t for t in turns if RE_REJECT.search(t["text"])]

    kept = [t["turn"] for t in (pivot_lines + ev_lines + cond_lines)]
    rej = [t["turn"] for t in neg_lines]
    l1 = f"CARD: {(pivot_lines[-1]['text'] if pivot_lines else 'no pivot')[:100]} | VERIFIED: {bool(ev_lines)}"
    l2 = [f"[P t{t['turn']}] {t['text']}" for t in pivot_lines]
    l2 += [f"[V t{t['turn']}] {t['text']}" for t in ev_lines]
    l2 += [f"[C t{t['turn']}] {t['text']}" for t in cond_lines]
    l2 += [f"[N t{t['turn']}] {t['text']}" for t in neg_lines]
    return _make_comp("HierarchicalL1L2", kept, rej, [l1] + l2, extra={"l1_tokens": count_tokens(l1)})


def c_atomic_fact_graph(turns: list[dict]) -> dict:
    """Typed atomic facts with explicit provenance turn links + separated negative slot."""
    facts = []
    kept, rej, lines = [], [], []
    for t in turns:
        txt, tn = t["text"], t["turn"]
        is_piv = bool(RE_PIVOT.search(txt))
        is_ev = bool(RE_EVIDENCE.search(txt))
        is_neg = bool(RE_REJECT.search(txt))
        is_cnd = bool(RE_COND.search(txt))
        if is_piv:
            facts.append(("PIVOT", tn, txt))
            kept.append(tn)
        elif is_ev and not is_neg:
            facts.append(("EVIDENCE", tn, txt))
            kept.append(tn)
        elif is_cnd and not is_neg:
            facts.append(("CONDITION", tn, txt))
            kept.append(tn)
        elif is_neg:
            facts.append(("NEGATIVE", tn, txt))
            rej.append(tn)
    for kind, tn, txt in facts:
        lines.append(f"{kind}(src=t{tn}): {txt}")
    # Only emit concise summary of facts with verified or pivot anchor
    return _make_comp("AtomicFactGraph", kept, rej, lines, extra={"fact_count": len(facts)})


def _lengthen_with_noise(inp: dict, ann: dict, target_turns: int = 75, seed: int = 42) -> tuple[dict, dict]:
    rng = random.Random(seed)
    inp2 = copy.deepcopy(inp)
    ann2 = copy.deepcopy(ann)
    cur = len(inp2["turns"])
    need = max(0, target_turns - cur)
    # Prepend noise turns at beginning & scatter inside (shifting turn indices!)
    inserted_at = sorted(rng.choices(range(cur + 1), k=need))
    new_turns = []
    old_to_new: dict[int, int] = {}
    ins_ptr = 0
    for old_i, t in enumerate(inp2["turns"], start=1):
        while ins_ptr < len(inserted_at) and inserted_at[ins_ptr] == old_i - 1:
            new_turns.append({
                "turn": len(new_turns) + 1,
                "speaker": "chatter",
                "role": "noise",
                "text": rng.choice(NOISE_LINES),
            })
            ins_ptr += 1
        new_tn = len(new_turns) + 1
        old_to_new[old_i] = new_tn
        t2 = dict(t)
        t2["turn"] = new_tn
        new_turns.append(t2)
    while ins_ptr < len(inserted_at):
        new_turns.append({"turn": len(new_turns) + 1, "speaker": "chatter", "role": "noise", "text": rng.choice(NOISE_LINES)})
        ins_ptr += 1

    inp2["turns"] = new_turns
    ann2["pivot_turn"] = old_to_new[ann["pivot_turn"]]
    ann2["evidence"]["turn"] = old_to_new[ann["evidence"]["turn"]]
    for fld in ("critical_facts", "applicability_conditions", "dead_ends"):
        for item in ann2[fld]:
            item["source_turns"] = [old_to_new[x] for x in item["source_turns"]]
    ann2["discardable_turns"] = [old_to_new[x] for x in ann["discardable_turns"]]
    return inp2, ann2


def _eval_set(pairs: list[tuple[dict, dict]]) -> dict:
    algos = [c_tail_window, c_keyword_receipt, c_structured_pivot_v2, c_evidence_first_backward,
             c_state_machine, c_hierarchical_two_tier, c_atomic_fact_graph]
    summary = {}
    for fn in algos:
        cf_h = cf_n = cnd_h = cnd_n = piv_h = ev_h = de_leak = de_tot = disc_k = 0
        ratios = []
        for inp, ann in pairs:
            comp = fn(inp["turns"])
            full_tok = sum(count_tokens(t["text"]) for t in inp["turns"])
            comp_tok = count_tokens(comp["text"])
            ratios.append(comp_tok / max(1, full_tok))
            kept = set(comp["kept_turns"])
            rej = set(comp["rejected_turns"])
            cf_h += sum(1 for it in ann["critical_facts"] if set(it["source_turns"]) & kept)
            cf_n += len(ann["critical_facts"])
            cnd_h += sum(1 for it in ann["applicability_conditions"] if set(it["source_turns"]) & kept)
            cnd_n += len(ann["applicability_conditions"])
            piv_h += int(ann["pivot_turn"] in kept)
            ev_h += int(ann["evidence"]["turn"] in kept)
            for de in ann["dead_ends"]:
                st = set(de["source_turns"])
                if (st & kept) and not (st & rej):
                    de_leak += 1
            de_tot += len(ann["dead_ends"])
            disc_k += len(set(ann["discardable_turns"]) & (kept | rej))
        summary[fn(pairs[0][0]["turns"])["strategy"]] = {
            "ratio": round(sum(ratios) / len(ratios), 3),
            "cf_ret": round(cf_h / cf_n, 3),
            "cond_ret": round(cnd_h / cnd_n, 3),
            "pivot": f"{piv_h}/{len(pairs)}",
            "evidence": f"{ev_h}/{len(pairs)}",
            "de_unlabelled_leaks": f"{de_leak}/{de_tot}",
            "disc_kept": disc_k,
        }
    return summary


def run_all() -> dict:
    base = Path("benchmarks/drafts/tier2_logs_v1")
    clean = []
    noisy75 = []
    for i, p in enumerate(sorted((base / "inputs").glob("*.json"))):
        inp = json.loads(p.read_text())
        ann = json.loads((base / "annotations" / p.name).read_text())
        clean.append((inp, ann))
        noisy75.append(_lengthen_with_noise(inp, ann, target_turns=75, seed=500 + i))
    return {
        "clean_8logs_30_36t": _eval_set(clean),
        "noisy_8logs_75t": _eval_set(noisy75),
    }


def main() -> int:
    res = run_all()
    print(json.dumps(res, indent=2))
    Path("experiments/antigravity/out_exp_c_compression.json").write_text(json.dumps(res, indent=2) + "\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
