/*
    The rule list (03-etl.md § 5). Precedence is the table's order: a row is quarantined once,
    under the first Reject rule it fails. Safe to run more than once.
*/
USE [$(EDW_DB_NAME)];
GO

MERGE dq.[Rule] AS t
USING (VALUES
    -- Malformed lines are caught by the loader, before raw (DEC-18). Attendance comes from the API, so it has none.
    ('SCH_MALFORMED_ROW',     'School',     'Validity',     'Reject', 10, N'Line has the wrong number of fields'),
    ('TCH_MALFORMED_ROW',     'Teacher',    'Validity',     'Reject', 10, N'Line has the wrong number of fields'),
    ('CRS_MALFORMED_ROW',     'Course',     'Validity',     'Reject', 10, N'Line has the wrong number of fields'),
    ('STU_MALFORMED_ROW',     'Student',    'Validity',     'Reject', 10, N'Line has the wrong number of fields'),
    ('ASM_MALFORMED_ROW',     'Assessment', 'Validity',     'Reject', 10, N'Line has the wrong number of fields'),

    ('SCH_MISSING_MANDATORY', 'School',     'Completeness', 'Reject', 20, N'SchoolID, SchoolName, SchoolLevel or ExtractDate is blank'),
    ('TCH_MISSING_MANDATORY', 'Teacher',    'Completeness', 'Reject', 20, N'TeacherID, LastName, SchoolID or ExtractDate is blank'),
    ('CRS_MISSING_MANDATORY', 'Course',     'Completeness', 'Reject', 20, N'CourseID, Subject, GradeLevel, SchoolID or ExtractDate is blank'),
    ('STU_MISSING_MANDATORY', 'Student',    'Completeness', 'Reject', 20, N'StudentID, GradeLevel, SchoolID, Status, EnrollDate or ExtractDate is blank'),
    ('ATT_MISSING_MANDATORY', 'Attendance', 'Completeness', 'Reject', 20, N'StudentID, SchoolID, AttendanceDate, Status or ModifiedAt is blank'),
    ('ASM_MISSING_MANDATORY', 'Assessment', 'Completeness', 'Reject', 20, N'StudentID, CourseID, TestWindow, TestDate or Score is blank'),

    ('SCH_TYPE_CAST',         'School',     'Validity',     'Reject', 30, N'ExtractDate is not a date'),
    ('TCH_TYPE_CAST',         'Teacher',    'Validity',     'Reject', 30, N'ExtractDate is not a date'),
    ('CRS_TYPE_CAST',         'Course',     'Validity',     'Reject', 30, N'ExtractDate is not a date'),
    ('STU_TYPE_CAST',         'Student',    'Validity',     'Reject', 30, N'BirthDate, EnrollDate, ExitDate or ExtractDate is not a date'),
    ('ATT_TYPE_CAST',         'Attendance', 'Validity',     'Reject', 30, N'AttendanceDate is not a date or ModifiedAt is not a datetime'),
    ('ASM_TYPE_CAST',         'Assessment', 'Validity',     'Reject', 30, N'TestDate is not a date or Score is not a number'),

    ('STU_INVALID_GRADE',      'Student',    'Validity',    'Reject', 40, N'GradeLevel is not KG or 01-12'),
    ('STU_INVALID_STATUS',     'Student',    'Validity',    'Reject', 41, N'Status is not Active, Withdrawn or Transferred'),
    ('STU_EXIT_BEFORE_ENROLL', 'Student',    'Validity',    'Reject', 42, N'ExitDate is before EnrollDate'),
    ('ATT_INVALID_STATUS',     'Attendance', 'Validity',    'Reject', 40, N'Status is not Present, Absent, Tardy or Excused'),
    ('ASM_INVALID_SUBJECT',    'Assessment', 'Validity',    'Reject', 40, N'Subject is not Math, ELA or Science'),
    ('ASM_SCORE_OUT_OF_RANGE', 'Assessment', 'Validity',    'Reject', 41, N'Score is outside 0-100'),

    ('SCH_DUPLICATE',         'School',     'Uniqueness',   'Reject', 50, N'Same natural key and same payload as an earlier row in the batch'),
    ('TCH_DUPLICATE',         'Teacher',    'Uniqueness',   'Reject', 50, N'Same natural key and same payload as an earlier row in the batch'),
    ('CRS_DUPLICATE',         'Course',     'Uniqueness',   'Reject', 50, N'Same natural key and same payload as an earlier row in the batch'),
    ('STU_DUPLICATE',         'Student',    'Uniqueness',   'Reject', 50, N'Same natural key and same payload as an earlier row in the batch'),
    ('ATT_DUPLICATE',         'Attendance', 'Uniqueness',   'Reject', 50, N'Same natural key and same payload as an earlier row in the batch'),
    ('ASM_DUPLICATE',         'Assessment', 'Uniqueness',   'Reject', 50, N'Same natural key and same payload as an earlier row in the batch'),

    ('STU_UNKNOWN_SCHOOL',    'Student',    'Referential',  'UnknownMember', 60, N'SchoolID has not arrived in the schools feed'),
    ('ATT_UNKNOWN_STUDENT',   'Attendance', 'Referential',  'UnknownMember', 60, N'StudentID has not arrived in the students feed'),
    ('ASM_UNKNOWN_STUDENT',   'Assessment', 'Referential',  'UnknownMember', 60, N'StudentID has not arrived in the students feed'),
    ('ASM_UNKNOWN_COURSE',    'Assessment', 'Referential',  'UnknownMember', 61, N'CourseID has not arrived in the courses feed'),

    ('ATT_LATE_ARRIVING',     'Attendance', 'Timeliness',   'Flag', 70, N'ModifiedAt is more than 2 days after AttendanceDate')
) AS s (RuleCode, Entity, RuleType, Severity, Precedence, Description)
ON t.RuleCode = s.RuleCode
WHEN MATCHED THEN UPDATE SET t.Entity = s.Entity, t.RuleType = s.RuleType, t.Severity = s.Severity,
    t.Precedence = s.Precedence, t.Description = s.Description
WHEN NOT MATCHED THEN INSERT (RuleCode, Entity, RuleType, Severity, Precedence, Description)
    VALUES (s.RuleCode, s.Entity, s.RuleType, s.Severity, s.Precedence, s.Description);
GO
