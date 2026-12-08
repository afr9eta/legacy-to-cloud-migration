# Proposed Azure deployment

## Data flow

1. ADF reads the last successful batch checkpoint and captures a stable source high watermark using a source-specific CDC mechanism or a consistent snapshot.
2. Copy the bounded change set, including delete events, into immutable ADLS Bronze files. Write a manifest with batch ID, low/high watermark, schema version and row count. Do not use a timestamp-only cursor for hard deletes.
3. Databricks validates keys, types and ranges, quarantines invalid rows, and resolves the latest event per key using the sequence number. Preserve operation and sequence for replay protection. If rejected records make reconciliation fail, stop the batch.
4. Apply Delta merges to customer and sales tables with source-key uniqueness. Process parent upserts before facts and child deletes before parent deletes. Retain deletion tombstones or equivalent per-key sequence metadata so an older replay cannot restore deleted records.
5. Refresh Gold reporting views only after reconciliation. Publish the batch ID to the control table and advance the checkpoint after successful validation.

## Operational boundaries

ADF and Delta do not provide a single transaction across all tables and the external control store. Use one active batch at a time, deterministic batch paths, idempotent writes, and a publish marker. Readers should consume only validated data snapshots or versions. On failure, retry the same bounded batch; do not advance the checkpoint until all checks pass.

## Infrastructure

The Terraform example is limited to a resource group, ADLS Gen2 storage account and Bronze/Silver/Gold containers. For an actual deployment, add managed identities, scoped RBAC, Key Vault, ADF, a Databricks workspace, secure networking/private endpoints, monitoring, and cost controls. Terraform state may contain sensitive metadata: store it in a secured remote backend and never commit it.

Power BI can read Gold views via the Databricks SQL connector after configuration. The local SQL reports regional sales and revenue, but no Power BI file is supplied.

## Cutover checklist

- Inventory source tables, keys, dependencies and transformation rules.
- Freeze or consistently snapshot source data; establish CDC retention.
- Run the initial extraction and record control totals.
- Repeat incremental batches while source remains active.
- Compare counts, sums, key sets, row values, and rejected records.
- Complete business acceptance and performance testing.
- Pause writes if required, apply the final delta and validate.
- Switch consumers only after approval. Retain source and checkpoint for rollback.

Rollback: before cutover, keep legacy reporting active. After cutover, restore consumer routing to the legacy system only if its data is still authoritative; otherwise reconcile post-cutover writes before switching back.
