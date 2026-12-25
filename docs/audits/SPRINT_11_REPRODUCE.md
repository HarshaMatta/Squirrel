# Sprint 11 evaluation reproduction

The measured production and test commit is `0f09f27df4db0ece2826005aeedaecfadfa90ed1`. Its parent is the preserved Sprint 10.3 commit. The evaluation runner is committed with the audit documents. It can be invoked by absolute path while the current directory is a clean checkout of the measured commit.

Requirements are Python 3.12, the original approval traces at `~/SquirrelLab11Dev/traces.jsonl`, the Experiment 11B scorecard and controls at `~/SquirrelLab11B`, and the existing pinned Qwen 4B model served by local Ollama. The runner verifies the Experiment 11 trace SHA-256 against the 11B audit and checks the frozen Sprint 10.3 approval fixture hash. It pins inference to loopback and verifies the installed model digest before and after each semantic run.

From a clean checkout of the candidate, with `runner` pointing to the committed `tools/approval_sprint_11.py` in the audit worktree:

    rtk proxy python3.12 -B -W error -m unittest -q
    run_dir="$(mktemp -d)"
    rtk proxy python3.12 -B "$runner" --frozen-commit "$(git rev-parse HEAD)" --out "$run_dir/offline" --modes deterministic
    rtk proxy python3.12 -B "$runner" --frozen-commit "$(git rev-parse HEAD)" --out "$run_dir/semantic" --modes local_model hybrid --suites experiment11 familiar soft_hedged frozen

For the independent permission review, also from the candidate:

    rtk proxy python3.12 -B ../reviewer-10.2/tools/policy_review.py --guarded --out "$run_dir/independent-policy.json"
    rtk proxy env PYTHONPATH=. python3.12 -B ../reviewer-10.2/tools/independent_probes.py

Output directories must be new. The runner emits a JSON summary and JSONL case traces per suite and mode. Traces include model requests and replies, extraction metadata, persisted rules where applicable, and simulated outcomes. The frozen challenge uses the original scorer and workflow. The historical banks have extraction labels and no operation identifiers, so they are scored at extraction and never presented as execution trials. Experiment 11 cases do not have a hidden source. Disclosure observations come from the frozen bank and independent permission review. Controlled interventions reuse the 11B inputs and translate the injected responses into the new recognition and grounding protocol.

The completed measurements are stored locally under the audit worktree's ignored `results/sprint-11` directory. The committed scorecard records their SHA-256 values. Do not use the independent holdout with this runner.

## Runtime configuration

Offline Service retains `SQUIRREL_APPROVAL_METHOD=deterministic` by default. For local experiments, set `SQUIRREL_APPROVAL_METHOD=local_model` or `hybrid` and `SQUIRREL_APPROVAL_MODEL=qwen3:4b-instruct-2507-q4_K_M`. Configure optional `approval_aliases` only through the trusted Service constructor. This sprint's evidence does not support enabling semantic extraction for production by default.
