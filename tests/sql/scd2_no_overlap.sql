-- SCD2 versions neither overlap nor leave gaps: each version ends where the next one starts,
-- and every version has ValidFrom < ValidTo. Returns the offending versions.
WITH v AS (
    SELECT 'DimStudent' AS Dim, StudentID AS ID, ValidFrom, ValidTo,
           LEAD(ValidFrom) OVER (PARTITION BY StudentID ORDER BY ValidFrom) AS NextFrom
    FROM dw.DimStudent WHERE StudentKey > 0
    UNION ALL
    SELECT 'DimSchool', SchoolID, ValidFrom, ValidTo,
           LEAD(ValidFrom) OVER (PARTITION BY SchoolID ORDER BY ValidFrom)
    FROM dw.DimSchool WHERE SchoolKey > 0
)
SELECT Dim, ID, ValidFrom, ValidTo, NextFrom
FROM v
WHERE ValidFrom >= ValidTo OR (NextFrom IS NOT NULL AND NextFrom <> ValidTo);
