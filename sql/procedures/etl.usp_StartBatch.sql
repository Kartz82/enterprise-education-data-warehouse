/*
    Starts a batch and returns its BatchID (03-etl.md § 3).
    - Refuses while the latest batch is Failed or still Running: it has to be resumed first.
    - A Full batch is the first load of an empty warehouse; reloading from scratch is `make rebuild` (DEC-26).
    - An Incremental batch needs an earlier batch and an AsOfDate no earlier than the latest one.
*/
USE [$(EDW_DB_NAME)];
GO
CREATE OR ALTER PROCEDURE etl.usp_StartBatch
    @BatchType    varchar(12),
    @AsOfDate     date,
    @Orchestrator varchar(20) = 'PythonRunner',
    @BatchID      int = NULL OUTPUT
AS
BEGIN
    SET NOCOUNT, XACT_ABORT ON;
    BEGIN TRY
        BEGIN TRAN;
        DECLARE @last int, @lastStatus varchar(10), @lastAsOf date, @msg nvarchar(400);
        SELECT TOP (1) @last = BatchID, @lastStatus = Status, @lastAsOf = AsOfDate
        FROM etl.BatchRun WITH (UPDLOCK, HOLDLOCK)
        ORDER BY BatchID DESC;

        IF @lastStatus IN ('Failed', 'Running')
        BEGIN
            SET @msg = CONCAT(N'Batch ', @last, N' is ', @lastStatus, N'. Resume it before starting a new batch.');
            THROW 50001, @msg, 1;
        END;
        IF @BatchType = 'Full' AND @last IS NOT NULL
            THROW 50002, N'A Full batch loads an empty warehouse. Use an Incremental batch, or make rebuild to start over.', 1;
        IF @BatchType = 'Incremental' AND @last IS NULL
            THROW 50003, N'No batch has run yet. Start with a Full batch.', 1;
        IF @BatchType = 'Incremental' AND @AsOfDate < @lastAsOf
        BEGIN
            SET @msg = CONCAT(N'AsOfDate ', CONVERT(char(10), @AsOfDate, 23), N' is before the latest batch''s ', CONVERT(char(10), @lastAsOf, 23), N'.');
            THROW 50004, @msg, 1;
        END;

        INSERT etl.BatchRun (BatchType, AsOfDate, Orchestrator, Status) VALUES (@BatchType, @AsOfDate, @Orchestrator, 'Running');
        SET @BatchID = SCOPE_IDENTITY();
        COMMIT;
        SELECT @BatchID AS BatchID;
    END TRY
    BEGIN CATCH
        IF @@TRANCOUNT > 0 ROLLBACK;
        THROW;
    END CATCH;
END;
GO
