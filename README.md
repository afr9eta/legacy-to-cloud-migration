# Legacy Data Warehouse to Cloud Migration

A migration lab that moves a small relational sales warehouse into a separate analytical database. The aim is to verify that the target stays consistent with the source, including after updates, deletes and failed loads.

## What the project covers

- Initial snapshot and incremental extraction using a monotonic change sequence.
- Source-to-target mappings for customers and sales.
- Key-based upserts, delete propagation and foreign-key checks.
- Transactional checkpointing, retry and full reconciliation.
- A proposed Azure Lakehouse deployment with ADLS Gen2, Azure Data Factory, Databricks and Power BI.

The local lab is runnable with Python and SQLite. The cloud files are deployment scaffolding and examples, not a deployed or validated Azure environment. All records are synthetic.

## Architecture

```mermaid
flowchart LR
    S[Legacy database] --> A[ADF extraction]
    A --> B[ADLS Bronze / change batches]
    B --> C[Databricks Silver / Delta merge]
    C --> D[Gold / reporting views]
    D --> E[Power BI]
    C --> R[Reconciliation]
    R --> W[Commit checkpoint]
```

Locally, SQLite triggers record changes in a source-side journal. Python reads a consistent snapshot and writes dimension and fact tables into a second SQLite database. A target transaction commits both data and watermark only when reconciliation succeeds. The local simulation reads the source snapshot directly rather than persisting Bronze/Silver/Gold layers.

## Run locally

Requires Python 3.10+ (standard library only). From the project root:

```bash
python -m src.migration --output run
python -m unittest discover -s tests -v
```

The demo creates `run/legacy.db`, `run/target.db` and `run/migration_report.json`. Use a different empty output directory to repeat the demo. No existing database is overwritten.

## Observed demo results

| Check | Initial load | Incremental load | Replay |
| --- | ---: | ---: | ---: |
| Customers | 40 | 41 | 41 |
| Sales | 200 | 201 | 201 |
| Revenue (synthetic currency units) | 15,887.00 | 16,252.89 | 16,252.89 |
| Change events | 240 | 6 | 0 |
| Watermark | 240 | 246 | 246 |
| Reconciliation | Pass | Pass | Pass |

The incremental batch contains customer and sale updates, inserts, and a sale deletion. All six automated tests passed in the local execution. See [migration report](outputs/migration_report.json) and [test log](outputs/test_results.txt).

## Repository layout

```text
src/migration.py           Local extraction and migration engine
tests/test_migration.py    Snapshot, CDC, replay, failure and integrity tests
sql/reconciliation.sql    Target-side analytical and validation queries
terraform/                 Azure resource group and ADLS storage scaffold
databricks/merge.sql        Illustrative Delta merge for a sales table
docs/                       Mapping, cloud design and cutover checklist
outputs/                    Observed local run results
.github/workflows/         Python CI configuration
```

## Cloud migration

The [cloud design](docs/cloud_design.md) describes the proposed ADF orchestration, batch manifests, Delta merge, reconciliation and cutover. Terraform provisions a resource group, a hierarchical-namespace storage account, and three private containers. ADF, Databricks, identities, networking, and Power BI must be configured separately. The Terraform and Databricks examples have not been executed here.

## Design decisions and limitations

- Monetary values use integer cents to avoid floating-point comparison errors.
- Source keys are stable; primary-key changes are outside the local model.
- The journal contains keys and operations, not historical row images. The migration resolves the final state of each changed key within a consistent read snapshot.
- The local reconciliation compares every row. For large warehouses, use partitioned counts, hashes, control totals and exception reports instead.
- No production security, performance or cloud deployment claims are made.

## References

- [Azure Data Factory incremental copy](https://learn.microsoft.com/en-us/azure/data-factory/tutorial-incremental-copy-overview)
- [Delta Lake MERGE](https://docs.databricks.com/aws/en/delta/merge)
- [AzureRM storage account](https://registry.terraform.io/providers/hashicorp/azurerm/latest/docs/resources/storage_account)
- [SQLite transactions](https://www.sqlite.org/lang_transaction.html)
