# Amendments to the project brief

The original brief is kept private, outside this repository. These amendments override it wherever they differ. Each line says what changed and points to the decision behind it.

| ID | Brief section | Change | Why |
|---|---|---|---|
| A-01 | §5.5, row 4 | On Windows, the SSIS Data Flow loads the assessment CSV into `raw.Assessment`, not into `stg`. | DEC-05 |
| A-02 | §5.5, orchestration | The Python runner and the `etl` step tables own order and restart on the Mac; the SSIS master package uses the same tables. | DEC-06 |
| A-03 | §4, Windows | Visual Studio 2022 or 2026 Community both work with SQL Server Integration Services Projects 2022+. | Handover check |
| A-04 | §4, Mac | Phase 1 starts with a Rosetta smoke test on macOS 26; the fallback is OrbStack. The SQL Server image is pinned to one CU tag. | DEC-02 |
| A-05 | §7, Phase 8 | The `etl` tables, including `etl.PackageEventLog` for SSIS event handlers, are designed in Phase 0, so the schema freeze isn't reopened in Phase 9. | Consistency |
| A-06 | §5.1 | Attendance rows exist only for days a student is enrolled. The generator fails above 1,000,000 attendance rows. | Consistency |
| A-07 | §2, README | The README describes a generic K-12 district and names no real district. | Handover H7 |
| A-08 | §6 | The layout adds `python/orchestration/` and a root `Makefile`. | DEC-06 |
| A-09 | §5.1 | The courses feed adds `SchoolID` and `TeacherID`. | DEC-13 |
| A-10 | Title | The project is called EDW, not "Project 1". | Handover H9 |
| A-11 | §10, item 5 | "Caught, quarantined and counted" applies to `MALFORMED_ROW`, `DUPLICATE`, `MISSING_MANDATORY`, `INVALID_CODE` and `ORPHAN_ID` (loaded with `-1` and reported as orphans, DEC-20). `LATE_ARRIVING_FACT` is caught and counted, and loaded because it's valid. `SCD2_*` entries are changes, proven by item 6. | Consistency |
| A-12 | §5.1, defects | Adds `MALFORMED_ROW` (a CSV line with the wrong field count). | DEC-18 |
| A-13 | §7, Phase 8 | The schema freeze is enforced by `sql/schema_freeze.json` and a test; a later change needs a new amendment. | DEC-33 |
