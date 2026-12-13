/*
    dw dimensions (02-data-model.md § 3.1, § 3.3). Safe to run more than once.
    dw.DimDate is filled by the deploy script from the generator's calendar (utilities/dimdate.py).
*/
USE [$(EDW_DB_NAME)];
GO

IF OBJECT_ID(N'dw.DimDate', N'U') IS NULL
    CREATE TABLE dw.DimDate (
        DateKey      int          NOT NULL CONSTRAINT pk_DimDate PRIMARY KEY,
        [Date]       date         NOT NULL CONSTRAINT uq_DimDate_Date UNIQUE,
        [Year]       smallint     NULL,
        [Quarter]    tinyint      NULL,
        [Month]      tinyint      NULL,
        [MonthName]  varchar(10)  NULL,
        DayOfMonth   tinyint      NULL,
        [DayOfWeek]  tinyint      NULL,   -- 1 = Monday ... 7 = Sunday
        [DayName]    varchar(10)  NULL,
        IsWeekend    bit          NOT NULL,
        SchoolYear   char(7)      NULL,
        IsSchoolDay  bit          NOT NULL,
        IsHoliday    bit          NOT NULL,
        HolidayName  nvarchar(40) NULL,
        TestWindow   varchar(12)  NULL
    );
GO

IF OBJECT_ID(N'dw.DimSchool', N'U') IS NULL
BEGIN
    CREATE TABLE dw.DimSchool (
        SchoolKey        int IDENTITY(1,1) NOT NULL CONSTRAINT pk_DimSchool PRIMARY KEY,
        SchoolID         varchar(10)   NOT NULL,
        SchoolName       nvarchar(100) NULL,
        SchoolLevel      varchar(12)   NULL,
        Region           varchar(12)   NULL,
        PrincipalName    nvarchar(100) NULL,
        RowHash          binary(32)    NULL,
        ValidFrom        date          NOT NULL,
        ValidTo          date          NOT NULL,
        IsCurrent        bit           NOT NULL,
        InsertedBatchID  int           NULL,
        UpdatedBatchID   int           NULL
    );
    CREATE UNIQUE INDEX uq_DimSchool_SchoolID_ValidFrom ON dw.DimSchool (SchoolID, ValidFrom) INCLUDE (ValidTo);
    CREATE UNIQUE INDEX ix_DimSchool_Current ON dw.DimSchool (SchoolID) WHERE IsCurrent = 1;
END;
GO

IF OBJECT_ID(N'dw.DimStudent', N'U') IS NULL
BEGIN
    CREATE TABLE dw.DimStudent (
        StudentKey       int IDENTITY(1,1) NOT NULL CONSTRAINT pk_DimStudent PRIMARY KEY,
        StudentID        varchar(10)   NOT NULL,
        FirstName        nvarchar(100) NULL,
        LastName         nvarchar(100) NULL,
        BirthDate        date          NULL,
        GradeLevel       char(2)       NULL,
        SchoolID         varchar(10)   NULL,
        Status           varchar(12)   NULL,
        EnrollDate       date          NULL,
        ExitDate         date          NULL,
        RowHash          binary(32)    NULL,
        ValidFrom        date          NOT NULL,
        ValidTo          date          NOT NULL,
        IsCurrent        bit           NOT NULL,
        InsertedBatchID  int           NULL,
        UpdatedBatchID   int           NULL
    );
    CREATE UNIQUE INDEX uq_DimStudent_StudentID_ValidFrom ON dw.DimStudent (StudentID, ValidFrom) INCLUDE (ValidTo);
    CREATE UNIQUE INDEX ix_DimStudent_Current ON dw.DimStudent (StudentID) WHERE IsCurrent = 1;
END;
GO

IF OBJECT_ID(N'dw.DimTeacher', N'U') IS NULL
    CREATE TABLE dw.DimTeacher (
        TeacherKey       int IDENTITY(1,1) NOT NULL CONSTRAINT pk_DimTeacher PRIMARY KEY,
        TeacherID        varchar(10)   NOT NULL CONSTRAINT uq_DimTeacher_TeacherID UNIQUE,
        FirstName        nvarchar(100) NULL,
        LastName         nvarchar(100) NULL,
        SchoolID         varchar(10)   NULL,
        Department       nvarchar(40)  NULL,
        RowHash          binary(32)    NULL,
        InsertedBatchID  int           NULL,
        UpdatedBatchID   int           NULL
    );
GO

IF OBJECT_ID(N'dw.DimCourse', N'U') IS NULL
    CREATE TABLE dw.DimCourse (
        CourseKey        int IDENTITY(1,1) NOT NULL CONSTRAINT pk_DimCourse PRIMARY KEY,
        CourseID         varchar(10)   NOT NULL CONSTRAINT uq_DimCourse_CourseID UNIQUE,
        CourseName       nvarchar(100) NULL,
        Subject          varchar(12)   NULL,
        GradeLevel       char(2)       NULL,
        SchoolID         varchar(10)   NULL,
        TeacherID        varchar(10)   NULL,
        RowHash          binary(32)    NULL,
        InsertedBatchID  int           NULL,
        UpdatedBatchID   int           NULL
    );
GO
