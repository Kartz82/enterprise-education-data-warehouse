/*
    etl: run control (02-data-model.md § 4). Safe to run more than once.
*/
USE [$(EDW_DB_NAME)];
GO

IF OBJECT_ID(N'etl.Step', N'U') IS NULL
    CREATE TABLE etl.Step (
        StepName      varchar(60)  NOT NULL CONSTRAINT pk_Step PRIMARY KEY,
        StepOrder     int          NOT NULL CONSTRAINT uq_Step_StepOrder UNIQUE,
        StepType      varchar(10)  NOT NULL CONSTRAINT ck_Step_StepType CHECK (StepType IN ('Python', 'Proc', 'SSIS')),
        TargetObject  varchar(128) NOT NULL,
        IsEnabled     bit          NOT NULL CONSTRAINT df_Step_IsEnabled DEFAULT (1)
    );
GO

IF OBJECT_ID(N'etl.BatchRun', N'U') IS NULL
    CREATE TABLE etl.BatchRun (
        BatchID       int IDENTITY(1,1) NOT NULL CONSTRAINT pk_BatchRun PRIMARY KEY,
        BatchType     varchar(12)   NOT NULL CONSTRAINT ck_BatchRun_BatchType CHECK (BatchType IN ('Full', 'Incremental')),
        AsOfDate      date          NOT NULL,
        Orchestrator  varchar(20)   NOT NULL CONSTRAINT ck_BatchRun_Orchestrator CHECK (Orchestrator IN ('PythonRunner', 'SSIS')),
        Status        varchar(10)   NOT NULL CONSTRAINT ck_BatchRun_Status CHECK (Status IN ('Running', 'Succeeded', 'Failed')),
        StartedAt     datetime2(3)  NOT NULL CONSTRAINT df_BatchRun_StartedAt DEFAULT (SYSUTCDATETIME()),
        EndedAt       datetime2(3)  NULL,
        ResumeCount   int           NOT NULL CONSTRAINT df_BatchRun_ResumeCount DEFAULT (0),
        ErrorMessage  nvarchar(2000) NULL
    );
GO

IF OBJECT_ID(N'etl.StepRun', N'U') IS NULL
BEGIN
    CREATE TABLE etl.StepRun (
        StepRunID     int IDENTITY(1,1) NOT NULL CONSTRAINT pk_StepRun PRIMARY KEY,
        BatchID       int           NOT NULL CONSTRAINT fk_StepRun_BatchRun REFERENCES etl.BatchRun (BatchID),
        StepName      varchar(60)   NOT NULL CONSTRAINT fk_StepRun_Step REFERENCES etl.Step (StepName),
        Attempt       int           NOT NULL,
        StepOrder     int           NOT NULL,
        Status        varchar(10)   NOT NULL CONSTRAINT ck_StepRun_Status CHECK (Status IN ('Running', 'Succeeded', 'Failed', 'Skipped')),
        StartedAt     datetime2(3)  NOT NULL CONSTRAINT df_StepRun_StartedAt DEFAULT (SYSUTCDATETIME()),
        EndedAt       datetime2(3)  NULL,
        RowsIn        int           NULL,
        RowsOut       int           NULL,
        RowsRejected  int           NULL,
        ErrorMessage  nvarchar(2000) NULL,
        CONSTRAINT uq_StepRun_Batch_Step_Attempt UNIQUE (BatchID, StepName, Attempt)
    );
END;
GO

-- PreviousValue: the value before this batch moved it, so an extract re-run inside the same
-- batch asks for the same window again (DEC-27).
IF OBJECT_ID(N'etl.Watermark', N'U') IS NULL
    CREATE TABLE etl.Watermark (
        SourceName      varchar(40)  NOT NULL CONSTRAINT pk_Watermark PRIMARY KEY,
        WatermarkValue  datetime2(3) NOT NULL,
        PreviousValue   datetime2(3) NOT NULL,
        UpdatedBatchID  int          NOT NULL,
        UpdatedAt       datetime2(3) NOT NULL CONSTRAINT df_Watermark_UpdatedAt DEFAULT (SYSUTCDATETIME())
    );
GO

IF OBJECT_ID(N'etl.FileManifest', N'U') IS NULL
BEGIN
    CREATE TABLE etl.FileManifest (
        FileID          int IDENTITY(1,1) NOT NULL CONSTRAINT pk_FileManifest PRIMARY KEY,
        SourceName      varchar(40)   NOT NULL,
        FileName        nvarchar(260) NOT NULL,
        FileHashSHA256  char(64)      NOT NULL,
        FileSizeBytes   bigint        NOT NULL,
        [RowCount]      int           NOT NULL,
        DropDate        date          NOT NULL,
        Status          varchar(20)   NOT NULL CONSTRAINT ck_FileManifest_Status CHECK (Status IN ('Loaded', 'SkippedDuplicate', 'Failed')),
        BatchID         int           NOT NULL,
        LoadedAt        datetime2(3)  NOT NULL CONSTRAINT df_FileManifest_LoadedAt DEFAULT (SYSUTCDATETIME()),
        CONSTRAINT uq_FileManifest_FileName_Hash UNIQUE (FileName, FileHashSHA256)
    );
    CREATE INDEX ix_FileManifest_FileHashSHA256 ON etl.FileManifest (FileHashSHA256);
END;
GO

IF OBJECT_ID(N'etl.RowCountReconciliation', N'U') IS NULL
    CREATE TABLE etl.RowCountReconciliation (
        ReconID              int IDENTITY(1,1) NOT NULL CONSTRAINT pk_RowCountReconciliation PRIMARY KEY,
        BatchID              int          NOT NULL,
        Entity               varchar(20)  NOT NULL,
        SourceRows           int          NULL,
        ExtractRejectedRows  int          NULL,
        RawRows              int          NULL,
        StgRows              int          NULL,
        QuarantinedRows      int          NULL,
        DuplicateRows        int          NULL,
        DwRows               int          NULL,
        ExpectedDwRows       int          NULL,
        Status               varchar(4)   NOT NULL CONSTRAINT ck_RowCountReconciliation_Status CHECK (Status IN ('Pass', 'Fail')),
        CheckedAt            datetime2(3) NOT NULL CONSTRAINT df_RowCountReconciliation_CheckedAt DEFAULT (SYSUTCDATETIME())
    );
GO

IF OBJECT_ID(N'etl.PackageEventLog', N'U') IS NULL
    CREATE TABLE etl.PackageEventLog (
        EventID      int IDENTITY(1,1) NOT NULL CONSTRAINT pk_PackageEventLog PRIMARY KEY,
        BatchID      int            NULL,
        PackageName  nvarchar(260)  NOT NULL,
        TaskName     nvarchar(260)  NULL,
        EventType    varchar(20)    NOT NULL CONSTRAINT ck_PackageEventLog_EventType CHECK (EventType IN ('OnPreExecute', 'OnPostExecute', 'OnError', 'OnWarning')),
        Message      nvarchar(max)  NULL,
        EventTime    datetime2(3)   NOT NULL CONSTRAINT df_PackageEventLog_EventTime DEFAULT (SYSUTCDATETIME())
    );
GO
