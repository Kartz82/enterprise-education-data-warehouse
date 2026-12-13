/*
    dw facts (02-data-model.md § 3.2, § 3.3). Every *Key column has an enforced foreign key; unresolved
    keys point to the -1 unknown member, never NULL. Facts keep the natural ID in the key (DEC-10).
*/
USE [$(EDW_DB_NAME)];
GO

IF OBJECT_ID(N'dw.FactAttendance', N'U') IS NULL
BEGIN
    CREATE TABLE dw.FactAttendance (
        DateKey           int          NOT NULL CONSTRAINT fk_FactAttendance_DimDate REFERENCES dw.DimDate (DateKey),
        StudentID         varchar(10)  NOT NULL,
        StudentKey        int          NOT NULL CONSTRAINT fk_FactAttendance_DimStudent REFERENCES dw.DimStudent (StudentKey),
        SchoolKey         int          NOT NULL CONSTRAINT fk_FactAttendance_DimSchool REFERENCES dw.DimSchool (SchoolKey),
        AttendanceStatus  varchar(12)  NOT NULL,
        IsPresent         tinyint      NOT NULL,
        IsAbsent          tinyint      NOT NULL,
        IsTardy           tinyint      NOT NULL,
        IsExcused         tinyint      NOT NULL,
        SourceModifiedAt  datetime2(3) NOT NULL,
        InsertedBatchID   int          NOT NULL,
        UpdatedBatchID    int          NULL,
        CONSTRAINT pk_FactAttendance PRIMARY KEY CLUSTERED (DateKey, StudentID)
    );
    CREATE INDEX ix_FactAttendance_SchoolKey_DateKey ON dw.FactAttendance (SchoolKey, DateKey)
        INCLUDE (IsPresent, IsAbsent, IsTardy, IsExcused);
    CREATE INDEX ix_FactAttendance_Unresolved ON dw.FactAttendance (StudentID) WHERE StudentKey = -1;
END;
GO

IF OBJECT_ID(N'dw.FactAssessment', N'U') IS NULL
BEGIN
    CREATE TABLE dw.FactAssessment (
        StudentID        varchar(10)  NOT NULL,
        CourseID         varchar(10)  NOT NULL,
        TestWindow       varchar(12)  NOT NULL,
        DateKey          int          NOT NULL CONSTRAINT fk_FactAssessment_DimDate REFERENCES dw.DimDate (DateKey),
        StudentKey       int          NOT NULL CONSTRAINT fk_FactAssessment_DimStudent REFERENCES dw.DimStudent (StudentKey),
        SchoolKey        int          NOT NULL CONSTRAINT fk_FactAssessment_DimSchool REFERENCES dw.DimSchool (SchoolKey),
        CourseKey        int          NOT NULL CONSTRAINT fk_FactAssessment_DimCourse REFERENCES dw.DimCourse (CourseKey),
        TeacherKey       int          NOT NULL CONSTRAINT fk_FactAssessment_DimTeacher REFERENCES dw.DimTeacher (TeacherKey),
        Subject          varchar(12)  NOT NULL,
        Score            decimal(5,2) NOT NULL,
        InsertedBatchID  int          NOT NULL,
        UpdatedBatchID   int          NULL,
        CONSTRAINT pk_FactAssessment PRIMARY KEY CLUSTERED (StudentID, CourseID, TestWindow)
    );
    CREATE INDEX ix_FactAssessment_SchoolKey_DateKey ON dw.FactAssessment (SchoolKey, DateKey) INCLUDE (Score);
    CREATE INDEX ix_FactAssessment_Unresolved ON dw.FactAssessment (StudentID) WHERE StudentKey = -1;
END;
GO

IF OBJECT_ID(N'dw.FactEnrollment', N'U') IS NULL
    CREATE TABLE dw.FactEnrollment (
        StudentID        varchar(10) NOT NULL,
        EventDateKey     int         NOT NULL CONSTRAINT fk_FactEnrollment_DimDate REFERENCES dw.DimDate (DateKey),
        EventType        varchar(10) NOT NULL CONSTRAINT ck_FactEnrollment_EventType CHECK (EventType IN ('Enroll', 'Transfer', 'Withdraw')),
        StudentKey       int         NOT NULL CONSTRAINT fk_FactEnrollment_DimStudent REFERENCES dw.DimStudent (StudentKey),
        FromSchoolKey    int         NOT NULL CONSTRAINT fk_FactEnrollment_FromSchool REFERENCES dw.DimSchool (SchoolKey),
        ToSchoolKey      int         NOT NULL CONSTRAINT fk_FactEnrollment_ToSchool REFERENCES dw.DimSchool (SchoolKey),
        GradeLevel       char(2)     NULL,
        ExitStatus       varchar(12) NULL,
        InsertedBatchID  int         NOT NULL,
        CONSTRAINT pk_FactEnrollment PRIMARY KEY CLUSTERED (StudentID, EventDateKey, EventType)
    );
GO
