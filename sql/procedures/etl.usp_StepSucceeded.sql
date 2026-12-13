/*
    1 if the step already succeeded in this batch, else 0. The SSIS master package asks this before
    each step, so it resumes the same way the Python runner does (03-etl.md § 7).
*/
USE [$(EDW_DB_NAME)];
GO
CREATE OR ALTER PROCEDURE etl.usp_StepSucceeded
    @BatchID   int,
    @StepName  varchar(60),
    @Succeeded bit = NULL OUTPUT
AS
BEGIN
    SET NOCOUNT ON;
    SET @Succeeded = CASE WHEN EXISTS (SELECT 1 FROM etl.StepRun WHERE BatchID = @BatchID AND StepName = @StepName
                                                                  AND Status = 'Succeeded') THEN 1 ELSE 0 END;
    SELECT @Succeeded AS Succeeded;
END;
GO
