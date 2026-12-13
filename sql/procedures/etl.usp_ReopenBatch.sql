/*
    Reopens a batch for `resume` (the latest batch, Failed or left Running by a crash: ResumeCount + 1)
    or for `rerun` (a Succeeded batch, reprocessed from its raw rows). Sets it back to Running.
*/
USE [$(EDW_DB_NAME)];
GO
CREATE OR ALTER PROCEDURE etl.usp_ReopenBatch
    @BatchID int,
    @Mode    varchar(10)   -- 'Resume' or 'Rerun'
AS
BEGIN
    SET NOCOUNT, XACT_ABORT ON;
    BEGIN TRY
        BEGIN TRAN;
        DECLARE @status varchar(10), @latest int, @msg nvarchar(400);
        SELECT @status = Status FROM etl.BatchRun WITH (UPDLOCK) WHERE BatchID = @BatchID;
        SELECT @latest = MAX(BatchID) FROM etl.BatchRun;
        IF @status IS NULL
        BEGIN
            SET @msg = CONCAT(N'Batch ', @BatchID, N' does not exist.');
            THROW 50010, @msg, 1;
        END;
        IF @Mode = 'Resume' AND (@status NOT IN ('Failed', 'Running') OR @BatchID <> @latest)
        BEGIN
            SET @msg = CONCAT(N'Batch ', @BatchID, N' is ', @status, N'; only the latest Failed batch can be resumed.');
            THROW 50011, @msg, 1;
        END;
        IF @Mode = 'Rerun' AND @status <> 'Succeeded'
        BEGIN
            SET @msg = CONCAT(N'Batch ', @BatchID, N' is ', @status, N'; only a Succeeded batch can be rerun.');
            THROW 50012, @msg, 1;
        END;
        IF @Mode NOT IN ('Resume', 'Rerun')
            THROW 50013, N'Mode must be Resume or Rerun.', 1;

        UPDATE etl.BatchRun
        SET Status = 'Running', EndedAt = NULL, ErrorMessage = NULL,
            ResumeCount = ResumeCount + CASE WHEN @Mode = 'Resume' THEN 1 ELSE 0 END
        WHERE BatchID = @BatchID;
        COMMIT;
    END TRY
    BEGIN CATCH
        IF @@TRANCOUNT > 0 ROLLBACK;
        THROW;
    END CATCH;
END;
GO
