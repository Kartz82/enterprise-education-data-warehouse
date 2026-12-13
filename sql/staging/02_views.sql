/*
    Version chains for the SCD2 dimensions, built from every version kept in stg (DEC-07).
    One definition, used by both the dimension loads and the reconciliation, so the two can't drift.

    - Consecutive versions with the same RowHash collapse into one (a re-sent unchanged row isn't a change).
    - ValidTo is the next version's ValidFrom (exclusive), or 9999-12-31 for the open version.
    - A student's first version starts on EnrollDate when that is earlier than the drop that carried it,
      so a late-arriving student's earlier facts still find their version (DEC-28).
*/
USE [$(EDW_DB_NAME)];
GO

CREATE OR ALTER VIEW stg.vSchoolVersion
AS
WITH c AS (
    SELECT s.*, LAG(s.RowHash) OVER (PARTITION BY s.SchoolID ORDER BY s.EffectiveDate) AS PrevHash
    FROM stg.School AS s
), k AS (
    SELECT * FROM c WHERE PrevHash IS NULL OR PrevHash <> RowHash
)
SELECT SchoolID, SchoolName, SchoolLevel, Region, PrincipalName, RowHash,
       EffectiveDate AS ValidFrom,
       ISNULL(LEAD(EffectiveDate) OVER (PARTITION BY SchoolID ORDER BY EffectiveDate), CONVERT(date, '9999-12-31')) AS ValidTo
FROM k;
GO

CREATE OR ALTER VIEW stg.vStudentVersion
AS
WITH c AS (
    SELECT s.*, LAG(s.RowHash) OVER (PARTITION BY s.StudentID ORDER BY s.EffectiveDate) AS PrevHash
    FROM stg.Student AS s
), k AS (
    SELECT *, ROW_NUMBER() OVER (PARTITION BY StudentID ORDER BY EffectiveDate) AS VersionNo
    FROM c WHERE PrevHash IS NULL OR PrevHash <> RowHash
)
SELECT StudentID, FirstName, LastName, BirthDate, GradeLevel, SchoolID, Status, EnrollDate, ExitDate, RowHash,
       CASE WHEN VersionNo = 1 THEN LEAST(EnrollDate, EffectiveDate) ELSE EffectiveDate END AS ValidFrom,
       ISNULL(LEAD(EffectiveDate) OVER (PARTITION BY StudentID ORDER BY EffectiveDate), CONVERT(date, '9999-12-31')) AS ValidTo
FROM k;
GO
