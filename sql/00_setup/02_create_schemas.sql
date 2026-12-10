/*
    Creates the five schemas (DEC-01). Runs as sa inside EduDW. Safe to run more than once.
    CREATE SCHEMA must be the only statement in its batch, so each one runs through sp_executesql.
*/
USE [$(EDW_DB_NAME)];
GO

IF SCHEMA_ID(N'raw') IS NULL EXEC sys.sp_executesql N'CREATE SCHEMA raw AUTHORIZATION dbo;';
IF SCHEMA_ID(N'stg') IS NULL EXEC sys.sp_executesql N'CREATE SCHEMA stg AUTHORIZATION dbo;';
IF SCHEMA_ID(N'dw')  IS NULL EXEC sys.sp_executesql N'CREATE SCHEMA dw  AUTHORIZATION dbo;';
IF SCHEMA_ID(N'etl') IS NULL EXEC sys.sp_executesql N'CREATE SCHEMA etl AUTHORIZATION dbo;';
IF SCHEMA_ID(N'dq')  IS NULL EXEC sys.sp_executesql N'CREATE SCHEMA dq  AUTHORIZATION dbo;';
GO
