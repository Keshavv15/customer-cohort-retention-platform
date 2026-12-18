"""
Analytics & Dashboard Builder for Customer Cohort Retention Platform.

Reads Olist raw CSV datasets, computes deterministic cohort retention,
RFM segmentation, and delivery SLA impact metrics, exports processed JSON
tables, and generates the standalone interactive dashboard HTML.
"""

import json
import os
from pathlib import Path

import numpy as np
import pandas as pd


ROOT_DIR = Path(__file__).resolve().parent.parent
RAW_DIR = ROOT_DIR / "data" / "raw"
PROCESSED_DIR = ROOT_DIR / "data" / "processed"
DASHBOARD_DIR = ROOT_DIR / "dashboard"
TEMPLATE_PATH = Path(__file__).resolve().parent / "dashboard_template.html"

DELAY_BUCKETS = [
    "Early / On-Time",
    "1-3 Days Late",
    "4-7 Days Late",
    "8-14 Days Late",
    "15+ Days Late",
]


def load_datasets(raw_dir: Path) -> tuple[pd.DataFrame, dict]:
    """Load and join Olist CSVs at order grain without double-counting."""
    orders = pd.read_csv(raw_dir / "olist_orders_dataset.csv")
    customers = pd.read_csv(raw_dir / "olist_customers_dataset.csv")
    payments = pd.read_csv(raw_dir / "olist_order_payments_dataset.csv")
    items = pd.read_csv(raw_dir / "olist_order_items_dataset.csv")
    products = pd.read_csv(raw_dir / "olist_products_dataset.csv")
    translations = pd.read_csv(raw_dir / "product_category_name_translation.csv")
    reviews = pd.read_csv(raw_dir / "olist_order_reviews_dataset.csv")

    raw_stats = {
        "total_raw_orders": int(len(orders)),
        "total_raw_unique_customers": int(customers["customer_unique_id"].nunique()),
        "order_status_counts": {
            str(k): int(v) for k, v in orders["order_status"].value_counts().items()
        },
    }

    pay_agg = payments.groupby("order_id", as_index=False)["payment_value"].sum()
    rev_agg = reviews.groupby("order_id", as_index=False)["review_score"].mean()

    prod_cat = products[["product_id", "product_category_name"]].merge(
        translations, on="product_category_name", how="left"
    )
    prod_cat["category"] = (
        prod_cat["product_category_name_english"]
        .fillna(prod_cat["product_category_name"])
        .fillna("uncategorized")
    )

    items_cat = items[["order_id", "product_id", "price"]].merge(
        prod_cat[["product_id", "category"]], on="product_id", how="left"
    )
    # Pick the highest-priced item's category as primary order category.
    primary_cat = (
        items_cat.sort_values("price", ascending=False)
        .drop_duplicates("order_id", keep="first")[["order_id", "category"]]
    )

    df = (
        orders.merge(
            customers[["customer_id", "customer_unique_id", "customer_city", "customer_state"]],
            on="customer_id",
            how="left",
        )
        .merge(pay_agg, on="order_id", how="left")
        .merge(rev_agg, on="order_id", how="left")
        .merge(primary_cat, on="order_id", how="left")
    )

    df["payment_value"] = df["payment_value"].fillna(0.0)
    df["category"] = df["category"].fillna("uncategorized")
    df["purchase_dt"] = pd.to_datetime(df["order_purchase_timestamp"])
    df["delivered_dt"] = pd.to_datetime(df["order_delivered_customer_date"])
    df["estimated_dt"] = pd.to_datetime(df["order_estimated_delivery_date"])

    delivered = df[df["order_status"] == "delivered"].copy()
    delivered["purchase_month"] = delivered["purchase_dt"].dt.to_period("M")

    # Known SLA flag for delivered rows with valid delivery and estimated dates.
    valid_sla = delivered["delivered_dt"].notna() & delivered["estimated_dt"].notna()
    delivered["delay_days"] = np.where(
        valid_sla,
        (delivered["delivered_dt"] - delivered["estimated_dt"]).dt.total_seconds() / 86400.0,
        np.nan,
    )
    delivered["is_delayed"] = np.where(valid_sla, delivered["delay_days"] > 0, np.nan)
    delivered["delay_bucket"] = delivered["delay_days"].apply(classify_delay_bucket)

    return delivered, raw_stats


def classify_delay_bucket(delay_days: float) -> str:
    """Map numeric delay in days to an ordered SLA bucket."""
    if pd.isna(delay_days):
        return "Unknown"
    if delay_days <= 0:
        return "Early / On-Time"
    if delay_days <= 3:
        return "1-3 Days Late"
    if delay_days <= 7:
        return "4-7 Days Late"
    if delay_days <= 14:
        return "8-14 Days Late"
    return "15+ Days Late"


def build_customer_summary(df: pd.DataFrame) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Attach cohort month to orders and build per-customer summary."""
    ordered = df.sort_values("purchase_dt").copy()
    cust_agg = ordered.groupby("customer_unique_id", as_index=False).agg(
        cohort_month=("purchase_month", "min"),
        first_purchase_dt=("purchase_dt", "min"),
        last_purchase_dt=("purchase_dt", "max"),
        order_count=("order_id", "nunique"),
        total_spend=("payment_value", "sum"),
        avg_review=("review_score", "mean"),
    )
    first_orders = ordered.drop_duplicates("customer_unique_id", keep="first")[
        ["customer_unique_id", "is_delayed", "delay_days", "delay_bucket", "customer_state", "category", "review_score"]
    ].rename(
        columns={
            "is_delayed": "first_is_delayed",
            "delay_days": "first_delay_days",
            "delay_bucket": "first_delay_bucket",
            "review_score": "first_review_score",
        }
    )
    cust_summary = cust_agg.merge(first_orders, on="customer_unique_id", how="left")
    cust_summary["is_repeat"] = cust_summary["order_count"] > 1

    orders_with_cohort = ordered.merge(
        cust_summary[["customer_unique_id", "cohort_month"]],
        on="customer_unique_id",
        how="left",
    )
    orders_with_cohort["month_offset"] = (
        orders_with_cohort["purchase_month"] - orders_with_cohort["cohort_month"]
    ).apply(lambda p: int(p.n))
    return orders_with_cohort, cust_summary


def compute_cohort_matrix(orders_with_cohort: pd.DataFrame, max_offset: int = 12) -> dict:
    """Build 12-month triangular cohort retention matrix."""
    bounded = orders_with_cohort[orders_with_cohort["month_offset"] <= max_offset]
    grouped = (
        bounded.groupby(["cohort_month", "month_offset"])["customer_unique_id"]
        .nunique()
        .reset_index(name="customers")
    )

    cohorts = sorted(grouped["cohort_month"].unique())
    latest_period = orders_with_cohort["purchase_month"].max()
    cohort_sizes = (
        grouped[grouped["month_offset"] == 0]
        .set_index("cohort_month")["customers"]
        .to_dict()
    )
    lookup = {
        (row["cohort_month"], int(row["month_offset"])): int(row["customers"])
        for _, row in grouped.iterrows()
    }

    rows = []
    for cohort in cohorts:
        size = int(cohort_sizes.get(cohort, 0))
        if size == 0:
            continue
        max_valid_offset = min(max_offset, int((latest_period - cohort).n))
        cells = []
        for offset in range(max_valid_offset + 1):
            retained = lookup.get((cohort, offset), 0)
            pct = round((retained / size) * 100.0, 2)
            cells.append({"offset": offset, "customers": retained, "pct": pct})
        rows.append(
            {
                "cohort": str(cohort),
                "size": size,
                "cells": cells,
            }
        )

    # Weighted Month-1 retention across cohorts that have reached at least M+1.
    m1_cohorts = [r for r in rows if len(r["cells"]) > 1]
    m1_base = sum(r["size"] for r in m1_cohorts)
    m1_retained = sum(r["cells"][1]["customers"] for r in m1_cohorts)
    weighted_m1_pct = round((m1_retained / m1_base) * 100.0, 2) if m1_base else 0.0

    return {
        "max_offset": max_offset,
        "weighted_m1_retention_pct": weighted_m1_pct,
        "weighted_m1_dropoff_pct": round(100.0 - weighted_m1_pct, 2) if m1_base else 0.0,
        "rows": rows,
    }


def assign_rfm_segment(row: pd.Series) -> str:
    """Assign an executive RFM segment tuned for low-repeat e-commerce."""
    r = int(row["r_score"])
    f = int(row["order_count"])
    if f >= 3 and r >= 4:
        return "Champions"
    if f >= 2 and r >= 3:
        return "Loyal Repeaters"
    if f >= 2 and r <= 2:
        return "At-Risk Repeaters"
    if f == 1 and r >= 4:
        return "Recent One-Time"
    if f == 1 and r == 3:
        return "Promising"
    if f == 1 and r == 2:
        return "Hibernating"
    return "Dormant / Lost"


def compute_rfm_segments(cust_summary: pd.DataFrame, snapshot_dt: pd.Timestamp) -> list[dict]:
    """Compute RFM quintiles and aggregate metrics per customer segment."""
    rfm = cust_summary.copy()
    rfm["recency_days"] = (snapshot_dt - rfm["last_purchase_dt"]).dt.days.clip(lower=1)

    # Rank before qcut so ties never break quintile boundaries.
    rfm["r_score"] = pd.qcut(
        rfm["recency_days"].rank(method="first", ascending=False),
        q=min(5, len(rfm)),
        labels=False,
    ) + 1
    rfm["m_score"] = pd.qcut(
        rfm["total_spend"].rank(method="first", ascending=True),
        q=min(5, len(rfm)),
        labels=False,
    ) + 1
    rfm["segment"] = rfm.apply(assign_rfm_segment, axis=1)

    total_customers = max(len(rfm), 1)
    total_revenue = max(float(rfm["total_spend"].sum()), 1e-9)

    grouped = (
        rfm.groupby("segment", as_index=False)
        .agg(
            customers=("customer_unique_id", "count"),
            revenue=("total_spend", "sum"),
            avg_recency_days=("recency_days", "mean"),
            avg_orders=("order_count", "mean"),
            avg_spend=("total_spend", "mean"),
            avg_review=("avg_review", "mean"),
        )
        .sort_values("revenue", ascending=False)
    )

    segments = []
    for _, row in grouped.iterrows():
        segments.append(
            {
                "segment": row["segment"],
                "customers": int(row["customers"]),
                "customer_share_pct": round((row["customers"] / total_customers) * 100.0, 2),
                "revenue": round(float(row["revenue"]), 2),
                "revenue_share_pct": round((row["revenue"] / total_revenue) * 100.0, 2),
                "avg_recency_days": round(float(row["avg_recency_days"]), 1),
                "avg_orders": round(float(row["avg_orders"]), 2),
                "avg_spend": round(float(row["avg_spend"]), 2),
                "avg_review": round(float(row["avg_review"]), 2) if pd.notna(row["avg_review"]) else None,
            }
        )
    return segments


def compute_delivery_sla(cust_summary: pd.DataFrame) -> dict:
    """Measure how first-order delivery SLA impacts retention and reviews."""
    known = cust_summary[cust_summary["first_is_delayed"].notna()].copy()
    known["first_is_delayed"] = known["first_is_delayed"].astype(bool)

    binary = {}
    for delayed_flag, label in [(False, "on_time"), (True, "delayed")]:
        sub = known[known["first_is_delayed"] == delayed_flag]
        cnt = int(len(sub))
        rep = int(sub["is_repeat"].sum())
        binary[label] = {
            "customers": cnt,
            "repeat_customers": rep,
            "retention_rate_pct": round((rep / cnt) * 100.0, 3) if cnt else 0.0,
            "avg_review": round(float(sub["first_review_score"].mean()), 2) if cnt else None,
            "total_spend": round(float(sub["total_spend"].sum()), 2),
        }

    on_rate = binary["on_time"]["retention_rate_pct"]
    del_rate = binary["delayed"]["retention_rate_pct"]
    relative_drop = (
        round(((on_rate - del_rate) / on_rate) * 100.0, 2) if on_rate > 0 else 0.0
    )

    bucket_rows = []
    for bucket in DELAY_BUCKETS:
        sub = known[known["first_delay_bucket"] == bucket]
        cnt = int(len(sub))
        if cnt == 0:
            continue
        rep = int(sub["is_repeat"].sum())
        bucket_rows.append(
            {
                "bucket": bucket,
                "customers": cnt,
                "share_pct": round((cnt / len(known)) * 100.0, 2),
                "repeat_customers": rep,
                "retention_rate_pct": round((rep / cnt) * 100.0, 3),
                "avg_review": round(float(sub["first_review_score"].mean()), 2)
                if sub["first_review_score"].notna().any()
                else None,
                "total_spend": round(float(sub["total_spend"].sum()), 2),
            }
        )

    state_rows = (
        known.groupby("customer_state", as_index=False)
        .agg(
            customers=("customer_unique_id", "count"),
            delayed_customers=("first_is_delayed", "sum"),
            repeat_customers=("is_repeat", "sum"),
            revenue=("total_spend", "sum"),
            avg_review=("first_review_score", "mean"),
        )
        .sort_values("customers", ascending=False)
        .head(10)
    )
    top_states = [
        {
            "state": r["customer_state"],
            "customers": int(r["customers"]),
            "delay_rate_pct": round((r["delayed_customers"] / r["customers"]) * 100.0, 2),
            "retention_rate_pct": round((r["repeat_customers"] / r["customers"]) * 100.0, 2),
            "revenue": round(float(r["revenue"]), 2),
            "avg_review": round(float(r["avg_review"]), 2) if pd.notna(r["avg_review"]) else None,
        }
        for _, r in state_rows.iterrows()
    ]

    return {
        "on_time_vs_delayed": binary,
        "relative_retention_drop_pct": relative_drop,
        "buckets": bucket_rows,
        "top_states": top_states,
    }


def compute_monthly_trends(orders_with_cohort: pd.DataFrame) -> list[dict]:
    """Build monthly order volume, revenue, new/repeat split, and delay rate."""
    df = orders_with_cohort.copy()
    df["is_new_order"] = df["month_offset"] == 0
    df["delayed_known"] = df["is_delayed"].fillna(False).astype(bool)

    grouped = (
        df.groupby("purchase_month", as_index=False)
        .agg(
            orders=("order_id", "nunique"),
            customers=("customer_unique_id", "nunique"),
            new_orders=("is_new_order", "sum"),
            revenue=("payment_value", "sum"),
            delayed_orders=("delayed_known", "sum"),
        )
        .sort_values("purchase_month")
    )

    trends = []
    for _, row in grouped.iterrows():
        orders_cnt = int(row["orders"])
        new_cnt = int(row["new_orders"])
        trends.append(
            {
                "month": str(row["purchase_month"]),
                "orders": orders_cnt,
                "customers": int(row["customers"]),
                "new_orders": new_cnt,
                "repeat_orders": max(orders_cnt - new_cnt, 0),
                "revenue": round(float(row["revenue"]), 2),
                "delay_rate_pct": round((row["delayed_orders"] / orders_cnt) * 100.0, 2)
                if orders_cnt
                else 0.0,
            }
        )
    return trends


def compute_kpis(
    df: pd.DataFrame,
    cust_summary: pd.DataFrame,
    cohort_data: dict,
    sla_data: dict,
    rfm_segments: list[dict],
) -> dict:
    """Summarize headline KPIs for a given slice."""
    delayed_revenue = sla_data["on_time_vs_delayed"]["delayed"]["total_spend"]
    at_risk_rep_rev = sum(
        s["revenue"] for s in rfm_segments if s["segment"] == "At-Risk Repeaters"
    )
    total_cust = int(len(cust_summary))
    repeat_cust = int(cust_summary["is_repeat"].sum())
    return {
        "delivered_orders": int(df["order_id"].nunique()),
        "unique_customers": total_cust,
        "repeat_customers": repeat_cust,
        "repeat_customer_rate_pct": round((repeat_cust / total_cust) * 100.0, 2)
        if total_cust
        else 0.0,
        "total_revenue": round(float(df["payment_value"].sum()), 2),
        "avg_order_value": round(float(df["payment_value"].mean()), 2) if len(df) else 0.0,
        "weighted_m1_retention_pct": cohort_data["weighted_m1_retention_pct"],
        "weighted_m1_dropoff_pct": cohort_data["weighted_m1_dropoff_pct"],
        "sla_relative_drop_pct": sla_data["relative_retention_drop_pct"],
        "delayed_revenue_at_risk": round(delayed_revenue, 2),
        "at_risk_repeater_revenue": round(at_risk_rep_rev, 2),
        "avg_review_score": round(float(df["review_score"].mean()), 2)
        if df["review_score"].notna().any()
        else None,
    }


def build_slice(df: pd.DataFrame, snapshot_dt: pd.Timestamp) -> dict:
    """Compute all dashboard analytics for a filtered order DataFrame."""
    orders_with_cohort, cust_summary = build_customer_summary(df)
    cohort_matrix = compute_cohort_matrix(orders_with_cohort, max_offset=12)
    rfm_segments = compute_rfm_segments(cust_summary, snapshot_dt)
    delivery_sla = compute_delivery_sla(cust_summary)
    monthly_trends = compute_monthly_trends(orders_with_cohort)
    kpis = compute_kpis(df, cust_summary, cohort_matrix, delivery_sla, rfm_segments)

    return {
        "kpis": kpis,
        "cohort_matrix": cohort_matrix,
        "rfm_segments": rfm_segments,
        "delivery_sla": delivery_sla,
        "monthly_trends": monthly_trends,
    }


def build_dashboard_payload(delivered: pd.DataFrame, raw_stats: dict) -> dict:
    """Build the full payload including ALL plus top states and categories."""
    snapshot_dt = delivered["purchase_dt"].max() + pd.Timedelta(days=1)

    top_states = delivered["customer_state"].value_counts().head(10).index.tolist()
    top_categories = (
        delivered[delivered["category"] != "uncategorized"]["category"]
        .value_counts()
        .head(10)
        .index.tolist()
    )

    slices = {"ALL": build_slice(delivered, snapshot_dt)}

    for state in top_states:
        sub = delivered[delivered["customer_state"] == state]
        if len(sub) >= 100:
            slices[f"STATE:{state}"] = build_slice(sub, snapshot_dt)

    for cat in top_categories:
        sub = delivered[delivered["category"] == cat]
        if len(sub) >= 100:
            slices[f"CAT:{cat}"] = build_slice(sub, snapshot_dt)

    return {
        "metadata": {
            "generated_at": pd.Timestamp.now().strftime("%Y-%m-%d %H:%M:%S"),
            "date_min": delivered["purchase_dt"].min().strftime("%Y-%m-%d"),
            "date_max": delivered["purchase_dt"].max().strftime("%Y-%m-%d"),
            "raw_stats": raw_stats,
            "states": [k.split(":", 1)[1] for k in slices if k.startswith("STATE:")],
            "categories": [k.split(":", 1)[1] for k in slices if k.startswith("CAT:")],
        },
        "slices": slices,
    }


def export_outputs(payload: dict) -> None:
    """Write processed JSON files and inject payload into dashboard HTML."""
    PROCESSED_DIR.mkdir(parents=True, exist_ok=True)
    DASHBOARD_DIR.mkdir(parents=True, exist_ok=True)

    all_slice = payload["slices"]["ALL"]
    exports = {
        "summary_kpis.json": {
            "metadata": payload["metadata"],
            "kpis": all_slice["kpis"],
        },
        "cohort_matrix.json": all_slice["cohort_matrix"],
        "rfm_segments.json": all_slice["rfm_segments"],
        "delivery_sla.json": all_slice["delivery_sla"],
        "monthly_trends.json": all_slice["monthly_trends"],
    }
    for filename, data in exports.items():
        with open(PROCESSED_DIR / filename, "w", encoding="utf-8") as f:
            json.dump(data, f, indent=2)

    template = TEMPLATE_PATH.read_text(encoding="utf-8")
    # Escape closing script tags defensively before embedding JSON in HTML.
    payload_json = json.dumps(payload, separators=(",", ":")).replace("</", "<\\/")
    html = template.replace("__DASHBOARD_PAYLOAD__", payload_json)
    out_html = DASHBOARD_DIR / "index.html"
    out_html.write_text(html, encoding="utf-8")


def main() -> None:
    """Run the full aggregation and dashboard generation pipeline."""
    if not RAW_DIR.exists():
        raise FileNotFoundError(f"Raw data directory not found: {RAW_DIR}")
    if not TEMPLATE_PATH.exists():
        raise FileNotFoundError(f"Dashboard template not found: {TEMPLATE_PATH}")

    print("Loading raw Olist CSVs...")
    delivered, raw_stats = load_datasets(RAW_DIR)
    print(f"Loaded {len(delivered):,} delivered orders across {delivered['customer_unique_id'].nunique():,} unique customers.")

    print("Computing cohort, RFM, and SLA slices...")
    payload = build_dashboard_payload(delivered, raw_stats)

    print("Exporting processed JSON and dashboard/index.html...")
    export_outputs(payload)

    kpis = payload["slices"]["ALL"]["kpis"]
    print(f"Done. M1 Drop-off: {kpis['weighted_m1_dropoff_pct']}% | SLA Drop: {kpis['sla_relative_drop_pct']}% | Delayed Spend: R$ {kpis['delayed_revenue_at_risk']:,.2f}")


if __name__ == "__main__":
    main()
