-- ============================================================================
-- 03_questions.sql
-- Phase 2 (M3): Exact DuckDB SQL answers for all 12 binding questions in
-- data/raw/questions.md, stored in individual views (q01_..q12_) and a single
-- consolidated answer table (`questions_answers`) containing the exact query.
-- ============================================================================

CREATE OR REPLACE VIEW q01_delivered_orders AS
SELECT COUNT(*) AS delivered_orders
FROM clean_delivered_orders;

CREATE OR REPLACE VIEW q02_net_gmv_by_city AS
SELECT
    city,
    ROUND(SUM(gmv), 2) AS gross_gmv,
    ROUND(SUM(refund_gmv), 2) AS refund_gmv,
    ROUND(SUM(net_gmv), 2) AS net_gmv,
    RANK() OVER (ORDER BY SUM(net_gmv) DESC) AS city_rank
FROM clean_delivered_orders
WHERE is_post_launch
GROUP BY city
ORDER BY city_rank;

CREATE OR REPLACE VIEW q03_night_share AS
SELECT
    SUM(CASE WHEN is_night THEN 1 ELSE 0 END) AS night_orders,
    COUNT(*) AS total_orders,
    ROUND(100.0 * SUM(CASE WHEN is_night THEN 1 ELSE 0 END) / COUNT(*), 2) AS night_share_pct
FROM clean_delivered_orders
WHERE is_post_launch;

CREATE OR REPLACE VIEW q04_aov_night_day AS
SELECT
    day_night_band,
    COUNT(*) AS orders,
    ROUND(AVG(gmv), 2) AS aov_gmv,
    ROUND(AVG(net_gmv), 2) AS aov_net_gmv
FROM clean_delivered_orders
WHERE is_post_launch
GROUP BY day_night_band
ORDER BY day_night_band DESC;

CREATE OR REPLACE VIEW q05_ontime_pct AS
SELECT
    day_night_band,
    SUM(CASE WHEN is_on_time THEN 1 ELSE 0 END) AS on_time_orders,
    COUNT(*) AS total_orders,
    ROUND(100.0 * AVG(CASE WHEN is_on_time THEN 1.0 ELSE 0.0 END), 2) AS on_time_pct
FROM clean_delivered_orders
WHERE is_post_launch
GROUP BY day_night_band
ORDER BY day_night_band DESC;

CREATE OR REPLACE VIEW q06_cm_per_order AS
SELECT
    day_night_band,
    orders,
    cm_headline_per_order,
    cm_sens_22_per_order,
    cm_sens_100_per_order
FROM ue_waterfall_day_vs_night
ORDER BY day_night_band DESC;

CREATE OR REPLACE VIEW q07_worst_city_night_cm AS
SELECT
    city,
    orders,
    store_nights,
    orders_per_store_night,
    cm_headline,
    cm_headline_per_order,
    cm_sens_22_per_order,
    cm_sens_100_per_order
FROM ue_by_day_night_city
WHERE day_night_band = 'night'
ORDER BY cm_headline_per_order ASC;

CREATE OR REPLACE VIEW q08_night_repeat_rate AS
WITH cust_night AS (
    SELECT customer_id, COUNT(*) AS night_orders
    FROM clean_delivered_orders
    WHERE is_post_launch AND is_night
    GROUP BY customer_id
)
SELECT
    COUNT(*) AS night_customers,
    SUM(CASE WHEN night_orders >= 2 THEN 1 ELSE 0 END) AS repeat_customers,
    ROUND(100.0 * SUM(CASE WHEN night_orders >= 2 THEN 1 ELSE 0 END) / COUNT(*), 2) AS repeat_rate_pct
FROM cust_night;

CREATE OR REPLACE VIEW q09_refund_rate AS
SELECT
    day_night_band,
    ROUND(SUM(gmv), 2) AS gross_gmv,
    ROUND(-SUM(refund_gmv), 2) AS refunded_gmv,
    ROUND(100.0 * (-SUM(refund_gmv)) / SUM(gmv), 2) AS refund_rate_gmv_pct,
    ROUND(100.0 * AVG(CASE WHEN has_refund THEN 1.0 ELSE 0.0 END), 2) AS refund_rate_orders_pct
FROM clean_delivered_orders
WHERE is_post_launch
GROUP BY day_night_band
ORDER BY day_night_band DESC;

CREATE OR REPLACE VIEW q10_duplicate_rows_removed AS
SELECT
    (SELECT COUNT(*) FROM raw_orders) - (SELECT COUNT(*) FROM clean_orders_all) AS duplicate_rows_removed,
    (SELECT COUNT(*) FROM raw_orders WHERE status = 'DELIVERED' AND LOWER(TRIM(is_test)) = 'false')
        - (SELECT COUNT(*) FROM clean_delivered_orders) AS delivered_non_test_dups_removed;

CREATE OR REPLACE VIEW q11_utc_raw_rows AS
SELECT
    COUNT(*) AS raw_utc_rows,
    SUM(CASE WHEN source_system = 'legacy_pos' THEN 1 ELSE 0 END) AS legacy_pos_raw_rows
FROM raw_orders
WHERE ENDS_WITH(created_at, 'Z');

CREATE OR REPLACE VIEW q12_exp_night_orders_per_user AS
WITH user_night AS (
    SELECT
        e.customer_id,
        e.experiment_group,
        COUNT(d.order_id) AS night_orders
    FROM raw_experiment_assignment e
    LEFT JOIN clean_delivered_orders d
        ON e.customer_id = d.customer_id
       AND d.is_post_launch
       AND d.is_night
    GROUP BY e.customer_id, e.experiment_group
),
grp AS (
    SELECT
        experiment_group,
        COUNT(*) AS assigned_users,
        SUM(night_orders) AS total_night_orders,
        AVG(night_orders) AS night_orders_per_user
    FROM user_night
    GROUP BY experiment_group
)
SELECT
    experiment_group,
    assigned_users,
    total_night_orders,
    ROUND(night_orders_per_user, 4) AS night_orders_per_user,
    ROUND(100.0 * (
        MAX(CASE WHEN experiment_group = 'free_delivery' THEN night_orders_per_user END) OVER ()
        / MAX(CASE WHEN experiment_group = 'control' THEN night_orders_per_user END) OVER () - 1.0
    ), 2) AS lift_pct
FROM grp
ORDER BY experiment_group;

-- Consolidated M3 answer table (answers read dynamically from the views above)
CREATE OR REPLACE TABLE questions_answers AS
SELECT
    1 AS q_num,
    'How many delivered orders are there after cleaning (all 16 weeks)?' AS question,
    PRINTF('%,d', (SELECT delivered_orders FROM q01_delivered_orders)) || ' delivered orders' AS answer,
    'SELECT COUNT(*) AS delivered_orders FROM clean_delivered_orders;' AS sql_query
UNION ALL
SELECT
    2,
    'What is the net GMV (GMV minus refunds) by city since launch? Rank the cities.',
    (SELECT STRING_AGG('#' || city_rank || ' ' || city || ': INR ' || PRINTF('%,.2f', net_gmv), '; ' ORDER BY city_rank) FROM q02_net_gmv_by_city),
    'SELECT city, ROUND(SUM(gmv), 2) AS gross_gmv, ROUND(SUM(refund_gmv), 2) AS refund_gmv, ROUND(SUM(net_gmv), 2) AS net_gmv, RANK() OVER (ORDER BY SUM(net_gmv) DESC) AS city_rank FROM clean_delivered_orders WHERE is_post_launch GROUP BY city ORDER BY city_rank;'
UNION ALL
SELECT
    3,
    'What share of orders since launch are night orders (%)?',
    PRINTF('%.2f%%', (SELECT night_share_pct FROM q03_night_share))
    || ' (' || PRINTF('%,d', (SELECT night_orders FROM q03_night_share))
    || ' / ' || PRINTF('%,d', (SELECT total_orders FROM q03_night_share)) || ')',
    'SELECT SUM(CASE WHEN is_night THEN 1 ELSE 0 END) AS night_orders, COUNT(*) AS total_orders, ROUND(100.0 * SUM(CASE WHEN is_night THEN 1 ELSE 0 END) / COUNT(*), 2) AS night_share_pct FROM clean_delivered_orders WHERE is_post_launch;'
UNION ALL
SELECT
    4,
    'What is the average order value (GMV) of night orders and of day orders since launch?',
    (SELECT STRING_AGG(day_night_band || ': INR ' || PRINTF('%.2f', aov_gmv), '; ' ORDER BY day_night_band DESC) FROM q04_aov_night_day),
    'SELECT day_night_band, COUNT(*) AS orders, ROUND(AVG(gmv), 2) AS aov_gmv FROM clean_delivered_orders WHERE is_post_launch GROUP BY day_night_band ORDER BY day_night_band DESC;'
UNION ALL
SELECT
    5,
    'What is the on-time % (delivered within promised minutes) for night and day orders since launch?',
    (SELECT STRING_AGG(day_night_band || ': ' || PRINTF('%.2f%%', on_time_pct), '; ' ORDER BY day_night_band DESC) FROM q05_ontime_pct),
    'SELECT day_night_band, SUM(CASE WHEN is_on_time THEN 1 ELSE 0 END) AS on_time_orders, COUNT(*) AS total_orders, ROUND(100.0 * AVG(CASE WHEN is_on_time THEN 1.0 ELSE 0.0 END), 2) AS on_time_pct FROM clean_delivered_orders WHERE is_post_launch GROUP BY day_night_band ORDER BY day_night_band DESC;'
UNION ALL
SELECT
    6,
    'What is the contribution margin per order for night and day orders since launch (headline, no refund deduction; sensitivities in note)?',
    (SELECT STRING_AGG(
        day_night_band || ': INR ' || PRINTF('%.2f', cm_headline_per_order)
        || ' [sens 22%: ' || PRINTF('%.2f', cm_sens_22_per_order)
        || ', 100%: ' || PRINTF('%.2f', cm_sens_100_per_order) || ']',
        '; ' ORDER BY day_night_band DESC
    ) FROM q06_cm_per_order),
    'SELECT day_night_band, orders, cm_headline_per_order, cm_sens_22_per_order, cm_sens_100_per_order FROM ue_waterfall_day_vs_night ORDER BY day_night_band DESC;'
UNION ALL
SELECT
    7,
    'Which city has the most negative contribution margin per night order?',
    (SELECT city || ' (INR ' || PRINTF('%.2f', cm_headline_per_order) || '/order; ' || PRINTF('%.2f', orders_per_store_night) || ' orders/store-night)' FROM q07_worst_city_night_cm LIMIT 1),
    'SELECT city, orders, store_nights, orders_per_store_night, cm_headline, cm_headline_per_order FROM ue_by_day_night_city WHERE day_night_band = ''night'' ORDER BY cm_headline_per_order ASC;'
UNION ALL
SELECT
    8,
    'What is the night repeat rate: of customers with >=1 night order since launch, what % placed 2+?',
    PRINTF('%.2f%%', (SELECT repeat_rate_pct FROM q08_night_repeat_rate))
    || ' (' || PRINTF('%,d', (SELECT repeat_customers FROM q08_night_repeat_rate))
    || ' / ' || PRINTF('%,d', (SELECT night_customers FROM q08_night_repeat_rate)) || ')',
    'WITH cust_night AS (SELECT customer_id, COUNT(*) AS night_orders FROM clean_delivered_orders WHERE is_post_launch AND is_night GROUP BY customer_id) SELECT COUNT(*) AS night_customers, SUM(CASE WHEN night_orders >= 2 THEN 1 ELSE 0 END) AS repeat_customers, ROUND(100.0 * SUM(CASE WHEN night_orders >= 2 THEN 1 ELSE 0 END) / COUNT(*), 2) AS repeat_rate_pct FROM cust_night;'
UNION ALL
SELECT
    9,
    'What is the refund rate (refunded GMV as % of GMV) for night and day orders since launch?',
    (SELECT STRING_AGG(day_night_band || ': ' || PRINTF('%.2f%%', refund_rate_gmv_pct), '; ' ORDER BY day_night_band DESC) FROM q09_refund_rate),
    'SELECT day_night_band, ROUND(SUM(gmv), 2) AS gross_gmv, ROUND(-SUM(refund_gmv), 2) AS refunded_gmv, ROUND(100.0 * (-SUM(refund_gmv)) / SUM(gmv), 2) AS refund_rate_gmv_pct FROM clean_delivered_orders WHERE is_post_launch GROUP BY day_night_band ORDER BY day_night_band DESC;'
UNION ALL
SELECT
    10,
    'How many duplicate order rows did you remove?',
    PRINTF('%,d', (SELECT duplicate_rows_removed FROM q10_duplicate_rows_removed))
    || ' duplicate rows (all statuses/test; see M1 breakdown)',
    'SELECT (SELECT COUNT(*) FROM raw_orders) - (SELECT COUNT(*) FROM clean_orders_all) AS duplicate_rows_removed;'
UNION ALL
SELECT
    11,
    'How many raw rows have timestamps stamped in UTC?',
    PRINTF('%,d', (SELECT raw_utc_rows FROM q11_utc_raw_rows)) || ' raw rows',
    'SELECT COUNT(*) AS raw_utc_rows FROM raw_orders WHERE ENDS_WITH(created_at, ''Z'');'
UNION ALL
SELECT
    12,
    'Experiment: night orders per assigned user for free_delivery vs control since launch, and % lift?',
    'free_delivery: ' || (SELECT PRINTF('%.4f', night_orders_per_user) FROM q12_exp_night_orders_per_user WHERE experiment_group = 'free_delivery')
    || ', control: ' || (SELECT PRINTF('%.4f', night_orders_per_user) FROM q12_exp_night_orders_per_user WHERE experiment_group = 'control')
    || ', lift: +' || (SELECT PRINTF('%.2f%%', lift_pct) FROM q12_exp_night_orders_per_user LIMIT 1),
    'WITH user_night AS (SELECT e.customer_id, e.experiment_group, COUNT(d.order_id) AS night_orders FROM raw_experiment_assignment e LEFT JOIN clean_delivered_orders d ON e.customer_id = d.customer_id AND d.is_post_launch AND d.is_night GROUP BY e.customer_id, e.experiment_group), grp AS (SELECT experiment_group, COUNT(*) AS assigned_users, SUM(night_orders) AS total_night_orders, AVG(night_orders) AS night_orders_per_user FROM user_night GROUP BY experiment_group) SELECT experiment_group, assigned_users, total_night_orders, ROUND(night_orders_per_user, 4) AS night_orders_per_user FROM grp ORDER BY experiment_group;'
ORDER BY q_num;
