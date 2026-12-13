/*
    raw.School → stg.School for one batch, with the data-quality rules (03-etl.md § 5).

    Reject, in precedence order: SCH_MISSING_MANDATORY, SCH_TYPE_CAST, SCH_DUPLICATE.
    SCH_MALFORMED_ROW belongs to the extract and isn't touched here.
    Every version is kept (SchoolID + EffectiveDate), for SCD2 (DEC-07).
*/
USE [$(EDW_DB_NAME)];
GO
CREATE OR ALTER PROCEDURE stg.usp_LoadSchool
    @BatchID int
AS
BEGIN
    SET NOCOUNT, XACT_ABORT ON;
    BEGIN TRY
        BEGIN TRAN;

        DELETE dq.Quarantine WHERE BatchID = @BatchID AND Entity = 'School' AND RuleCode <> 'SCH_MALFORMED_ROW';
        DELETE dq.RuleResult WHERE BatchID = @BatchID AND RuleCode LIKE 'SCH[_]%' AND RuleCode <> 'SCH_MALFORMED_ROW';

        SELECT r.RawRowID, r.SchoolID, r.SchoolName, r.SchoolLevel, r.Region, r.PrincipalName, r.ExtractDate,
               TRY_CONVERT(date, r.ExtractDate, 23) AS tExtract,
               CAST(NULL AS varchar(40))            AS FailRule,
               CAST(NULL AS nvarchar(400))          AS Reason
        INTO #r
        FROM raw.School AS r
        WHERE r.BatchID = @BatchID;

        UPDATE #r SET FailRule = CASE
                WHEN NULLIF(TRIM(SchoolID), N'') IS NULL
                  OR NULLIF(TRIM(SchoolName), N'') IS NULL
                  OR NULLIF(TRIM(SchoolLevel), N'') IS NULL
                  OR NULLIF(TRIM(ExtractDate), N'') IS NULL
                    THEN 'SCH_MISSING_MANDATORY'
                WHEN tExtract IS NULL OR LEN(SchoolID) > 10 OR LEN(SchoolName) > 100 OR LEN(SchoolLevel) > 12 OR LEN(Region) > 12 OR LEN(PrincipalName) > 100
                    THEN 'SCH_TYPE_CAST'
            END;

        UPDATE #r SET Reason = CASE FailRule
                WHEN 'SCH_MISSING_MANDATORY' THEN CONCAT_WS(N', ', IIF(NULLIF(TRIM(SchoolID), N'') IS NULL, N'SchoolID', NULL), IIF(NULLIF(TRIM(SchoolName), N'') IS NULL, N'SchoolName', NULL), IIF(NULLIF(TRIM(SchoolLevel), N'') IS NULL, N'SchoolLevel', NULL), IIF(NULLIF(TRIM(ExtractDate), N'') IS NULL, N'ExtractDate', NULL)) + N' is blank'
                WHEN 'SCH_TYPE_CAST'         THEN N'ExtractDate is not a date, or a value is too long'
            END
        WHERE FailRule IS NOT NULL;

        WITH d AS (
            SELECT FailRule, Reason, ROW_NUMBER() OVER (PARTITION BY SchoolID, SchoolName, SchoolLevel, Region, PrincipalName, ExtractDate ORDER BY RawRowID) AS rn
            FROM #r WHERE FailRule IS NULL
        )
        UPDATE d SET FailRule = 'SCH_DUPLICATE', Reason = N'Exact copy of an earlier row in the batch' WHERE rn > 1;

        INSERT dq.Quarantine (BatchID, Entity, RawRowID, RecordKey, RecordDate, RuleCode, Reason, Disposition, PayloadJson)
        SELECT @BatchID, 'School', r.RawRowID, CONCAT(r.SchoolID, N'|', r.ExtractDate), r.tExtract, r.FailRule, r.Reason, 'Rejected',
               (SELECT r.SchoolID, r.SchoolName, r.SchoolLevel, r.Region, r.PrincipalName, r.ExtractDate FOR JSON PATH, WITHOUT_ARRAY_WRAPPER, INCLUDE_NULL_VALUES)
        FROM #r AS r WHERE r.FailRule IS NOT NULL;

        DECLARE @in int = (SELECT COUNT(*) FROM #r),
                @rejected int = (SELECT COUNT(*) FROM #r WHERE FailRule IS NOT NULL);

        INSERT dq.RuleResult (BatchID, RuleCode, RowsChecked, RowsFailed)
        SELECT @BatchID, ru.RuleCode, @in, (SELECT COUNT(*) FROM #r WHERE FailRule = ru.RuleCode)
        FROM dq.[Rule] AS ru
        WHERE ru.Entity = 'School' AND ru.RuleCode <> 'SCH_MALFORMED_ROW' AND ru.IsActive = 1;

        WITH s AS (
            SELECT CAST(SchoolID AS varchar(10)) AS SchoolID,
                   CAST(SchoolName AS nvarchar(100)) AS SchoolName,
                   CAST(SchoolLevel AS varchar(12)) AS SchoolLevel,
                   CAST(Region AS varchar(12)) AS Region,
                   CAST(PrincipalName AS nvarchar(100)) AS PrincipalName,
                   tExtract AS EffectiveDate, RawRowID,
                   HASHBYTES('SHA2_256', CONCAT(SchoolName, N'|', SchoolLevel, N'|', Region, N'|', PrincipalName)) AS RowHash,
                   ROW_NUMBER() OVER (PARTITION BY SchoolID, tExtract ORDER BY RawRowID DESC) AS rn
            FROM #r WHERE FailRule IS NULL
        )
        MERGE stg.School AS t
        USING (SELECT * FROM s WHERE rn = 1) AS s
        ON t.SchoolID = s.SchoolID AND t.EffectiveDate = s.EffectiveDate
        WHEN MATCHED THEN UPDATE SET t.SchoolName = s.SchoolName, t.SchoolLevel = s.SchoolLevel, t.Region = s.Region, t.PrincipalName = s.PrincipalName, t.RowHash = s.RowHash, t.BatchID = @BatchID, t.RawRowID = s.RawRowID
        WHEN NOT MATCHED THEN INSERT (SchoolID, EffectiveDate, SchoolName, SchoolLevel, Region, PrincipalName, RowHash, BatchID, RawRowID)
            VALUES (s.SchoolID, s.EffectiveDate, s.SchoolName, s.SchoolLevel, s.Region, s.PrincipalName, s.RowHash, @BatchID, s.RawRowID);

        COMMIT;
        SELECT @in AS RowsIn, @in - @rejected AS RowsOut, @rejected AS RowsRejected;
    END TRY
    BEGIN CATCH
        IF @@TRANCOUNT > 0 ROLLBACK;
        THROW;
    END CATCH;
END;
GO
