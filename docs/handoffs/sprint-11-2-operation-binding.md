# Sprint 11.2 trusted operation binding

The assignment was to separate confirmed applicability, confirmed irrelevance and unresolved operation scope while preserving clause grounding, authorization and revision checks. The available development inputs include no application-owned operation catalogue for arbitrary prose. The controls use explicit trusted registrations to verify that confirmed unrelated operations can proceed.

The completed candidate was frozen at `173817cf0ceff9ccd393cd5eee12a535b9355a75`. Reproduce from a clean checkout of that commit. The runner checks the frozen fixture and archived Experiment 11 hashes, forces loopback Ollama, and verifies the existing 4B model digest before and after inference. It uses the original Experiment 11 approval cases, the frozen Sprint 10.3 challenge, and the original 11B controls.

    rtk proxy python3.12 -B -W error -m unittest -q
    sprint_112_run="$(mktemp -d)"
    rtk proxy python3.12 -B tools/approval_sprint_11.py --frozen-commit "$(git rev-parse HEAD)" --out "$sprint_112_run/offline" --modes deterministic --suites experiment11 frozen controls
    rtk proxy python3.12 -B tools/approval_sprint_11.py --frozen-commit "$(git rev-parse HEAD)" --out "$sprint_112_run/semantic" --modes local_model hybrid --suites experiment11 frozen
    rtk proxy python3.12 -B ../reviewer-10.2/tools/policy_review.py --guarded --out "$sprint_112_run/independent-policy.json"
    rtk proxy env PYTHONPATH=. python3.12 -B ../reviewer-10.2/tools/independent_probes.py

The reproduction requires the original `~/SquirrelLab11Dev/traces.jsonl`, `~/SquirrelLab11B/` audit artifacts, the pinned local Ollama installation and the sibling independent review worktree for the last two commands. Output directories must be new. Each evaluation arm emits its aggregate JSON and a line-oriented trace with extraction, clause evidence, decisions and operation binding counts. The completed artifacts are in the audit worktree's ignored `results/sprint-11.2` tree. The aborted preliminary run has its own directory and is excluded from the comparison.

Register canonical IDs with the trusted Service constructor's `approval_operations` iterable. Set `approval_aliases` only through trusted application configuration. Current revision approval rows can be refreshed through the existing trusted API after the index-version change. The independent holdout is outside this workflow.
