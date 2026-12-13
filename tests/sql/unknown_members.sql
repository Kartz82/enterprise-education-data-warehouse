-- Every dimension has its -1 unknown member (02-data-model.md § 3.1). Returns the dimensions missing it.
SELECT d.TableName
FROM (VALUES ('DimDate'), ('DimSchool'), ('DimStudent'), ('DimTeacher'), ('DimCourse')) AS d (TableName)
WHERE (d.TableName = 'DimDate'    AND NOT EXISTS (SELECT 1 FROM dw.DimDate    WHERE DateKey = -1))
   OR (d.TableName = 'DimSchool'  AND NOT EXISTS (SELECT 1 FROM dw.DimSchool  WHERE SchoolKey = -1))
   OR (d.TableName = 'DimStudent' AND NOT EXISTS (SELECT 1 FROM dw.DimStudent WHERE StudentKey = -1))
   OR (d.TableName = 'DimTeacher' AND NOT EXISTS (SELECT 1 FROM dw.DimTeacher WHERE TeacherKey = -1))
   OR (d.TableName = 'DimCourse'  AND NOT EXISTS (SELECT 1 FROM dw.DimCourse  WHERE CourseKey = -1));
