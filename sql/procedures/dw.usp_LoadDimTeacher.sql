/*
    SCD Type 1 load of dw.DimTeacher (02-data-model.md § 3.1): the latest snapshot overwrites.
    Inserts new TeacherIDs and updates rows whose RowHash changed. Running it twice changes nothing.
*/
USE [$(EDW_DB_NAME)];
GO
CREATE OR ALTER PROCEDURE dw.usp_LoadDimTeacher
    @BatchID int
AS
BEGIN
    SET NOCOUNT, XACT_ABORT ON;
    BEGIN TRY
        BEGIN TRAN;
        DECLARE @in int = (SELECT COUNT(*) FROM stg.Teacher WHERE BatchID = @BatchID);

        MERGE dw.DimTeacher AS t
        USING (SELECT * FROM stg.Teacher WHERE BatchID = @BatchID) AS s
        ON t.TeacherID = s.TeacherID
        WHEN MATCHED AND t.RowHash <> s.RowHash THEN UPDATE SET t.FirstName = s.FirstName, t.LastName = s.LastName, t.SchoolID = s.SchoolID, t.Department = s.Department, t.RowHash = s.RowHash, t.UpdatedBatchID = @BatchID
        WHEN NOT MATCHED THEN INSERT (TeacherID, FirstName, LastName, SchoolID, Department, RowHash, InsertedBatchID) VALUES (s.TeacherID, s.FirstName, s.LastName, s.SchoolID, s.Department, s.RowHash, @BatchID);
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
