# Sprint 21l Blind Synthetic Fixture Handoff (`fresh21l`)

## Isolation

Authored strictly blind for Sprint 21l (Phase II development research only). No selector implementation code, earlier sprint directories (`sprint21i/`, `sprint21j/`, `sprint21k/`), or external `.py` files were read, searched, or inspected. Only the two files inside `SquirrelSprintWork/sprint21l/` were created:

- [fresh21l.py](file:///Users/harsha/Harsha/Code/squirrel/SquirrelSprintWork/sprint21l/draft/fresh21l.py)
- [fresh21l.md](file:///Users/harsha/Harsha/Code/squirrel/SquirrelSprintWork/sprint21l/docs/handoffs/fresh21l.md)

## Composition

- **Total cases:** 24 (`cases() -> list[dict]`)
- **Families:** 24 distinct families (all unique fresh ordinary engineering domains)
- **Unique opaque hex IDs:** 267 (`sha256(f"fresh21l/{index}/{pos}").hexdigest()[:16]`)
- **Heads per case:** 10–12 (`baseline = list(heads)[:8]`)
- **Counts by `kind`:**
  - `natural`: 8 (4 `int` missing, 4 `str` missing; pure natural prose, zero `:`, `=`, `:=`, `_`, zero normalized/raw field key leaks, zero standalone `int`/`str` tokens, zero `[k: v]` forms, competing-entity + negated/retired/historical + generic-word/small-number distractors in every case; no raw underscore field names in questions)
  - `collision`: 4 (heading `# Entity`, bracketed `[Entity sheet]`, inline `field for Entity: val`, and prefixed `Unit = Entity | field = val` formats with competing-entity assignment on the same missing field label)
  - `assigned`: 4 (`Entity card: field = val`, `Entity | field: val | ...`, `Entity -> field := val`, comma-separated `Entity settings: other: x, field: val`, each paired with a competing-entity distractor)
  - `control`: 4 (both gold heads inside `baseline`; archived/retired/draft/unapproved and comma-separated competing-entity distractors placed outside `baseline`)
  - `ambiguous`: 4 (single baseline gold head; missing field unresolved via conflicting current sheets, pending/awaiting sign-off note alongside concrete competing entity value, and two un-disambiguated sub-plans)
- **Position spread:**
  - Baseline gold indices (`0..7`): `{0: 3, 1: 4, 2: 4, 3: 3, 4: 4, 5: 3, 6: 4, 7: 3}`
  - Missing gold indices (`8..11`): `{8: 4, 9: 4, 10: 4, 11: 4}`

### Domains Covered

Marine tide station, alpine weather mast, brewery glycol chiller, bakery deck proofer, sawmill debarker, greenhouse fertigation skid, harbor foghorn, observatory dome shutter, EV depot load controller, municipal lift station, satellite ground rotator, textile dye vat, centrifuge separator, stage DMX dimmer rack, cryostat sample changer, hydro intake trashrack, beekeeping hive scale, glass annealing lehr, dairy pasteurizer, wind tunnel pressure scanner, airport de-icing rig, bike-share dock hub, ferry ramp hydraulics, and orchard frost fan.

## Self-Check

Command:

```bash
rtk python3.12 -B /Users/harsha/Harsha/Code/squirrel/SquirrelSprintWork/sprint21l/draft/fresh21l.py
```

Output (exit code 0):

```text
cases=24 families=24 unique_ids=267
kinds={'natural': 8, 'collision': 4, 'assigned': 4, 'control': 4, 'ambiguous': 4}
natural_missing_types={'int': 4, 'str': 4}
baseline_gold_positions={0: 3, 1: 4, 2: 4, 3: 3, 4: 4, 5: 3, 6: 4, 7: 3}
missing_gold_positions={8: 4, 9: 4, 10: 4, 11: 4}
manifest_sha256=2e6034a90652ed1a294c3fc1dcb26be5055eabb180ed395655be3e41e676f39d
```

Canonical manifest SHA-256: `2e6034a90652ed1a294c3fc1dcb26be5055eabb180ed395655be3e41e676f39d`

## Status

These drafts are complete and self-checked, and await Harsha's approval for qualification before any evaluation or selector testing.
