/*
    SCD Type 2 load of dw.DimStudent for the StudentIDs in this batch (02-data-model.md § 3.1, DEC-14).

    The full version chain of each touched StudentID comes from stg.vStudentVersion (every version kept in stg,
    unchanged consecutive versions collapsed, ValidTo from the next version). The proc then makes dw match:
      1. close or correct existing versions whose ValidTo or attributes differ, set IsCurrent;
      2. insert versions dw doesn't have yet.
    Set-based, no cursor; a batch that carries several changes for one StudentID gets every version.
    Running it twice changes nothing. Returns RowsIn (stg rows in the batch) and RowsOut (versions written).
*/
USE [$(EDW_DB_NAME)];
GO
CREATE OR ALTER PROCEDURE dw.usp_LoadDimStudent
    @BatchID int
AS
BEGIN
    SET NOCOUNT, XACT_ABORT ON;
    BEGIN TRY
        BEGIN TRAN;
        DECLARE @in int = (SELECT COUNT(*) FROM stg.Student WHERE BatchID = @BatchID), @out int = 0;

        SELECT v.*
        INTO #v
        FROM stg.vStudentVersion AS v
        WHERE v.StudentID IN (SELECT StudentID FROM stg.Student WHERE BatchID = @BatchID);

        -- 1. Versions dw already has: close them, or correct them if the chain changed.
        --    Close first, so the filtered unique index on IsCurrent never sees two open versions.
        UPDATE t SET
            t.FirstName = v.FirstName,
            t.LastName = v.LastName,
            t.BirthDate = v.BirthDate,
            t.GradeLevel = v.GradeLevel,
            t.SchoolID = v.SchoolID,
            t.Status = v.Status,
            t.EnrollDate = v.EnrollDate,
            t.ExitDate = v.ExitDate,
            t.RowHash = v.RowHash, t.ValidTo = v.ValidTo,
            t.IsCurrent = CASE WHEN v.ValidTo = '9999-12-31' THEN 1 ELSE 0 END, t.UpdatedBatchID = @BatchID
        FROM dw.DimStudent AS t
        JOIN #v AS v ON v.StudentID = t.StudentID AND v.ValidFrom = t.ValidFrom
        WHERE t.ValidTo <> v.ValidTo OR t.RowHash <> v.RowHash;
        SET @out += @@ROWCOUNT;

        -- 2. New versions.
        INSERT dw.DimStudent (StudentID, FirstName, LastName, BirthDate, GradeLevel, SchoolID, Status, EnrollDate, ExitDate, RowHash, ValidFrom, ValidTo, IsCurrent, InsertedBatchID)
        SELECT v.StudentID, v.FirstName, v.LastName, v.BirthDate, v.GradeLevel, v.SchoolID, v.Status, v.EnrollDate, v.ExitDate, v.RowHash, v.ValidFrom, v.ValidTo, CASE WHEN v.ValidTo = '9999-12-31' THEN 1 ELSE 0 END, @BatchID
        FROM #v AS v
        WHERE NOT EXISTS (SELECT 1 FROM dw.DimStudent AS t WHERE t.StudentID = v.StudentID AND t.ValidFrom = v.ValidFrom);
        SET @out += @@ROWCOUNT;

        COMMIT;
        SELECT @in AS RowsIn, @out AS RowsOut, 0 AS RowsRejected;
    END TRY
    BEGIN CATCH
        IF @@TRANCOUNT > 0 ROLLBACK;
        THROW;
    END CATCH;
END;
GO
