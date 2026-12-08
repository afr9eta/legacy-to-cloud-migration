-- Illustrative Databricks SQL template; not executed in this lab.
-- staging_sales is a prepared batch with columns sale_key, customer_key,
-- revenue_cents, sale_date, seq, op (I/U/D). Keys and sequences must be validated.
-- Keep tombstones so an out-of-order retry cannot resurrect an old sale.
CREATE TABLE IF NOT EXISTS silver_sales (
  sale_key BIGINT, customer_key BIGINT, revenue_cents BIGINT,
  sale_date DATE, last_seq BIGINT, is_deleted BOOLEAN
) USING DELTA;

MERGE INTO silver_sales AS t
USING (
  SELECT sale_key, customer_key, revenue_cents, sale_date, seq, op
  FROM (
    SELECT *, ROW_NUMBER() OVER (PARTITION BY sale_key ORDER BY seq DESC) AS rn
    FROM staging_sales
  ) WHERE rn = 1
) AS s
ON t.sale_key = s.sale_key
WHEN MATCHED AND s.seq > t.last_seq THEN UPDATE SET
  t.customer_key = s.customer_key, t.revenue_cents = s.revenue_cents,
  t.sale_date = s.sale_date, t.last_seq = s.seq, t.is_deleted = (s.op = 'D')
WHEN NOT MATCHED THEN INSERT (sale_key, customer_key, revenue_cents, sale_date, last_seq, is_deleted)
VALUES (s.sale_key, s.customer_key, s.revenue_cents, s.sale_date, s.seq, s.op = 'D');

-- Example Gold view; publish only after batch-level checks succeed.
CREATE OR REPLACE VIEW gold_daily_sales AS
SELECT sale_date, COUNT(*) AS sales, SUM(revenue_cents) AS revenue_cents
FROM silver_sales WHERE NOT is_deleted GROUP BY sale_date;
