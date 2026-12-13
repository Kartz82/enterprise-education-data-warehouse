/*
    raw.Assessment → stg.Assessment for one batch, with the data-quality rules (03-etl.md § 5).

    Reject, in precedence order: ASM_MISSING_MANDATORY, ASM_TYPE_CAST, ASM_INVALID_SUBJECT,
    ASM_SCORE_OUT_OF_RANGE, ASM_DUPLICATE.
    UnknownMember: ASM_UNKNOWN_STUDENT, then ASM_UNKNOWN_COURSE (one copy per row, under the first).
    ASM_MALFORMED_ROW belongs to the extract (Python on the Mac, SSIS on Windows) and isn't touched here.
    Accepted rows are MERGEd on StudentID + CourseID + TestWindow.
*/
USE [$(EDW_DB_NAME)];
GO
CREATE OR ALTER PROCEDURE stg.usp_LoadAssessment
    @BatchID int
AS
BEGIN
    SET NOCOUNT, XACT_ABORT ON;
    BEGIN TRY
        BEGIN TRAN;

        DELETE dq.Quarantine WHERE BatchID = @BatchID AND Entity = 'Assessment' AND RuleCode <> 'ASM_MALFORMED_ROW';
        DELETE dq.RuleResult WHERE BatchID = @BatchID AND RuleCode LIKE 'ASM[_]%' AND RuleCode <> 'ASM_MALFORMED_ROW';

        SELECT r.RawRowID, r.StudentID, r.CourseID, r.Subject, r.TestWindow, r.TestDate, r.Score,
               TRY_CONVERT(date, r.TestDate, 23)    AS tDate,
               TRY_CONVERT(decimal(5,2), r.Score)   AS tScore,
               CAST(NULL AS varchar(40))            AS FailRule,
               CAST(NULL AS nvarchar(400))          AS Reason
        INTO #r
        FROM raw.Assessment AS r
        WHERE r.BatchID = @BatchID;

        UPDATE #r SET FailRule = CASE
                WHEN NULLIF(TRIM(StudentID), N'') IS NULL OR NULLIF(TRIM(CourseID), N'') IS NULL
                  OR NULLIF(TRIM(TestWindow), N'') IS NULL OR NULLIF(TRIM(TestDate), N'') IS NULL
                  OR NULLIF(TRIM(Score), N'') IS NULL                                       THEN 'ASM_MISSING_MANDATORY'
                WHEN tDate IS NULL OR tScore IS NULL OR LEN(StudentID) > 10 OR LEN(CourseID) > 10
                  OR LEN(TestWindow) > 12                                                   THEN 'ASM_TYPE_CAST'
                WHEN Subject IS NULL OR Subject NOT IN (N'Math', N'ELA', N'Science')         THEN 'ASM_INVALID_SUBJECT'
                WHEN tScore < 0 OR tScore > 100                                             THEN 'ASM_SCORE_OUT_OF_RANGE'
            END;

        UPDATE #r SET Reason = CASE FailRule
                WHEN 'ASM_MISSING_MANDATORY' THEN CONCAT_WS(N', ',
                        IIF(NULLIF(TRIM(StudentID), N'') IS NULL, N'StudentID', NULL), IIF(NULLIF(TRIM(CourseID), N'') IS NULL, N'CourseID', NULL),
                        IIF(NULLIF(TRIM(TestWindow), N'') IS NULL, N'TestWindow', NULL), IIF(NULLIF(TRIM(TestDate), N'') IS NULL, N'TestDate', NULL),
                        IIF(NULLIF(TRIM(Score), N'') IS NULL, N'Score', NULL)) + N' is blank'
                WHEN 'ASM_TYPE_CAST'          THEN N'TestDate, Score or an ID does not convert'
                WHEN 'ASM_INVALID_SUBJECT'    THEN CONCAT(N'Subject ''', Subject, N''' is not Math, ELA or Science')
                WHEN 'ASM_SCORE_OUT_OF_RANGE' THEN CONCAT(N'Score ', Score, N' is outside 0-100')
            END
        WHERE FailRule IS NOT NULL;

        WITH d AS (
            SELECT FailRule, Reason,
                   ROW_NUMBER() OVER (PARTITION BY StudentID, CourseID, Subject, TestWindow, TestDate, Score ORDER BY RawRowID) AS rn
            FROM #r WHERE FailRule IS NULL
        )
        UPDATE d SET FailRule = 'ASM_DUPLICATE', Reason = N'Exact copy of an earlier row in the batch' WHERE rn > 1;

        INSERT dq.Quarantine (BatchID, Entity, RawRowID, RecordKey, RecordDate, RuleCode, Reason, Disposition, PayloadJson)
        SELECT @BatchID, 'Assessment', r.RawRowID, CONCAT(r.StudentID, N'|', r.CourseID, N'|', r.TestWindow), r.tDate,
               r.FailRule, r.Reason, 'Rejected',
               (SELECT r.StudentID, r.CourseID, r.Subject, r.TestWindow, r.TestDate, r.Score
                FOR JSON PATH, WITHOUT_ARRAY_WRAPPER, INCLUDE_NULL_VALUES)
        FROM #r AS r WHERE r.FailRule IS NOT NULL;

        INSERT dq.Quarantine (BatchID, Entity, RawRowID, RecordKey, RecordDate, RuleCode, Reason, Disposition, PayloadJson)
        SELECT @BatchID, 'Assessment', r.RawRowID, CONCAT(r.StudentID, N'|', r.CourseID, N'|', r.TestWindow), r.tDate,
               u.RuleCode, u.Reason, 'LoadedAsUnknown',
               (SELECT r.StudentID, r.CourseID, r.Subject, r.TestWindow, r.TestDate, r.Score
                FOR JSON PATH, WITHOUT_ARRAY_WRAPPER, INCLUDE_NULL_VALUES)
        FROM #r AS r
        CROSS APPLY (SELECT CASE
                         WHEN NOT EXISTS (SELECT 1 FROM stg.Student AS s WHERE s.StudentID = r.StudentID) THEN 'ASM_UNKNOWN_STUDENT'
                         WHEN NOT EXISTS (SELECT 1 FROM stg.Course AS c WHERE c.CourseID = r.CourseID)    THEN 'ASM_UNKNOWN_COURSE'
                     END AS RuleCode,
                     CASE
                         WHEN NOT EXISTS (SELECT 1 FROM stg.Student AS s WHERE s.StudentID = r.StudentID) THEN CONCAT(N'StudentID ', r.StudentID, N' has not arrived')
                         WHEN NOT EXISTS (SELECT 1 FROM stg.Course AS c WHERE c.CourseID = r.CourseID)    THEN CONCAT(N'CourseID ', r.CourseID, N' has not arrived')
                     END AS Reason) AS u
        WHERE r.FailRule IS NULL AND u.RuleCode IS NOT NULL;

        DECLARE @in int = (SELECT COUNT(*) FROM #r),
                @rejected int = (SELECT COUNT(*) FROM #r WHERE FailRule IS NOT NULL);

        INSERT dq.RuleResult (BatchID, RuleCode, RowsChecked, RowsFailed)
        SELECT @BatchID, ru.RuleCode, @in,
               CASE WHEN ru.Severity = 'UnknownMember'
                    THEN (SELECT COUNT(*) FROM dq.Quarantine WHERE BatchID = @BatchID AND RuleCode = ru.RuleCode)
                    ELSE (SELECT COUNT(*) FROM #r WHERE FailRule = ru.RuleCode) END
        FROM dq.[Rule] AS ru
        WHERE ru.Entity = 'Assessment' AND ru.RuleCode <> 'ASM_MALFORMED_ROW' AND ru.IsActive = 1;

        WITH s AS (
            SELECT CAST(StudentID AS varchar(10)) AS StudentID, CAST(CourseID AS varchar(10)) AS CourseID,
                   CAST(TestWindow AS varchar(12)) AS TestWindow, CAST(Subject AS varchar(12)) AS Subject,
                   tDate AS TestDate, tScore AS Score,
                   ROW_NUMBER() OVER (PARTITION BY StudentID, CourseID, TestWindow ORDER BY RawRowID DESC) AS rn
            FROM #r WHERE FailRule IS NULL
        )
        MERGE stg.Assessment AS t
        USING (SELECT * FROM s WHERE rn = 1) AS s
        ON t.StudentID = s.StudentID AND t.CourseID = s.CourseID AND t.TestWindow = s.TestWindow
        WHEN MATCHED THEN UPDATE SET t.Subject = s.Subject, t.TestDate = s.TestDate, t.Score = s.Score, t.BatchID = @BatchID
        WHEN NOT MATCHED THEN INSERT (StudentID, CourseID, TestWindow, Subject, TestDate, Score, BatchID)
            VALUES (s.StudentID, s.CourseID, s.TestWindow, s.Subject, s.TestDate, s.Score, @BatchID);

        COMMIT;
        SELECT @in AS RowsIn, @in - @rejected AS RowsOut, @rejected AS RowsRejected;
    END TRY
    BEGIN CATCH
        IF @@TRANCOUNT > 0 ROLLBACK;
        THROW;
    END CATCH;
END;
GO
