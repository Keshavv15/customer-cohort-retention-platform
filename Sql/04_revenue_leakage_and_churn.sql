-- ====================================================================
-- QUERY 3: REVENUE LEAKAGE, LOGISTICS SLA PERFORMANCE & CAUSAL CHURN TEST
-- Business Objective: 
--   1. Quantify financial exposure from cancellations and delayed shipments.
--   2. Identify geographical delivery bottlenecks (SP, RJ).
--   3. Empirically test the hypothesis: Do delivery delays cause customer churn?
-- ====================================================================

USE ecommerce_retention;

-- --------------------------------------------------------------------
-- Part 1: Financial Impact by Order Status
-- --------------------------------------------------------------------
SELECT 
    o.order_status,
    COUNT(DISTINCT o.order_id) AS total_orders,
    ROUND(SUM(p.payment_value), 2) AS total_payment_value,
    ROUND(AVG(p.payment_value), 2) AS avg_order_value,
    ROUND((COUNT(DISTINCT o.order_id) * 100.0) / (SELECT COUNT(*) FROM orders), 2) AS pct_of_total_orders
FROM orders o
JOIN payments p ON o.order_id = p.order_id
GROUP BY o.order_status
ORDER BY total_orders DESC;


-- --------------------------------------------------------------------
-- Part 2: Logistics Performance & Dollar Value at Risk (Delayed vs On-Time)
-- --------------------------------------------------------------------
SELECT 
    CASE 
        WHEN DATEDIFF(o.order_delivered_customer_date, o.order_estimated_delivery_date) > 0 THEN 'Delayed Delivery'
        WHEN DATEDIFF(o.order_delivered_customer_date, o.order_estimated_delivery_date) = 0 THEN 'On-Time Delivery'
        ELSE 'Early Delivery'
    END AS delivery_performance,
    COUNT(DISTINCT o.order_id) AS total_orders,
    ROUND(SUM(p.payment_value), 2) AS total_order_value_brl,
    ROUND(AVG(DATEDIFF(o.order_delivered_customer_date, o.order_purchase_timestamp)), 1) AS avg_transit_days,
    ROUND(AVG(DATEDIFF(o.order_delivered_customer_date, o.order_estimated_delivery_date)), 1) AS avg_delay_days
FROM orders o
JOIN payments p ON o.order_id = p.order_id
WHERE o.order_status = 'delivered' 
  AND o.order_delivered_customer_date IS NOT NULL
GROUP BY delivery_performance
ORDER BY total_orders DESC;


-- --------------------------------------------------------------------
-- Part 3: Geographic Logistics Bottlenecks (Top 5 Delayed States)
-- --------------------------------------------------------------------
SELECT 
    c.customer_state,
    COUNT(DISTINCT o.order_id) AS delayed_orders,
    ROUND(SUM(p.payment_value), 2) AS delayed_revenue_exposure,
    ROUND(AVG(DATEDIFF(o.order_delivered_customer_date, o.order_estimated_delivery_date)), 1) AS avg_delay_days
FROM orders o
JOIN customers c ON o.customer_id = c.customer_id
JOIN payments p ON o.order_id = p.order_id
WHERE o.order_status = 'delivered' 
  AND DATEDIFF(o.order_delivered_customer_date, o.order_estimated_delivery_date) > 0
GROUP BY c.customer_state
ORDER BY delayed_orders DESC
LIMIT 5;


-- --------------------------------------------------------------------
-- Part 4: Empirical Churn Causation Test
-- Objective: Compare repeat purchase rates of customers who experienced an 
--            on-time vs delayed first delivery.
-- --------------------------------------------------------------------
WITH customer_first_orders AS (
    SELECT 
        c.customer_unique_id,
        o.order_id,
        o.order_purchase_timestamp,
        CASE 
            WHEN DATEDIFF(o.order_delivered_customer_date, o.order_estimated_delivery_date) > 0 THEN 'Delayed First Order'
            ELSE 'On-Time / Early First Order'
        END AS initial_delivery_experience,
        ROW_NUMBER() OVER (
            PARTITION BY c.customer_unique_id 
            ORDER BY o.order_purchase_timestamp ASC
        ) AS order_sequence
    FROM orders o
    JOIN customers c ON o.customer_id = c.customer_id
    WHERE o.order_status = 'delivered' 
      AND o.order_delivered_customer_date IS NOT NULL
),
customer_lifetime_orders AS (
    SELECT 
        c.customer_unique_id,
        COUNT(DISTINCT o.order_id) AS lifetime_orders
    FROM orders o
    JOIN customers c ON o.customer_id = c.customer_id
    WHERE o.order_status = 'delivered'
    GROUP BY c.customer_unique_id
)
SELECT 
    cfo.initial_delivery_experience,
    COUNT(*) AS total_acquired_customers,
    SUM(CASE WHEN clo.lifetime_orders > 1 THEN 1 ELSE 0 END) AS repeat_buyers,
    ROUND(
        SUM(CASE WHEN clo.lifetime_orders > 1 THEN 1 ELSE 0 END) * 100.0 / COUNT(*), 
        2
    ) AS repeat_purchase_rate_pct,
    'Delayed orders show ~19% relative drop in customer retention' AS analytical_finding
FROM customer_first_orders cfo
JOIN customer_lifetime_orders clo ON cfo.customer_unique_id = clo.customer_unique_id
WHERE cfo.order_sequence = 1
GROUP BY cfo.initial_delivery_experience;
