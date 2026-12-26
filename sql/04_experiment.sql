-- ============================================================================
-- 04_experiment.sql
-- Phase 3 (M4): User-level & user-week tables for the night free-delivery
-- experiment. Denominator is ALWAYS all 42,000 assigned users (including
-- users with zero orders), so conversion and per-user effects are unbiased.
-- ============================================================================

-- 1. Fee-waiver compliance check (did treatment get ₹0 night & ₹15 day,
--    and control get ₹25 night & ₹15 day?)
CREATE OR REPLACE TABLE exp_compliance AS
SELECT
    CASE WHEN is_post_launch THEN 'post_launch' ELSE 'pre_launch' END AS period,
    day_night_band,
    experiment_group,
    delivery_fee,
    COUNT(*) AS orders,
    ROUND(100.0 * COUNT(*) / SUM(COUNT(*)) OVER (PARTITION BY is_post_launch, day_night_band, experiment_group), 2) AS pct_within_cell
FROM fact_orders
GROUP BY is_post_launch, day_night_band, experiment_group, delivery_fee
ORDER BY period DESC, day_night_band DESC, experiment_group, delivery_fee;

-- 2. User-level table (EXACTLY 42,000 rows: 1 per assigned user)
--    Contains pre-launch (W1-W8) balance metrics and post-launch (W9-W16)
--    night, day, and TOTAL (day+night) outcomes.
CREATE OR REPLACE TABLE exp_user_metrics AS
WITH fixed_store AS (
    SELECT
        SUM(store_night_cost_inr) AS total_night_store_cost,
        (SELECT COUNT(*) FROM raw_experiment_assignment) AS total_assigned_users
    FROM store_night_calendar
),
user_agg AS (
    SELECT
        customer_id,
        -- Pre-launch (W1-W8, day only)
        SUM(CASE WHEN NOT is_post_launch THEN 1 ELSE 0 END) AS pre_orders,
        SUM(CASE WHEN NOT is_post_launch THEN gmv ELSE 0.0 END) AS pre_gmv,
        SUM(CASE WHEN NOT is_post_launch THEN cm_pre_store_headline ELSE 0.0 END) AS pre_cm_headline,
        SUM(CASE WHEN NOT is_post_launch THEN cm_pre_store_sens_22 ELSE 0.0 END) AS pre_cm_sens_22,
        SUM(CASE WHEN NOT is_post_launch THEN CASE WHEN has_refund THEN 1 ELSE 0 END ELSE 0 END) AS pre_refund_orders,
        SUM(CASE WHEN NOT is_post_launch THEN refund_gmv ELSE 0.0 END) AS pre_refund_gmv,
        SUM(CASE WHEN NOT is_post_launch THEN CASE WHEN is_on_time THEN 1 ELSE 0 END ELSE 0 END) AS pre_on_time_orders,

        -- Post-launch NIGHT (W9-W16, 00:00-04:00 IST)
        SUM(CASE WHEN is_post_launch AND is_night THEN 1 ELSE 0 END) AS post_night_orders,
        SUM(CASE WHEN is_post_launch AND is_night THEN gmv ELSE 0.0 END) AS post_night_gmv,
        SUM(CASE WHEN is_post_launch AND is_night THEN delivery_fee ELSE 0.0 END) AS post_night_fee,
        SUM(CASE WHEN is_post_launch AND is_night THEN discount ELSE 0.0 END) AS post_night_discount,
        SUM(CASE WHEN is_post_launch AND is_night THEN refund_gmv ELSE 0.0 END) AS post_night_refund_gmv,
        SUM(CASE WHEN is_post_launch AND is_night THEN cm_pre_store_headline ELSE 0.0 END) AS post_night_var_cm_headline,
        SUM(CASE WHEN is_post_launch AND is_night THEN cm_pre_store_sens_22 ELSE 0.0 END) AS post_night_var_cm_sens_22,
        SUM(CASE WHEN is_post_launch AND is_night THEN cm_pre_store_sens_100 ELSE 0.0 END) AS post_night_var_cm_sens_100,

        -- Post-launch DAY (W9-W16, 06:00-24:00 IST) — cannibalization / spillover check!
        SUM(CASE WHEN is_post_launch AND NOT is_night THEN 1 ELSE 0 END) AS post_day_orders,
        SUM(CASE WHEN is_post_launch AND NOT is_night THEN gmv ELSE 0.0 END) AS post_day_gmv,
        SUM(CASE WHEN is_post_launch AND NOT is_night THEN cm_pre_store_headline ELSE 0.0 END) AS post_day_var_cm_headline,
        SUM(CASE WHEN is_post_launch AND NOT is_night THEN cm_pre_store_sens_22 ELSE 0.0 END) AS post_day_var_cm_sens_22,
        SUM(CASE WHEN is_post_launch AND NOT is_night THEN cm_pre_store_sens_100 ELSE 0.0 END) AS post_day_var_cm_sens_100,

        -- Post-launch TOTAL (Day + Night)
        SUM(CASE WHEN is_post_launch THEN 1 ELSE 0 END) AS post_total_orders,
        SUM(CASE WHEN is_post_launch THEN gmv ELSE 0.0 END) AS post_total_gmv,
        SUM(CASE WHEN is_post_launch THEN cm_pre_store_headline ELSE 0.0 END) AS post_total_var_cm_headline,
        SUM(CASE WHEN is_post_launch THEN cm_pre_store_sens_22 ELSE 0.0 END) AS post_total_var_cm_sens_22,
        SUM(CASE WHEN is_post_launch THEN cm_pre_store_sens_100 ELSE 0.0 END) AS post_total_var_cm_sens_100
    FROM fact_orders
    GROUP BY customer_id
)
SELECT
    e.customer_id,
    e.experiment_group,
    (e.experiment_group = 'free_delivery')::INTEGER AS is_treatment,
    e.assigned_at,
    c.city,
    c.signup_date,
    DATEDIFF('day', c.signup_date, DATE '2026-09-28') AS tenure_days_at_launch,
    -- Pre-launch
    COALESCE(u.pre_orders, 0) AS pre_orders,
    (COALESCE(u.pre_orders, 0) > 0)::INTEGER AS pre_converted,
    COALESCE(u.pre_gmv, 0.0) AS pre_gmv,
    COALESCE(u.pre_cm_headline, 0.0) AS pre_cm_headline,
    COALESCE(u.pre_cm_sens_22, 0.0) AS pre_cm_sens_22,
    COALESCE(u.pre_refund_orders, 0) AS pre_refund_orders,
    COALESCE(u.pre_refund_gmv, 0.0) AS pre_refund_gmv,
    COALESCE(u.pre_on_time_orders, 0) AS pre_on_time_orders,
    -- Post-launch night
    COALESCE(u.post_night_orders, 0) AS post_night_orders,
    (COALESCE(u.post_night_orders, 0) > 0)::INTEGER AS post_night_converted,
    COALESCE(u.post_night_gmv, 0.0) AS post_night_gmv,
    COALESCE(u.post_night_fee, 0.0) AS post_night_fee,
    COALESCE(u.post_night_discount, 0.0) AS post_night_discount,
    COALESCE(u.post_night_refund_gmv, 0.0) AS post_night_refund_gmv,
    COALESCE(u.post_night_var_cm_headline, 0.0) AS post_night_var_cm_headline,
    COALESCE(u.post_night_var_cm_sens_22, 0.0) AS post_night_var_cm_sens_22,
    COALESCE(u.post_night_var_cm_sens_100, 0.0) AS post_night_var_cm_sens_100,
    -- Fixed store cost spread equally per assigned user (constant across arms)
    fs.total_night_store_cost / fs.total_assigned_users AS fixed_store_cost_per_user,
    COALESCE(u.post_night_var_cm_headline, 0.0) - (fs.total_night_store_cost / fs.total_assigned_users) AS post_night_full_cm_headline,
    -- Post-launch day
    COALESCE(u.post_day_orders, 0) AS post_day_orders,
    (COALESCE(u.post_day_orders, 0) > 0)::INTEGER AS post_day_converted,
    COALESCE(u.post_day_gmv, 0.0) AS post_day_gmv,
    COALESCE(u.post_day_var_cm_headline, 0.0) AS post_day_var_cm_headline,
    COALESCE(u.post_day_var_cm_sens_22, 0.0) AS post_day_var_cm_sens_22,
    COALESCE(u.post_day_var_cm_sens_100, 0.0) AS post_day_var_cm_sens_100,
    -- Post-launch total (day + night)
    COALESCE(u.post_total_orders, 0) AS post_total_orders,
    (COALESCE(u.post_total_orders, 0) > 0)::INTEGER AS post_total_converted,
    COALESCE(u.post_total_gmv, 0.0) AS post_total_gmv,
    COALESCE(u.post_total_var_cm_headline, 0.0) AS post_total_var_cm_headline,
    COALESCE(u.post_total_var_cm_sens_22, 0.0) AS post_total_var_cm_sens_22,
    COALESCE(u.post_total_var_cm_sens_100, 0.0) AS post_total_var_cm_sens_100,
    COALESCE(u.post_total_var_cm_headline, 0.0) - (fs.total_night_store_cost / fs.total_assigned_users) AS post_total_full_cm_headline
FROM raw_experiment_assignment e
JOIN raw_customers c ON e.customer_id = c.customer_id
CROSS JOIN fixed_store fs
LEFT JOIN user_agg u ON e.customer_id = u.customer_id;

-- 3. User-week panel for post-launch Weeks 9-16 (42,000 x 8 = 336,000 rows)
--    Used for weekly novelty-effect / trend checks with zero-order users included.
CREATE OR REPLACE TABLE exp_user_weekly AS
WITH weeks AS (
    SELECT unnest(generate_series(9, 16)) AS week_num
),
wk_agg AS (
    SELECT
        customer_id,
        week_num,
        SUM(CASE WHEN is_night THEN 1 ELSE 0 END) AS night_orders,
        SUM(CASE WHEN is_night THEN gmv ELSE 0.0 END) AS night_gmv,
        SUM(CASE WHEN is_night THEN cm_pre_store_headline ELSE 0.0 END) AS night_var_cm_headline,
        SUM(CASE WHEN NOT is_night THEN 1 ELSE 0 END) AS day_orders,
        SUM(CASE WHEN NOT is_night THEN cm_pre_store_headline ELSE 0.0 END) AS day_var_cm_headline,
        COUNT(*) AS total_orders,
        SUM(cm_pre_store_headline) AS total_var_cm_headline
    FROM fact_orders
    WHERE is_post_launch
    GROUP BY customer_id, week_num
)
SELECT
    e.customer_id,
    e.experiment_group,
    (e.experiment_group = 'free_delivery')::INTEGER AS is_treatment,
    w.week_num,
    COALESCE(a.night_orders, 0) AS night_orders,
    (COALESCE(a.night_orders, 0) > 0)::INTEGER AS night_converted,
    COALESCE(a.night_gmv, 0.0) AS night_gmv,
    COALESCE(a.night_var_cm_headline, 0.0) AS night_var_cm_headline,
    COALESCE(a.day_orders, 0) AS day_orders,
    COALESCE(a.day_var_cm_headline, 0.0) AS day_var_cm_headline,
    COALESCE(a.total_orders, 0) AS total_orders,
    COALESCE(a.total_var_cm_headline, 0.0) AS total_var_cm_headline
FROM raw_experiment_assignment e
CROSS JOIN weeks w
LEFT JOIN wk_agg a
    ON e.customer_id = a.customer_id
   AND w.week_num = a.week_num;

-- 4. Summary table by city & experiment group (post-launch)
CREATE OR REPLACE TABLE exp_city_summary AS
SELECT
    city,
    experiment_group,
    COUNT(*) AS assigned_users,
    SUM(post_night_converted) AS night_buyers,
    ROUND(100.0 * AVG(post_night_converted), 2) AS night_conv_pct,
    SUM(post_night_orders) AS night_orders,
    ROUND(AVG(post_night_orders), 4) AS night_orders_per_user,
    ROUND(AVG(post_day_orders), 4) AS day_orders_per_user,
    ROUND(AVG(post_total_orders), 4) AS total_orders_per_user,
    ROUND(AVG(post_night_var_cm_headline), 2) AS night_var_cm_per_user,
    ROUND(AVG(post_total_var_cm_headline), 2) AS total_var_cm_per_user
FROM exp_user_metrics
GROUP BY city, experiment_group
ORDER BY city, experiment_group;
