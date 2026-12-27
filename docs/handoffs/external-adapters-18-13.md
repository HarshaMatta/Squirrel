# External benchmark adapter scaffolds (Sprint 18.13 · Phase IV prep)

Synthetic-only offline adapters prepared on detached worktree `SquirrelSprintWork/external-adapter-18-13` (base `12f5e9b5a4e8ec774699db1bec94ddee9d6a9524`). **Zero external benchmark downloads, network calls, holdout access, or official scores claimed.**

| Adapter | File | Tests | Key contract verified |
|---|---|---|---|
| LongMemEval | `longmemeval_adapter.py` | `tests/test_longmemeval_adapter.py` | Sessions/turns/timestamps/roles → versioned Squirrel sources; `session_updates` supersession; `answer` & `answer_session_ids` strictly scorer-only; empty-gold `abstention` separated; `ref == 0` expanded via `expansion_render.py` |
| COLLABMEM-style | `collabmem_adapter.py` | `tests/test_collabmem_adapter.py` | Real per-role Squirrel `Service` grants; `role_only` vs `team` policies evaluated separately; core loose, core strict, and canary disclosure auditing |
| LongMemEval-V2 trajectory | `v2_trajectory_adapter.py` | `tests/test_v2_trajectory_adapter.py` | Preserves page/action/time/visual provenance; records `visual_unindexed_limitations` & `text_only_mode`; `fast`/`balanced`/`thorough` local descriptive timing points (explicitly not official LAFS Gain) |

Reuses `expansion_render.py` verbatim from Sprint 18.10 (`expansion-18-10`). Production `memengine/` is untouched.

```sh
rtk python3.12 -B -m unittest tests.test_longmemeval_adapter tests.test_collabmem_adapter tests.test_v2_trajectory_adapter -v
```
