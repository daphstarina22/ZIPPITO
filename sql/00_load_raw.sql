-- ============================================================================
-- 00_load_raw.sql
-- Loads all raw CSV / JSON files from data/raw/ into DuckDB raw_* tables.
-- Note: orders.csv is loaded with all_varchar=true so zero silent coercion
-- or timezone mis-parsing can happen before explicit validation in 01_clean.sql.
-- Run with working directory = project root (zippto_night_owl/).
-- ============================================================================

CREATE OR REPLACE TABLE raw_orders AS
SELECT
    row_number() OVER () AS raw_row_num,
    order_id,
    customer_id,
    store_id,
    rider_id,
    city,
    created_at,
    source_system,
    status,
    gmv,
    discount,
    delivery_fee,
    promo_code,
    promised_minutes,
    delivered_minutes,
    is_test
FROM read_csv(
    'data/raw/orders.csv',
    all_varchar = true,
    header = true,
    auto_detect = false,
    columns = {
        'order_id': 'VARCHAR',
        'customer_id': 'VARCHAR',
        'store_id': 'VARCHAR',
        'rider_id': 'VARCHAR',
        'city': 'VARCHAR',
        'created_at': 'VARCHAR',
        'source_system': 'VARCHAR',
        'status': 'VARCHAR',
        'gmv': 'VARCHAR',
        'discount': 'VARCHAR',
        'delivery_fee': 'VARCHAR',
        'promo_code': 'VARCHAR',
        'promised_minutes': 'VARCHAR',
        'delivered_minutes': 'VARCHAR',
        'is_test': 'VARCHAR'
    }
);

CREATE OR REPLACE TABLE raw_customers AS
SELECT
    customer_id,
    TRIM(city) AS city,
    CAST(signup_date AS DATE) AS signup_date
FROM read_csv_auto('data/raw/customers.csv', header = true);

CREATE OR REPLACE TABLE raw_stores AS
SELECT
    store_id,
    TRIM(city) AS city,
    CAST(night_enabled AS BOOLEAN) AS night_enabled
FROM read_csv_auto('data/raw/stores.csv', header = true);

CREATE OR REPLACE TABLE raw_riders AS
SELECT
    rider_id,
    TRIM(city) AS city
FROM read_csv_auto('data/raw/riders.csv', header = true);

CREATE OR REPLACE TABLE raw_experiment_assignment AS
SELECT
    customer_id,
    TRIM(experiment_group) AS experiment_group,
    CAST(assigned_at AS DATE) AS assigned_at
FROM read_csv_auto('data/raw/experiment_assignment.csv', header = true);

CREATE OR REPLACE TABLE raw_cost_rider_by_hour AS
SELECT
    CAST(hour AS INTEGER) AS hour_ist,
    CAST(rider_cost_per_order AS DOUBLE) AS rider_cost_per_order
FROM read_csv_auto('data/raw/cost_rider_by_hour.csv', header = true);

CREATE OR REPLACE TABLE raw_cost_sheet AS
SELECT
    CAST(gross_margin_on_goods AS DOUBLE) AS gross_margin_on_goods,
    CAST(packaging_cost_per_order AS DOUBLE) AS packaging_cost_per_order,
    CAST(night_store_cost_per_store_per_night_inr AS DOUBLE) AS night_store_cost_per_store_per_night_inr,
    notes
FROM read_json_auto('data/raw/cost_sheet.json');
