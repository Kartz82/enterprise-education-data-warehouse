/*
    Closes a step attempt with its outcome and row counts.
*/
USE [$(EDW_DB_NAME)];
GO
CREATE OR ALTER PROCEDURE etl.usp_EndStep
    @StepRunID    int,
    @Status       varchar(10),
    @RowsIn       int = NULL,
    @RowsOut      int = NULL,
    @RowsRejected int = NULL,
    @ErrorMessage nvarchar(2000) = NULL
AS
BEGIN
    SET NOCOUNT, XACT_ABORT ON;
    UPDATE etl.StepRun
    SET Status = @Status, EndedAt = SYSUTCDATETIME(), RowsIn = @RowsIn, RowsOut = @RowsOut,
        RowsRejected = @RowsRejected, ErrorMessage = @ErrorMessage
    WHERE StepRunID = @StepRunID;
    IF @@ROWCOUNT = 0 THROW 50021, N'Unknown StepRunID.', 1;
END;
GO
