/*
    SCD Type 1 load of dw.DimCourse (02-data-model.md § 3.1): the latest snapshot overwrites.
    Inserts new CourseIDs and updates rows whose RowHash changed. Running it twice changes nothing.
*/
USE [$(EDW_DB_NAME)];
GO
CREATE OR ALTER PROCEDURE dw.usp_LoadDimCourse
    @BatchID int
AS
BEGIN
    SET NOCOUNT, XACT_ABORT ON;
    BEGIN TRY
        BEGIN TRAN;
        DECLARE @in int = (SELECT COUNT(*) FROM stg.Course WHERE BatchID = @BatchID);

        MERGE dw.DimCourse AS t
        USING (SELECT * FROM stg.Course WHERE BatchID = @BatchID) AS s
        ON t.CourseID = s.CourseID
        WHEN MATCHED AND t.RowHash <> s.RowHash THEN UPDATE SET t.CourseName = s.CourseName, t.Subject = s.Subject, t.GradeLevel = s.GradeLevel, t.SchoolID = s.SchoolID, t.TeacherID = s.TeacherID, t.RowHash = s.RowHash, t.UpdatedBatchID = @BatchID
        WHEN NOT MATCHED THEN INSERT (CourseID, CourseName, Subject, GradeLevel, SchoolID, TeacherID, RowHash, InsertedBatchID) VALUES (s.CourseID, s.CourseName, s.Subject, s.GradeLevel, s.SchoolID, s.TeacherID, s.RowHash, @BatchID);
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
