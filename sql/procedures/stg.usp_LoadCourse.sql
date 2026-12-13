/*
    raw.Course → stg.Course for one batch, with the data-quality rules (03-etl.md § 5).

    Reject, in precedence order: CRS_MISSING_MANDATORY, CRS_TYPE_CAST, CRS_DUPLICATE.
    CRS_MALFORMED_ROW belongs to the extract and isn't touched here.
    Latest snapshot wins (Type 1): a row older than the stored one is ignored.
*/
USE [$(EDW_DB_NAME)];
GO
CREATE OR ALTER PROCEDURE stg.usp_LoadCourse
    @BatchID int
AS
BEGIN
    SET NOCOUNT, XACT_ABORT ON;
    BEGIN TRY
        BEGIN TRAN;

        DELETE dq.Quarantine WHERE BatchID = @BatchID AND Entity = 'Course' AND RuleCode <> 'CRS_MALFORMED_ROW';
        DELETE dq.RuleResult WHERE BatchID = @BatchID AND RuleCode LIKE 'CRS[_]%' AND RuleCode <> 'CRS_MALFORMED_ROW';

        SELECT r.RawRowID, r.CourseID, r.CourseName, r.Subject, r.GradeLevel, r.SchoolID, r.TeacherID, r.ExtractDate,
               TRY_CONVERT(date, r.ExtractDate, 23) AS tExtract,
               CAST(NULL AS varchar(40))            AS FailRule,
               CAST(NULL AS nvarchar(400))          AS Reason
        INTO #r
        FROM raw.Course AS r
        WHERE r.BatchID = @BatchID;

        UPDATE #r SET FailRule = CASE
                WHEN NULLIF(TRIM(CourseID), N'') IS NULL
                  OR NULLIF(TRIM(Subject), N'') IS NULL
                  OR NULLIF(TRIM(GradeLevel), N'') IS NULL
                  OR NULLIF(TRIM(SchoolID), N'') IS NULL
                  OR NULLIF(TRIM(ExtractDate), N'') IS NULL
                    THEN 'CRS_MISSING_MANDATORY'
                WHEN tExtract IS NULL OR LEN(CourseID) > 10 OR LEN(CourseName) > 100 OR LEN(Subject) > 12 OR LEN(GradeLevel) > 2 OR LEN(SchoolID) > 10 OR LEN(TeacherID) > 10
                    THEN 'CRS_TYPE_CAST'
            END;

        UPDATE #r SET Reason = CASE FailRule
                WHEN 'CRS_MISSING_MANDATORY' THEN CONCAT_WS(N', ', IIF(NULLIF(TRIM(CourseID), N'') IS NULL, N'CourseID', NULL), IIF(NULLIF(TRIM(Subject), N'') IS NULL, N'Subject', NULL), IIF(NULLIF(TRIM(GradeLevel), N'') IS NULL, N'GradeLevel', NULL), IIF(NULLIF(TRIM(SchoolID), N'') IS NULL, N'SchoolID', NULL), IIF(NULLIF(TRIM(ExtractDate), N'') IS NULL, N'ExtractDate', NULL)) + N' is blank'
                WHEN 'CRS_TYPE_CAST'         THEN N'ExtractDate is not a date, or a value is too long'
            END
        WHERE FailRule IS NOT NULL;

        WITH d AS (
            SELECT FailRule, Reason, ROW_NUMBER() OVER (PARTITION BY CourseID, CourseName, Subject, GradeLevel, SchoolID, TeacherID, ExtractDate ORDER BY RawRowID) AS rn
            FROM #r WHERE FailRule IS NULL
        )
        UPDATE d SET FailRule = 'CRS_DUPLICATE', Reason = N'Exact copy of an earlier row in the batch' WHERE rn > 1;

        INSERT dq.Quarantine (BatchID, Entity, RawRowID, RecordKey, RecordDate, RuleCode, Reason, Disposition, PayloadJson)
        SELECT @BatchID, 'Course', r.RawRowID, CONCAT(r.CourseID, N'|', r.ExtractDate), r.tExtract, r.FailRule, r.Reason, 'Rejected',
               (SELECT r.CourseID, r.CourseName, r.Subject, r.GradeLevel, r.SchoolID, r.TeacherID, r.ExtractDate FOR JSON PATH, WITHOUT_ARRAY_WRAPPER, INCLUDE_NULL_VALUES)
        FROM #r AS r WHERE r.FailRule IS NOT NULL;

        DECLARE @in int = (SELECT COUNT(*) FROM #r),
                @rejected int = (SELECT COUNT(*) FROM #r WHERE FailRule IS NOT NULL);

        INSERT dq.RuleResult (BatchID, RuleCode, RowsChecked, RowsFailed)
        SELECT @BatchID, ru.RuleCode, @in, (SELECT COUNT(*) FROM #r WHERE FailRule = ru.RuleCode)
        FROM dq.[Rule] AS ru
        WHERE ru.Entity = 'Course' AND ru.RuleCode <> 'CRS_MALFORMED_ROW' AND ru.IsActive = 1;

        WITH s AS (
            SELECT CAST(CourseID AS varchar(10)) AS CourseID,
                   CAST(CourseName AS nvarchar(100)) AS CourseName,
                   CAST(Subject AS varchar(12)) AS Subject,
                   CAST(GradeLevel AS char(2)) AS GradeLevel,
                   CAST(SchoolID AS varchar(10)) AS SchoolID,
                   CAST(TeacherID AS varchar(10)) AS TeacherID,
                   tExtract AS EffectiveDate, RawRowID,
                   HASHBYTES('SHA2_256', CONCAT(CourseName, N'|', Subject, N'|', GradeLevel, N'|', SchoolID, N'|', TeacherID)) AS RowHash,
                   ROW_NUMBER() OVER (PARTITION BY CourseID ORDER BY tExtract DESC, RawRowID DESC) AS rn
            FROM #r WHERE FailRule IS NULL
        )
        MERGE stg.Course AS t
        USING (SELECT * FROM s WHERE rn = 1) AS s
        ON t.CourseID = s.CourseID
        WHEN MATCHED AND s.EffectiveDate >= t.EffectiveDate THEN UPDATE SET t.CourseName = s.CourseName, t.Subject = s.Subject, t.GradeLevel = s.GradeLevel, t.SchoolID = s.SchoolID, t.TeacherID = s.TeacherID, t.EffectiveDate = s.EffectiveDate, t.RowHash = s.RowHash, t.BatchID = @BatchID
        WHEN NOT MATCHED THEN INSERT (CourseID, CourseName, Subject, GradeLevel, SchoolID, TeacherID, EffectiveDate, RowHash, BatchID)
            VALUES (s.CourseID, s.CourseName, s.Subject, s.GradeLevel, s.SchoolID, s.TeacherID, s.EffectiveDate, s.RowHash, @BatchID);

        COMMIT;
        SELECT @in AS RowsIn, @in - @rejected AS RowsOut, @rejected AS RowsRejected;
    END TRY
    BEGIN CATCH
        IF @@TRANCOUNT > 0 ROLLBACK;
        THROW;
    END CATCH;
END;
GO
