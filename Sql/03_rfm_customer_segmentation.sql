-- ====================================================================
-- QUERY 2: RFM CUSTOMER SEGMENTATION (RECENCY, FREQUENCY, MONETARY)
-- Business Objective: Segment 93,000+ unique customers into actionable behavioral cohorts.
-- Methodology & Statistical Defense:
--   - Recency (R): NTILE(5) DESC. Fewer inactive days = Higher Score (5 is best).
--   - Monetary (M): NTILE(5) ASC. Higher historical spend = Higher Score (5 is best).
--   - Frequency (F): Discrete Domain Scoring (1, 3, 5).
--     STATISTICAL JUSTIFICATION: 97.0% of customers have exactly 1 order. Naive NTILE(5) 
--     would arbitrarily split identical 1-order customers across buckets 1 to 4. 
--     We use discrete behavioral tiers: F=1 (Single Order, 97%), F=3 (Repeat Buyer: 2 orders, 2.8%), 
--     and F=5 (Power Buyer: >=3 orders, 0.2%).
-- ====================================================================

USE ecommerce_retention;

WITH dataset_snapshot AS (
    -- Reference snapshot date: Latest purchase timestamp in dataset (2018-08-29)
    SELECT MAX(order_purchase_timestamp) AS snapshot_timestamp FROM orders WHERE order_status = 'delivered'
),
customer_rfm_raw AS (
    -- Step 1: Calculate raw Recency, Frequency, and Monetary metrics per customer_unique_id
    SELECT 
        c.customer_unique_id,
        DATEDIFF((SELECT snapshot_timestamp FROM dataset_snapshot), MAX(o.order_purchase_timestamp)) AS recency_days,
        COUNT(DISTINCT o.order_id) AS frequency_orders,
        ROUND(SUM(p.payment_value), 2) AS monetary_spend
    FROM customers c
    JOIN orders o ON c.customer_id = o.customer_id
    JOIN payments p ON o.order_id = p.order_id
    WHERE o.order_status = 'delivered'
    GROUP BY c.customer_unique_id
),
rfm_ranked AS (
    -- Step 2: Assign statistical quintiles for Recency & Monetary
    SELECT 
        customer_unique_id,
        recency_days,
        frequency_orders,
        monetary_spend,
        -- R_Score: Rank descending so that lowest recency_days gets score 5
        NTILE(5) OVER (ORDER BY recency_days DESC) AS r_score,
        -- M_Score: Rank ascending so that highest monetary_spend gets score 5
        NTILE(5) OVER (ORDER BY monetary_spend ASC) AS m_score,
        -- F_Score: Domain-driven discrete tiering to prevent tie-breaking distortion
        CASE 
            WHEN frequency_orders = 1 THEN 1
            WHEN frequency_orders = 2 THEN 3
            ELSE 5
        END AS f_score
    FROM customer_rfm_raw
)
-- Step 3: Segment Categorization and Business Strategy Mapping
SELECT 
    customer_unique_id,
    recency_days,
    frequency_orders,
    monetary_spend,
    r_score,
    f_score,
    m_score,
    CONCAT(r_score, f_score, m_score) AS rfm_cell,
    CASE 
        WHEN r_score >= 4 AND f_score >= 3 AND m_score >= 4 THEN 'Champions'
        WHEN r_score >= 3 AND f_score >= 3 AND m_score >= 3 THEN 'Loyal Customers'
        WHEN r_score >= 4 AND f_score = 1 THEN 'Recent New Customers'
        WHEN r_score <= 2 AND f_score >= 3 THEN 'At Risk (High Value Churn)'
        WHEN r_score <= 2 AND f_score <= 2 AND m_score >= 4 THEN 'Hibernating Big Spenders'
        WHEN r_score = 1 AND f_score = 1 THEN 'Lost / Dormant'
        ELSE 'Potential Loyalists'
    END AS customer_segment
FROM rfm_ranked
ORDER BY monetary_spend DESC;
