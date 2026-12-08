# Source-to-target mapping

| Source | Target | Rule |
|---|---|---|
| customers.id | dim_customer.customer_key | Stable integer business key |
| customers.name | dim_customer.customer_name | Non-null string |
| customers.region | dim_customer.region | Non-null string |
| sales.id | fact_sales.sale_key | Stable integer business key |
| sales.customer_id | fact_sales.customer_key | Must exist in customer dimension |
| sales.amount_cents | fact_sales.revenue_cents | Non-negative integer cents |
| sales.sale_date | fact_sales.sale_date | ISO date string in demo |
| changes.seq | migration_state.watermark | Highest committed sequence |

Customer dimension grain: one row per customer (Type 1 overwrite). Sales fact grain: one row per sale. No currency conversion or historical customer dimension is modeled. Source dates are generated in ISO format; production ingestion must explicitly parse and validate dates.

The local journal records inserts, updates and deletes through triggers. Reconciliation compares all mapped columns, row counts, total revenue and referential integrity. The checkpoint is stored in the same database transaction as target writes.
