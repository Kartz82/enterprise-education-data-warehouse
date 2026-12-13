/*
    Late-arriving dimension members (DEC-20, 03-etl.md § 5).
      1. Re-key fact rows that still hold -1 where the member has now arrived.
      2. Quarantine copies (LoadedAsUnknown or Orphan) whose member has arrived become Resolved.
      3. Copies still unresolved 10 or more school days after their record date, counted up to the
         batch's AsOfDate, become Orphan. They stay loaded.
    Returns RowsIn (facts at -1 before), RowsOut (facts re-keyed), RowsRejected (new orphans).
*/
USE [$(EDW_DB_NAME)];
GO
CREATE OR ALTER PROCEDURE dw.usp_ResolveLateArrivingKeys
    @BatchID int
AS
BEGIN
    SET NOCOUNT, XACT_ABORT ON;
    BEGIN TRY
        BEGIN TRAN;
        DECLARE @asOf date = (SELECT AsOfDate FROM etl.BatchRun WHERE BatchID = @BatchID);
        DECLARE @in int = (SELECT COUNT(*) FROM dw.FactAttendance WHERE StudentKey = -1 OR SchoolKey = -1)
                        + (SELECT COUNT(*) FROM dw.FactAssessment WHERE StudentKey = -1 OR CourseKey = -1
                                                                     OR SchoolKey = -1 OR TeacherKey = -1),
                @out int = 0, @orphans int = 0;

        -- 1a. Attendance
        UPDATE f SET
            f.StudentKey = COALESCE(NULLIF(f.StudentKey, -1), st.StudentKey, -1),
            f.SchoolKey  = COALESCE(NULLIF(f.SchoolKey, -1), sc.SchoolKey, -1),
            f.UpdatedBatchID = @BatchID
        FROM dw.FactAttendance AS f
        JOIN dw.DimDate AS dd ON dd.DateKey = f.DateKey
        JOIN stg.Attendance AS s ON s.StudentID = f.StudentID AND s.AttendanceDate = dd.[Date]
        OUTER APPLY (SELECT TOP (1) d.StudentKey FROM dw.DimStudent AS d
                     WHERE d.StudentID = f.StudentID AND d.StudentKey > 0
                       AND d.ValidFrom <= dd.[Date] AND dd.[Date] < d.ValidTo) AS st
        OUTER APPLY (SELECT TOP (1) d.SchoolKey FROM dw.DimSchool AS d
                     WHERE d.SchoolID = s.SchoolID AND d.SchoolKey > 0
                       AND d.ValidFrom <= dd.[Date] AND dd.[Date] < d.ValidTo) AS sc
        WHERE (f.StudentKey = -1 AND st.StudentKey IS NOT NULL) OR (f.SchoolKey = -1 AND sc.SchoolKey IS NOT NULL);
        SET @out += @@ROWCOUNT;

        -- 1b. Assessments
        UPDATE f SET
            f.StudentKey = COALESCE(NULLIF(f.StudentKey, -1), st.StudentKey, -1),
            f.CourseKey  = COALESCE(NULLIF(f.CourseKey, -1), c.CourseKey, -1),
            f.TeacherKey = COALESCE(NULLIF(f.TeacherKey, -1), te.TeacherKey, -1),
            f.SchoolKey  = COALESCE(NULLIF(f.SchoolKey, -1), sc.SchoolKey, -1),
            f.UpdatedBatchID = @BatchID
        FROM dw.FactAssessment AS f
        JOIN stg.Assessment AS s ON s.StudentID = f.StudentID AND s.CourseID = f.CourseID AND s.TestWindow = f.TestWindow
        OUTER APPLY (SELECT TOP (1) d.StudentKey FROM dw.DimStudent AS d
                     WHERE d.StudentID = f.StudentID AND d.StudentKey > 0
                       AND d.ValidFrom <= s.TestDate AND s.TestDate < d.ValidTo) AS st
        OUTER APPLY (SELECT TOP (1) d.CourseKey, d.SchoolID, d.TeacherID FROM dw.DimCourse AS d
                     WHERE d.CourseID = f.CourseID AND d.CourseKey > 0) AS c
        OUTER APPLY (SELECT TOP (1) d.TeacherKey FROM dw.DimTeacher AS d WHERE d.TeacherID = c.TeacherID AND d.TeacherKey > 0) AS te
        OUTER APPLY (SELECT TOP (1) d.SchoolKey FROM dw.DimSchool AS d
                     WHERE d.SchoolID = c.SchoolID AND d.SchoolKey > 0
                       AND d.ValidFrom <= s.TestDate AND s.TestDate < d.ValidTo) AS sc
        WHERE (f.StudentKey = -1 AND st.StudentKey IS NOT NULL) OR (f.CourseKey = -1 AND c.CourseKey IS NOT NULL)
           OR (f.TeacherKey = -1 AND te.TeacherKey IS NOT NULL) OR (f.SchoolKey = -1 AND sc.SchoolKey IS NOT NULL);
        SET @out += @@ROWCOUNT;

        -- 2. Quarantine copies whose member has arrived
        UPDATE q SET q.Disposition = 'Resolved', q.ResolvedBatchID = @BatchID
        FROM dq.Quarantine AS q
        WHERE q.Disposition IN ('LoadedAsUnknown', 'Orphan')
          AND (
               (q.RuleCode = 'ATT_UNKNOWN_STUDENT' AND EXISTS (
                    SELECT 1 FROM raw.Attendance AS r
                    JOIN dw.FactAttendance AS f ON f.StudentID = r.StudentID
                         AND f.DateKey = YEAR(q.RecordDate) * 10000 + MONTH(q.RecordDate) * 100 + DAY(q.RecordDate)
                    WHERE r.RawRowID = q.RawRowID AND f.StudentKey <> -1))
            OR (q.RuleCode = 'ASM_UNKNOWN_STUDENT' AND EXISTS (
                    SELECT 1 FROM raw.Assessment AS r
                    JOIN dw.FactAssessment AS f ON f.StudentID = r.StudentID AND f.CourseID = r.CourseID AND f.TestWindow = r.TestWindow
                    WHERE r.RawRowID = q.RawRowID AND f.StudentKey <> -1))
            OR (q.RuleCode = 'ASM_UNKNOWN_COURSE' AND EXISTS (
                    SELECT 1 FROM raw.Assessment AS r
                    JOIN dw.FactAssessment AS f ON f.StudentID = r.StudentID AND f.CourseID = r.CourseID AND f.TestWindow = r.TestWindow
                    WHERE r.RawRowID = q.RawRowID AND f.CourseKey <> -1))
            OR (q.RuleCode = 'STU_UNKNOWN_SCHOOL' AND EXISTS (
                    SELECT 1 FROM raw.Student AS r
                    JOIN dw.DimSchool AS d ON d.SchoolID = r.SchoolID AND d.SchoolKey > 0
                    WHERE r.RawRowID = q.RawRowID))
              );

        -- 3. Still unresolved after the grace period: orphans
        UPDATE q SET q.Disposition = 'Orphan'
        FROM dq.Quarantine AS q
        WHERE q.Disposition = 'LoadedAsUnknown'
          AND (SELECT COUNT(*) FROM dw.DimDate AS d
               WHERE d.IsSchoolDay = 1 AND d.[Date] > q.RecordDate AND d.[Date] <= @asOf) >= 10;
        SET @orphans = @@ROWCOUNT;

        COMMIT;
        SELECT @in AS RowsIn, @out AS RowsOut, @orphans AS RowsRejected;
    END TRY
    BEGIN CATCH
        IF @@TRANCOUNT > 0 ROLLBACK;
        THROW;
    END CATCH;
END;
GO
