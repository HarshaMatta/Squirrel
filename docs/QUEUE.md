# Work queue

Each row is a small change with its own review. C means Codex, A means Antigravity and H means Harsha. Start C01 and A01 in parallel.

| ID | Owner | Depends on | Deliverable and check |
|---|---|---|---|
| C01 | C | starter | Reproduce nine tests and two observations. Capture Git state and source digest. |
| A01 | A | starter | Adversarial review with expected and actual outcomes for six behaviors. |
| C02 | C | C01 | Scoreboard schema, bad-row rejection and append tests. |
| A02 | A | A01 | Ten scenario pairs and five log outlines for review, no private cases. |
| C03 | C | C02, A01 | Integrate reviewed tests. Resolve each discrepancy or document it as a blocker. |
| G00 | H | C03, A02 | Inspect run, accept or reject Phase 0. |
| D11 | A | G00 | Draft 20 dev cases and five logs. Ask H to approve labels before scoring. |
| B11 | C | G00 | Add explicit backend registry and budget counter. Test impossible fits and stable ties. |
| B12 | C | B11 | Naive chronological share, BM25Latest and oracle harness. Test no future notes. |
| D12 | H | D11 | Supply two-sentence manual handoffs before seeing rankings. Lock dataset digest. |
| E11 | C | D12, B12 | Compare available arms, record unsupported ones, pair by case and inspect every mismatch. |
| E12 | A | E11 | Recompute scores independently. Flag unequal context budgets and selection bias. |
| G01 | H | E12 | Resolve deferred hybrid and answering model work. No automatic scope reduction. |

For Phase 2, first prove retrieval with an explicitly authored note. Next compare automatic compression against that note on identical tasks. A manual success alone cannot close the writer gate.
