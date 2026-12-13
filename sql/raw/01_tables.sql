/*
    raw: one table per feed, as ingested (02-data-model.md § 1).
    Every source column is nullable nvarchar(200) text (DEC-09). No constraint besides the primary key,
    so bad rows land here and are caught by the stg procs. Safe to run more than once.
*/
USE [$(EDW_DB_NAME)];
GO

IF OBJECT_ID(N'raw.Student', N'U') IS NULL
BEGIN
    CREATE TABLE raw.Student (
        RawRowID           bigint IDENTITY(1,1) NOT NULL,
        BatchID            int           NOT NULL,
        SourceFile         nvarchar(260) NOT NULL,
        SourceRowNumber    int           NOT NULL,
        LoadedAt           datetime2(3)  NOT NULL CONSTRAINT df_raw_Student_LoadedAt DEFAULT (SYSUTCDATETIME()),
        StudentID          nvarchar(200) NULL,
        FirstName          nvarchar(200) NULL,
        LastName           nvarchar(200) NULL,
        BirthDate          nvarchar(200) NULL,
        GradeLevel         nvarchar(200) NULL,
        SchoolID           nvarchar(200) NULL,
        EnrollDate         nvarchar(200) NULL,
        ExitDate           nvarchar(200) NULL,
        Status             nvarchar(200) NULL,
        ExtractDate        nvarchar(200) NULL,
        CONSTRAINT pk_raw_Student PRIMARY KEY CLUSTERED (RawRowID)
    );
    CREATE INDEX ix_raw_Student_BatchID ON raw.Student (BatchID);
END;
GO

IF OBJECT_ID(N'raw.Attendance', N'U') IS NULL
BEGIN
    CREATE TABLE raw.Attendance (
        RawRowID           bigint IDENTITY(1,1) NOT NULL,
        BatchID            int           NOT NULL,
        SourceFile         nvarchar(260) NOT NULL,
        SourceRowNumber    int           NOT NULL,
        LoadedAt           datetime2(3)  NOT NULL CONSTRAINT df_raw_Attendance_LoadedAt DEFAULT (SYSUTCDATETIME()),
        AttendanceRecordID nvarchar(200) NULL,
        StudentID          nvarchar(200) NULL,
        SchoolID           nvarchar(200) NULL,
        AttendanceDate     nvarchar(200) NULL,
        Status             nvarchar(200) NULL,
        ModifiedAt         nvarchar(200) NULL,
        CONSTRAINT pk_raw_Attendance PRIMARY KEY CLUSTERED (RawRowID)
    );
    CREATE INDEX ix_raw_Attendance_BatchID ON raw.Attendance (BatchID);
END;
GO

IF OBJECT_ID(N'raw.Assessment', N'U') IS NULL
BEGIN
    CREATE TABLE raw.Assessment (
        RawRowID           bigint IDENTITY(1,1) NOT NULL,
        BatchID            int           NOT NULL,
        SourceFile         nvarchar(260) NOT NULL,
        SourceRowNumber    int           NOT NULL,
        LoadedAt           datetime2(3)  NOT NULL CONSTRAINT df_raw_Assessment_LoadedAt DEFAULT (SYSUTCDATETIME()),
        StudentID          nvarchar(200) NULL,
        CourseID           nvarchar(200) NULL,
        Subject            nvarchar(200) NULL,
        TestWindow         nvarchar(200) NULL,
        TestDate           nvarchar(200) NULL,
        Score              nvarchar(200) NULL,
        CONSTRAINT pk_raw_Assessment PRIMARY KEY CLUSTERED (RawRowID)
    );
    CREATE INDEX ix_raw_Assessment_BatchID ON raw.Assessment (BatchID);
END;
GO

IF OBJECT_ID(N'raw.School', N'U') IS NULL
BEGIN
    CREATE TABLE raw.School (
        RawRowID           bigint IDENTITY(1,1) NOT NULL,
        BatchID            int           NOT NULL,
        SourceFile         nvarchar(260) NOT NULL,
        SourceRowNumber    int           NOT NULL,
        LoadedAt           datetime2(3)  NOT NULL CONSTRAINT df_raw_School_LoadedAt DEFAULT (SYSUTCDATETIME()),
        SchoolID           nvarchar(200) NULL,
        SchoolName         nvarchar(200) NULL,
        SchoolLevel        nvarchar(200) NULL,
        Region             nvarchar(200) NULL,
        PrincipalName      nvarchar(200) NULL,
        ExtractDate        nvarchar(200) NULL,
        CONSTRAINT pk_raw_School PRIMARY KEY CLUSTERED (RawRowID)
    );
    CREATE INDEX ix_raw_School_BatchID ON raw.School (BatchID);
END;
GO

IF OBJECT_ID(N'raw.Teacher', N'U') IS NULL
BEGIN
    CREATE TABLE raw.Teacher (
        RawRowID           bigint IDENTITY(1,1) NOT NULL,
        BatchID            int           NOT NULL,
        SourceFile         nvarchar(260) NOT NULL,
        SourceRowNumber    int           NOT NULL,
        LoadedAt           datetime2(3)  NOT NULL CONSTRAINT df_raw_Teacher_LoadedAt DEFAULT (SYSUTCDATETIME()),
        TeacherID          nvarchar(200) NULL,
        FirstName          nvarchar(200) NULL,
        LastName           nvarchar(200) NULL,
        SchoolID           nvarchar(200) NULL,
        Department         nvarchar(200) NULL,
        ExtractDate        nvarchar(200) NULL,
        CONSTRAINT pk_raw_Teacher PRIMARY KEY CLUSTERED (RawRowID)
    );
    CREATE INDEX ix_raw_Teacher_BatchID ON raw.Teacher (BatchID);
END;
GO

IF OBJECT_ID(N'raw.Course', N'U') IS NULL
BEGIN
    CREATE TABLE raw.Course (
        RawRowID           bigint IDENTITY(1,1) NOT NULL,
        BatchID            int           NOT NULL,
        SourceFile         nvarchar(260) NOT NULL,
        SourceRowNumber    int           NOT NULL,
        LoadedAt           datetime2(3)  NOT NULL CONSTRAINT df_raw_Course_LoadedAt DEFAULT (SYSUTCDATETIME()),
        CourseID           nvarchar(200) NULL,
        CourseName         nvarchar(200) NULL,
        Subject            nvarchar(200) NULL,
        GradeLevel         nvarchar(200) NULL,
        SchoolID           nvarchar(200) NULL,
        TeacherID          nvarchar(200) NULL,
        ExtractDate        nvarchar(200) NULL,
        CONSTRAINT pk_raw_Course PRIMARY KEY CLUSTERED (RawRowID)
    );
    CREATE INDEX ix_raw_Course_BatchID ON raw.Course (BatchID);
END;
GO
