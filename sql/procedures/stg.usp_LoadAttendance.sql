/*
    raw.Attendance → stg.Attendance for one batch, with the data-quality rules (03-etl.md § 5).

    Rules in precedence order; a row is quarantined once, under the first Reject rule it fails:
      ATT_MISSING_MANDATORY, ATT_TYPE_CAST, ATT_INVALID_STATUS, ATT_DUPLICATE   (Reject)
      ATT_UNKNOWN_STUDENT   (UnknownMember: loaded, copied to quarantine as LoadedAsUnknown)
      ATT_LATE_ARRIVING     (Flag: loaded, counted)
    Accepted rows are MERGEd on StudentID + AttendanceDate; the latest ModifiedAt wins.
    Safe to run twice for the same batch. Returns RowsIn, RowsOut (accepted), RowsRejected.
*/
USE [$(EDW_DB_NAME)];
GO
CREATE OR ALTER PROCEDURE stg.usp_LoadAttendance
    @BatchID int
AS
BEGIN
    SET NOCOUNT, XACT_ABORT ON;
    BEGIN TRY
        BEGIN TRAN;

        DELETE dq.Quarantine WHERE BatchID = @BatchID AND Entity = 'Attendance';
        DELETE dq.RuleResult WHERE BatchID = @BatchID AND RuleCode LIKE 'ATT[_]%';

        SELECT r.RawRowID, r.AttendanceRecordID, r.StudentID, r.SchoolID, r.AttendanceDate, r.Status, r.ModifiedAt,
               TRY_CONVERT(date, r.AttendanceDate, 23)          AS tDate,
               TRY_CONVERT(datetime2(3), r.ModifiedAt, 126)     AS tModified,
               CAST(NULL AS varchar(40))                        AS FailRule,
               CAST(NULL AS nvarchar(400))                      AS Reason
        INTO #r
        FROM raw.Attendance AS r
        WHERE r.BatchID = @BatchID;

        UPDATE #r SET
            FailRule = CASE
                WHEN NULLIF(TRIM(StudentID), N'') IS NULL OR NULLIF(TRIM(SchoolID), N'') IS NULL
                  OR NULLIF(TRIM(AttendanceDate), N'') IS NULL OR NULLIF(TRIM(Status), N'') IS NULL
                  OR NULLIF(TRIM(ModifiedAt), N'') IS NULL                         THEN 'ATT_MISSING_MANDATORY'
                WHEN tDate IS NULL OR tModified IS NULL OR LEN(StudentID) > 10
                  OR LEN(SchoolID) > 10 OR LEN(AttendanceRecordID) > 10           THEN 'ATT_TYPE_CAST'
                WHEN Status NOT IN (N'Present', N'Absent', N'Tardy', N'Excused')   THEN 'ATT_INVALID_STATUS'
            END,
            Reason = CASE
                WHEN NULLIF(TRIM(StudentID), N'') IS NULL OR NULLIF(TRIM(SchoolID), N'') IS NULL
                  OR NULLIF(TRIM(AttendanceDate), N'') IS NULL OR NULLIF(TRIM(Status), N'') IS NULL
                  OR NULLIF(TRIM(ModifiedAt), N'') IS NULL
                    THEN CONCAT_WS(N', ', IIF(NULLIF(TRIM(StudentID), N'') IS NULL, N'StudentID', NULL),
                                         IIF(NULLIF(TRIM(SchoolID), N'') IS NULL, N'SchoolID', NULL),
                                         IIF(NULLIF(TRIM(AttendanceDate), N'') IS NULL, N'AttendanceDate', NULL),
                                         IIF(NULLIF(TRIM(Status), N'') IS NULL, N'Status', NULL),
                                         IIF(NULLIF(TRIM(ModifiedAt), N'') IS NULL, N'ModifiedAt', NULL)) + N' is blank'
                WHEN tDate IS NULL OR tModified IS NULL OR LEN(StudentID) > 10
                  OR LEN(SchoolID) > 10 OR LEN(AttendanceRecordID) > 10
                    THEN N'AttendanceDate, ModifiedAt or an ID does not convert'
                WHEN Status NOT IN (N'Present', N'Absent', N'Tardy', N'Excused')
                    THEN CONCAT(N'Status ''', Status, N''' is not a valid code')
            END;

        WITH d AS (
            SELECT FailRule, Reason,
                   ROW_NUMBER() OVER (PARTITION BY AttendanceRecordID, StudentID, SchoolID, AttendanceDate, Status, ModifiedAt
                                      ORDER BY RawRowID) AS rn
            FROM #r WHERE FailRule IS NULL
        )
        UPDATE d SET FailRule = 'ATT_DUPLICATE', Reason = N'Exact copy of an earlier row in the batch' WHERE rn > 1;

        INSERT dq.Quarantine (BatchID, Entity, RawRowID, RecordKey, RecordDate, RuleCode, Reason, Disposition, PayloadJson)
        SELECT @BatchID, 'Attendance', r.RawRowID, CONCAT(r.StudentID, N'|', r.AttendanceDate), r.tDate, r.FailRule, r.Reason,
               'Rejected',
               (SELECT r.AttendanceRecordID, r.StudentID, r.SchoolID, r.AttendanceDate, r.Status, r.ModifiedAt
                FOR JSON PATH, WITHOUT_ARRAY_WRAPPER, INCLUDE_NULL_VALUES)
        FROM #r AS r
        WHERE r.FailRule IS NOT NULL;

        -- UnknownMember: loaded, with a copy in quarantine until the student arrives (DEC-20)
        INSERT dq.Quarantine (BatchID, Entity, RawRowID, RecordKey, RecordDate, RuleCode, Reason, Disposition, PayloadJson)
        SELECT @BatchID, 'Attendance', r.RawRowID, CONCAT(r.StudentID, N'|', r.AttendanceDate), r.tDate, 'ATT_UNKNOWN_STUDENT',
               CONCAT(N'StudentID ', r.StudentID, N' has not arrived'), 'LoadedAsUnknown',
               (SELECT r.AttendanceRecordID, r.StudentID, r.SchoolID, r.AttendanceDate, r.Status, r.ModifiedAt
                FOR JSON PATH, WITHOUT_ARRAY_WRAPPER, INCLUDE_NULL_VALUES)
        FROM #r AS r
        WHERE r.FailRule IS NULL
          AND NOT EXISTS (SELECT 1 FROM stg.Student AS s WHERE s.StudentID = r.StudentID);

        DECLARE @in int = (SELECT COUNT(*) FROM #r),
                @rejected int = (SELECT COUNT(*) FROM #r WHERE FailRule IS NOT NULL);

        INSERT dq.RuleResult (BatchID, RuleCode, RowsChecked, RowsFailed)
        SELECT @BatchID, ru.RuleCode, @in,
               CASE ru.RuleCode
                   WHEN 'ATT_UNKNOWN_STUDENT' THEN (SELECT COUNT(*) FROM dq.Quarantine WHERE BatchID = @BatchID AND RuleCode = ru.RuleCode)
                   WHEN 'ATT_LATE_ARRIVING'   THEN (SELECT COUNT(*) FROM #r WHERE FailRule IS NULL AND DATEDIFF(day, tDate, tModified) > 2)
                   ELSE (SELECT COUNT(*) FROM #r WHERE FailRule = ru.RuleCode)
               END
        FROM dq.[Rule] AS ru
        WHERE ru.Entity = 'Attendance' AND ru.RuleCode <> 'ATT_MALFORMED_ROW' AND ru.IsActive = 1;

        WITH s AS (
            SELECT CAST(StudentID AS varchar(10)) AS StudentID, tDate AS AttendanceDate, CAST(SchoolID AS varchar(10)) AS SchoolID,
                   CAST(Status AS varchar(12)) AS Status, tModified AS ModifiedAt, CAST(AttendanceRecordID AS varchar(10)) AS AttendanceRecordID,
                   ROW_NUMBER() OVER (PARTITION BY StudentID, tDate ORDER BY tModified DESC, RawRowID DESC) AS rn
            FROM #r WHERE FailRule IS NULL
        )
        MERGE stg.Attendance AS t
        USING (SELECT * FROM s WHERE rn = 1) AS s
        ON t.StudentID = s.StudentID AND t.AttendanceDate = s.AttendanceDate
        WHEN MATCHED AND s.ModifiedAt >= t.ModifiedAt THEN UPDATE SET
            t.SchoolID = s.SchoolID, t.Status = s.Status, t.ModifiedAt = s.ModifiedAt,
            t.AttendanceRecordID = s.AttendanceRecordID, t.BatchID = @BatchID
        WHEN NOT MATCHED THEN INSERT (StudentID, AttendanceDate, SchoolID, Status, ModifiedAt, AttendanceRecordID, BatchID)
            VALUES (s.StudentID, s.AttendanceDate, s.SchoolID, s.Status, s.ModifiedAt, s.AttendanceRecordID, @BatchID);

        COMMIT;
        SELECT @in AS RowsIn, @in - @rejected AS RowsOut, @rejected AS RowsRejected;
    END TRY
    BEGIN CATCH
        IF @@TRANCOUNT > 0 ROLLBACK;
        THROW;
    END CATCH;
END;
GO
