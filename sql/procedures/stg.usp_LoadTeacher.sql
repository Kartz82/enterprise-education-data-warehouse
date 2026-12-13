/*
    raw.Teacher → stg.Teacher for one batch, with the data-quality rules (03-etl.md § 5).

    Reject, in precedence order: TCH_MISSING_MANDATORY, TCH_TYPE_CAST, TCH_DUPLICATE.
    TCH_MALFORMED_ROW belongs to the extract and isn't touched here.
    Latest snapshot wins (Type 1): a row older than the stored one is ignored.
*/
USE [$(EDW_DB_NAME)];
GO
CREATE OR ALTER PROCEDURE stg.usp_LoadTeacher
    @BatchID int
AS
BEGIN
    SET NOCOUNT, XACT_ABORT ON;
    BEGIN TRY
        BEGIN TRAN;

        DELETE dq.Quarantine WHERE BatchID = @BatchID AND Entity = 'Teacher' AND RuleCode <> 'TCH_MALFORMED_ROW';
        DELETE dq.RuleResult WHERE BatchID = @BatchID AND RuleCode LIKE 'TCH[_]%' AND RuleCode <> 'TCH_MALFORMED_ROW';

        SELECT r.RawRowID, r.TeacherID, r.FirstName, r.LastName, r.SchoolID, r.Department, r.ExtractDate,
               TRY_CONVERT(date, r.ExtractDate, 23) AS tExtract,
               CAST(NULL AS varchar(40))            AS FailRule,
               CAST(NULL AS nvarchar(400))          AS Reason
        INTO #r
        FROM raw.Teacher AS r
        WHERE r.BatchID = @BatchID;

        UPDATE #r SET FailRule = CASE
                WHEN NULLIF(TRIM(TeacherID), N'') IS NULL
                  OR NULLIF(TRIM(LastName), N'') IS NULL
                  OR NULLIF(TRIM(SchoolID), N'') IS NULL
                  OR NULLIF(TRIM(ExtractDate), N'') IS NULL
                    THEN 'TCH_MISSING_MANDATORY'
                WHEN tExtract IS NULL OR LEN(TeacherID) > 10 OR LEN(FirstName) > 100 OR LEN(LastName) > 100 OR LEN(SchoolID) > 10 OR LEN(Department) > 40
                    THEN 'TCH_TYPE_CAST'
            END;

        UPDATE #r SET Reason = CASE FailRule
                WHEN 'TCH_MISSING_MANDATORY' THEN CONCAT_WS(N', ', IIF(NULLIF(TRIM(TeacherID), N'') IS NULL, N'TeacherID', NULL), IIF(NULLIF(TRIM(LastName), N'') IS NULL, N'LastName', NULL), IIF(NULLIF(TRIM(SchoolID), N'') IS NULL, N'SchoolID', NULL), IIF(NULLIF(TRIM(ExtractDate), N'') IS NULL, N'ExtractDate', NULL)) + N' is blank'
                WHEN 'TCH_TYPE_CAST'         THEN N'ExtractDate is not a date, or a value is too long'
            END
        WHERE FailRule IS NOT NULL;

        WITH d AS (
            SELECT FailRule, Reason, ROW_NUMBER() OVER (PARTITION BY TeacherID, FirstName, LastName, SchoolID, Department, ExtractDate ORDER BY RawRowID) AS rn
            FROM #r WHERE FailRule IS NULL
        )
        UPDATE d SET FailRule = 'TCH_DUPLICATE', Reason = N'Exact copy of an earlier row in the batch' WHERE rn > 1;

        INSERT dq.Quarantine (BatchID, Entity, RawRowID, RecordKey, RecordDate, RuleCode, Reason, Disposition, PayloadJson)
        SELECT @BatchID, 'Teacher', r.RawRowID, CONCAT(r.TeacherID, N'|', r.ExtractDate), r.tExtract, r.FailRule, r.Reason, 'Rejected',
               (SELECT r.TeacherID, r.FirstName, r.LastName, r.SchoolID, r.Department, r.ExtractDate FOR JSON PATH, WITHOUT_ARRAY_WRAPPER, INCLUDE_NULL_VALUES)
        FROM #r AS r WHERE r.FailRule IS NOT NULL;

        DECLARE @in int = (SELECT COUNT(*) FROM #r),
                @rejected int = (SELECT COUNT(*) FROM #r WHERE FailRule IS NOT NULL);

        INSERT dq.RuleResult (BatchID, RuleCode, RowsChecked, RowsFailed)
        SELECT @BatchID, ru.RuleCode, @in, (SELECT COUNT(*) FROM #r WHERE FailRule = ru.RuleCode)
        FROM dq.[Rule] AS ru
        WHERE ru.Entity = 'Teacher' AND ru.RuleCode <> 'TCH_MALFORMED_ROW' AND ru.IsActive = 1;

        WITH s AS (
            SELECT CAST(TeacherID AS varchar(10)) AS TeacherID,
                   CAST(FirstName AS nvarchar(100)) AS FirstName,
                   CAST(LastName AS nvarchar(100)) AS LastName,
                   CAST(SchoolID AS varchar(10)) AS SchoolID,
                   CAST(Department AS nvarchar(40)) AS Department,
                   tExtract AS EffectiveDate, RawRowID,
                   HASHBYTES('SHA2_256', CONCAT(FirstName, N'|', LastName, N'|', SchoolID, N'|', Department)) AS RowHash,
                   ROW_NUMBER() OVER (PARTITION BY TeacherID ORDER BY tExtract DESC, RawRowID DESC) AS rn
            FROM #r WHERE FailRule IS NULL
        )
        MERGE stg.Teacher AS t
        USING (SELECT * FROM s WHERE rn = 1) AS s
        ON t.TeacherID = s.TeacherID
        WHEN MATCHED AND s.EffectiveDate >= t.EffectiveDate THEN UPDATE SET t.FirstName = s.FirstName, t.LastName = s.LastName, t.SchoolID = s.SchoolID, t.Department = s.Department, t.EffectiveDate = s.EffectiveDate, t.RowHash = s.RowHash, t.BatchID = @BatchID
        WHEN NOT MATCHED THEN INSERT (TeacherID, FirstName, LastName, SchoolID, Department, EffectiveDate, RowHash, BatchID)
            VALUES (s.TeacherID, s.FirstName, s.LastName, s.SchoolID, s.Department, s.EffectiveDate, s.RowHash, @BatchID);

        COMMIT;
        SELECT @in AS RowsIn, @in - @rejected AS RowsOut, @rejected AS RowsRejected;
    END TRY
    BEGIN CATCH
        IF @@TRANCOUNT > 0 ROLLBACK;
        THROW;
    END CATCH;
END;
GO
