/*
    dq: data quality (02-data-model.md § 5). Safe to run more than once.
*/
USE [$(EDW_DB_NAME)];
GO

IF OBJECT_ID(N'dq.[Rule]', N'U') IS NULL
    CREATE TABLE dq.[Rule] (
        RuleCode     varchar(40)   NOT NULL CONSTRAINT pk_Rule PRIMARY KEY,
        Entity       varchar(20)   NOT NULL,
        RuleType     varchar(20)   NOT NULL CONSTRAINT ck_Rule_RuleType CHECK (RuleType IN ('Completeness', 'Validity', 'Uniqueness', 'Referential', 'Timeliness')),
        Severity     varchar(20)   NOT NULL CONSTRAINT ck_Rule_Severity CHECK (Severity IN ('Reject', 'Flag', 'UnknownMember')),
        Precedence   int           NOT NULL,
        Description  nvarchar(400) NOT NULL,
        IsActive     bit           NOT NULL CONSTRAINT df_Rule_IsActive DEFAULT (1)
    );
GO

IF OBJECT_ID(N'dq.RuleResult', N'U') IS NULL
BEGIN
    CREATE TABLE dq.RuleResult (
        RuleResultID  int IDENTITY(1,1) NOT NULL CONSTRAINT pk_RuleResult PRIMARY KEY,
        BatchID       int          NOT NULL,
        RuleCode      varchar(40)  NOT NULL CONSTRAINT fk_RuleResult_Rule REFERENCES dq.[Rule] (RuleCode),
        RowsChecked   int          NOT NULL,
        RowsFailed    int          NOT NULL,
        RunAt         datetime2(3) NOT NULL CONSTRAINT df_RuleResult_RunAt DEFAULT (SYSUTCDATETIME())
    );
    CREATE INDEX ix_RuleResult_BatchID ON dq.RuleResult (BatchID, RuleCode);
END;
GO

-- RecordDate: the record's own date (AttendanceDate, TestDate or ExtractDate), used for the
-- 10-school-day orphan grace period (DEC-20, DEC-29).
IF OBJECT_ID(N'dq.Quarantine', N'U') IS NULL
BEGIN
    CREATE TABLE dq.Quarantine (
        QuarantineID     bigint IDENTITY(1,1) NOT NULL CONSTRAINT pk_Quarantine PRIMARY KEY,
        BatchID          int            NOT NULL,
        Entity           varchar(20)    NOT NULL,
        RawRowID         bigint         NULL,
        RecordKey        nvarchar(400)  NOT NULL,
        RecordDate       date           NULL,
        RuleCode         varchar(40)    NOT NULL CONSTRAINT fk_Quarantine_Rule REFERENCES dq.[Rule] (RuleCode),
        Reason           nvarchar(400)  NOT NULL,
        Disposition      varchar(20)    NOT NULL CONSTRAINT ck_Quarantine_Disposition CHECK (Disposition IN ('Rejected', 'LoadedAsUnknown', 'Resolved', 'Orphan')),
        PayloadJson      nvarchar(max)  NOT NULL,
        QuarantinedAt    datetime2(3)   NOT NULL CONSTRAINT df_Quarantine_QuarantinedAt DEFAULT (SYSUTCDATETIME()),
        ResolvedBatchID  int            NULL
    );
    CREATE INDEX ix_Quarantine_Batch_Entity ON dq.Quarantine (BatchID, Entity) INCLUDE (RuleCode, Disposition, RawRowID);
    CREATE INDEX ix_Quarantine_Open ON dq.Quarantine (Entity, RuleCode) INCLUDE (RecordKey, RecordDate)
        WHERE Disposition = 'LoadedAsUnknown';
END;
GO
