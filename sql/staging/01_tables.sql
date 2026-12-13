/*
    stg: typed, deduplicated, standardized (02-data-model.md § 2). Safe to run more than once.
*/
USE [$(EDW_DB_NAME)];
GO

IF OBJECT_ID(N'stg.School', N'U') IS NULL
BEGIN
    CREATE TABLE stg.School (
        SchoolID       varchar(10)   NOT NULL,
        EffectiveDate  date          NOT NULL,
        SchoolName     nvarchar(100) NOT NULL,
        SchoolLevel    varchar(12)   NOT NULL,
        Region         varchar(12)   NULL,
        PrincipalName  nvarchar(100) NULL,
        RowHash        binary(32)    NOT NULL,
        BatchID        int           NOT NULL,
        RawRowID       bigint        NOT NULL,
        CONSTRAINT pk_stg_School PRIMARY KEY (SchoolID, EffectiveDate)
    );
    CREATE INDEX ix_stg_School_BatchID ON stg.School (BatchID);
END;
GO

IF OBJECT_ID(N'stg.Teacher', N'U') IS NULL
BEGIN
    CREATE TABLE stg.Teacher (
        TeacherID      varchar(10)   NOT NULL CONSTRAINT pk_stg_Teacher PRIMARY KEY,
        FirstName      nvarchar(100) NULL,
        LastName       nvarchar(100) NOT NULL,
        SchoolID       varchar(10)   NOT NULL,
        Department     nvarchar(40)  NULL,
        EffectiveDate  date          NOT NULL,
        RowHash        binary(32)    NOT NULL,
        BatchID        int           NOT NULL
    );
    CREATE INDEX ix_stg_Teacher_BatchID ON stg.Teacher (BatchID);
END;
GO

IF OBJECT_ID(N'stg.Course', N'U') IS NULL
BEGIN
    CREATE TABLE stg.Course (
        CourseID       varchar(10)   NOT NULL CONSTRAINT pk_stg_Course PRIMARY KEY,
        CourseName     nvarchar(100) NULL,
        Subject        varchar(12)   NOT NULL,
        GradeLevel     char(2)       NOT NULL,
        SchoolID       varchar(10)   NOT NULL,
        TeacherID      varchar(10)   NULL,
        EffectiveDate  date          NOT NULL,
        RowHash        binary(32)    NOT NULL,
        BatchID        int           NOT NULL
    );
    CREATE INDEX ix_stg_Course_BatchID ON stg.Course (BatchID);
END;
GO

IF OBJECT_ID(N'stg.Student', N'U') IS NULL
BEGIN
    CREATE TABLE stg.Student (
        StudentID      varchar(10)   NOT NULL,
        EffectiveDate  date          NOT NULL,
        FirstName      nvarchar(100) NULL,
        LastName       nvarchar(100) NULL,
        BirthDate      date          NULL,
        GradeLevel     char(2)       NOT NULL,
        SchoolID       varchar(10)   NOT NULL,
        EnrollDate     date          NOT NULL,
        ExitDate       date          NULL,
        Status         varchar(12)   NOT NULL,
        RowHash        binary(32)    NOT NULL,
        BatchID        int           NOT NULL,
        RawRowID       bigint        NOT NULL,
        CONSTRAINT pk_stg_Student PRIMARY KEY (StudentID, EffectiveDate)
    );
    CREATE INDEX ix_stg_Student_BatchID ON stg.Student (BatchID);
END;
GO

IF OBJECT_ID(N'stg.Attendance', N'U') IS NULL
BEGIN
    CREATE TABLE stg.Attendance (
        StudentID           varchar(10)  NOT NULL,
        AttendanceDate      date         NOT NULL,
        SchoolID            varchar(10)  NOT NULL,
        Status              varchar(12)  NOT NULL,
        ModifiedAt          datetime2(3) NOT NULL,
        AttendanceRecordID  varchar(10)  NULL,
        BatchID             int          NOT NULL,
        CONSTRAINT pk_stg_Attendance PRIMARY KEY (StudentID, AttendanceDate)
    );
    CREATE INDEX ix_stg_Attendance_BatchID ON stg.Attendance (BatchID);
END;
GO

IF OBJECT_ID(N'stg.Assessment', N'U') IS NULL
BEGIN
    CREATE TABLE stg.Assessment (
        StudentID   varchar(10)  NOT NULL,
        CourseID    varchar(10)  NOT NULL,
        TestWindow  varchar(12)  NOT NULL,
        Subject     varchar(12)  NOT NULL,
        TestDate    date         NOT NULL,
        Score       decimal(5,2) NOT NULL,
        BatchID     int          NOT NULL,
        CONSTRAINT pk_stg_Assessment PRIMARY KEY (StudentID, CourseID, TestWindow)
    );
    CREATE INDEX ix_stg_Assessment_BatchID ON stg.Assessment (BatchID);
END;
GO
