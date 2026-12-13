/*
    dw.FactEnrollment from DimStudent history, for the students this batch touched (02-data-model.md § 3.2):
      Enroll   - first version: from -1 to the school enrolled in
      Transfer - SchoolID differs from the previous version: from the old school to the new one
      Withdraw - Status becomes Withdrawn or Transferred: from the last school to -1
    School keys are the versions valid on the event date. MERGE on StudentID + EventDateKey + EventType.
*/
USE [$(EDW_DB_NAME)];
GO
CREATE OR ALTER PROCEDURE dw.usp_LoadFactEnrollment
    @BatchID int
AS
BEGIN
    SET NOCOUNT, XACT_ABORT ON;
    BEGIN TRY
        BEGIN TRAN;

        WITH v AS (
            SELECT d.StudentKey, d.StudentID, d.SchoolID, d.Status, d.GradeLevel, d.ValidFrom,
                   LAG(d.SchoolID) OVER (PARTITION BY d.StudentID ORDER BY d.ValidFrom) AS PrevSchoolID,
                   LAG(d.Status)   OVER (PARTITION BY d.StudentID ORDER BY d.ValidFrom) AS PrevStatus,
                   ROW_NUMBER()    OVER (PARTITION BY d.StudentID ORDER BY d.ValidFrom) AS VersionNo
            FROM dw.DimStudent AS d
            WHERE d.StudentKey > 0
              AND d.StudentID IN (SELECT StudentID FROM stg.Student WHERE BatchID = @BatchID)
        ), e AS (
            SELECT StudentID, ValidFrom AS EventDate, 'Enroll' AS EventType, StudentKey,
                   CAST(NULL AS varchar(10)) AS FromSchoolID, SchoolID AS ToSchoolID, GradeLevel, CAST(NULL AS varchar(12)) AS ExitStatus
            FROM v WHERE VersionNo = 1
            UNION ALL
            SELECT StudentID, ValidFrom, 'Transfer', StudentKey, PrevSchoolID, SchoolID, GradeLevel, NULL
            FROM v WHERE VersionNo > 1 AND SchoolID <> PrevSchoolID
            UNION ALL
            SELECT StudentID, ValidFrom, 'Withdraw', StudentKey, SchoolID, NULL, GradeLevel, Status
            FROM v WHERE Status IN ('Withdrawn', 'Transferred')
                     AND (VersionNo = 1 OR PrevStatus NOT IN ('Withdrawn', 'Transferred'))
        )
        SELECT e.StudentID, ISNULL(dd.DateKey, -1) AS EventDateKey, e.EventType, e.StudentKey,
               ISNULL(fs.SchoolKey, -1) AS FromSchoolKey, ISNULL(ts.SchoolKey, -1) AS ToSchoolKey, e.GradeLevel, e.ExitStatus
        INTO #e
        FROM e
        LEFT JOIN dw.DimDate AS dd ON dd.[Date] = e.EventDate
        OUTER APPLY (SELECT TOP (1) d.SchoolKey FROM dw.DimSchool AS d WHERE d.SchoolID = e.FromSchoolID AND d.SchoolKey > 0
                       AND d.ValidFrom <= e.EventDate AND e.EventDate < d.ValidTo) AS fs
        OUTER APPLY (SELECT TOP (1) d.SchoolKey FROM dw.DimSchool AS d WHERE d.SchoolID = e.ToSchoolID AND d.SchoolKey > 0
                       AND d.ValidFrom <= e.EventDate AND e.EventDate < d.ValidTo) AS ts;

        DECLARE @in int = @@ROWCOUNT;

        MERGE dw.FactEnrollment AS t
        USING #e AS s
        ON t.StudentID = s.StudentID AND t.EventDateKey = s.EventDateKey AND t.EventType = s.EventType
        WHEN MATCHED AND (t.StudentKey <> s.StudentKey OR t.FromSchoolKey <> s.FromSchoolKey OR t.ToSchoolKey <> s.ToSchoolKey
                          OR ISNULL(t.GradeLevel, '') <> ISNULL(s.GradeLevel, '') OR ISNULL(t.ExitStatus, '') <> ISNULL(s.ExitStatus, ''))
            THEN UPDATE SET t.StudentKey = s.StudentKey, t.FromSchoolKey = s.FromSchoolKey, t.ToSchoolKey = s.ToSchoolKey,
                            t.GradeLevel = s.GradeLevel, t.ExitStatus = s.ExitStatus
        WHEN NOT MATCHED THEN INSERT (StudentID, EventDateKey, EventType, StudentKey, FromSchoolKey, ToSchoolKey, GradeLevel, ExitStatus, InsertedBatchID)
            VALUES (s.StudentID, s.EventDateKey, s.EventType, s.StudentKey, s.FromSchoolKey, s.ToSchoolKey, s.GradeLevel, s.ExitStatus, @BatchID);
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
