/*
    Creates the EduDW database if it doesn't exist.
    Runs as sa. Safe to run more than once.

    SIMPLE recovery: this is a development warehouse that is rebuilt from source,
    so point-in-time restore isn't needed, and log backups would only grow the .bak
    that is copied to the Windows machine.
*/
IF DB_ID(N'$(EDW_DB_NAME)') IS NULL
BEGIN
    DECLARE @sql nvarchar(max) = N'CREATE DATABASE ' + QUOTENAME(N'$(EDW_DB_NAME)') + N';';
    EXEC sys.sp_executesql @sql;
END;
GO

DECLARE @sql nvarchar(max) = N'ALTER DATABASE ' + QUOTENAME(N'$(EDW_DB_NAME)') + N' SET RECOVERY SIMPLE;';
EXEC sys.sp_executesql @sql;
GO
