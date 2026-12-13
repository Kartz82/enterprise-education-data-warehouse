-- Reconciliation rows that failed, in any batch (03-etl.md § 6).
SELECT BatchID, Entity, SourceRows, ExtractRejectedRows, RawRows, StgRows, QuarantinedRows, DwRows, ExpectedDwRows
FROM etl.RowCountReconciliation WHERE Status <> 'Pass';
