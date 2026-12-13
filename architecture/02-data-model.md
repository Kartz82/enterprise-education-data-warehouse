# 02 · Data model

Status: **Phase 0, approved 2026-12-10.**

Database: `EduDW`. Naming follows the brief: PascalCase, schema-qualified names, `pk_` / `fk_` / `ix_` / `uq_` / `ck_` prefixes.

## 1. `raw`: as ingested

One table per feed: `raw.Student`, `raw.Attendance`, `raw.Assessment`, `raw.School`, `raw.Teacher`, `raw.Course`.

| Column | Type | Why |
|---|---|---|
| `RawRowID` | `bigint IDENTITY` | `pk_raw_<Table>`. Lets quarantine point to the exact row received. |
| `BatchID` | `int` | The batch that loaded the row. |
| `SourceFile` | `nvarchar(260)` | The file name, or for the API the request window (`/attendance?modified_since=…&modified_until=…`). |
| `SourceRowNumber` | `int` | Line number in the file, or position in the API response. |
| `LoadedAt` | `datetime2(3)` | UTC load time. |
| Source columns | `nvarchar(200)`, nullable | Exactly the columns in `01-sources.md` § 2, as text (DEC-09). |

No constraints besides the primary key: raw must accept bad rows so they can be caught later.
Index: `ix_raw_<Table>_BatchID`. Every `stg` proc reads one batch at a time.

## 2. `stg`: typed, deduplicated, standardized

| Table | Primary key | Columns besides the key | Load rule |
|---|---|---|---|
| `stg.Student` | `StudentID, EffectiveDate` | FirstName, LastName, BirthDate, GradeLevel, SchoolID, EnrollDate, ExitDate, Status, RowHash, BatchID, RawRowID | One row per student per drop. Keeps every version, so a batch covering several drops keeps every change (DEC-07). |
| `stg.School` | `SchoolID, EffectiveDate` | SchoolName, SchoolLevel, Region, PrincipalName, RowHash, BatchID, RawRowID | Same: one row per school per snapshot. |
| `stg.Teacher` | `TeacherID` | FirstName, LastName, SchoolID, Department, EffectiveDate, RowHash, BatchID | Latest snapshot wins (Type 1). |
| `stg.Course` | `CourseID` | CourseName, Subject, GradeLevel, SchoolID, TeacherID, EffectiveDate, RowHash, BatchID | Latest snapshot wins (Type 1). |
| `stg.Attendance` | `StudentID, AttendanceDate` | SchoolID, Status, ModifiedAt, AttendanceRecordID, BatchID | The latest `ModifiedAt` wins, so corrections overwrite. |
| `stg.Assessment` | `StudentID, CourseID, TestWindow` | Subject, TestDate, Score `decimal(5,2)`, BatchID | One row per grain. |

Types: IDs `varchar(10)`, codes `varchar(12)` or `char(2)` for `GradeLevel`, dates `date`, `ModifiedAt` `datetime2(3)`. `RowHash` is `binary(32)`: `HASHBYTES('SHA2_256', …)` over the tracked attributes, used for change detection.

## 3. `dw`: star schema

```mermaid
erDiagram
  DimDate ||--o{ FactAttendance : DateKey
  DimStudent ||--o{ FactAttendance : StudentKey
  DimSchool ||--o{ FactAttendance : SchoolKey
  DimDate ||--o{ FactAssessment : DateKey
  DimStudent ||--o{ FactAssessment : StudentKey
  DimSchool ||--o{ FactAssessment : SchoolKey
  DimCourse ||--o{ FactAssessment : CourseKey
  DimTeacher ||--o{ FactAssessment : TeacherKey
  DimDate ||--o{ FactEnrollment : EventDateKey
  DimStudent ||--o{ FactEnrollment : StudentKey
  DimSchool ||--o{ FactEnrollment : "FromSchoolKey, ToSchoolKey"

  DimStudent {
    int StudentKey PK
    varchar StudentID
    char GradeLevel
    varchar SchoolID
    varchar Status
    date ValidFrom
    date ValidTo
    bit IsCurrent
  }
  DimSchool {
    int SchoolKey PK
    varchar SchoolID
    varchar Region
    varchar PrincipalName
    date ValidFrom
    date ValidTo
    bit IsCurrent
  }
  FactAttendance {
    int DateKey PK
    varchar StudentID PK
    int StudentKey FK
    int SchoolKey FK
    varchar AttendanceStatus
  }
```

The diagram shows the key columns only. The full column lists are below.

### 3.1 Dimensions

Every dimension has an **unknown member**, key `-1`, inserted by `sql/00_setup` with `IDENTITY_INSERT`. Facts never hold a NULL foreign key: an unresolved key points to `-1`. When a `-1` is used and how it's later resolved is DEC-20 (rules in `03-etl.md` § 5).

| Table | Type | Columns |
|---|---|---|
| `dw.DimDate` | Static, generated | DateKey `int` (yyyymmdd, PK), Date, Year, Quarter, Month, MonthName, DayOfMonth, DayOfWeek, DayName, IsWeekend, SchoolYear (`2025-26`), IsSchoolDay, IsHoliday, HolidayName, TestWindow (NULL outside windows). Covers 2025-07-01 to 2026-06-30 plus the `-1` row. |
| `dw.DimSchool` | **SCD Type 2** | SchoolKey `int IDENTITY` (PK), SchoolID, SchoolName, SchoolLevel, Region, PrincipalName, RowHash, ValidFrom, ValidTo (`9999-12-31` when open), IsCurrent, InsertedBatchID, UpdatedBatchID |
| `dw.DimStudent` | **SCD Type 2** | StudentKey `int IDENTITY` (PK), StudentID, FirstName, LastName, BirthDate, GradeLevel, SchoolID, Status, EnrollDate, ExitDate, RowHash, ValidFrom, ValidTo, IsCurrent, InsertedBatchID, UpdatedBatchID |
| `dw.DimTeacher` | Type 1 | TeacherKey `int IDENTITY` (PK), TeacherID, FirstName, LastName, SchoolID, Department, RowHash, InsertedBatchID, UpdatedBatchID |
| `dw.DimCourse` | Type 1 | CourseKey `int IDENTITY` (PK), CourseID, CourseName, Subject, GradeLevel, SchoolID, TeacherID, RowHash, InsertedBatchID, UpdatedBatchID |

In both SCD2 dimensions, every descriptive attribute is tracked as Type 2 (DEC-14). `DimStudent.SchoolID` is a plain attribute, not a foreign key: facts link to `DimSchool` directly, which keeps the model a star rather than a snowflake.

### 3.2 Facts

| Table | Grain | Primary key (clustered) | Other columns |
|---|---|---|---|
| `dw.FactAttendance` | One row per student per school day | `DateKey, StudentID` | StudentKey, SchoolKey, AttendanceStatus, IsPresent, IsAbsent, IsTardy, IsExcused (`tinyint`, additive), SourceModifiedAt, InsertedBatchID, UpdatedBatchID |
| `dw.FactAssessment` | One row per student per assessment window per course | `StudentID, CourseID, TestWindow` | DateKey (test date), StudentKey, SchoolKey, CourseKey, TeacherKey, Subject, Score `decimal(5,2)`, InsertedBatchID, UpdatedBatchID |
| `dw.FactEnrollment` | One row per enrollment event | `StudentID, EventDateKey, EventType` | StudentKey, FromSchoolKey, ToSchoolKey, GradeLevel, ExitStatus, InsertedBatchID |

Why the facts keep the natural ID (`StudentID`, `CourseID`) in the key: a fact row loaded with `StudentKey = -1` must still be unique and findable, so it can be re-keyed later. A key built on `StudentKey` would collide for every unresolved student (DEC-10).

How the surrogate keys are found:

- `StudentKey`: the `DimStudent` version whose `ValidFrom ≤ fact date < ValidTo`.
- `SchoolKey`: the `DimSchool` version valid on the fact date. For attendance, the school comes from the record's own `SchoolID`. For assessments, it comes from the course's `SchoolID`.
- `CourseKey` and `TeacherKey`: current Type 1 rows. `TeacherKey` comes from `DimCourse.TeacherID`.

Enrollment events are derived from `DimStudent` history:

| EventType | When | FromSchoolKey | ToSchoolKey |
|---|---|---|---|
| `Enroll` | First version of a student | `-1` | The school enrolled in |
| `Transfer` | `SchoolID` differs from the previous version (a move inside the district) | The old school | The new school |
| `Withdraw` | `Status` changes to `Withdrawn` or `Transferred` (leaving the district) | The last school | `-1` |

### 3.3 Constraints and indexes

Foreign keys: every fact column ending in `Key` has an enforced foreign key to its dimension. With unknown members, this always holds, so a violation means a bug, not bad data.

| Index | On | Reason |
|---|---|---|
| `uq_DimStudent_StudentID_ValidFrom` | `DimStudent (StudentID, ValidFrom)` | Stops two versions starting the same day. Also the seek for date-range key lookups. |
| `ix_DimStudent_Current` | `DimStudent (StudentID) WHERE IsCurrent = 1`, unique, filtered | The SCD2 load compares incoming rows with the current version only. |
| `uq_DimSchool_SchoolID_ValidFrom`, `ix_DimSchool_Current` | Same pattern on `DimSchool` | Same reasons. |
| `uq_DimTeacher_TeacherID`, `uq_DimCourse_CourseID` | Natural keys | Type 1 MERGE matches on them. |
| `ix_FactAttendance_SchoolKey_DateKey` INCLUDE (IsPresent, IsAbsent, IsTardy, IsExcused) | `FactAttendance` | Daily attendance rate by school, the main dashboard query, is answered from this index alone. |
| `ix_FactAttendance_Unresolved` | `FactAttendance (StudentID) WHERE StudentKey = -1` | Keeps late-key resolution cheap: it touches only unresolved rows. |
| `ix_FactAssessment_SchoolKey_DateKey` INCLUDE (Score) | `FactAssessment` | Average score by school and window. |
| `ix_FactAssessment_Unresolved` | `FactAssessment (StudentID) WHERE StudentKey = -1` | Same as for attendance. |

No columnstore index at this scale (DEC-12).

## 4. `etl`: run control

| Table | Key | Columns | Purpose |
|---|---|---|---|
| `etl.Step` | `StepName` | StepOrder, StepType (`Python`, `Proc`, `SSIS`), TargetObject, IsEnabled | The step catalog. Both runners read the order from here. |
| `etl.BatchRun` | `BatchID IDENTITY` | BatchType (`Full`, `Incremental`), AsOfDate, Orchestrator (`PythonRunner`, `SSIS`), Status (`Running`, `Succeeded`, `Failed`), StartedAt, EndedAt, ResumeCount, ErrorMessage | One row per batch. |
| `etl.StepRun` | `StepRunID IDENTITY`, unique `(BatchID, StepName, Attempt)` | StepOrder, Status (`Running`, `Succeeded`, `Failed`, `Skipped`), StartedAt, EndedAt, RowsIn, RowsOut, RowsRejected, ErrorMessage | One row per attempt of a step. Restart reads it. |
| `etl.Watermark` | `SourceName` | WatermarkValue `datetime2(3)`, UpdatedBatchID, UpdatedAt | API high-water mark. |
| `etl.FileManifest` | `FileID IDENTITY`, unique `(FileName, FileHashSHA256)`, index on `FileHashSHA256` | SourceName, FileName, FileSizeBytes, RowCount, DropDate, Status (`Loaded`, `SkippedDuplicate`, `Failed`), BatchID, LoadedAt | Which files were loaded, and proof that a file isn't loaded twice. |
| `etl.RowCountReconciliation` | `ReconID IDENTITY` | BatchID, Entity, SourceRows, ExtractRejectedRows, RawRows, StgRows, QuarantinedRows, DuplicateRows, DwRows, Status (`Pass`, `Fail`), CheckedAt | Source → raw → stg → dw counts per entity per batch. |
| `etl.PackageEventLog` | `EventID IDENTITY` | BatchID, PackageName, TaskName, EventType (`OnPreExecute`, `OnPostExecute`, `OnError`, `OnWarning`), Message, EventTime | Written by the SSIS event handlers in Phase 9. Designed now so the Phase 8 schema freeze holds (A-05). |

## 5. `dq`: data quality

| Table | Key | Columns |
|---|---|---|
| `dq.Rule` | `RuleCode` | Entity, RuleType (`Completeness`, `Validity`, `Uniqueness`, `Referential`, `Timeliness`), Severity (`Reject`, `Flag`, `UnknownMember`), Description, IsActive |
| `dq.RuleResult` | `RuleResultID IDENTITY` | BatchID, RuleCode, RowsChecked, RowsFailed, RunAt |
| `dq.Quarantine` | `QuarantineID IDENTITY` | BatchID, Entity, RawRowID (NULL for malformed lines, which never reach `raw`), RecordKey, RuleCode, Reason, Disposition, PayloadJson (the row as received, as JSON), QuarantinedAt, ResolvedBatchID |

The rule list and what each severity does live in `03-etl.md` § 5. `Disposition` is `Rejected` for Reject rules. Referential rules use `LoadedAsUnknown`, `Resolved` and `Orphan` (DEC-20).

## 6. Added while building (Phases 4–7)

| Object | Change | Why |
|---|---|---|
| `raw.*` | A blank CSV field is stored as `NULL` | Same as the API, which serves blanks as `null` |
| `etl.Watermark` | `PreviousValue datetime2(3)` | DEC-27 |
| `etl.RowCountReconciliation` | `ExpectedDwRows int` | DEC-30 |
| `dq.Rule` | `Precedence int`: the rule order of `03-etl.md` § 5 | DEC-24 |
| `dq.Quarantine` | `RecordDate date`: the record's own date | DEC-29 |
| `stg.vSchoolVersion`, `stg.vStudentVersion` | Views: the SCD2 version chain from every stg version | One definition for the loads and the reconciliation (DEC-30) |
| `dw.DimDate` | Filled by the deploy script from `datasets/generator_config.yaml` (holidays carry their names there) | The calendar's only home |
| `dw.DimStudent` | The first version's `ValidFrom` is `EnrollDate` when earlier than its drop | DEC-28 |

## 7. What to defend in an interview

1. **SCD2 with several changes in one batch.** `stg` keeps every version, and the load builds `ValidTo` with `LEAD(ValidFrom)` in one set-based statement. A batch that covers a month of drops still gets every intermediate version, with no cursor.
2. **Natural ID in the fact key.** It's what makes late-arriving dimensions fixable: the unknown-member row can be found and re-keyed.
3. **Every index has a query behind it.** Filtered indexes on `IsCurrent = 1` and `StudentKey = -1` stay small and match how the loads actually read the data.
4. **Raw is all text.** A badly typed value can't make the load fail; it becomes a quarantined row with a reason.
