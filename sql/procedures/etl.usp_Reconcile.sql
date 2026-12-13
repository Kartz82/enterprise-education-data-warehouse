/*
    Row-count reconciliation for one batch (03-etl.md § 6, DEC-17). One row per entity in
    etl.RowCountReconciliation; the step fails (and so the batch) if any check fails.

      Source → raw : SourceRows = RawRows + ExtractRejectedRows (malformed lines)
      Raw → stg    : RawRows = StgRows (accepted, as the stg step reported) + QuarantinedRows (Rejected)
      Stg → dw     : DwRows = ExpectedDwRows, checked as content, not as "rows written", so a rerun holds too:
        SCD2 dims  - versions in dw matching the stg version chain (ValidFrom, ValidTo, RowHash) for the IDs
                     in the batch, and no other versions for those IDs
        Type 1     - dw rows whose RowHash equals the batch's stg row
        Facts      - fact rows whose content equals the batch's stg row (DEC-30)

    SourceRows and StgRows come from etl.StepRun (the latest succeeded attempt of the extract and stg steps),
    so the SSIS extract has to record RowsIn the same way the Python loaders do.
*/
USE [$(EDW_DB_NAME)];
GO
CREATE OR ALTER PROCEDURE etl.usp_Reconcile
    @BatchID int
AS
BEGIN
    SET NOCOUNT, XACT_ABORT ON;
    BEGIN TRY
        BEGIN TRAN;
        DELETE etl.RowCountReconciliation WHERE BatchID = @BatchID;

        DECLARE @e TABLE (Entity varchar(20), Code char(3), ExtractStep varchar(60), StgStep varchar(60));
        INSERT @e VALUES ('School', 'SCH', 'ExtractSchools', 'stg.usp_LoadSchool'), ('Teacher', 'TCH', 'ExtractTeachers', 'stg.usp_LoadTeacher'),
                         ('Course', 'CRS', 'ExtractCourses', 'stg.usp_LoadCourse'), ('Student', 'STU', 'ExtractStudents', 'stg.usp_LoadStudent'),
                         ('Attendance', 'ATT', 'ExtractAttendance', 'stg.usp_LoadAttendance'), ('Assessment', 'ASM', 'ExtractAssessments', 'stg.usp_LoadAssessment');

        DECLARE @raw TABLE (Entity varchar(20), RawRows int);
        INSERT @raw
        SELECT 'School', COUNT(*) FROM raw.School WHERE BatchID = @BatchID UNION ALL
        SELECT 'Teacher', COUNT(*) FROM raw.Teacher WHERE BatchID = @BatchID UNION ALL
        SELECT 'Course', COUNT(*) FROM raw.Course WHERE BatchID = @BatchID UNION ALL
        SELECT 'Student', COUNT(*) FROM raw.Student WHERE BatchID = @BatchID UNION ALL
        SELECT 'Attendance', COUNT(*) FROM raw.Attendance WHERE BatchID = @BatchID UNION ALL
        SELECT 'Assessment', COUNT(*) FROM raw.Assessment WHERE BatchID = @BatchID;

        DECLARE @dw TABLE (Entity varchar(20), DwRows int, ExpectedDwRows int, ExtraDwRows int);

        -- SCD2: schools
        WITH ids AS (SELECT DISTINCT SchoolID FROM stg.School WHERE BatchID = @BatchID),
             v AS (SELECT * FROM stg.vSchoolVersion WHERE SchoolID IN (SELECT SchoolID FROM ids))
        INSERT @dw SELECT 'School',
            (SELECT COUNT(*) FROM v JOIN dw.DimSchool d ON d.SchoolID = v.SchoolID AND d.ValidFrom = v.ValidFrom
                                     AND d.ValidTo = v.ValidTo AND d.RowHash = v.RowHash),
            (SELECT COUNT(*) FROM v),
            (SELECT COUNT(*) FROM dw.DimSchool d WHERE d.SchoolID IN (SELECT SchoolID FROM ids)) - (SELECT COUNT(*) FROM v);

        -- SCD2: students
        WITH ids AS (SELECT DISTINCT StudentID FROM stg.Student WHERE BatchID = @BatchID),
             v AS (SELECT * FROM stg.vStudentVersion WHERE StudentID IN (SELECT StudentID FROM ids))
        INSERT @dw SELECT 'Student',
            (SELECT COUNT(*) FROM v JOIN dw.DimStudent d ON d.StudentID = v.StudentID AND d.ValidFrom = v.ValidFrom
                                     AND d.ValidTo = v.ValidTo AND d.RowHash = v.RowHash),
            (SELECT COUNT(*) FROM v),
            (SELECT COUNT(*) FROM dw.DimStudent d WHERE d.StudentID IN (SELECT StudentID FROM ids)) - (SELECT COUNT(*) FROM v);

        -- Type 1
        INSERT @dw SELECT 'Teacher',
            (SELECT COUNT(*) FROM stg.Teacher s JOIN dw.DimTeacher d ON d.TeacherID = s.TeacherID AND d.RowHash = s.RowHash WHERE s.BatchID = @BatchID),
            (SELECT COUNT(*) FROM stg.Teacher WHERE BatchID = @BatchID), 0;
        INSERT @dw SELECT 'Course',
            (SELECT COUNT(*) FROM stg.Course s JOIN dw.DimCourse d ON d.CourseID = s.CourseID AND d.RowHash = s.RowHash WHERE s.BatchID = @BatchID),
            (SELECT COUNT(*) FROM stg.Course WHERE BatchID = @BatchID), 0;

        -- Facts
        INSERT @dw SELECT 'Attendance',
            (SELECT COUNT(*) FROM stg.Attendance s
             JOIN dw.DimDate dd ON dd.[Date] = s.AttendanceDate
             JOIN dw.FactAttendance f ON f.DateKey = dd.DateKey AND f.StudentID = s.StudentID
                  AND f.AttendanceStatus = s.Status AND f.SourceModifiedAt = s.ModifiedAt
             WHERE s.BatchID = @BatchID),
            (SELECT COUNT(*) FROM stg.Attendance WHERE BatchID = @BatchID), 0;
        INSERT @dw SELECT 'Assessment',
            (SELECT COUNT(*) FROM stg.Assessment s
             JOIN dw.FactAssessment f ON f.StudentID = s.StudentID AND f.CourseID = s.CourseID AND f.TestWindow = s.TestWindow
                  AND f.Score = s.Score AND f.Subject = s.Subject
             WHERE s.BatchID = @BatchID),
            (SELECT COUNT(*) FROM stg.Assessment WHERE BatchID = @BatchID), 0;

        INSERT etl.RowCountReconciliation (BatchID, Entity, SourceRows, ExtractRejectedRows, RawRows, StgRows,
                                           QuarantinedRows, DuplicateRows, DwRows, ExpectedDwRows, Status)
        SELECT @BatchID, e.Entity, x.SourceRows, x.Malformed, r.RawRows, x.StgRows, x.Quarantined, x.Duplicates,
               d.DwRows, d.ExpectedDwRows,
               CASE WHEN ISNULL(x.SourceRows, -1) = r.RawRows + x.Malformed
                     AND ISNULL(x.StgRows, -1) + x.Quarantined = r.RawRows
                     AND d.DwRows = d.ExpectedDwRows AND d.ExtraDwRows = 0
                    THEN 'Pass' ELSE 'Fail' END
        FROM @e AS e
        JOIN @raw AS r ON r.Entity = e.Entity
        JOIN @dw AS d ON d.Entity = e.Entity
        CROSS APPLY (SELECT
            (SELECT TOP (1) RowsIn FROM etl.StepRun WHERE BatchID = @BatchID AND StepName = e.ExtractStep AND Status = 'Succeeded' ORDER BY Attempt DESC) AS SourceRows,
            (SELECT TOP (1) RowsOut FROM etl.StepRun WHERE BatchID = @BatchID AND StepName = e.StgStep AND Status = 'Succeeded' ORDER BY Attempt DESC) AS StgRows,
            (SELECT COUNT(*) FROM dq.Quarantine WHERE BatchID = @BatchID AND Entity = e.Entity AND RawRowID IS NULL) AS Malformed,
            (SELECT COUNT(*) FROM dq.Quarantine WHERE BatchID = @BatchID AND Entity = e.Entity AND RawRowID IS NOT NULL AND Disposition = 'Rejected') AS Quarantined,
            (SELECT COUNT(*) FROM dq.Quarantine WHERE BatchID = @BatchID AND Entity = e.Entity AND RuleCode = e.Code + '_DUPLICATE') AS Duplicates
        ) AS x;

        DECLARE @failed nvarchar(400) = (SELECT STRING_AGG(Entity, ', ') FROM etl.RowCountReconciliation
                                         WHERE BatchID = @BatchID AND Status = 'Fail');
        COMMIT;  -- the rows are kept even when a check fails, so the failure can be inspected

        IF @failed IS NOT NULL
        BEGIN
            DECLARE @msg nvarchar(500) = CONCAT(N'Reconciliation failed for: ', @failed, N'. See etl.RowCountReconciliation.');
            THROW 50100, @msg, 1;
        END;
        SELECT (SELECT COUNT(*) FROM @e) AS RowsIn,
               (SELECT COUNT(*) FROM etl.RowCountReconciliation WHERE BatchID = @BatchID AND Status = 'Pass') AS RowsOut,
               0 AS RowsRejected;
    END TRY
    BEGIN CATCH
        IF @@TRANCOUNT > 0 ROLLBACK;
        THROW;
    END CATCH;
END;
GO
