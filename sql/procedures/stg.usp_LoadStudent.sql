/*
    raw.Student → stg.Student for one batch, with the data-quality rules (03-etl.md § 5).

    Reject, in precedence order: STU_MISSING_MANDATORY, STU_TYPE_CAST, STU_INVALID_GRADE,
    STU_INVALID_STATUS, STU_EXIT_BEFORE_ENROLL, STU_DUPLICATE.
    UnknownMember: STU_UNKNOWN_SCHOOL (loaded; DimStudent.SchoolID is an attribute, so no key is set).
    STU_MALFORMED_ROW belongs to the extract and isn't touched here.
    Accepted rows are MERGEd on StudentID + EffectiveDate (= ExtractDate): every version is kept (DEC-07).
*/
USE [$(EDW_DB_NAME)];
GO
CREATE OR ALTER PROCEDURE stg.usp_LoadStudent
    @BatchID int
AS
BEGIN
    SET NOCOUNT, XACT_ABORT ON;
    BEGIN TRY
        BEGIN TRAN;

        DELETE dq.Quarantine WHERE BatchID = @BatchID AND Entity = 'Student' AND RuleCode <> 'STU_MALFORMED_ROW';
        DELETE dq.RuleResult WHERE BatchID = @BatchID AND RuleCode LIKE 'STU[_]%' AND RuleCode <> 'STU_MALFORMED_ROW';

        SELECT r.RawRowID, r.StudentID, r.FirstName, r.LastName, r.BirthDate, r.GradeLevel, r.SchoolID,
               r.EnrollDate, r.ExitDate, r.Status, r.ExtractDate,
               TRY_CONVERT(date, r.BirthDate, 23)   AS tBirth,
               TRY_CONVERT(date, r.EnrollDate, 23)  AS tEnroll,
               TRY_CONVERT(date, r.ExitDate, 23)    AS tExit,
               TRY_CONVERT(date, r.ExtractDate, 23) AS tExtract,
               CAST(NULL AS varchar(40))            AS FailRule,
               CAST(NULL AS nvarchar(400))          AS Reason
        INTO #r
        FROM raw.Student AS r
        WHERE r.BatchID = @BatchID;

        UPDATE #r SET FailRule = CASE
                WHEN NULLIF(TRIM(StudentID), N'') IS NULL OR NULLIF(TRIM(GradeLevel), N'') IS NULL
                  OR NULLIF(TRIM(SchoolID), N'') IS NULL OR NULLIF(TRIM(Status), N'') IS NULL
                  OR NULLIF(TRIM(EnrollDate), N'') IS NULL OR NULLIF(TRIM(ExtractDate), N'') IS NULL  THEN 'STU_MISSING_MANDATORY'
                WHEN (BirthDate IS NOT NULL AND tBirth IS NULL) OR tEnroll IS NULL
                  OR (ExitDate IS NOT NULL AND tExit IS NULL) OR tExtract IS NULL
                  OR LEN(StudentID) > 10 OR LEN(SchoolID) > 10 OR LEN(FirstName) > 100 OR LEN(LastName) > 100 THEN 'STU_TYPE_CAST'
                WHEN GradeLevel NOT IN (N'KG', N'01', N'02', N'03', N'04', N'05', N'06', N'07', N'08', N'09', N'10', N'11', N'12')
                                                                                                    THEN 'STU_INVALID_GRADE'
                WHEN Status NOT IN (N'Active', N'Withdrawn', N'Transferred')                        THEN 'STU_INVALID_STATUS'
                WHEN tExit < tEnroll                                                                THEN 'STU_EXIT_BEFORE_ENROLL'
            END;

        UPDATE #r SET Reason = CASE FailRule
                WHEN 'STU_MISSING_MANDATORY' THEN CONCAT_WS(N', ',
                        IIF(NULLIF(TRIM(StudentID), N'') IS NULL, N'StudentID', NULL), IIF(NULLIF(TRIM(GradeLevel), N'') IS NULL, N'GradeLevel', NULL),
                        IIF(NULLIF(TRIM(SchoolID), N'') IS NULL, N'SchoolID', NULL), IIF(NULLIF(TRIM(Status), N'') IS NULL, N'Status', NULL),
                        IIF(NULLIF(TRIM(EnrollDate), N'') IS NULL, N'EnrollDate', NULL), IIF(NULLIF(TRIM(ExtractDate), N'') IS NULL, N'ExtractDate', NULL)) + N' is blank'
                WHEN 'STU_TYPE_CAST'          THEN N'A date or ID does not convert'
                WHEN 'STU_INVALID_GRADE'      THEN CONCAT(N'GradeLevel ''', GradeLevel, N''' is not KG or 01-12')
                WHEN 'STU_INVALID_STATUS'     THEN CONCAT(N'Status ''', Status, N''' is not a valid code')
                WHEN 'STU_EXIT_BEFORE_ENROLL' THEN CONCAT(N'ExitDate ', ExitDate, N' is before EnrollDate ', EnrollDate)
            END
        WHERE FailRule IS NOT NULL;

        WITH d AS (
            SELECT FailRule, Reason,
                   ROW_NUMBER() OVER (PARTITION BY StudentID, FirstName, LastName, BirthDate, GradeLevel, SchoolID,
                                                   EnrollDate, ExitDate, Status, ExtractDate ORDER BY RawRowID) AS rn
            FROM #r WHERE FailRule IS NULL
        )
        UPDATE d SET FailRule = 'STU_DUPLICATE', Reason = N'Exact copy of an earlier row in the batch' WHERE rn > 1;

        INSERT dq.Quarantine (BatchID, Entity, RawRowID, RecordKey, RecordDate, RuleCode, Reason, Disposition, PayloadJson)
        SELECT @BatchID, 'Student', r.RawRowID, CONCAT(r.StudentID, N'|', r.ExtractDate), r.tExtract, r.FailRule, r.Reason, 'Rejected',
               (SELECT r.StudentID, r.FirstName, r.LastName, r.BirthDate, r.GradeLevel, r.SchoolID, r.EnrollDate, r.ExitDate,
                       r.Status, r.ExtractDate FOR JSON PATH, WITHOUT_ARRAY_WRAPPER, INCLUDE_NULL_VALUES)
        FROM #r AS r WHERE r.FailRule IS NOT NULL;

        INSERT dq.Quarantine (BatchID, Entity, RawRowID, RecordKey, RecordDate, RuleCode, Reason, Disposition, PayloadJson)
        SELECT @BatchID, 'Student', r.RawRowID, CONCAT(r.StudentID, N'|', r.ExtractDate), r.tExtract, 'STU_UNKNOWN_SCHOOL',
               CONCAT(N'SchoolID ', r.SchoolID, N' has not arrived'), 'LoadedAsUnknown',
               (SELECT r.StudentID, r.FirstName, r.LastName, r.BirthDate, r.GradeLevel, r.SchoolID, r.EnrollDate, r.ExitDate,
                       r.Status, r.ExtractDate FOR JSON PATH, WITHOUT_ARRAY_WRAPPER, INCLUDE_NULL_VALUES)
        FROM #r AS r
        WHERE r.FailRule IS NULL AND NOT EXISTS (SELECT 1 FROM stg.School AS s WHERE s.SchoolID = r.SchoolID);

        DECLARE @in int = (SELECT COUNT(*) FROM #r),
                @rejected int = (SELECT COUNT(*) FROM #r WHERE FailRule IS NOT NULL);

        INSERT dq.RuleResult (BatchID, RuleCode, RowsChecked, RowsFailed)
        SELECT @BatchID, ru.RuleCode, @in,
               CASE WHEN ru.Severity = 'UnknownMember'
                    THEN (SELECT COUNT(*) FROM dq.Quarantine WHERE BatchID = @BatchID AND RuleCode = ru.RuleCode)
                    ELSE (SELECT COUNT(*) FROM #r WHERE FailRule = ru.RuleCode) END
        FROM dq.[Rule] AS ru
        WHERE ru.Entity = 'Student' AND ru.RuleCode <> 'STU_MALFORMED_ROW' AND ru.IsActive = 1;

        WITH s AS (
            SELECT CAST(StudentID AS varchar(10)) AS StudentID, tExtract AS EffectiveDate, FirstName, LastName, tBirth AS BirthDate,
                   CAST(GradeLevel AS char(2)) AS GradeLevel, CAST(SchoolID AS varchar(10)) AS SchoolID, tEnroll AS EnrollDate,
                   tExit AS ExitDate, CAST(Status AS varchar(12)) AS Status, RawRowID,
                   HASHBYTES('SHA2_256', CONCAT(FirstName, N'|', LastName, N'|', CONVERT(char(10), tBirth, 23), N'|', GradeLevel, N'|',
                             SchoolID, N'|', Status, N'|', CONVERT(char(10), tEnroll, 23), N'|', CONVERT(char(10), tExit, 23))) AS RowHash,
                   ROW_NUMBER() OVER (PARTITION BY StudentID, tExtract ORDER BY RawRowID DESC) AS rn
            FROM #r WHERE FailRule IS NULL
        )
        MERGE stg.Student AS t
        USING (SELECT * FROM s WHERE rn = 1) AS s
        ON t.StudentID = s.StudentID AND t.EffectiveDate = s.EffectiveDate
        WHEN MATCHED THEN UPDATE SET
            t.FirstName = s.FirstName, t.LastName = s.LastName, t.BirthDate = s.BirthDate, t.GradeLevel = s.GradeLevel,
            t.SchoolID = s.SchoolID, t.EnrollDate = s.EnrollDate, t.ExitDate = s.ExitDate, t.Status = s.Status,
            t.RowHash = s.RowHash, t.BatchID = @BatchID, t.RawRowID = s.RawRowID
        WHEN NOT MATCHED THEN INSERT (StudentID, EffectiveDate, FirstName, LastName, BirthDate, GradeLevel, SchoolID,
                                      EnrollDate, ExitDate, Status, RowHash, BatchID, RawRowID)
            VALUES (s.StudentID, s.EffectiveDate, s.FirstName, s.LastName, s.BirthDate, s.GradeLevel, s.SchoolID,
                    s.EnrollDate, s.ExitDate, s.Status, s.RowHash, @BatchID, s.RawRowID);

        COMMIT;
        SELECT @in AS RowsIn, @in - @rejected AS RowsOut, @rejected AS RowsRejected;
    END TRY
    BEGIN CATCH
        IF @@TRANCOUNT > 0 ROLLBACK;
        THROW;
    END CATCH;
END;
GO
