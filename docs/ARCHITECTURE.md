# Architecture and tools

## Two paths

**During a task** the caller supplies the task, requester, spheres and token budget. Retrieval ranks candidates, checks evidence, applies a relevance threshold and returns zero to three cards. Opening a card loads one note plus lineage. The caller records whether the note helped.

**After a task** remove previously injected content, redact sensitive inputs, separate failed attempts from verified outcomes, preserve applicability conditions, then propose a new immutable note and links. Lint length, references and cycles before indexing. The writer cannot verify itself.

| Layer | Starting choice | When to introduce |
|---|---|---|
| Runtime | Python 3.12 reference, 3.11 minimum, uv lock | Included. Standard library dataclasses, Protocol, argparse and unittest keep first run offline. |
| Contracts | JSON Schema, Pydantic v2 | Tier 1 schema included. Add Pydantic when multiple producers need identical validation. |
| Testing | unittest now, pytest, Ruff and Pyright later | Add locked dev tools when available. Run in CI only within existing allowance and authorization. |
| Lexical search | rank-bm25, stable recency tie break | Phase 1. Freeze tokenizer and token budget counter before comparisons. |
| Semantic search | Sentence Transformers, BGE-small-en-v1.5 and MiniLM reranker candidates | Deferred. Verify model versions, license and local resources before adoption. |
| Durable data | Markdown with front matter, immutable receipt and outcome files | Phase 2. Separate private directory. Local git sync only if approved. |
| Derived indexes | SQLite, NetworkX | Rebuild from vault after approval. Deleting an index must never erase knowledge. |
| Analysis | JSONL, optional DuckDB | Add query engine only when repeated analysis needs it. |
| Integration | CLI first, MCP later | Expose search, read and propose-write separately. Verify each client before promising compatibility. |

## Contract evolution

The smoke Event represents an already written candidate. A retrieved ID refers to one event in the current case. For compression, introduce a durable Note with its own ID, source IDs, author, agent, timestamp, sphere hints, conditions, evidence, lineage and a body capped at 250 tokens. Version the mapping from notes to scored facts before comparing writers. Keep labels inaccessible to production code.

Use the five types and five relations in archived plan §4.2. Start PROPOSED. Require a test receipt tied to the relevant revision or human approval for VERIFIED. A changed evidence file makes a claim UNCONFIRMED. Only a verified successor can retire a note. If two claims conflict, show both with labels. A narrower improvement leaves the original available elsewhere.

Example: A fixes a CSV import for all versions. B finds a faster option for v3. Link B IMPROVES_ON A with condition v3. A v2 query must still retrieve A. An unknown version must not get B as an unconditional fix.
