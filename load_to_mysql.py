"""
Fast Ingestion Script: Loads Olist CSVs into MySQL database `ecommerce_retention`
"""

import os
import sys
import getpass
import pandas as pd
import mysql.connector

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DATA_DIR = os.path.join(BASE_DIR, "Data")
SQL_SCHEMA = os.path.join(BASE_DIR, "Sql", "01_create_tables.sql")

def connect_db():
    pwd = os.environ.get("MYSQL_PASSWORD")
    if not pwd:
        pwd = input("Enter MySQL root password: ")
    try:
        conn = mysql.connector.connect(
            host="localhost",
            user="root",
            password=pwd,
            allow_local_infile=True
        )
        return conn
    except mysql.connector.Error as e:
        print(f"❌ Connection failed: {e}")
        sys.exit(1)

def init_tables(conn):
    print("🛠️ Creating tables from 01_create_tables.sql...")
    cursor = conn.cursor()
    with open(SQL_SCHEMA, "r", encoding="utf-8") as f:
        statements = f.read().split(";")
        for stmt in statements:
            stmt = stmt.strip()
            if stmt:
                cursor.execute(stmt)
    conn.commit()
    cursor.close()
    print("✅ Schema created successfully.")

def bulk_insert(conn, df, table_name, columns):
    print(f"⏳ Ingesting {len(df):,} rows into `{table_name}`...")
    cursor = conn.cursor()
    cursor.execute("USE ecommerce_retention;")
    
    placeholders = ", ".join(["%s"] * len(columns))
    col_str = ", ".join(columns)
    sql = f"INSERT INTO {table_name} ({col_str}) VALUES ({placeholders})"
    
    clean_df = df[columns].where(pd.notnull(df[columns]), None)
    records = [tuple(x) for x in clean_df.to_numpy()]
    
    batch = 5000
    for i in range(0, len(records), batch):
        cursor.executemany(sql, records[i:i + batch])
        conn.commit()
    
    cursor.execute(f"SELECT COUNT(*) FROM {table_name};")
    count = cursor.fetchone()[0]
    cursor.close()
    print(f"✅ `{table_name}` ready: {count:,} rows loaded.")

def main():
    print("=" * 60)
    print("🚀 LOADING DATASET INTO MYSQL")
    print("=" * 60)
    
    conn = connect_db()
    init_tables(conn)
    
    # 1. Customers
    print("\n[1/5] Customers...")
    df_c = pd.read_csv(os.path.join(DATA_DIR, "olist_customers_dataset.csv"))
    bulk_insert(conn, df_c, "customers", [
        "customer_id", "customer_unique_id", "customer_zip_code_prefix", "customer_city", "customer_state"
    ])
    
    # 2. Products + Category Translation
    print("\n[2/5] Products...")
    df_p = pd.read_csv(os.path.join(DATA_DIR, "olist_products_dataset.csv"))
    df_t = pd.read_csv(os.path.join(DATA_DIR, "product_category_name_translation.csv"))
    df_p = df_p.merge(df_t, on="product_category_name", how="left")
    bulk_insert(conn, df_p, "products", [
        "product_id", "product_category_name", "product_category_name_english"
    ])
    
    # 3. Orders
    print("\n[3/5] Orders...")
    df_o = pd.read_csv(os.path.join(DATA_DIR, "olist_orders_dataset.csv"))
    for d in ["order_purchase_timestamp", "order_approved_at", "order_delivered_carrier_date", "order_delivered_customer_date", "order_estimated_delivery_date"]:
        df_o[d] = pd.to_datetime(df_o[d]).dt.strftime('%Y-%m-%d %H:%M:%S')
    bulk_insert(conn, df_o, "orders", [
        "order_id", "customer_id", "order_status", "order_purchase_timestamp",
        "order_approved_at", "order_delivered_carrier_date", "order_delivered_customer_date", "order_estimated_delivery_date"
    ])
    
    # 4. Order Items
    print("\n[4/5] Order Items...")
    df_i = pd.read_csv(os.path.join(DATA_DIR, "olist_order_items_dataset.csv"))
    df_i["shipping_limit_date"] = pd.to_datetime(df_i["shipping_limit_date"]).dt.strftime('%Y-%m-%d %H:%M:%S')
    bulk_insert(conn, df_i, "order_items", [
        "order_id", "order_item_id", "product_id", "seller_id", "shipping_limit_date", "price", "freight_value"
    ])
    
    # 5. Payments
    print("\n[5/5] Payments...")
    df_pay = pd.read_csv(os.path.join(DATA_DIR, "olist_order_payments_dataset.csv"))
    bulk_insert(conn, df_pay, "payments", [
        "order_id", "payment_sequential", "payment_type", "payment_installments", "payment_value"
    ])
    
    conn.close()
    print("\n" + "=" * 60)
    print("🎉 SUCCESS! All 5 tables are populated in `ecommerce_retention` database.")
    print("=" * 60)

if __name__ == "__main__":
    main()
