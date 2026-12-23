"""Offline snapshot comparison. Timings describe this workload only."""
import json
import platform
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from statistics import median
from time import perf_counter_ns

from memengine.notes import Note
from memengine.v2.legacy import migrate
from memengine.v2.records import digest, load
from memengine.v2.storage import MarkdownStore, SQLiteStore
from memengine.vault import Vault

ACCESS = {"local"}
COUNT = 32


def measure(call):
    start = perf_counter_ns()
    result = call()
    return result, (perf_counter_ns() - start) / 1_000_000


def require(value):
    if not value:
        raise ValueError("snapshot parity failed")


def run(root):
    vault = Vault(root / "legacy")
    notes = [Note(f"n{i}", "Fact", "tester", "local", "Source", f"Item {i}.",
                  (f"ref-{i}",), conditions=("active",)) for i in range(COUNT)]
    _, write = measure(lambda: vault.batch(notes, apply=True))
    _, rebuild = measure(vault.rebuild)
    package, migration = measure(lambda: migrate(vault.root, "demo", "local", policies=ACCESS))
    _, rows, _ = load(package)
    stats = dict(records=len(rows), package_sha256=digest(package), package_bytes=len(package),
                 legacy_write_ms=write, legacy_rebuild_ms=rebuild, conversion_ms=migration)
    keys = [n.id for n in notes]
    subjects = {row.id: row.subject for row in rows if hasattr(row, "subject")}
    for backend in (Vault, MarkdownStore, SQLiteStore):
        if backend is Vault:
            path = vault.root

            def read(i):
                return Vault(path).lookup(f"Item {i}.")
        else:
            path = root / backend.__name__
            store = backend(path, "demo")
            changed, install = measure(lambda: store.install(package))
            require(changed and not store.install(package))
            require(backend(path, "demo").dump(policies=ACCESS) == package)
            stats[backend.__name__ + "_install_ms"] = install

            def read(i):
                current = backend(path, "demo")
                name = subjects[keys[i]]
                return current.applicable(name, {"active"}, policies=ACCESS)

        def readers():
            with ThreadPoolExecutor(max_workers=4) as pool:
                return list(pool.map(read, range(8)))

        outputs, elapsed = measure(readers)
        expected = [[key] for key in keys[:8]]
        require([sorted(group) for group in outputs] == [sorted(group) for group in expected])
        stats[backend.__name__ + "_8_reads_ms"] = elapsed
        stats[backend.__name__ + "_bytes"] = sum(p.stat().st_size for p in path.rglob("*") if p.is_file())
    return stats


def main():
    runs = []
    for _ in range(5):
        with tempfile.TemporaryDirectory() as folder:
            runs.append(run(Path(folder)))
    if len({r["package_sha256"] for r in runs}) != 1:
        raise ValueError("nondeterministic export")
    medians = {k: round(median(r[k] for r in runs), 3) for k in runs[0] if k.endswith("_ms")}
    print(json.dumps(dict(python=platform.python_version(), platform=platform.platform(),
                          notes=COUNT, medians=medians, runs=runs), indent=2))


if __name__ == "__main__":
    main()
