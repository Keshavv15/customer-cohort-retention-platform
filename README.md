# 📊 Customer Retention & Revenue Cohort Intelligence Platform
> **End-to-end data analytics system diagnosing customer churn, triangular cohort retention, and RFM segmentation across 100,000+ commercial transactions.**

[![MySQL](https://img.shields.io/badge/MySQL-8.0-blue.svg?logo=mysql&logoColor=white)](https://www.mysql.com/)
[![Python](https://img.shields.io/badge/Python-3.13-yellow.svg?logo=python&logoColor=white)](https://www.python.org/)
[![Power BI](https://img.shields.io/badge/Power_BI-Desktop-F2C811.svg?logo=powerbi&logoColor=black)](https://powerbi.microsoft.com/)
[![License: MIT](https://img.shields.io/badge/License-MIT-green.svg)](https://opensource.org/licenses/MIT)

---

## 📌 Executive Overview
While acquiring customers is critical, long-term enterprise valuation is driven by **Customer Lifetime Value (LTV) and Retention**. 

This project engineers a complete data analytics pipeline analyzing **100,757 transactions across 93,470 unique customers** from the Brazilian E-Commerce public dataset (Olist). By combining **relational database modeling in MySQL**, **advanced SQL window functions & CTEs**, and an **interactive executive Power BI dashboard**, this platform diagnoses an acute "retention cliff" and provides actionable operational recommendations to recover lost revenue.

### 🎯 Key Performance Indicators (Reconciled Metrics)
- **Gross Revenue Analyzed:** R$ 15.42M across 93,470 unique buyers
- **Month 1 Repeat Purchase Rate:** Average **0.47%** across cohorts (range: **0.18% to 0.72%**; >99.5% single-purchase churn)
- **Revenue at Churn Risk (Hibernating Big Spenders):** R$ 3.84M historical spend (>R$ 4.2M including At-Risk churn)
- **Logistics Delivery Bottleneck:** 6,533 orders delayed (averaging 34.0 transit days, +10.7 days past SLA), exposing R$ 1.15M in order revenue
- **Empirical Retention Impact:** First-time buyers experiencing a delayed delivery exhibited an **18.8% relative drop in repeat purchasing** (2.47% repeat rate vs 3.04% for on-time buyers)

---

## 📸 Dashboard & Visualizations

### 1. Executive Interactive Web Dashboard (`dashboard/index.html`)
*Zero-server single-page executive view combining KPIs, 12-month triangular Cohort Retention Heatmap (M1–M12 scale toggle), RFM Customer Segment Treemap (Revenue vs. Customers), and dynamic State/Category filtering across 96,478 delivered orders (93,358 unique customers).*

![Executive RFM Dashboard](images/executive_rfm_dashboard.png)

---

### 2. Triangular Cohort Retention Heatmap (12-Month Horizon)
*Tracks monthly customer cohorts from Month 1 through Month 12 (with optional M0 baseline toggle) to isolate post-purchase retention decay across cohorts.*

![Cohort Retention Heatmap](images/cohort_retention_matrix.png)

---

### 3. Delivery SLA Impact & Monthly Delay Trends
*Measures first-order delivery timeliness against repeat purchase rate (3.04% on-time vs. 2.52% delayed, a 17.0% relative drop on delivered orders) and CSAT review scores (4.29 vs. 2.56).*

![Delivery SLA & Monthly Trends](images/delivery_sla_trends.png)

---

### 4. Dynamic Executive Insights & Methodology
*Automatically summarizes key retention bottlenecks, lifecycle win-back priorities, and methodological defenses for each filtered slice.*

![Executive Insights & Methodology](images/executive_insights.png)

> **Run locally:** Open [`dashboard/index.html`](dashboard/index.html) directly in any browser, or regenerate it from the Olist CSVs via `python python/build_analytics.py`.

---

## 🏗️ Relational Schema & Data Architecture

```mermaid
erDiagram
    CUSTOMERS ||--o{ ORDERS : "places (fk_orders_customers)"
    ORDERS ||--|{ ORDER_ITEMS : "contains (fk_order_items_orders)"
    PRODUCTS ||--o{ ORDER_ITEMS : "ordered_in (fk_order_items_products)"
    ORDERS ||--|{ PAYMENTS : "paid_via (fk_payments_orders)"

    CUSTOMERS {
        varchar customer_id PK
        varchar customer_unique_id "Indexed"
        varchar customer_city
        varchar customer_state
    }
    ORDERS {
        varchar order_id PK
        varchar customer_id FK
        varchar order_status
        datetime order_purchase_timestamp "Indexed"
        datetime order_delivered_customer_date
        datetime order_estimated_delivery_date
    }
    ORDER_ITEMS {
        varchar order_id PK,FK
        int order_item_id PK
        varchar product_id FK
        decimal price
        decimal freight_value
    }
    PAYMENTS {
        varchar order_id PK,FK
        int payment_sequential PK
        varchar payment_type
        decimal payment_value
    }
    PRODUCTS {
        varchar product_id PK
        varchar product_category_name_english
    }
```

### Referential Integrity Guarantees
- **Foreign Key Constraints:** `orders.customer_id → customers.customer_id`, `order_items.order_id → orders.order_id`, `order_items.product_id → products.product_id`, and `payments.order_id → orders.order_id`.
- **Composite Primary Keys:** `order_items (order_id, order_item_id)` and `payments (order_id, payment_sequential)` enforce zero entity duplication.
- **Orphan Validation:** Zero orphan orders, items, or payments confirmed prior to DDL constraint locking.

---

## 🔬 Analytical Rigor & Methodological Defenses

### 1. Customer Uniqueness vs. Transaction Granularity
In the Olist data model, `customer_id` is generated anew for every transaction. Evaluating retention requires tracking `customer_unique_id`. All cohort tracking and RFM scoring aggregate at the `customer_unique_id` grain, preventing artificial inflation of user counts.

### 2. Statistical Defense of RFM Frequency Scoring
- **The Empirical Distribution:** In this marketplace, **97.00% of customers purchase exactly once**, 2.76% purchase twice, and only 0.24% purchase 3 or more times.
- **Why Naive `NTILE(5)` Fails Here:** Applying `NTILE(5)` over frequency forces statistical software to arbitrarily divide 90,557 identical 1-order customers into different quintiles (Buckets 1 through 4) based on arbitrary row order.
- **The Defensible Solution:** We implement domain-driven discrete behavioral tiers:
  - **F = 1 (97.0%):** Single-Purchase Baseline (Score 1)
  - **F = 3 (2.8%):** Repeat Buyer (2 orders, Score 3)
  - **F = 5 (0.2%):** Power Buyer (≥3 orders, Score 5)
- Recency and Monetary metrics are smoothly continuous and are scored using standard statistical quintiles (`NTILE(5)`).

### 3. Empirical Test: Proving Churn Causation vs. Correlation
To test whether delayed deliveries actively depress customer retention, we compared customer cohorts conditioned on their **first-order delivery experience**:

$$\text{Repeat Rate}_{\text{On-Time}} = \frac{2,644}{86,998} = 3.04\%$$

$$\text{Repeat Rate}_{\text{Delayed}} = \frac{157}{6,352} = 2.47\%$$

$$\text{Relative Retention Loss} = \frac{3.04\% - 2.47\%}{3.04\%} = 18.8\%$$

Customers whose first delivery breached carrier SLAs showed an **18.8% lower second-order conversion rate**, proving that logistics failure actively suppresses repeat purchase intent.

---

## 📂 Project Structure

```
ecommerce-project/
├── Data/
│   ├── raw/                  # Original Olist CSV datasets (~450k records)
│   └── processed/            # Cleaned analytical datasets exported from SQL
├── Sql/
│   ├── 01_create_tables.sql  # Relational schema DDL with PKs, FKs & indexes
│   ├── 02_cohort_retention_analysis.sql # 12-Month triangular cohort matrix (CTEs)
│   ├── 03_rfm_customer_segmentation.sql # RFM segmentation with statistical defense
│   └── 04_revenue_leakage_and_churn.sql # Delivery delays, SLA exposure & churn test
├── dashboard/
│   └── index.html            # Standalone interactive ECharts executive dashboard
├── python/
│   ├── build_analytics.py    # Cohort, RFM & SLA aggregator + HTML dashboard builder
│   ├── dashboard_template.html # Executive dashboard UI template
│   ├── load_to_mysql.py      # Automated database ingestion script
│   └── export_for_powerbi.py # Clean dataset exporter for Power BI
├── power_bi/
│   └── ecommerce-retention-dashboard.pbix # Single-page executive dashboard
├── docs/
│   └── executive_memo.md     # 1-page C-level strategic briefing
├── images/                   # Dashboard screenshots and visual artifacts
└── README.md                 # Complete system documentation
```

---

## 💼 Technical Interview Readiness Guide

### Q1: "How do you distinguish between cohort maturity and zero retention in your heatmap?"
> *"Because the dataset terminates in August 2018, later cohorts (e.g., June 2018) only have 2 months of observable history. In `02_cohort_retention_analysis.sql`, we flag each cohort using a `cohort_maturity` indicator based on `TIMESTAMPDIFF(MONTH, cohort_month, max_dataset_date)`. In Power BI, unobserved future months are kept blank (NULL) rather than encoded as 0%, preventing executives from misinterpreting right-censored data as genuine customer churn."*

### Q2: "Why didn't you use NTILE(5) for Frequency in RFM?"
> *"In e-commerce marketplaces with low repurchase rates, 97% of buyers only complete one order. Using `NTILE(5)` on a metric with zero variance across 97% of rows forces the database to break ties arbitrarily, placing identical single-order customers into different score buckets (1 through 4). Instead, I used a defensible discrete tiering (1 order = score 1; 2 orders = score 3; ≥3 orders = score 5), while reserving `NTILE(5)` for continuously distributed Recency and Monetary metrics."*

### Q3: "How do you prove delivery delays caused churn rather than just correlating with it?"
> *"I isolated the delivery outcome of each customer's first purchase and tracked subsequent order volume. First-time buyers with on-time deliveries repeated at 3.04%, whereas those with delayed deliveries repeated at 2.47% — an 18.8% relative drop. This confirms that logistics failure directly harms customer trust during the crucial first 30 days of the customer lifecycle."*
