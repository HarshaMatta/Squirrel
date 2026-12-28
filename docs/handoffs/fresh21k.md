# Sprint 21k Blind Synthetic Fixture Handoff (`fresh21k`)

## Scope & Isolation

- Authored 24 fresh, independent synthetic engineering scenarios in [fresh21k.py](file:///Users/harsha/Harsha/Code/squirrel/SquirrelSprintWork/sprint21k/draft/fresh21k.py) exposing `cases() -> list[dict]`.
- Strict blind isolation maintained: no selector implementation code (`context21j.py`, `recover.py`, `screen.py`, `supplement.py`, `aggregate.py`, `verify21j.py`) and no files in `sprint21i/` or `sprint21j/draft/` were read, searched, or inspected.
- Domains cover distinct ordinary engineering systems (CNC coolant, LoRaWAN soil beacon, wafer rinse bench, AMR dock charger, vaccine reefer, SDI video encoder, ozone contact basin, rail axle counter, bilge separator, flexo press feeder, VRF HVAC manifold, anechoic turntable, liquid handler, LiDAR gimbal, Cargo cache proxy, baghouse pulse filter, ROV tether winch, tunnel oven burner, pneumatic tube diverter, nacelle yaw brake, dry-etch scrubber, solar anti-islanding relay, espresso boiler PID, and fiber fusion splicer).

## Composition

- **Total cases:** 24 (24 distinct `family` values, 262 globally unique 16-hex SHA-256 head IDs)
- **Counts by `kind`:** `natural=8`, `collision=4`, `assigned=4`, `control=4`, `ambiguous=4`
- **`natural` missing field types:** `int=5` (3 numeric, 2 spelled-out), `str=3`
- **Natural constraints verified:** no `:`, `=`, `:=`, or `_` in any missing `natural` record; no raw or normalized field key leakage; no standalone `int`/`str` tokens or bracketed `[k: v]` forms; competing-entity distractors in every case; negated/retired/obsolete/historical target-entity distractors in 5 cases.
- **Gold positioning:** first baseline gold spread across indices `0..7`; missing gold spread across indices `8..11`; `control` cases have both gold heads inside `baseline` with stale/competing records outside; `ambiguous` cases have 1 confirmed baseline gold head and conflicting, pending, or profile-unspecified secondary evidence outside `baseline`.

## Self-Check

Command:

```bash
rtk python3.12 -B /Users/harsha/Harsha/Code/squirrel/SquirrelSprintWork/sprint21k/draft/fresh21k.py
```

Output:

```text
total_cases=24
kind_counts={'ambiguous': 4, 'assigned': 4, 'collision': 4, 'control': 4, 'natural': 8}
natural_missing_types={'int': 5, 'str': 3}
family_count=24
unique_head_ids=262
manifest_sha256=08c0f84e8667308d292919bdd0b47b375abbd7ed75adb3d51476c9ca384edf07
```

## Status

These 24 blind synthetic drafts are complete and self-checked, and **await Harsha's approval for qualification**. No phase transition, merge, push, or evaluation run has been performed.
