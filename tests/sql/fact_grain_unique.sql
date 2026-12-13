-- No duplicate grain keys in any fact. Returns the duplicated keys.
SELECT 'FactAttendance' AS FactTable, CONCAT(DateKey, '|', StudentID) AS GrainKey, COUNT(*) AS N
FROM dw.FactAttendance GROUP BY DateKey, StudentID HAVING COUNT(*) > 1
UNION ALL
SELECT 'FactAssessment', CONCAT(StudentID, '|', CourseID, '|', TestWindow), COUNT(*)
FROM dw.FactAssessment GROUP BY StudentID, CourseID, TestWindow HAVING COUNT(*) > 1
UNION ALL
SELECT 'FactEnrollment', CONCAT(StudentID, '|', EventDateKey, '|', EventType), COUNT(*)
FROM dw.FactEnrollment GROUP BY StudentID, EventDateKey, EventType HAVING COUNT(*) > 1;
