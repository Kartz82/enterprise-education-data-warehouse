/*
    Closes a batch: Succeeded or Failed.
*/
USE [$(EDW_DB_NAME)];
GO
CREATE OR ALTER PROCEDURE etl.usp_EndBatch
    @BatchID      int,
    @Status       varchar(10),
    @ErrorMessage nvarchar(2000) = NULL
AS
BEGIN
    SET NOCOUNT, XACT_ABORT ON;
    UPDATE etl.BatchRun SET Status = @Status, EndedAt = SYSUTCDATETIME(), ErrorMessage = @ErrorMessage
    WHERE BatchID = @BatchID;
    IF @@ROWCOUNT = 0 THROW 50022, N'Unknown BatchID.', 1;
END;
GO
