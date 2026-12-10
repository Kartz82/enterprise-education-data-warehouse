/*
    Creates the least-privilege login the pipeline uses (DEC-19). Runs as sa.
    edw_etl can read and write data and execute procs in the five schemas,
    but can't create, alter or drop objects. Safe to run more than once:
    an existing login gets its password reset to the value in .env.
*/
USE master;
GO

IF SUSER_ID(N'edw_etl') IS NULL
    CREATE LOGIN edw_etl WITH PASSWORD = N'$(ETL_LOGIN_PASSWORD)', CHECK_POLICY = ON, DEFAULT_DATABASE = [$(EDW_DB_NAME)];
ELSE
    ALTER LOGIN edw_etl WITH PASSWORD = N'$(ETL_LOGIN_PASSWORD)';
GO

USE [$(EDW_DB_NAME)];
GO

IF USER_ID(N'edw_etl') IS NULL
    CREATE USER edw_etl FOR LOGIN edw_etl WITH DEFAULT_SCHEMA = etl;
GO

ALTER ROLE db_datareader ADD MEMBER edw_etl;
ALTER ROLE db_datawriter ADD MEMBER edw_etl;
GRANT EXECUTE ON SCHEMA::raw TO edw_etl;
GRANT EXECUTE ON SCHEMA::stg TO edw_etl;
GRANT EXECUTE ON SCHEMA::dw  TO edw_etl;
GRANT EXECUTE ON SCHEMA::etl TO edw_etl;
GRANT EXECUTE ON SCHEMA::dq  TO edw_etl;
GO
