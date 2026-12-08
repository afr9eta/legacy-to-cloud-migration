-- Run against target.db (SQLite).
SELECT COUNT(*) AS customers FROM dim_customer;
SELECT COUNT(*) AS sales, COALESCE(SUM(revenue_cents),0) AS revenue_cents FROM fact_sales;
SELECT f.sale_key FROM fact_sales f LEFT JOIN dim_customer c ON c.customer_key=f.customer_key WHERE c.customer_key IS NULL;
SELECT sale_key, COUNT(*) AS copies FROM fact_sales GROUP BY sale_key HAVING COUNT(*)>1;
SELECT c.region, COUNT(f.sale_key) AS sales, SUM(f.revenue_cents) AS revenue_cents
FROM dim_customer c JOIN fact_sales f USING(customer_key) GROUP BY c.region ORDER BY c.region;
SELECT watermark, initialized FROM migration_state;
