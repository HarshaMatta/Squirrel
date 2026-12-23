# M2 · Local memory service

One laptop process owns a private SQLite store. An owner supervisor provisions access through its private stdin and stdout pipes. Clients use a separate Unix socket with scoped bearer tokens. The service uses one worker and no hosted models, network listener or new package dependencies.

## Run the synthetic demonstration

From the V1.1 worktree on macOS, run the following in a session that permits local Unix sockets and sandbox-exec.

```sh
rtk proxy python3.12 -m tools.m2_probe
```

[The probe](../../tools/m2_probe.py) creates disposable storage, launches the service, delegates different rights to two users and starts two scripted clients. The author publishes a synthetic source. The reviewer reads it and contributes a finding. The author sees that finding. The reviewer cannot delete the source or read after revocation. Both processes attempt a direct database read and must receive a permission error. The test removes its temporary directory on exit.

**Isolation boundary.** The macOS probe explicitly denies each client filesystem access to the service directory. A private directory and socket alone cannot isolate arbitrary programs running under the owner's OS account. Real clients need equivalent sandboxing or separate OS identities. No live agent, private conversation or Project Next repository was used.

## Service interface

Start the [transport](../../memengine/v2/server.py) as a child process with private pipes. Supply a new database directory and socket path in a separate existing directory owned by the current user with mode 0700. Use a short path. Closing the owner input ends the service. The in-process [Service](../../memengine/v2/service.py) can also be used as a context manager. Call start() once for background processing.

```sh
rtk proxy python3.12 -m memengine.v2.server /path/to/private-store /path/to/private-socket-dir/agent.sock
```

The owner receives a ready message and can send one JSON object per line. Only the owner pipe accepts these commands. Never log the delegate response or put tokens on a command line. Give each application only its own token through a private channel. Revocation uses the token and is effective on subsequent calls even after a restart.

```json
{"operation":"rights","user":"ana","space":"work","task":"demo","policy":"team","permissions":["read","submit","contribute"]}
{"operation":"delegate","user":"ana","agent":"author","space":"work","task":"demo","policy":"team","permissions":["read","submit"]}
```

An agent sends one JSON line per connection with token, operation and operation fields. Use the Python request function in the transport module. Each reply contains result or error. The server derives user, application, workspace, task and source policy from the grant. Issue separate grants for separate scopes. User rights and grant actions must both allow the operation. The database stores token digests. Audit rows record actors, operations, decisions and times without submitted text.

| Operation | Fields | Contract |
| --- | --- | --- |
| submit | source, key, parent, content | Send null parent for creation or the exact head for update. Updates also require read. UTF-8 text up to 64 KiB. Returns revision, job and source version. |
| job | job | Read processing state, revision, attempts and sanitized error. |
| retrieve | source, optional query, budget, mode, timeout_ms | Within the grant’s task, filter assertions by literal substring. Default 400 offline units. Returns current revision, job state, truncation flag and attributed claims with their own revision and freshness. |
| inspect | source, revision | Read exact authorized source text with current head, freshness and processing state. |
| contribute | source, revision, key, assertion, conditions | Cite the current revision. Returns a proposal receipt. The author and agent come from the grant. This does not verify the claim. |
| restrict | source, version | Restrict to the source owner's user identity, still subject to active permissions. |
| delete | source, version | Immediately remove this source's originals, chunks and source-bound assertions. Keep a tombstone and operational metadata to prevent replay. |

Source names and request keys use lowercase ASCII identifiers of up to 64 characters. Scope is fixed by the grant. The same request key on the same grant returns the original response only for identical input while access persists. Parent or version conflicts require a fresh read. Agent errors include denied, unavailable, conflict, invalid, freshness_unavailable and internal. A caller should never interpret an error as an empty search.

## Publication, consistency and recovery

- Submission commits the new head, original revision, durable job and replay receipt together. A previous revision's claims become stale by revision comparison. The new original is immediately inspectable.
- The worker reads outside the write transaction for processing and verifies exact bytes before publication. It checks the submitting grant, user rights, source restrictions and current head again. The first processor creates one lossless whole-text chunk. Full ingestion and extraction remain later work.
- Completion and chunk publication share a transaction. A newer submission supersedes unfinished older work. Processing errors retry up to three attempts. Restart recovers interrupted attempts within the same limit. A failed job remains visible.
- Progressive reads expose stale labels. Strong reads follow the latest revision and omit stale claims. They wait for processing for up to the requested 0–5000 ms, default 1000, with authorization checked after wakeup. The deadline bounds freshness waiting, not filesystem or transport latency. No fallback to stale answers occurs.
- There is no response cache. Restriction and deletion take effect at transaction commit. Bytes already delivered to another process cannot be recalled. Hard deletion removes the only supporting source and all its local derivatives in one transaction. M2 has no cross-source consolidation or independent derivative retention. Physical eradication from filesystem snapshots and backups is outside this guarantee.
- Service.snapshot exports one authorized source into the M1 interchange format. This is a portability bridge, not a backup of users, grants, jobs or audit history. M1 snapshot stores remain comparison implementations. The mutable service uses SQLite transactions for the first experiment.

## Reproduce the checks

```sh
rtk proxy python3.12 -m unittest
rtk proxy python3.11 -m unittest tests.test_m2
rtk proxy python3.14 -m unittest tests.test_m2
rtk proxy python3.12 -m tools.m2_bench 1
rtk proxy python3.12 -m tools.m2_bench 2
rtk proxy python3.12 -m eval.intelligence_run --suite dev --offline --out results/m2-repeat
```

Use a new directory for the final command. The [service tests](../../tests/test_m2.py) include simultaneous retries, rollback, process death during processing and after commit, out-of-order completions, deletion during extraction, scope separation, revocation during a strong read, retries and timeouts. 175 tests passed with Python 3.12. All 15 M2 tests also passed with 3.11 and 3.14. The socket probe passed separately. The 3,600 normalized V1 development observations matched the [M0 digest](../m0/baseline.json) at the same budgets. That regression check does not measure the new service's intelligence.

## Worker comparison

Each fresh process used four client threads, two delegated identities, 64 separate synthetic sources and 400 units per read. Each trial submitted a source, contributed a claim and requested a strong read. The probe checks the returned claim and counts every publication. Queue delay runs from job creation to worker pickup. Lock wait measures entry to the submission critical section. Timings exclude the socket.

| Experiment | Completed | Queue p95 | Submit lock p95 | Submit p95 | Strong read p95 | Peak process memory |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| [One worker](one.json) | 64/64 | 8.38 ms | 1.50 ms | 4.27 ms | 10.64 ms | 26.4 MiB |
| [Two workers](two.json) | 64/64 | 4.84 ms | 3.86 ms | 4.25 ms | 7.67 ms | 25.9 MiB |

Keep one worker as the initial default. The second worker lowered observed queue delay but increased submission contention in one short run. Repeat with realistic M3 processing costs before choosing a pool size. These measurements establish neither production capacity nor enterprise isolation.
