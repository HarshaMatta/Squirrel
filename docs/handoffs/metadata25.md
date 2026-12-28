# Sprint 25 CLI metadata validation

`remember --metadata` validates JSON before submitting a source. It checks the UTF-8 byte count of the CLI input and of the canonical JSON used by the engine. Invalid input, duplicate keys at any depth, nonfinite numbers, unpaired surrogates and excessive nesting become usage errors.

The Sprint 25 integration owner wired `memengine.cli_metadata.parse_metadata` into `remember` using the existing 65,536-byte document limit. The existing ingestion layer still validates metadata fields for each source kind.

From `SquirrelSprintWork/sprint25`, `rtk python3 -m unittest -v tests.test_metadata25` passed all four tests. Eleven malformed CLI requests each returned exit 2 with a JSON `invalid_input` error, empty stderr and zero visible sources. A valid ranges request saved a source and a separate CLI process read its content. The parser tests checked the inclusive byte limit and Unicode handling. All cases used disposable local workspaces.

Installed-wheel parity and the shared-server lifecycle are covered by the Sprint 25 integration assignment.
