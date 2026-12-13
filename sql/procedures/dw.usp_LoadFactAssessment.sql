/*
    stg.Assessment → dw.FactAssessment for the rows this batch touched (02-data-model.md § 3.2).
    Grain: student + course + test window. Keys: StudentKey by test date; CourseKey current; TeacherKey from
    the course's TeacherID; SchoolKey from the course's SchoolID, version valid on the test date. -1 if unresolved.
*/
USE [$(EDW_DB_NAME)];
GO
CREATE OR ALTER PROCEDURE dw.usp_LoadFactAssessment
    @BatchID int
AS
BEGIN
    SET NOCOUNT, XACT_ABORT ON;
    BEGIN TRY
        BEGIN TRAN;

        SELECT s.StudentID, s.CourseID, s.TestWindow, ISNULL(dd.DateKey, -1) AS DateKey,
               ISNULL(st.StudentKey, -1) AS StudentKey, ISNULL(sc.SchoolKey, -1) AS SchoolKey,
               ISNULL(c.CourseKey, -1) AS CourseKey, ISNULL(te.TeacherKey, -1) AS TeacherKey,
               s.Subject, s.Score
        INTO #f
        FROM stg.Assessment AS s
        LEFT JOIN dw.DimDate AS dd ON dd.[Date] = s.TestDate
        OUTER APPLY (SELECT TOP (1) d.StudentKey FROM dw.DimStudent AS d
                     WHERE d.StudentID = s.StudentID AND d.StudentKey > 0
                       AND d.ValidFrom <= s.TestDate AND s.TestDate < d.ValidTo) AS st
        OUTER APPLY (SELECT TOP (1) d.CourseKey, d.SchoolID, d.TeacherID FROM dw.DimCourse AS d
                     WHERE d.CourseID = s.CourseID AND d.CourseKey > 0) AS c
        OUTER APPLY (SELECT TOP (1) d.TeacherKey FROM dw.DimTeacher AS d
                     WHERE d.TeacherID = c.TeacherID AND d.TeacherKey > 0) AS te
        OUTER APPLY (SELECT TOP (1) d.SchoolKey FROM dw.DimSchool AS d
                     WHERE d.SchoolID = c.SchoolID AND d.SchoolKey > 0
                       AND d.ValidFrom <= s.TestDate AND s.TestDate < d.ValidTo) AS sc
        WHERE s.BatchID = @BatchID;

        DECLARE @in int = @@ROWCOUNT;

        MERGE dw.FactAssessment AS t
        USING #f AS s
        ON t.StudentID = s.StudentID AND t.CourseID = s.CourseID AND t.TestWindow = s.TestWindow
        WHEN MATCHED THEN UPDATE SET
            t.DateKey = s.DateKey, t.StudentKey = s.StudentKey, t.SchoolKey = s.SchoolKey, t.CourseKey = s.CourseKey,
            t.TeacherKey = s.TeacherKey, t.Subject = s.Subject, t.Score = s.Score, t.UpdatedBatchID = @BatchID
        WHEN NOT MATCHED THEN INSERT (StudentID, CourseID, TestWindow, DateKey, StudentKey, SchoolKey, CourseKey, TeacherKey,
                                      Subject, Score, InsertedBatchID)
            VALUES (s.StudentID, s.CourseID, s.TestWindow, s.DateKey, s.StudentKey, s.SchoolKey, s.CourseKey, s.TeacherKey,
                    s.Subject, s.Score, @BatchID);
        DECLARE @out int = @@ROWCOUNT;

        COMMIT;
        SELECT @in AS RowsIn, @out AS RowsOut, 0 AS RowsRejected;
    END TRY
    BEGIN CATCH
        IF @@TRANCOUNT > 0 ROLLBACK;
        THROW;
    END CATCH;
END;
GO
