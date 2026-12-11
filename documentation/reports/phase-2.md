# Phase 2 report: synthetic source generator

Run 2026-12-11 in the cloud build workspace (DEC-21), Python 3.13, Faker 39.1.0. Only real output is quoted below.

## What was built

| Path | Role |
|---|---|
| `datasets/generator_config.yaml` | Every generator setting: seed `20251`, calendar, scale, defect and SCD2 rates. The only home of these values. |
| `python/generator/school_calendar.py` | School days from the config; fails if they don't come to exactly 180 |
| `python/generator/world.py` | The clean world: schools, teachers, courses, students and their mid-year changes, attendance, assessments |
| `python/generator/generate.py` | Plants the defects (DEC-24, DEC-25), writes the files and `datasets/defect_manifest.json`. `--clean` builds the same world with no defects. |
| `tests/unit/test_generator.py` | The Phase 2 tests |
| `make generate` | Runs the generator |

Output: CSV drops in `datasets/landing/`, the attendance store the Phase 3 API will serve in `datasets/api/`, and the manifest. All three are git-ignored and rebuilt by `make generate`.

## Generator run

`make generate`, 7.2 s:

```
Wrote 149 files
  schools            41 rows
  teachers          251 rows
  courses           151 rows
  students        5,363 rows
  attendance    909,042 rows
  assessments    26,587 rows
Manifest: 21336 defect entries, 253 SCD2 changes
  DUPLICATE            4,681
  INVALID_CODE         2,819
  LATE_ARRIVING_DIM       20
  LATE_ARRIVING_FACT   9,081
  MALFORMED_ROW           31
  MISSING_MANDATORY    2,825
  ORPHAN_ID            1,879
```

Files: 139 student drops, 4 school snapshots, 1 teacher and 1 course snapshot, 3 assessment files, and the attendance store.
151 rows carry more than one code (DEC-24). The most common pairs are `DUPLICATE` + `LATE_ARRIVING_FACT` (36) and `INVALID_CODE` + `LATE_ARRIVING_FACT` (31).
The summary counts manifest entries, so a duplicate of a defective row also counts toward its original's code.

## Tests

| Command | Expected | Actual |
|---|---|---|
| `python -m pytest tests/unit` | All pass | `15 passed in 22.53s` (7 from Phase 1, 8 new) |
| `make test-integration` | 4 passed | `4 passed, 16 deselected in 0.24s` |

The new tests:

| Test | Proves |
|---|---|
| `test_seed_determinism` | A second run gives byte-identical files, and the same manifest apart from `generated_at` (DEC-23) |
| `test_calendar`, `test_calendar_rejects_wrong_day_count` | 180 school days, Mon 2025-08-25 to Mon 2026-06-01, no weekends or holidays; a wrong count is refused |
| `test_attendance_cap`, `test_attendance_cap_enforced` | 909,042 rows, under 1,000,000; a config over its cap fails before writing anything |
| `test_manifest_complete` | Diffing the defect run against the `--clean` run: the changed or added rows are exactly the manifest's rows, every removed row belongs to a manifest record, and each defect appears in every feed it's configured for |
| `test_late_records_match_manifest` | Rows modified on a later day, and students whose first drop is after their enroll date, are exactly the manifest's late entries |
| `test_scd2_changes_complete` | Every attribute change between consecutive versions is in `scd2_changes`, nothing else is, and the counts match the config |

**Checking the test itself:** with the generator changed to leave one entry out of the manifest, `test_manifest_complete` failed (`assert changed == in_manifest`, `1 failed`). With the code restored, it passes.

## Changes to the design

- DEC-23, DEC-24 and DEC-25 added to `decisions.md`.
- `01-sources.md` § 4: manifest entries now carry `row` and `detail`.
- `04-test-plan.md`: two Phase 2 tests added.
- `requirements.txt`: Faker pinned to `39.1.0`, so the same seed gives the same files on every machine.

## Mac check, 2026-12-11

On the owner's Mac (Python 3.12.0, `main` at `4da3ee4`, requirements reinstalled for the Faker pin):

| Command | Expected | Actual |
|---|---|---|
| `make generate` | Same counts as the workspace run | `Wrote 149 files`; schools 41, teachers 251, courses 151, students 5,363, attendance 909,042, assessments 26,587; `Manifest: 21336 defect entries, 253 SCD2 changes`; every defect count identical to the table above |
| `make test-unit` | 15 passed | `15 passed, 5 deselected in 13.40s` |

The counts match across machines. File hashes weren't compared between machines; byte identity is proven within each machine by `test_seed_determinism`.

**Phase 2 is done.**

## What to defend in an interview

1. **The manifest is proven against a diff, not trusted.** The same world is built with and without defects, and every difference has to be in the manifest. That's how the answer key is shown to be right.
2. **Corrupt copies, not real rows, on dimensions.** A rejected student row would silently orphan every fact pointing to that student. Putting the defect on a re-sent copy keeps every consequence of a defect in the manifest.
3. **Separate random streams.** The world and the defects draw from different seeded generators, so turning defects off doesn't change the world. That's what makes the clean run comparable.
