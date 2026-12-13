/*
    The -1 unknown member in every dimension (02-data-model.md § 3.1, DEC-20). Runs as sa
    (IDENTITY_INSERT needs it). Safe to run more than once.
*/
USE [$(EDW_DB_NAME)];
GO

IF NOT EXISTS (SELECT 1 FROM dw.DimDate WHERE DateKey = -1)
    INSERT dw.DimDate (DateKey, [Date], IsWeekend, IsSchoolDay, IsHoliday) VALUES (-1, '1900-01-01', 0, 0, 0);
GO

IF NOT EXISTS (SELECT 1 FROM dw.DimSchool WHERE SchoolKey = -1)
BEGIN
    SET IDENTITY_INSERT dw.DimSchool ON;
    INSERT dw.DimSchool (SchoolKey, SchoolID, SchoolName, ValidFrom, ValidTo, IsCurrent)
    VALUES (-1, 'UNKNOWN', N'Unknown', '1900-01-01', '9999-12-31', 1);
    SET IDENTITY_INSERT dw.DimSchool OFF;
END;
GO

IF NOT EXISTS (SELECT 1 FROM dw.DimStudent WHERE StudentKey = -1)
BEGIN
    SET IDENTITY_INSERT dw.DimStudent ON;
    INSERT dw.DimStudent (StudentKey, StudentID, FirstName, LastName, ValidFrom, ValidTo, IsCurrent)
    VALUES (-1, 'UNKNOWN', N'Unknown', N'Unknown', '1900-01-01', '9999-12-31', 1);
    SET IDENTITY_INSERT dw.DimStudent OFF;
END;
GO

IF NOT EXISTS (SELECT 1 FROM dw.DimTeacher WHERE TeacherKey = -1)
BEGIN
    SET IDENTITY_INSERT dw.DimTeacher ON;
    INSERT dw.DimTeacher (TeacherKey, TeacherID, FirstName, LastName) VALUES (-1, 'UNKNOWN', N'Unknown', N'Unknown');
    SET IDENTITY_INSERT dw.DimTeacher OFF;
END;
GO

IF NOT EXISTS (SELECT 1 FROM dw.DimCourse WHERE CourseKey = -1)
BEGIN
    SET IDENTITY_INSERT dw.DimCourse ON;
    INSERT dw.DimCourse (CourseKey, CourseID, CourseName) VALUES (-1, 'UNKNOWN', N'Unknown');
    SET IDENTITY_INSERT dw.DimCourse OFF;
END;
GO
