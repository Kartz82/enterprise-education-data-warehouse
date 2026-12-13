-- Each ID in an SCD2 dimension has exactly one current version, and it is the open one (ValidTo 9999-12-31).
SELECT 'DimStudent' AS Dim, StudentID AS ID, SUM(CAST(IsCurrent AS int)) AS CurrentVersions
FROM dw.DimStudent WHERE StudentKey > 0 GROUP BY StudentID
HAVING SUM(CAST(IsCurrent AS int)) <> 1 OR MAX(CASE WHEN IsCurrent = 1 THEN ValidTo END) <> '9999-12-31'
UNION ALL
SELECT 'DimSchool', SchoolID, SUM(CAST(IsCurrent AS int))
FROM dw.DimSchool WHERE SchoolKey > 0 GROUP BY SchoolID
HAVING SUM(CAST(IsCurrent AS int)) <> 1 OR MAX(CASE WHEN IsCurrent = 1 THEN ValidTo END) <> '9999-12-31';
