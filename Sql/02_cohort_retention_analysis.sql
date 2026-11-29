-- ====================================================================
-- QUERY 1: TRIANGULAR COHORT RETENTION ANALYSIS (MONTH 0 TO 12)
-- Business Objective: Measure monthly calendar retention decay from initial acquisition.
-- Tech Stack & Concepts: Common Table Expressions (CTEs), TIMESTAMPDIFF, 
--                        MIN() Window Aggregation, Cohort Maturity Filtering.
-- ====================================================================

USE ecommerce_retention;

WITH customer_first_purchase AS (
    -- Step 1: Identify acquisition cohort month (first delivered purchase) per customer_unique_id
    SELECT 
        c.customer_unique_id,
        MIN(DATE(DATE_FORMAT(o.order_purchase_timestamp, '%Y-%m-01'))) AS cohort_month
    FROM orders o
    JOIN customers c ON o.customer_id = c.customer_id
    WHERE o.order_status = 'delivered'
    GROUP BY c.customer_unique_id
),
order_activities AS (
    -- Step 2: Extract all distinct calendar purchase months per unique customer
    SELECT 
        c.customer_unique_id,
        DATE(DATE_FORMAT(o.order_purchase_timestamp, '%Y-%m-01')) AS order_month
    FROM orders o
    JOIN customers c ON o.customer_id = c.customer_id
    WHERE o.order_status = 'delivered'
    GROUP BY c.customer_unique_id, DATE(DATE_FORMAT(o.order_purchase_timestamp, '%Y-%m-01'))
),
cohort_sizes AS (
    -- Step 3: Count total newly acquired unique customers per cohort (Baseline = 100%)
    SELECT 
        cohort_month,
        COUNT(DISTINCT customer_unique_id) AS total_cohort_customers
    FROM customer_first_purchase
    GROUP BY cohort_month
),
retention_matrix AS (
    -- Step 4: Calculate month index (Month 0 = Acquisition, Months 1..12 = Retention)
    SELECT 
        fp.cohort_month,
        TIMESTAMPDIFF(MONTH, fp.cohort_month, oa.order_month) AS month_index,
        COUNT(DISTINCT fp.customer_unique_id) AS active_customers
    FROM customer_first_purchase fp
    JOIN order_activities oa ON fp.customer_unique_id = oa.customer_unique_id
    GROUP BY fp.cohort_month, month_index
),
dataset_bounds AS (
    -- Reference maximum purchase month to distinguish true zero retention from unobserved future months
    SELECT DATE(DATE_FORMAT(MAX(order_purchase_timestamp), '%Y-%m-01')) AS max_dataset_month FROM orders WHERE order_status = 'delivered'
)
-- Step 5: Final Output with Retention % and Cohort Maturity Tag
SELECT 
    rm.cohort_month,
    cs.total_cohort_customers AS cohort_size,
    rm.month_index,
    rm.active_customers,
    ROUND((rm.active_customers * 100.0) / cs.total_cohort_customers, 2) AS retention_rate_pct,
    CASE 
        WHEN rm.month_index = 0 THEN 'Acquisition Baseline'
        ELSE 'Repeat Retention'
    END AS metric_type,
    CASE 
        WHEN TIMESTAMPDIFF(MONTH, rm.cohort_month, (SELECT max_dataset_month FROM dataset_bounds)) >= 12 THEN 'Mature (Full 12M Observed)'
        ELSE 'In-Progress (Right-Censored)'
    END AS cohort_maturity
FROM retention_matrix rm
JOIN cohort_sizes cs ON rm.cohort_month = cs.cohort_month
WHERE rm.cohort_month >= '2017-01-01' AND rm.month_index <= 12
ORDER BY rm.cohort_month, rm.month_index;
