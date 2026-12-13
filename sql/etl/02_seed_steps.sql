/*
    The step catalog (03-etl.md § 1). Both runners read the order from here. Safe to run more than once:
    rows are matched on StepName. ExtractAssessments stays as deployed on this machine (Python on the Mac;
    the Windows setup sets it to SSIS, DEC-05), so an existing row's StepType isn't overwritten.
*/
USE [$(EDW_DB_NAME)];
GO

MERGE etl.Step AS t
USING (VALUES
    ('ExtractSchools',                  10, 'Python', 'raw.School'),
    ('ExtractTeachers',                 20, 'Python', 'raw.Teacher'),
    ('ExtractCourses',                  30, 'Python', 'raw.Course'),
    ('ExtractStudents',                 40, 'Python', 'raw.Student'),
    ('ExtractAttendance',               50, 'Python', 'raw.Attendance'),
    ('ExtractAssessments',              60, 'Python', 'raw.Assessment'),
    ('stg.usp_LoadSchool',             110, 'Proc',   'stg.School'),
    ('stg.usp_LoadTeacher',            120, 'Proc',   'stg.Teacher'),
    ('stg.usp_LoadCourse',             130, 'Proc',   'stg.Course'),
    ('stg.usp_LoadStudent',            140, 'Proc',   'stg.Student'),
    ('stg.usp_LoadAttendance',         150, 'Proc',   'stg.Attendance'),
    ('stg.usp_LoadAssessment',         160, 'Proc',   'stg.Assessment'),
    ('dw.usp_LoadDimSchool',           210, 'Proc',   'dw.DimSchool'),
    ('dw.usp_LoadDimTeacher',          220, 'Proc',   'dw.DimTeacher'),
    ('dw.usp_LoadDimCourse',           230, 'Proc',   'dw.DimCourse'),
    ('dw.usp_LoadDimStudent',          240, 'Proc',   'dw.DimStudent'),
    ('dw.usp_LoadFactEnrollment',      310, 'Proc',   'dw.FactEnrollment'),
    ('dw.usp_LoadFactAttendance',      320, 'Proc',   'dw.FactAttendance'),
    ('dw.usp_LoadFactAssessment',      330, 'Proc',   'dw.FactAssessment'),
    ('dw.usp_ResolveLateArrivingKeys', 340, 'Proc',   'dw.FactAttendance, dw.FactAssessment, dq.Quarantine'),
    ('etl.usp_Reconcile',              410, 'Proc',   'etl.RowCountReconciliation')
) AS s (StepName, StepOrder, StepType, TargetObject)
ON t.StepName = s.StepName
WHEN MATCHED THEN UPDATE SET t.StepOrder = s.StepOrder, t.TargetObject = s.TargetObject,
    t.StepType = CASE WHEN t.StepName = 'ExtractAssessments' THEN t.StepType ELSE s.StepType END
WHEN NOT MATCHED THEN INSERT (StepName, StepOrder, StepType, TargetObject) VALUES (s.StepName, s.StepOrder, s.StepType, s.TargetObject);
GO
