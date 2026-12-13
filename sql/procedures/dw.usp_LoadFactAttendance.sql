/*
    stg.Attendance → dw.FactAttendance for the rows this batch touched (02-data-model.md § 3.2).
    Grain: one row per student per school day; MERGE on DateKey + StudentID, so a correction or a late
    record updates or fills its own date (03-etl.md § 4).
    Keys: StudentKey = the student's version valid on the attendance date; SchoolKey = the record's own
    school, version valid on that date. An unresolved key is -1 (DEC-20).
*/
USE [$(EDW_DB_NAME)];
GO
CREATE OR ALTER PROCEDURE dw.usp_LoadFactAttendance
    @BatchID int
AS
BEGIN
    SET NOCOUNT, XACT_ABORT ON;
    BEGIN TRY
        BEGIN TRAN;

        SELECT ISNULL(dd.DateKey, -1) AS DateKey, s.StudentID, ISNULL(st.StudentKey, -1) AS StudentKey,
               ISNULL(sc.SchoolKey, -1) AS SchoolKey, s.Status AS AttendanceStatus,
               CAST(IIF(s.Status = 'Present', 1, 0) AS tinyint) AS IsPresent,
               CAST(IIF(s.Status = 'Absent', 1, 0) AS tinyint)  AS IsAbsent,
               CAST(IIF(s.Status = 'Tardy', 1, 0) AS tinyint)   AS IsTardy,
               CAST(IIF(s.Status = 'Excused', 1, 0) AS tinyint) AS IsExcused,
               s.ModifiedAt AS SourceModifiedAt
        INTO #f
        FROM stg.Attendance AS s
        LEFT JOIN dw.DimDate AS dd ON dd.[Date] = s.AttendanceDate
        OUTER APPLY (SELECT TOP (1) d.StudentKey FROM dw.DimStudent AS d
                     WHERE d.StudentID = s.StudentID AND d.StudentKey > 0
                       AND d.ValidFrom <= s.AttendanceDate AND s.AttendanceDate < d.ValidTo) AS st
        OUTER APPLY (SELECT TOP (1) d.SchoolKey FROM dw.DimSchool AS d
                     WHERE d.SchoolID = s.SchoolID AND d.SchoolKey > 0
                       AND d.ValidFrom <= s.AttendanceDate AND s.AttendanceDate < d.ValidTo) AS sc
        WHERE s.BatchID = @BatchID;

        DECLARE @in int = @@ROWCOUNT;

        MERGE dw.FactAttendance AS t
        USING #f AS s
        ON t.DateKey = s.DateKey AND t.StudentID = s.StudentID
        WHEN MATCHED THEN UPDATE SET
            t.StudentKey = s.StudentKey, t.SchoolKey = s.SchoolKey, t.AttendanceStatus = s.AttendanceStatus,
            t.IsPresent = s.IsPresent, t.IsAbsent = s.IsAbsent, t.IsTardy = s.IsTardy, t.IsExcused = s.IsExcused,
            t.SourceModifiedAt = s.SourceModifiedAt, t.UpdatedBatchID = @BatchID
        WHEN NOT MATCHED THEN INSERT (DateKey, StudentID, StudentKey, SchoolKey, AttendanceStatus, IsPresent, IsAbsent,
                                      IsTardy, IsExcused, SourceModifiedAt, InsertedBatchID)
            VALUES (s.DateKey, s.StudentID, s.StudentKey, s.SchoolKey, s.AttendanceStatus, s.IsPresent, s.IsAbsent,
                    s.IsTardy, s.IsExcused, s.SourceModifiedAt, @BatchID);
        DECLARE @out int = @@ROWCOUNT;

        COMMIT;
        SELECT @in AS RowsIn, @out AS RowsOut, 0 AS RowsRejected;
    END TRY
    BEGIN CATCH
        IF @@TRANCOUNT > 0 ROLLBACK;
        THROW;
    END CATCH;
END;
GO
