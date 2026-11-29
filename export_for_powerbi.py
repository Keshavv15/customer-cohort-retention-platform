"""
Export Processed Analytics Views from MySQL to CSV for Power BI Dashboarding
"""

import os
import mysql.connector
import pandas as pd

BASE_DIR = r"C:\Users\Spartans\ecommerce-project"
OUT_DIR = os.path.join(BASE_DIR, "Data", "processed")
DESKTOP_OUT_DIR = r"C:\Users\Spartans\OneDrive\Desktop\ecommerce-project\Data\processed"

os.makedirs(OUT_DIR, exist_ok=True)
os.makedirs(DESKTOP_OUT_DIR, exist_ok=True)

conn = mysql.connector.connect(
    host="localhost",
    user="root",
    password="YourNewPassword123!",
    database="ecommerce_retention"
)

print("Connected to MySQL `ecommerce_retention` database.")

# 1. Cohort Retention Matrix
print("\n[1/4] Generating Cohort Retention Matrix...")
sql_cohort = """
WITH customer_first_purchase AS (
    SELECT 
        c.customer_unique_id,
        MIN(DATE_FORMAT(o.order_purchase_timestamp, '%Y-%m-01')) AS cohort_month
    FROM orders o
    JOIN customers c ON o.customer_id = c.customer_id
    WHERE o.order_status = 'delivered'
    GROUP BY c.customer_unique_id
),
order_activities AS (
    SELECT 
        c.customer_unique_id,
        DATE_FORMAT(o.order_purchase_timestamp, '%Y-%m-01') AS order_month
    FROM orders o
    JOIN customers c ON o.customer_id = c.customer_id
    WHERE o.order_status = 'delivered'
    GROUP BY c.customer_unique_id, DATE_FORMAT(o.order_purchase_timestamp, '%Y-%m-01')
),
cohort_sizes AS (
    SELECT 
        cohort_month,
        COUNT(DISTINCT customer_unique_id) AS total_cohort_customers
    FROM customer_first_purchase
    GROUP BY cohort_month
),
retention_matrix AS (
    SELECT 
        fp.cohort_month,
        PERIOD_DIFF(
            DATE_FORMAT(oa.order_month, '%Y%m'), 
            DATE_FORMAT(fp.cohort_month, '%Y%m')
        ) AS month_index,
        COUNT(DISTINCT fp.customer_unique_id) AS active_customers
    FROM customer_first_purchase fp
    JOIN order_activities oa ON fp.customer_unique_id = oa.customer_unique_id
    GROUP BY fp.cohort_month, month_index
)
SELECT 
    rm.cohort_month,
    cs.total_cohort_customers AS cohort_size,
    rm.month_index,
    rm.active_customers,
    ROUND((rm.active_customers * 100.0) / cs.total_cohort_customers, 2) AS retention_rate_pct
FROM retention_matrix rm
JOIN cohort_sizes cs ON rm.cohort_month = cs.cohort_month
WHERE rm.cohort_month >= '2017-01-01' AND rm.month_index <= 12
ORDER BY rm.cohort_month, rm.month_index;
"""
df_cohort = pd.read_sql(sql_cohort, conn)
df_cohort.to_csv(os.path.join(OUT_DIR, "cohort_retention.csv"), index=False)
df_cohort.to_csv(os.path.join(DESKTOP_OUT_DIR, "cohort_retention.csv"), index=False)
print(f"[OK] `cohort_retention.csv` saved ({len(df_cohort)} rows).")

# 2. RFM Customer Segmentation
print("\n[2/4] Generating RFM Customer Segmentation...")
sql_rfm = """
WITH max_order_date AS (
    SELECT MAX(order_purchase_timestamp) AS max_date FROM orders
),
customer_rfm_raw AS (
    SELECT 
        c.customer_unique_id,
        c.customer_city,
        c.customer_state,
        DATEDIFF((SELECT max_date FROM max_order_date), MAX(o.order_purchase_timestamp)) AS recency_days,
        COUNT(DISTINCT o.order_id) AS frequency_orders,
        ROUND(SUM(p.payment_value), 2) AS monetary_spend
    FROM customers c
    JOIN orders o ON c.customer_id = o.customer_id
    JOIN payments p ON o.order_id = p.order_id
    WHERE o.order_status = 'delivered'
    GROUP BY c.customer_unique_id, c.customer_city, c.customer_state
),
rfm_scores AS (
    SELECT 
        customer_unique_id,
        customer_city,
        customer_state,
        recency_days,
        frequency_orders,
        monetary_spend,
        NTILE(5) OVER (ORDER BY recency_days DESC) AS r_score,
        CASE 
            WHEN frequency_orders = 1 THEN 1
            WHEN frequency_orders = 2 THEN 3
            WHEN frequency_orders >= 3 THEN 5
        END AS f_score,
        NTILE(5) OVER (ORDER BY monetary_spend ASC) AS m_score
    FROM customer_rfm_raw
)
SELECT 
    customer_unique_id,
    customer_city,
    customer_state,
    recency_days,
    frequency_orders,
    monetary_spend,
    r_score,
    f_score,
    m_score,
    CONCAT(r_score, f_score, m_score) AS rfm_cell,
    CASE 
        WHEN r_score >= 4 AND f_score >= 4 AND m_score >= 4 THEN 'Champions'
        WHEN r_score >= 3 AND f_score >= 3 AND m_score >= 3 THEN 'Loyal Customers'
        WHEN r_score >= 4 AND f_score = 1 THEN 'Recent New Customers'
        WHEN r_score <= 2 AND f_score >= 3 THEN 'At Risk (High Value Churn)'
        WHEN r_score <= 2 AND f_score <= 2 AND m_score >= 4 THEN 'Hibernating Big Spenders'
        WHEN r_score = 1 AND f_score = 1 THEN 'Lost / Dormant'
        ELSE 'Potential Loyalists'
    END AS customer_segment
FROM rfm_scores
ORDER BY monetary_spend DESC;
"""
df_rfm = pd.read_sql(sql_rfm, conn)
df_rfm.to_csv(os.path.join(OUT_DIR, "rfm_customer_segments.csv"), index=False)
df_rfm.to_csv(os.path.join(DESKTOP_OUT_DIR, "rfm_customer_segments.csv"), index=False)
print(f"[OK] `rfm_customer_segments.csv` saved ({len(df_rfm):,} rows).")

# 3. Delivery Delay & Revenue Leakage
print("\n[3/4] Generating Delivery Delay & Churn Analysis...")
sql_leakage = """
SELECT 
    order_status,
    COUNT(DISTINCT o.order_id) AS total_orders,
    ROUND(SUM(p.payment_value), 2) AS total_value_at_risk,
    ROUND(AVG(p.payment_value), 2) AS avg_order_value,
    ROUND((COUNT(DISTINCT o.order_id) * 100.0) / (SELECT COUNT(*) FROM orders), 2) AS pct_of_total_orders
FROM orders o
JOIN payments p ON o.order_id = p.order_id
GROUP BY order_status
ORDER BY total_orders DESC;
"""
df_leak = pd.read_sql(sql_leakage, conn)
df_leak.to_csv(os.path.join(OUT_DIR, "revenue_churn_analysis.csv"), index=False)
df_leak.to_csv(os.path.join(DESKTOP_OUT_DIR, "revenue_churn_analysis.csv"), index=False)
print(f"[OK] `revenue_churn_analysis.csv` saved ({len(df_leak)} rows).")

# 4. Orders Master Detail for Executive Dashboards
print("\n[4/4] Generating Orders Master Table...")
sql_orders_master = """
SELECT 
    o.order_id,
    c.customer_unique_id,
    c.customer_city,
    c.customer_state,
    o.order_status,
    o.order_purchase_timestamp,
    DATE(o.order_purchase_timestamp) AS order_date,
    DATE_FORMAT(o.order_purchase_timestamp, '%Y-%m') AS order_year_month,
    o.order_delivered_customer_date,
    o.order_estimated_delivery_date,
    DATEDIFF(o.order_delivered_customer_date, o.order_purchase_timestamp) AS delivery_days,
    DATEDIFF(o.order_delivered_customer_date, o.order_estimated_delivery_date) AS delivery_delay_days,
    CASE 
        WHEN DATEDIFF(o.order_delivered_customer_date, o.order_estimated_delivery_date) > 0 THEN 'Delayed'
        WHEN DATEDIFF(o.order_delivered_customer_date, o.order_estimated_delivery_date) = 0 THEN 'On-Time'
        WHEN DATEDIFF(o.order_delivered_customer_date, o.order_estimated_delivery_date) < 0 THEN 'Early'
        ELSE 'Pending / Cancelled'
    END AS delivery_status,
    p.payment_type,
    p.payment_installments,
    p.payment_value
FROM orders o
JOIN customers c ON o.customer_id = c.customer_id
LEFT JOIN payments p ON o.order_id = p.order_id
WHERE o.order_status = 'delivered';
"""
df_master = pd.read_sql(sql_orders_master, conn)
df_master.to_csv(os.path.join(OUT_DIR, "orders_master.csv"), index=False)
df_master.to_csv(os.path.join(DESKTOP_OUT_DIR, "orders_master.csv"), index=False)
print(f"[OK] `orders_master.csv` saved ({len(df_master):,} rows).")

conn.close()
print("\n[SUCCESS] ALL CSVs EXPORTED TO `Data/processed/` AND READY FOR POWER BI IMPORT!")
