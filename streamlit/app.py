import os
import pandas as pd
import matplotlib.pyplot as plt
import streamlit as st
from sqlalchemy import create_engine, text, URL, inspect

st.set_page_config(page_title="E-commerce Business Dashboard", page_icon="📊", layout="wide")

st.title("E-commerce Business Dashboard")
st.caption("SQL-powered analysis of sales, customers, sellers, delivery, products, and reviews")

DB_HOST = os.getenv("DB_HOST", "localhost")
DB_PORT = int(os.getenv("DB_PORT", "3306"))
DB_NAME = os.getenv("DB_NAME", "olist")
DB_USER = os.getenv("DB_USER", "root")
DB_PASSWORD = os.getenv("DB_PASSWORD", "")

@st.cache_resource
def get_engine(host, port, database, username, password):
    url = URL.create(
        "mysql+pymysql",
        username=username,
        password=password,
        host=host,
        port=port,
        database=database
    )
    return create_engine(url, pool_pre_ping=True)

@st.cache_data(ttl=300)
def load_dashboard_data(_engine):
    order_sql = """
    WITH item_summary AS (
        SELECT
            order_id,
            SUM(price) AS item_revenue,
            SUM(price + freight_value) AS total_order_value,
            SUM(freight_value) AS freight_value,
            COUNT(*) AS item_count,
            COUNT(DISTINCT seller_id) AS seller_count
        FROM olist_order_items_dataset
        GROUP BY order_id
    ),
    payment_summary AS (
        SELECT order_id, SUM(payment_value) AS payment_value
        FROM olist_order_payments_dataset
        GROUP BY order_id
    ),
    review_summary AS (
        SELECT order_id, AVG(review_score) AS average_review_score
        FROM olist_order_reviews_dataset
        GROUP BY order_id
    ),
    customer_summary AS (
    SELECT
        o.customer_id,
        COUNT(DISTINCT o.order_id) AS customer_order_count
    FROM olist_orders_dataset o
    GROUP BY o.customer_id
)
    SELECT
        o.order_id,
        o.customer_id,
        c.customer_city,
        c.customer_state,
        o.order_status,
        o.order_purchase_timestamp,
        o.order_approved_at,
        o.order_delivered_carrier_date,
        o.order_delivered_customer_date,
        o.order_estimated_delivery_date,
        COALESCE(i.item_revenue, 0) AS item_revenue,
        COALESCE(i.total_order_value, 0) AS total_order_value,
        COALESCE(i.freight_value, 0) AS freight_value,
        COALESCE(i.item_count, 0) AS item_count,
        COALESCE(i.seller_count, 0) AS seller_count,
        COALESCE(p.payment_value, 0) AS payment_value,
        r.average_review_score,
        DATEDIFF(o.order_delivered_customer_date, o.order_purchase_timestamp) AS delivery_days,
        DATEDIFF(o.order_delivered_customer_date, o.order_estimated_delivery_date) AS delivery_delay,
        COALESCE(cs.customer_order_count, 0) AS customer_order_count,
        CASE WHEN COALESCE(cs.customer_order_count, 0) > 1 THEN 1 ELSE 0 END AS repeat_customer_indicator
    FROM olist_orders_dataset o
    JOIN olist_customers_dataset c ON c.customer_id = o.customer_id
    LEFT JOIN item_summary i ON i.order_id = o.order_id
    LEFT JOIN payment_summary p ON p.order_id = o.order_id
    LEFT JOIN review_summary r ON r.order_id = o.order_id
    LEFT JOIN customer_summary cs ON cs.customer_id = c.customer_id
    """
    item_sql = """
    SELECT
        oi.order_id,
        oi.order_item_id,
        oi.product_id,
        oi.seller_id,
        oi.shipping_limit_date,
        oi.price,
        oi.freight_value,
        o.order_purchase_timestamp,
        o.order_status,
        c.customer_state,
        s.seller_city,
        s.seller_state,
        p.product_category_name,
        COALESCE(t.product_category_name_english, p.product_category_name) AS category_english,
        p.product_name_lenght,
        p.product_description_lenght,
        p.product_photos_qty,
        p.product_weight_g,
        p.product_length_cm,
        p.product_height_cm,
        p.product_width_cm
    FROM olist_order_items_dataset oi
    JOIN olist_orders_dataset o ON o.order_id = oi.order_id
    LEFT JOIN olist_customers_dataset c ON c.customer_id = o.customer_id
    LEFT JOIN olist_sellers_dataset s ON s.seller_id = oi.seller_id
    LEFT JOIN olist_products_dataset p ON p.product_id = oi.product_id
    LEFT JOIN product_category_name_translation t
        ON t.product_category_name = p.product_category_name
    """
    orders = pd.read_sql(text(order_sql), _engine)
    items = pd.read_sql(text(item_sql), _engine)

    orders["order_purchase_timestamp"] = pd.to_datetime(orders["order_purchase_timestamp"], errors="coerce")
    for col in ["order_approved_at", "order_delivered_carrier_date", "order_delivered_customer_date", "order_estimated_delivery_date"]:
        orders[col] = pd.to_datetime(orders[col], errors="coerce")
    items["order_purchase_timestamp"] = pd.to_datetime(items["order_purchase_timestamp"], errors="coerce")

    customer_metrics = orders.groupby(["customer_id"], as_index=False).agg(
        customer_order_count=("order_id", "nunique"),
        customer_total_spending=("total_order_value", "sum"),
        average_order_value=("total_order_value", "mean"),
        customer_city=("customer_city", "first"),
        customer_state=("customer_state", "first")
    )
    customer_metrics["repeat_customer_indicator"] = (customer_metrics["customer_order_count"] > 1).astype(int)

    seller_metrics = items.groupby("seller_id", as_index=False).agg(
        seller_revenue=("price", "sum"),
        seller_order_count=("order_id", "nunique"),
        seller_city=("seller_city", "first"),
        seller_state=("seller_state", "first"),
        item_count=("order_item_id", "count")
    )

    inspector = inspect(_engine)
    feature_tables = {}
    for table_name in ["order_features", "customer_features", "seller_features"]:
        if inspector.has_table(table_name):
            feature_tables[table_name] = pd.read_sql(text(f"SELECT * FROM `{table_name}` LIMIT 1000"), _engine)

    return orders, items, customer_metrics, seller_metrics, feature_tables

with st.sidebar:
    st.header("Database connection")
    host = st.text_input("Host", DB_HOST)
    port = st.number_input("Port", min_value=1, max_value=65535, value=DB_PORT)
    database = st.text_input("Database", DB_NAME)
    username = st.text_input("Username", DB_USER)
    password = st.text_input("Password", DB_PASSWORD, type="password")
    connect = st.button("Connect / Refresh data", type="primary")

if "connected" not in st.session_state:
    st.session_state.connected = False

if connect:
    st.cache_data.clear()
    st.session_state.connected = True

if not st.session_state.connected:
    st.info("Enter your MySQL connection details in the sidebar and click Connect / Refresh data.")
    st.stop()

try:
    engine = get_engine(host, int(port), database, username, password)
    with engine.connect() as connection:
        connection.execute(text("SELECT 1"))
    orders, items, customer_metrics, seller_metrics, feature_tables = load_dashboard_data(engine)
except Exception as error:
    st.error("Could not connect or load the tables. Check the database details and table names.")
    st.exception(error)
    st.stop()

if orders.empty:
    st.warning("The orders query returned no rows.")
    st.stop()

st.sidebar.header("Dashboard filters")
states = sorted(orders["customer_state"].dropna().unique().tolist())
selected_states = st.sidebar.multiselect("Customer state", states, default=states)

min_date = orders["order_purchase_timestamp"].min()
max_date = orders["order_purchase_timestamp"].max()
if pd.isna(min_date) or pd.isna(max_date):
    st.error("Purchase timestamps are missing or invalid.")
    st.stop()

date_range = st.sidebar.date_input(
    "Purchase date range",
    value=(min_date.date(), max_date.date()),
    min_value=min_date.date(),
    max_value=max_date.date()
)

filtered = orders[orders["customer_state"].isin(selected_states)].copy()
filtered_items = items[items["customer_state"].isin(selected_states)].copy()

if isinstance(date_range, tuple) and len(date_range) == 2:
    start_date, end_date = date_range
    filtered = filtered[
        filtered["order_purchase_timestamp"].dt.date.between(start_date, end_date)
    ]
    filtered_items = filtered_items[
        filtered_items["order_purchase_timestamp"].dt.date.between(start_date, end_date)
    ]

valid_orders = filtered[filtered["order_status"] == "delivered"].copy()
revenue = filtered["item_revenue"].sum()
total_orders = filtered["order_id"].nunique()
total_customers = filtered["customer_id"].nunique()
total_sellers = filtered_items["seller_id"].nunique()
average_order_value = filtered["total_order_value"].mean()
average_review_score = filtered["average_review_score"].mean()

tab1, tab2, tab3, tab4, tab5, tab6, tab7 = st.tabs([
    "Business Overview",
    "Sales Analysis",
    "Customer Analysis",
    "Seller & Product",
    "Delivery Analysis",
    "Customer Experience",
    "Feature Tables"
])

def show_bar(data, x, y, title, xlabel=None, ylabel=None, rotate=35, horizontal=False):
    fig, ax = plt.subplots(figsize=(10, 5))
    if horizontal:
        ax.barh(data[x].astype(str), data[y])
        ax.set_xlabel(ylabel or y)
        ax.set_ylabel(xlabel or x)
    else:
        ax.bar(data[x].astype(str), data[y])
        ax.set_xlabel(xlabel or x)
        ax.set_ylabel(ylabel or y)
        ax.tick_params(axis="x", rotation=rotate)
    ax.set_title(title)
    fig.tight_layout()
    st.pyplot(fig)
    plt.close(fig)

def show_line(data, x, y, title, xlabel=None, ylabel=None):
    fig, ax = plt.subplots(figsize=(10, 5))
    ax.plot(data[x], data[y], marker="o")
    ax.set_title(title)
    ax.set_xlabel(xlabel or x)
    ax.set_ylabel(ylabel or y)
    ax.tick_params(axis="x", rotation=35)
    fig.tight_layout()
    st.pyplot(fig)
    plt.close(fig)

def show_hist(data, column, title, bins=25):
    values = data[column].dropna()
    fig, ax = plt.subplots(figsize=(9, 4))
    ax.hist(values, bins=bins, edgecolor="black")
    ax.set_title(title)
    ax.set_xlabel(column)
    ax.set_ylabel("Frequency")
    fig.tight_layout()
    st.pyplot(fig)
    plt.close(fig)

def show_scatter(data, x, y, title):
    plot_data = data[[x, y]].dropna()
    fig, ax = plt.subplots(figsize=(8, 5))
    ax.scatter(plot_data[x], plot_data[y], alpha=0.35)
    ax.set_title(title)
    ax.set_xlabel(x)
    ax.set_ylabel(y)
    fig.tight_layout()
    st.pyplot(fig)
    plt.close(fig)

with tab1:
    st.subheader("Business Overview")
    c1, c2, c3 = st.columns(3)
    c1.metric("Total Revenue", f"R$ {revenue:,.2f}")
    c2.metric("Total Orders", f"{total_orders:,}")
    c3.metric("Total Customers", f"{total_customers:,}")
    c4, c5, c6 = st.columns(3)
    c4.metric("Total Sellers", f"{total_sellers:,}")
    c5.metric("Average Order Value", f"R$ {average_order_value:,.2f}" if pd.notna(average_order_value) else "N/A")
    c6.metric("Average Review Score", f"{average_review_score:.2f}" if pd.notna(average_review_score) else "N/A")
    monthly = filtered.dropna(subset=["order_purchase_timestamp"]).copy()
    monthly["month"] = monthly["order_purchase_timestamp"].dt.to_period("M").astype(str)
    monthly_revenue = monthly.groupby("month", as_index=False)["item_revenue"].sum()
    show_line(monthly_revenue, "month", "item_revenue", "Monthly Revenue Trend", "Month", "Revenue (R$)")
    st.dataframe(filtered.head(100), use_container_width=True)

with tab2:
    st.subheader("Sales Analysis")
    monthly = filtered.dropna(subset=["order_purchase_timestamp"]).copy()
    monthly["month"] = monthly["order_purchase_timestamp"].dt.to_period("M").astype(str)
    monthly_revenue = monthly.groupby("month", as_index=False)["item_revenue"].sum()
    show_line(monthly_revenue, "month", "item_revenue", "Monthly Revenue", "Month", "Revenue (R$)")

    category_sales = filtered_items.groupby("category_english", as_index=False).agg(
        revenue=("price", "sum"),
        units_sold=("order_item_id", "count")
    ).sort_values("revenue", ascending=False).head(15)
    show_bar(category_sales, "category_english", "revenue", "Top Categories by Revenue", ylabel="Revenue (R$)")

    product_sales = filtered_items.groupby("product_id", as_index=False).agg(
        revenue=("price", "sum"),
        units_sold=("order_item_id", "count")
    ).sort_values("units_sold", ascending=False).head(15)
    show_bar(product_sales, "product_id", "units_sold", "Top 15 Products by Units Sold", ylabel="Units sold")

    location_sales = filtered.groupby("customer_state", as_index=False)["item_revenue"].sum().sort_values("item_revenue", ascending=False)
    show_bar(location_sales, "customer_state", "item_revenue", "Revenue by Customer State", ylabel="Revenue (R$)")

with tab3:
    st.subheader("Customer Analysis")
    state_customers = filtered.groupby("customer_state", as_index=False)["customer_id"].nunique().rename(
        columns={"customer_id": "customers"}
    ).sort_values("customers", ascending=False)
    show_bar(state_customers, "customer_state", "customers", "Customer Distribution by State", ylabel="Customers")

    customer_ids = filtered["customer_id"].dropna().unique()
    customer_view = customer_metrics[customer_metrics["customer_id"].isin(customer_ids)].copy()
    show_hist(customer_view, "customer_total_spending", "Customer Total Spending Distribution")
    show_hist(customer_view, "customer_order_count", "Customer Order Count Distribution", bins=10)

    repeat_counts = customer_view["repeat_customer_indicator"].value_counts().rename_axis("customer_type").reset_index(name="customers")
    repeat_counts["customer_type"] = repeat_counts["customer_type"].map({0: "New / one-time", 1: "Repeat"})
    show_bar(repeat_counts, "customer_type", "customers", "Repeat vs One-time Customers", ylabel="Customers")

    st.write("Top customers by total spending")
    st.dataframe(
        customer_view.sort_values("customer_total_spending", ascending=False).head(20),
        use_container_width=True
    )

with tab4:
    st.subheader("Seller & Product Analysis")
    top_sellers = seller_metrics[seller_metrics["seller_id"].isin(filtered_items["seller_id"].unique())].copy()
    top_sellers = top_sellers.sort_values("seller_revenue", ascending=False).head(15)
    show_bar(top_sellers, "seller_id", "seller_revenue", "Top Sellers by Revenue", ylabel="Revenue (R$)")

    show_bar(
        top_sellers.sort_values("seller_order_count", ascending=False),
        "seller_id",
        "seller_order_count",
        "Top Sellers by Number of Orders",
        ylabel="Orders"
    )

    category_units = filtered_items.groupby("category_english", as_index=False).agg(
        units_sold=("order_item_id", "count"),
        average_price=("price", "mean")
    ).sort_values("units_sold", ascending=False).head(15)
    show_bar(category_units, "category_english", "units_sold", "Category Performance by Units Sold", ylabel="Units sold")
    st.dataframe(top_sellers, use_container_width=True)

with tab5:
    st.subheader("Delivery Analysis")
    delivered = valid_orders.dropna(subset=["delivery_days"])
    avg_delivery = delivered["delivery_days"].mean()
    late = delivered[delivered["delivery_delay"] > 0].shape[0]
    on_time = delivered[delivered["delivery_delay"] <= 0].shape[0]
    a, b, c = st.columns(3)
    a.metric("Average Delivery Days", f"{avg_delivery:.2f}" if pd.notna(avg_delivery) else "N/A")
    b.metric("On-time / Early Orders", f"{on_time:,}")
    c.metric("Delayed Orders", f"{late:,}")

    delivery_counts = pd.DataFrame({
        "delivery_status": ["On-time / Early", "Delayed"],
        "orders": [on_time, late]
    })
    show_bar(delivery_counts, "delivery_status", "orders", "On-time vs Delayed Orders", ylabel="Orders")

    state_delivery = delivered.groupby("customer_state", as_index=False).agg(
        average_delivery_days=("delivery_days", "mean"),
        average_delay_days=("delivery_delay", "mean"),
        orders=("order_id", "nunique")
    ).sort_values("average_delivery_days", ascending=False)
    show_bar(state_delivery, "customer_state", "average_delivery_days", "Average Delivery Days by State", ylabel="Days")

    show_scatter(delivered, "delivery_delay", "average_review_score", "Delivery Delay vs Review Score")
    st.dataframe(state_delivery, use_container_width=True)

with tab6:
    st.subheader("Customer Experience")
    review_data = filtered.dropna(subset=["average_review_score"])
    review_distribution = review_data["average_review_score"].round().value_counts().sort_index()
    fig, ax = plt.subplots(figsize=(8, 4))
    ax.bar(review_distribution.index.astype(str), review_distribution.values)
    ax.set_title("Review Score Distribution")
    ax.set_xlabel("Review Score")
    ax.set_ylabel("Number of Orders")
    fig.tight_layout()
    st.pyplot(fig)
    plt.close(fig)

    category_reviews = filtered_items.merge(
        filtered[["order_id", "average_review_score"]].drop_duplicates("order_id"),
        on="order_id",
        how="left"
    ).groupby("category_english", as_index=False)["average_review_score"].mean().dropna()
    category_reviews = category_reviews.sort_values("average_review_score", ascending=False).head(15)
    show_bar(category_reviews, "category_english", "average_review_score", "Average Review Score by Category", ylabel="Average score")

    show_scatter(delivered, "delivery_days", "average_review_score", "Delivery Days vs Review Score")

with tab7:
    st.subheader("Existing Feature Tables")
    st.caption("These tables are read directly from SQL. The main dashboard also calculates the same business metrics from the source tables to keep the calculations transparent.")
    if feature_tables:
        for table_name, feature_df in feature_tables.items():
            st.markdown(f"**{table_name}**")
            st.write("Columns:", ", ".join(feature_df.columns.astype(str)))
            st.dataframe(feature_df.head(100), use_container_width=True)
    else:
        st.warning("No order_features, customer_features, or seller_features table was found in this database.")

st.sidebar.success("Dashboard loaded")
st.sidebar.caption("Data is cached for 5 minutes. Use Connect / Refresh data after updating SQL tables.")
