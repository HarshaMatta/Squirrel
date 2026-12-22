# Evidence index · Astra 01

Read AUDIT.md for decision, finding IDs and minimal counterexamples. GRAPH.tsv records every ordered Tier 3 query. R active = E active ∪ R_only since E_only is empty. COVERAGE.tsv links each tracked path and blob to raw SHA-256, review depth and associated finding, including mappings from outputs to scripts. RUNS.tsv lists 74 measured test, experiment and probe invocations. Exit and elapsed seconds are for the whole subprocess. Inspection, inventory and report preparation are excluded. No raw logs, repositories, programs or transcripts are included.

## Reproduction boundaries

From either repository inspect worktree list --porcelain, status --porcelain=v1 --untracked-files=all, rev-parse HEAD, merge-base and ls-tree -r with GIT_OPTIONAL_LOCKS=0. Use git archive on the full SHAs in AUDIT.md. Unpack into **new** temporary E and R directories, without .git. Make W by copying R before experiments. Use a scratch home, temporary directory and cache, PYTHONDONTWRITEBYTECODE=1, LC_ALL=en_US.UTF-8 and the hash seed shown. Python3 in RUNS means 3.14.5. Run repository commands only in those copies. Test suite entry points were inspected for filesystem, child processes, repository metadata, temporary vault and SQLite use. W outputs replace its disposable copies. A failed experiment may leave the archived file in W. Never count file existence as success. E intentionally reports null commit/dirty without Git. Archive identity is recorded externally. No Git-dependent live differential was run.

Snapshot comparison references are 4157155d77cb116a77b5d34a17412651b5e751d6 (E) and f7a04d4fc027ea6db6c8da7e2ef3349754358384 (R). E delta only ENGINEERING, STATUS, codex-01 handoff, nightshift report and progress. R delta +89,110 / −143 lines. From bac3bd9 to R tip only five Wave 4 programs, five output files, report and progress. The most recent reports and ledger are claims to compare with reruns. External citations were not verified under the local-only mandate.

## Reproduction recipes for scratch-only probes

The .py filenames in RUNS outside the exported projects refer to disposable audit probes. The following recipes and the finding traces specify inputs and checks without distributing those files. Import E before R only for mixed engine/data checks. Use R alone for the research runner and run from R or W for cwd-relative drafts.

|Probe|Operations and evidence|
|---|---|
|graphcheck, flat|G1. Map every Tier 3 v2 ID, type, summary, spheres, applies_when and edge into Note. Use summary as body too, synthetic author, audit agent, single tier3_v2 source. Use graphlib.TopologicalSorter with every target as dependency, synthetic exit 0 revision r on VERIFIED only. For each context add all, call resolve_lineage, Graph.active and search at .25, 400, hops 2 or 0. Record set differences before comparing cards.|
|storage, sqlprobe, identity|S1–S6 and G2–G3. In distinct temporary roots create synthetic Fact or Fix records. Use revision r and explicit synthetic receipt. Repeat membership checks fresh and cached. Inject replacement failure via unittest.mock, alter only derived rows in scratch, rebuild and retry. R SQL uses query with scope and dependency flags, limit 1, default context all, changing only multiplier in the window test.|
|lineage|G5. Iterate itertools.permutations of three equally scoped verified nodes, once per naming scheme. Compare both R resolvers, E Graph.active, SQL resolve_all_lineage and query. Test a→b→c improvements with context a+c and b proposed vs verified.|
|packs, contracts2|B1–B3, G5, W1. Match histories by sorted event texts, locate counterpart by target text. Compare sanitize_tier1 on all three v1s with v2. Validate both input/annotation directories, regenerate manifest datasets and procedural seed 20261222, check expanded fold pair intersections. Rationale lookup requires R as cwd, causing the earlier contracts probe failure.|
|observations, edges, finalchecks|B2–B5 and M2. Mock fresh and reused instances, test wrong count and unknown ID. Remove one checkpoint from consideration, retry, inject nonfinite timing separately. Simulate an fsync error after write. Evaluate opaque packs with strict controls and disposable per-case vaults. Shuffle each event list with Random(0…19) in stored case order. Compare E and R grade for v1. Independently repeat source hashing and history validation.|
|replay|B5, W4. Compare flattened row leaves excluding ms/write_ms/p95_ms. Check nearest-rank, intervals, extras and hit rules. Use A4 _build_paired_instances(30,.75), repeat 8/12/16/24 with reversed edges, preserving scores, node IDs and origins. Resample 30 seed means with replacement, 10,000 draws with Random(123), sorted positions 250 and 9750 zero-based.|
|fit*, wprobes, packing|W1–W5, B6. Call original _eval_oof_expanded with build_category_stratified_folds, seed 20261222 and grid .4/.5/.6/.7/.8/.9/1/1.2/1.4. Separately evaluate default .9 on hard and generated probes, call _evaluate_tier6_custom at 160. Compare rendered_text when available. Stress E4 simulation functions with seeds 0…9 and original 25 rounds. C3 synthetic turns and budgets are listed in W1.|
|traceE, traceR|Standard-library unittest discovery from each root with sys.settrace recording distinct project line events in the main interpreter only. No child-process, other-thread or branch coverage inferred. Zero trace lines alone do not establish no testing. No Wave 4 references in R test sources either.|

## Independent identities and score checks

- E code digest 6600e0e41b55146322684c1f6c2d0bbaec47d8aba63a585f751c66d88fd68fc1. Hash sorted package Python and schema relative paths, NUL then binary SHA-256 for each. Smoke raw de9f35fb440013b6dae323f9a0c650b808e40a92375e9c201850b38b8d30fa6c. Original v1 and new v2 validated. Local zipapp 9ffd5f8258adaae09f80ab1cb6f88157e2711f0529c22d723945fd18039f7c46.
- Non-timing row fingerprints from the replay probe use compact sorted JSON mapping slash-prefixed leaf paths including row indices to values. Tail 88f2a33cd9f857afd1f3a923fcfe46005b8336ec78e3cf8bc760dc4032152c39, mixed a23cc735ff664033e476c43fb65f0dd07346e86710e182b5758506014b0a445b, graph cb923a812965bc55620ca4f94b91100a9e515df2640099d406043848c6fcec6a.
- R ledger 17 lines, eight artifact-linked Wave 3 entries matched config and dataset metadata. 13 archived outputs include config hashes, all independently recomputed. Listed raw dataset digests were found in the draft corpus except generated glossary, challenger suites and script_config entries that represent generated objects. No global binding to all code or environments. Rerun comparison uses parsed metrics when available, otherwise parsed result objects. Skip I and failed B4 regardless of copied file content.
- Strict T1 at cap 400, entries are share hits / isolate hits / total extras / total units. Denominator in each class equals pair count. Combined costs span all cases.

|Draft|Pairs|NoMem|NaiveFullShare|BM25Latest|Oracle|
|---|---:|---|---|---|---|
|dev|10|0 / 10 / 0 / 0|10 / 0 / 50 / 2760|8 / 0 / 17 / 1345|10 / 10 / 0 / 612|
|expanded|28|0 / 28 / 0 / 0|28 / 0 / 140 / 7490|27 / 7 / 55 / 3939|28 / 28 / 0 / 1558|
|hard|12|0 / 12 / 0 / 0|12 / 0 / 60 / 2880|12 / 0 / 23 / 1663|12 / 12 / 0 / 656|

On the same drafts E vault push completed 0/10 and 10/10, 1/28 and 28/28, 9/11 and 10/11. Pull completed 5/10 and 8/10, 15/28 and 26/28, 11/11 and 0/11. Hard excludes two rejected ingestions for each channel. The vault duplicates text as summary/body, uses original IDs and a three-card cap. Do not rank these against Event arms as if payloads were equivalent.

