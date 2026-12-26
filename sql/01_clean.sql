-- ============================================================================
-- 01_clean.sql
-- Phase 1 cleaning, canonicalization, UTC->IST timestamp conversion,
-- deduplication, test-order filtering, refund linkage, and store-night spine.
-- Binding definitions (from data/raw/questions.md):
--   - Night        = 00:00 <= hour_ist < 04:00 (IST); everything else = Day
--   - Since launch = created_at_ist >= '2026-09-28 00:00:00' (Week 9 onwards)
--   - Cleaned data = delivered orders only, duplicates/test/city fixed, IST
--   - Refunds      = negative rows with '-R' suffix linked by base order_id
-- ============================================================================

-- 1. Canonical city lookup table (maps all 13 raw variants -> 4 cities)
CREATE OR REPLACE TABLE stg_city_map AS
SELECT * FROM (
    VALUES
        ('bengaluru', 'Bengaluru'),
        ('bangalore', 'Bengaluru'),
        ('blr',       'Bengaluru'),
        ('mumbai',    'Mumbai'),
        ('bombay',    'Mumbai'),
        ('gurugram',  'Gurugram'),
        ('gurgaon',   'Gurugram'),
        ('hyderabad', 'Hyderabad'),
        ('hyd',       'Hyderabad')
) AS t(city_norm, city_canonical);

-- 2. Parse timestamps to IST wall-clock, standardize cities, cast numerics
CREATE OR REPLACE TABLE stg_orders_parsed AS
SELECT
    o.raw_row_num,
    o.order_id,
    REGEXP_REPLACE(o.order_id, '-R$', '') AS base_order_id,
    ENDS_WITH(o.order_id, '-R') AS is_refund_suffix,
    o.customer_id,
    o.store_id,
    o.rider_id,
    o.city AS raw_city,
    cm.city_canonical AS city,
    o.created_at AS raw_created_at,
    o.source_system,
    ENDS_WITH(o.created_at, 'Z') AS is_utc_timestamp,
    -- Convert legacy_pos UTC ('...Z') explicitly to IST; app strings are already IST
    CASE
        WHEN o.source_system = 'legacy_pos' OR ENDS_WITH(o.created_at, 'Z') THEN
            (strptime(o.created_at, '%Y-%m-%dT%H:%M:%SZ')::TIMESTAMP
             AT TIME ZONE 'UTC' AT TIME ZONE 'Asia/Kolkata')::TIMESTAMP
        ELSE
            strptime(o.created_at, '%Y-%m-%d %H:%M:%S')::TIMESTAMP
    END AS created_at_ist,
    -- Keep naive parsed raw clock hour purely to audit UTC->IST band flips
    CASE
        WHEN ENDS_WITH(o.created_at, 'Z') THEN
            EXTRACT(HOUR FROM strptime(o.created_at, '%Y-%m-%dT%H:%M:%SZ')::TIMESTAMP)::INTEGER
        ELSE
            EXTRACT(HOUR FROM strptime(o.created_at, '%Y-%m-%d %H:%M:%S')::TIMESTAMP)::INTEGER
    END AS raw_clock_hour,
    UPPER(TRIM(o.status)) AS status,
    CAST(o.gmv AS DOUBLE) AS gmv,
    CAST(o.discount AS DOUBLE) AS discount,
    CAST(o.delivery_fee AS DOUBLE) AS delivery_fee,
    NULLIF(TRIM(o.promo_code), '') AS promo_code,
    CAST(o.promised_minutes AS INTEGER) AS promised_minutes,
    CAST(NULLIF(TRIM(o.delivered_minutes), '') AS DOUBLE) AS delivered_minutes,
    CAST(LOWER(TRIM(o.is_test)) = 'true' AS BOOLEAN) AS is_test
FROM raw_orders o
LEFT JOIN stg_city_map cm
    ON LOWER(TRIM(o.city)) = cm.city_norm;

-- Add derived IST time, week (W1 starts Mon 2026-08-03), night flag, post-launch flag
CREATE OR REPLACE TABLE stg_orders_enriched AS
SELECT
    *,
    CAST(created_at_ist AS DATE) AS order_date_ist,
    EXTRACT(HOUR FROM created_at_ist)::INTEGER AS hour_ist,
    (EXTRACT(HOUR FROM created_at_ist)::INTEGER < 4) AS is_night,
    CASE WHEN EXTRACT(HOUR FROM created_at_ist)::INTEGER < 4 THEN 'night' ELSE 'day' END AS day_night_band,
    (created_at_ist >= TIMESTAMP '2026-09-28 00:00:00') AS is_post_launch,
    (DATEDIFF('day', DATE '2026-08-03', CAST(created_at_ist AS DATE)) // 7 + 1)::INTEGER AS week_num,
    (raw_clock_hour < 4) AS raw_clock_is_night
FROM stg_orders_parsed;

-- 3. Deduplicate on order_id (after IST conversion & city canonicalization).
--    Deterministic tie-breaker: prefer 'app' source_system, then earliest raw_row_num.
--    Note: tests verify that 0 business columns differ across dup rows after step 2.
CREATE OR REPLACE TABLE clean_orders_all AS
WITH ranked AS (
    SELECT
        *,
        ROW_NUMBER() OVER (
            PARTITION BY order_id
            ORDER BY
                CASE WHEN source_system = 'app' THEN 0 ELSE 1 END,
                raw_row_num
        ) AS rn,
        COUNT(*) OVER (PARTITION BY order_id) AS raw_dup_group_size
    FROM stg_orders_enriched
)
SELECT * EXCLUDE (rn)
FROM ranked
WHERE rn = 1;

-- 4. Remove test / QA orders (is_test = TRUE / customer_id = 'C_TEST_QA')
CREATE OR REPLACE TABLE clean_orders AS
SELECT *
FROM clean_orders_all
WHERE NOT is_test
  AND customer_id <> 'C_TEST_QA';

-- 5. Clean delivered orders (base analytical grain: 1 row per delivered order)
--    Link each refund row via base_order_id and attribute it to the ORIGINAL order's
--    timestamp, week, city, and day/night band.
CREATE OR REPLACE TABLE clean_refunds AS
SELECT
    r.order_id AS refund_order_id,
    r.base_order_id,
    r.customer_id,
    r.store_id,
    r.rider_id,
    r.city AS refund_city,
    r.created_at_ist AS refund_created_at_ist,
    r.order_date_ist AS refund_date_ist,
    r.hour_ist AS refund_hour_ist,
    r.is_night AS refund_is_night,
    r.is_post_launch AS refund_is_post_launch,
    r.gmv AS refund_gmv,
    r.discount AS refund_discount,
    r.delivery_fee AS refund_delivery_fee,
    -- Original order attributes (binding attribution!)
    orig.created_at_ist AS orig_created_at_ist,
    orig.order_date_ist AS orig_order_date_ist,
    orig.hour_ist AS orig_hour_ist,
    orig.is_night AS orig_is_night,
    orig.day_night_band AS orig_day_night_band,
    orig.is_post_launch AS orig_is_post_launch,
    orig.week_num AS orig_week_num,
    orig.city AS orig_city,
    orig.gmv AS orig_gmv,
    DATEDIFF('minute', orig.created_at_ist, r.created_at_ist) / 60.0 AS refund_lag_hours,
    (-r.gmv) / orig.gmv AS refund_pct_of_orig_gmv
FROM clean_orders r
LEFT JOIN clean_orders orig
    ON r.base_order_id = orig.order_id
   AND orig.status = 'DELIVERED'
WHERE r.status = 'REFUNDED';

CREATE OR REPLACE TABLE clean_delivered_orders AS
SELECT
    o.order_id,
    o.customer_id,
    o.store_id,
    o.rider_id,
    o.city,
    o.created_at_ist,
    o.order_date_ist,
    o.hour_ist,
    o.is_night,
    o.day_night_band,
    o.is_post_launch,
    o.week_num,
    o.source_system,
    o.raw_created_at,
    o.is_utc_timestamp,
    o.raw_city,
    o.gmv,
    o.discount,
    o.delivery_fee,
    o.promo_code,
    o.promised_minutes,
    o.delivered_minutes,
    (o.delivered_minutes <= o.promised_minutes) AS is_on_time,
    s.night_enabled AS store_night_enabled,
    e.experiment_group,
    c.signup_date AS customer_signup_date,
    -- Refund linked on base_order_id (negative value in refund_gmv; 0 if unrefunded)
    (ref.refund_order_id IS NOT NULL) AS has_refund,
    ref.refund_order_id,
    ref.refund_created_at_ist,
    COALESCE(ref.refund_gmv, 0.0) AS refund_gmv,
    o.gmv + COALESCE(ref.refund_gmv, 0.0) AS net_gmv
FROM clean_orders o
LEFT JOIN raw_stores s ON o.store_id = s.store_id
LEFT JOIN raw_experiment_assignment e ON o.customer_id = e.customer_id
LEFT JOIN raw_customers c ON o.customer_id = c.customer_id
LEFT JOIN clean_refunds ref ON o.order_id = ref.base_order_id
WHERE o.status = 'DELIVERED';

-- 6. Cancelled orders (preserved separately for audit, excluded from analytical layer)
CREATE OR REPLACE TABLE clean_cancelled_orders AS
SELECT *
FROM clean_orders
WHERE status = 'CANCELLED';

-- 7. Full post-launch store-night spine (16 night-enabled stores x 56 nights = 896 rows)
--    Includes store-nights with zero delivered orders by design.
CREATE OR REPLACE TABLE store_night_calendar AS
WITH post_launch_dates AS (
    SELECT CAST(d AS DATE) AS night_date_ist
    FROM generate_series(DATE '2026-09-28', DATE '2026-11-22', INTERVAL 1 DAY) AS t(d)
),
night_stores AS (
    SELECT store_id, city
    FROM raw_stores
    WHERE night_enabled = true
),
night_orders_agg AS (
    SELECT
        store_id,
        order_date_ist AS night_date_ist,
        COUNT(*) AS night_orders,
        SUM(gmv) AS night_gmv,
        SUM(net_gmv) AS night_net_gmv
    FROM clean_delivered_orders
    WHERE is_post_launch AND is_night
    GROUP BY store_id, order_date_ist
)
SELECT
    ns.store_id,
    ns.city,
    pd.night_date_ist,
    (DATEDIFF('day', DATE '2026-08-03', pd.night_date_ist) // 7 + 1)::INTEGER AS week_num,
    COALESCE(noa.night_orders, 0) AS night_orders,
    COALESCE(noa.night_gmv, 0.0) AS night_gmv,
    COALESCE(noa.night_net_gmv, 0.0) AS night_net_gmv,
    cs.night_store_cost_per_store_per_night_inr AS store_night_cost_inr,
    (COALESCE(noa.night_orders, 0) = 0) AS is_zero_order_store_night
FROM night_stores ns
CROSS JOIN post_launch_dates pd
CROSS JOIN raw_cost_sheet cs
LEFT JOIN night_orders_agg noa
    ON ns.store_id = noa.store_id
   AND pd.night_date_ist = noa.night_date_ist;

-- 8. Row-count reconciliation waterfall table
CREATE OR REPLACE TABLE dq_audit_waterfall AS
SELECT 1 AS step_order, 'raw_orders (as loaded)' AS step_name,
       COUNT(*) AS row_count, 0 AS rows_removed,
       'All raw CSV rows from data/raw/orders.csv' AS notes
FROM raw_orders
UNION ALL
SELECT 2, 'After deduplication on order_id (clean_orders_all)',
       (SELECT COUNT(*) FROM clean_orders_all),
       (SELECT COUNT(*) FROM raw_orders) - (SELECT COUNT(*) FROM clean_orders_all),
       'Removed duplicate order_id rows (exact + cross-system + city-variant duplicates)'
UNION ALL
SELECT 3, 'After removing test/QA orders (clean_orders)',
       (SELECT COUNT(*) FROM clean_orders),
       (SELECT COUNT(*) FROM clean_orders_all) - (SELECT COUNT(*) FROM clean_orders),
       'Removed is_test=TRUE / customer_id=C_TEST_QA'
UNION ALL
SELECT 4, 'After removing CANCELLED rows',
       (SELECT COUNT(*) FROM clean_orders WHERE status <> 'CANCELLED'),
       (SELECT COUNT(*) FROM clean_cancelled_orders),
       'Excluded status=CANCELLED (retained in clean_cancelled_orders for audit)'
UNION ALL
SELECT 5, 'Separate REFUNDED rows linked by base_order_id',
       (SELECT COUNT(*) FROM clean_delivered_orders),
       (SELECT COUNT(*) FROM clean_refunds),
       'Refund rows joined onto original DELIVERED orders (clean_delivered_orders = 1 row/order)'
ORDER BY step_order;

-- 9. Detailed data quality issues summary table (powers M1 report)
CREATE OR REPLACE TABLE dq_issues_summary AS
SELECT
    'DQ-01' AS issue_id,
    'Mixed UTC & IST timestamps' AS issue,
    (SELECT COUNT(*) FROM stg_orders_parsed WHERE is_utc_timestamp) AS rows_affected,
    'source_system=legacy_pos rows end in Z (UTC). Converted explicitly UTC -> Asia/Kolkata BEFORE hour/date/week logic. '
    || (SELECT COUNT(*) FROM clean_orders WHERE status = 'DELIVERED' AND raw_clock_is_night <> is_night)
    || ' delivered orders flip day/night band if unconverted.' AS fix_and_impact
UNION ALL
SELECT
    'DQ-02',
    'Duplicate order_id rows (exact + cross-system + city variant)',
    (SELECT COUNT(*) FROM raw_orders) - (SELECT COUNT(*) FROM clean_orders_all),
    'Exact-row dedup catches only '
    || (SELECT COUNT(*) - COUNT(DISTINCT (order_id, customer_id, store_id, rider_id, raw_city, raw_created_at, source_system, status, gmv, discount, delivery_fee, promo_code, promised_minutes, delivered_minutes, is_test)) FROM stg_orders_parsed)
    || ' rows; '
    || ((SELECT COUNT(*) FROM raw_orders) - (SELECT COUNT(*) FROM clean_orders_all)
        - (SELECT COUNT(*) - COUNT(DISTINCT (order_id, customer_id, store_id, rider_id, raw_city, raw_created_at, source_system, status, gmv, discount, delivery_fee, promo_code, promised_minutes, delivered_minutes, is_test)) FROM stg_orders_parsed))
    || ' more differ in city spelling and/or UTC vs IST timestamp. Deduped by order_id after standardization (0 business-column conflicts).'
UNION ALL
SELECT
    'DQ-03',
    'Non-canonical city spellings / case / trailing spaces',
    (SELECT COUNT(*) FROM stg_orders_parsed WHERE raw_city <> city),
    (SELECT COUNT(DISTINCT raw_city) FROM stg_orders_parsed) || ' raw city values mapped to 4 canonical cities (Bengaluru, Mumbai, Gurugram, Hyderabad).'
UNION ALL
SELECT
    'DQ-04',
    'Test / QA orders',
    (SELECT COUNT(*) FROM raw_orders WHERE LOWER(TRIM(is_test)) = 'true'),
    'Raw rows with is_test=TRUE (all customer_id=C_TEST_QA, order_id LIKE T%); '
    || (SELECT COUNT(*) FROM clean_orders_all WHERE is_test)
    || ' unique after dedup ('
    || (SELECT COUNT(*) FROM clean_orders_all WHERE is_test AND status = 'DELIVERED')
    || ' DELIVERED, '
    || (SELECT COUNT(*) FROM clean_orders_all WHERE is_test AND status = 'CANCELLED')
    || ' CANCELLED) excluded.'
UNION ALL
SELECT
    'DQ-05',
    'Cancelled orders',
    (SELECT COUNT(*) FROM clean_cancelled_orders),
    'Unique non-test CANCELLED orders (delivered_minutes NULL) excluded from sales/margin/SLA.'
UNION ALL
SELECT
    'DQ-06',
    'Refund rows (-R suffix, negative GMV, +6h lag)',
    (SELECT COUNT(*) FROM clean_refunds),
    'Unique non-test REFUNDED rows (raw='
    || (SELECT COUNT(*) FROM raw_orders WHERE UPPER(TRIM(status)) = 'REFUNDED')
    || ', '
    || ((SELECT COUNT(*) FROM raw_orders WHERE UPPER(TRIM(status)) = 'REFUNDED') - (SELECT COUNT(*) FROM clean_refunds))
    || ' duplicate refund rows removed). All 100% link to a DELIVERED order; '
    || (SELECT COUNT(*) FROM clean_refunds WHERE refund_is_night <> orig_is_night)
    || ' flip day/night band and '
    || (SELECT COUNT(*) FROM clean_refunds WHERE refund_is_post_launch <> orig_is_post_launch)
    || ' flip pre/post-launch if using refund timestamp. Attributed to original order time & band.'
UNION ALL
SELECT
    'DQ-07',
    'Store-night calendar spine (zero-order coverage)',
    (SELECT COUNT(*) FROM store_night_calendar WHERE is_zero_order_store_night),
    'Built full 16 night-enabled stores x 56 post-launch nights = '
    || (SELECT COUNT(*) FROM store_night_calendar)
    || ' store-nights spine so fixed cost (INR 2,300/store-night) covers all store-nights by design.';
