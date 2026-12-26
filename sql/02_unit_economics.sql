-- ============================================================================
-- 02_unit_economics.sql
-- Phase 2 (M2): Order-level P&L, Day vs Night Waterfall, Hour Band x City,
-- Night by Experiment Group, Refund Sensitivities (0%, 22%, 100%), Break-even.
-- Headline formula (approved by user, matches cost_sheet.json as written):
--   Net revenue         = 0.22 * (GMV - discount) + delivery_fee
--   Contribution margin = Net revenue - rider_cost - packaging_cost - night_store_cost
-- Sensitivities:
--   22% refund deduction  = 0.22 * (GMV + refund_gmv - discount) + delivery_fee - costs
--   100% refund deduction = Net revenue + refund_gmv - costs
--   (Note: refund_gmv is negative.)
-- ============================================================================

CREATE OR REPLACE TABLE fact_orders AS
WITH params AS (
    SELECT
        gross_margin_on_goods AS gm_rate,
        packaging_cost_per_order AS pkg_cost,
        night_store_cost_per_store_per_night_inr AS store_night_cost
    FROM raw_cost_sheet
)
SELECT
    d.order_id,
    d.customer_id,
    d.store_id,
    d.rider_id,
    d.city,
    d.created_at_ist,
    d.order_date_ist,
    d.hour_ist,
    CASE
        WHEN d.hour_ist < 4 THEN '00:00-04:00 (Night)'
        WHEN d.hour_ist < 6 THEN '04:00-06:00 (Early AM)'
        WHEN d.hour_ist < 22 THEN '06:00-22:00 (Daytime)'
        ELSE '22:00-24:00 (Late PM)'
    END AS hour_band,
    CASE
        WHEN d.hour_ist < 4 THEN 1
        WHEN d.hour_ist < 6 THEN 2
        WHEN d.hour_ist < 22 THEN 3
        ELSE 4
    END AS hour_band_order,
    d.is_night,
    d.day_night_band,
    d.is_post_launch,
    d.week_num,
    d.store_night_enabled,
    d.experiment_group,
    d.promo_code,
    d.promised_minutes,
    d.delivered_minutes,
    d.is_on_time,
    d.has_refund,
    d.refund_order_id,
    d.refund_created_at_ist,
    d.gmv,
    d.discount,
    (d.gmv - d.discount) AS goods_net_of_discount,
    d.refund_gmv,
    d.net_gmv,
    d.delivery_fee,
    -- Headline net revenue (no refund deduction, per cost_sheet.json as written)
    p.gm_rate * (d.gmv - d.discount) AS goods_margin_headline,
    p.gm_rate * (d.gmv - d.discount) + d.delivery_fee AS net_revenue_headline,
    -- Refund sensitivity net revenues (refund_gmv is negative)
    p.gm_rate * (d.gmv + d.refund_gmv - d.discount) + d.delivery_fee AS net_revenue_sens_22,
    p.gm_rate * (d.gmv - d.discount) + d.delivery_fee + d.refund_gmv AS net_revenue_sens_100,
    -- Costs
    rc.rider_cost_per_order AS rider_cost,
    p.pkg_cost AS packaging_cost,
    CASE
        WHEN d.is_post_launch AND d.is_night AND sn.night_orders > 0
            THEN sn.store_night_cost_inr / sn.night_orders
        ELSE 0.0
    END AS night_store_cost_alloc,
    -- Variable contribution margin (before fixed night store cost)
    (p.gm_rate * (d.gmv - d.discount) + d.delivery_fee)
        - rc.rider_cost_per_order - p.pkg_cost AS cm_pre_store_headline,
    (p.gm_rate * (d.gmv + d.refund_gmv - d.discount) + d.delivery_fee)
        - rc.rider_cost_per_order - p.pkg_cost AS cm_pre_store_sens_22,
    (p.gm_rate * (d.gmv - d.discount) + d.delivery_fee + d.refund_gmv)
        - rc.rider_cost_per_order - p.pkg_cost AS cm_pre_store_sens_100,
    -- Full contribution margin (after allocated night store cost)
    (p.gm_rate * (d.gmv - d.discount) + d.delivery_fee)
        - rc.rider_cost_per_order - p.pkg_cost
        - CASE WHEN d.is_post_launch AND d.is_night AND sn.night_orders > 0
               THEN sn.store_night_cost_inr / sn.night_orders ELSE 0.0 END AS cm_headline,
    (p.gm_rate * (d.gmv + d.refund_gmv - d.discount) + d.delivery_fee)
        - rc.rider_cost_per_order - p.pkg_cost
        - CASE WHEN d.is_post_launch AND d.is_night AND sn.night_orders > 0
               THEN sn.store_night_cost_inr / sn.night_orders ELSE 0.0 END AS cm_sens_22,
    (p.gm_rate * (d.gmv - d.discount) + d.delivery_fee + d.refund_gmv)
        - rc.rider_cost_per_order - p.pkg_cost
        - CASE WHEN d.is_post_launch AND d.is_night AND sn.night_orders > 0
               THEN sn.store_night_cost_inr / sn.night_orders ELSE 0.0 END AS cm_sens_100
FROM clean_delivered_orders d
CROSS JOIN params p
LEFT JOIN raw_cost_rider_by_hour rc
    ON d.hour_ist = rc.hour_ist
LEFT JOIN store_night_calendar sn
    ON d.store_id = sn.store_id
   AND d.order_date_ist = sn.night_date_ist;

-- 1. Post-launch Day vs Night Waterfall (totals + per-order)
--    Night store cost pulled straight from store_night_calendar so zero-order
--    store-nights are ALWAYS included even on arbitrary datasets.
CREATE OR REPLACE TABLE ue_waterfall_day_vs_night AS
WITH band_agg AS (
    SELECT
        day_night_band,
        COUNT(*) AS orders,
        SUM(gmv) AS gmv,
        SUM(discount) AS discount,
        SUM(goods_net_of_discount) AS goods_net_of_discount,
        SUM(goods_margin_headline) AS goods_margin_22pct,
        SUM(delivery_fee) AS delivery_fee,
        SUM(net_revenue_headline) AS net_revenue_headline,
        SUM(rider_cost) AS rider_cost,
        SUM(packaging_cost) AS packaging_cost,
        SUM(cm_pre_store_headline) AS cm_pre_store_headline,
        SUM(refund_gmv) AS refund_gmv,
        SUM(net_revenue_sens_22) AS net_revenue_sens_22,
        SUM(net_revenue_sens_100) AS net_revenue_sens_100
    FROM fact_orders
    WHERE is_post_launch
    GROUP BY day_night_band
),
fixed_store AS (
    SELECT SUM(store_night_cost_inr) AS total_night_store_cost
    FROM store_night_calendar
)
SELECT
    b.day_night_band,
    b.orders,
    ROUND(b.gmv, 2) AS gmv,
    ROUND(b.discount, 2) AS discount,
    ROUND(b.goods_net_of_discount, 2) AS goods_net_of_discount,
    ROUND(b.goods_margin_22pct, 2) AS goods_margin_22pct,
    ROUND(b.delivery_fee, 2) AS delivery_fee,
    ROUND(b.net_revenue_headline, 2) AS net_revenue_headline,
    ROUND(b.rider_cost, 2) AS rider_cost,
    ROUND(b.packaging_cost, 2) AS packaging_cost,
    ROUND(CASE WHEN b.day_night_band = 'night' THEN fs.total_night_store_cost ELSE 0.0 END, 2) AS night_store_cost,
    ROUND(b.cm_pre_store_headline, 2) AS cm_pre_store_headline,
    ROUND(b.cm_pre_store_headline - CASE WHEN b.day_night_band = 'night' THEN fs.total_night_store_cost ELSE 0.0 END, 2) AS cm_headline,
    ROUND(b.refund_gmv, 2) AS refund_gmv,
    ROUND(b.net_revenue_sens_22 - b.rider_cost - b.packaging_cost - CASE WHEN b.day_night_band = 'night' THEN fs.total_night_store_cost ELSE 0.0 END, 2) AS cm_sens_22,
    ROUND(b.net_revenue_sens_100 - b.rider_cost - b.packaging_cost - CASE WHEN b.day_night_band = 'night' THEN fs.total_night_store_cost ELSE 0.0 END, 2) AS cm_sens_100,
    -- Per-order figures
    ROUND(b.gmv / b.orders, 2) AS gmv_per_order,
    ROUND(b.discount / b.orders, 2) AS discount_per_order,
    ROUND(b.goods_margin_22pct / b.orders, 2) AS goods_margin_per_order,
    ROUND(b.delivery_fee / b.orders, 2) AS delivery_fee_per_order,
    ROUND(b.net_revenue_headline / b.orders, 2) AS net_revenue_per_order,
    ROUND(b.rider_cost / b.orders, 2) AS rider_cost_per_order,
    ROUND(b.packaging_cost / b.orders, 2) AS packaging_cost_per_order,
    ROUND((CASE WHEN b.day_night_band = 'night' THEN fs.total_night_store_cost ELSE 0.0 END) / b.orders, 2) AS night_store_cost_per_order,
    ROUND(b.cm_pre_store_headline / b.orders, 2) AS cm_pre_store_per_order,
    ROUND((b.cm_pre_store_headline - CASE WHEN b.day_night_band = 'night' THEN fs.total_night_store_cost ELSE 0.0 END) / b.orders, 2) AS cm_headline_per_order,
    ROUND((b.net_revenue_sens_22 - b.rider_cost - b.packaging_cost - CASE WHEN b.day_night_band = 'night' THEN fs.total_night_store_cost ELSE 0.0 END) / b.orders, 2) AS cm_sens_22_per_order,
    ROUND((b.net_revenue_sens_100 - b.rider_cost - b.packaging_cost - CASE WHEN b.day_night_band = 'night' THEN fs.total_night_store_cost ELSE 0.0 END) / b.orders, 2) AS cm_sens_100_per_order
FROM band_agg b
CROSS JOIN fixed_store fs
ORDER BY CASE WHEN b.day_night_band = 'night' THEN 1 ELSE 2 END;

-- 2. Post-launch Unit Economics by Hour Band x City (includes zero-order store-nights for night)
CREATE OR REPLACE TABLE ue_by_hour_band_city AS
WITH city_store_cost AS (
    SELECT city, SUM(store_night_cost_inr) AS total_night_store_cost, COUNT(*) AS store_nights
    FROM store_night_calendar
    GROUP BY city
),
agg AS (
    SELECT
        hour_band_order,
        hour_band,
        day_night_band,
        city,
        COUNT(*) AS orders,
        SUM(gmv) AS gmv,
        SUM(discount) AS discount,
        SUM(goods_margin_headline) AS goods_margin_22pct,
        SUM(delivery_fee) AS delivery_fee,
        SUM(net_revenue_headline) AS net_revenue_headline,
        SUM(rider_cost) AS rider_cost,
        SUM(packaging_cost) AS packaging_cost,
        SUM(cm_pre_store_headline) AS cm_pre_store_headline,
        SUM(refund_gmv) AS refund_gmv,
        SUM(net_revenue_sens_22) AS net_revenue_sens_22,
        SUM(net_revenue_sens_100) AS net_revenue_sens_100,
        AVG(CASE WHEN is_on_time THEN 1.0 ELSE 0.0 END) * 100.0 AS on_time_pct
    FROM fact_orders
    WHERE is_post_launch
    GROUP BY hour_band_order, hour_band, day_night_band, city
)
SELECT
    a.hour_band_order,
    a.hour_band,
    a.day_night_band,
    a.city,
    a.orders,
    ROUND(a.gmv, 2) AS gmv,
    ROUND(a.gmv / a.orders, 2) AS aov,
    ROUND(a.discount / a.orders, 2) AS discount_per_order,
    ROUND(a.goods_margin_22pct / a.orders, 2) AS goods_margin_per_order,
    ROUND(a.delivery_fee / a.orders, 2) AS delivery_fee_per_order,
    ROUND(a.net_revenue_headline / a.orders, 2) AS net_revenue_per_order,
    ROUND(a.rider_cost / a.orders, 2) AS rider_cost_per_order,
    ROUND(a.packaging_cost / a.orders, 2) AS packaging_cost_per_order,
    ROUND(CASE WHEN a.day_night_band = 'night' THEN csc.total_night_store_cost / a.orders ELSE 0.0 END, 2) AS store_cost_per_order,
    ROUND(CASE WHEN a.day_night_band = 'night' THEN csc.total_night_store_cost ELSE 0.0 END, 2) AS total_store_cost,
    ROUND(a.cm_pre_store_headline / a.orders, 2) AS cm_pre_store_per_order,
    ROUND((a.cm_pre_store_headline - CASE WHEN a.day_night_band = 'night' THEN csc.total_night_store_cost ELSE 0.0 END), 2) AS cm_headline,
    ROUND((a.cm_pre_store_headline - CASE WHEN a.day_night_band = 'night' THEN csc.total_night_store_cost ELSE 0.0 END) / a.orders, 2) AS cm_headline_per_order,
    ROUND((a.net_revenue_sens_22 - a.rider_cost - a.packaging_cost - CASE WHEN a.day_night_band = 'night' THEN csc.total_night_store_cost ELSE 0.0 END) / a.orders, 2) AS cm_sens_22_per_order,
    ROUND((a.net_revenue_sens_100 - a.rider_cost - a.packaging_cost - CASE WHEN a.day_night_band = 'night' THEN csc.total_night_store_cost ELSE 0.0 END) / a.orders, 2) AS cm_sens_100_per_order,
    ROUND((-a.refund_gmv / a.gmv) * 100.0, 2) AS refund_rate_pct,
    ROUND(a.on_time_pct, 2) AS on_time_pct
FROM agg a
LEFT JOIN city_store_cost csc ON a.city = csc.city
ORDER BY a.hour_band_order, a.city;

-- 3. Post-launch Day vs Night by City (compact summary + Q7 ranking)
CREATE OR REPLACE TABLE ue_by_day_night_city AS
WITH city_store_cost AS (
    SELECT city, SUM(store_night_cost_inr) AS total_night_store_cost, COUNT(*) AS store_nights
    FROM store_night_calendar
    GROUP BY city
),
agg AS (
    SELECT
        day_night_band,
        city,
        COUNT(*) AS orders,
        SUM(gmv) AS gmv,
        SUM(discount) AS discount,
        SUM(delivery_fee) AS delivery_fee,
        SUM(net_revenue_headline) AS net_revenue_headline,
        SUM(rider_cost) AS rider_cost,
        SUM(packaging_cost) AS packaging_cost,
        SUM(cm_pre_store_headline) AS cm_pre_store_headline,
        SUM(refund_gmv) AS refund_gmv,
        SUM(net_revenue_sens_22) AS net_revenue_sens_22,
        SUM(net_revenue_sens_100) AS net_revenue_sens_100
    FROM fact_orders
    WHERE is_post_launch
    GROUP BY day_night_band, city
)
SELECT
    a.day_night_band,
    a.city,
    a.orders,
    CASE WHEN a.day_night_band = 'night' THEN csc.store_nights ELSE NULL END AS store_nights,
    CASE WHEN a.day_night_band = 'night' THEN ROUND(a.orders * 1.0 / csc.store_nights, 2) ELSE NULL END AS orders_per_store_night,
    ROUND(a.gmv, 2) AS gmv,
    ROUND(a.gmv / a.orders, 2) AS aov,
    ROUND(a.net_revenue_headline / a.orders, 2) AS net_revenue_per_order,
    ROUND(a.rider_cost / a.orders, 2) AS rider_cost_per_order,
    ROUND(a.packaging_cost / a.orders, 2) AS packaging_cost_per_order,
    ROUND(CASE WHEN a.day_night_band = 'night' THEN csc.total_night_store_cost / a.orders ELSE 0.0 END, 2) AS store_cost_per_order,
    ROUND(a.cm_pre_store_headline / a.orders, 2) AS cm_pre_store_per_order,
    ROUND((a.cm_pre_store_headline - CASE WHEN a.day_night_band = 'night' THEN csc.total_night_store_cost ELSE 0.0 END), 2) AS cm_headline,
    ROUND((a.cm_pre_store_headline - CASE WHEN a.day_night_band = 'night' THEN csc.total_night_store_cost ELSE 0.0 END) / a.orders, 2) AS cm_headline_per_order,
    ROUND((a.net_revenue_sens_22 - a.rider_cost - a.packaging_cost - CASE WHEN a.day_night_band = 'night' THEN csc.total_night_store_cost ELSE 0.0 END) / a.orders, 2) AS cm_sens_22_per_order,
    ROUND((a.net_revenue_sens_100 - a.rider_cost - a.packaging_cost - CASE WHEN a.day_night_band = 'night' THEN csc.total_night_store_cost ELSE 0.0 END) / a.orders, 2) AS cm_sens_100_per_order
FROM agg a
LEFT JOIN city_store_cost csc ON a.city = csc.city
ORDER BY a.day_night_band DESC, cm_headline_per_order ASC;

-- 4. Night margin by individual hour (00:00-04:00 IST)
CREATE OR REPLACE TABLE ue_night_by_hour AS
SELECT
    hour_ist,
    LPAD(CAST(hour_ist AS VARCHAR), 2, '0') || ':00-' || LPAD(CAST(hour_ist + 1 AS VARCHAR), 2, '0') || ':00' AS hour_label,
    COUNT(*) AS orders,
    ROUND(AVG(gmv), 2) AS aov,
    ROUND(AVG(discount), 2) AS discount_per_order,
    ROUND(AVG(delivery_fee), 2) AS delivery_fee_per_order,
    ROUND(AVG(net_revenue_headline), 2) AS net_revenue_per_order,
    ROUND(AVG(rider_cost), 2) AS rider_cost_per_order,
    ROUND(AVG(packaging_cost), 2) AS packaging_cost_per_order,
    ROUND(AVG(night_store_cost_alloc), 2) AS store_cost_alloc_per_order,
    ROUND(AVG(cm_pre_store_headline), 2) AS cm_pre_store_per_order,
    ROUND(SUM(cm_headline), 2) AS cm_headline,
    ROUND(AVG(cm_headline), 2) AS cm_headline_per_order,
    ROUND(AVG(cm_sens_22), 2) AS cm_sens_22_per_order,
    ROUND(AVG(cm_sens_100), 2) AS cm_sens_100_per_order
FROM fact_orders
WHERE is_post_launch AND is_night
GROUP BY hour_ist
ORDER BY hour_ist;

-- 5. Night margin split by experiment group (free_delivery vs control)
--    Each order carries its store-night's pro-rata share of INR 2,300 so total
--    store cost sums to exactly INR 2,060,800. We also report the fee-waiver
--    impact explicitly (actual fee ₹0 vs ₹25).
CREATE OR REPLACE TABLE ue_night_by_experiment_group AS
SELECT
    experiment_group,
    COUNT(*) AS orders,
    ROUND(COUNT(*) * 100.0 / SUM(COUNT(*)) OVER (), 2) AS share_of_night_orders_pct,
    ROUND(SUM(gmv), 2) AS gmv,
    ROUND(AVG(gmv), 2) AS aov,
    ROUND(AVG(discount), 2) AS discount_per_order,
    ROUND(AVG(goods_margin_headline), 2) AS goods_margin_per_order,
    ROUND(AVG(delivery_fee), 2) AS avg_delivery_fee,
    ROUND(SUM(delivery_fee), 2) AS total_delivery_fee,
    ROUND(AVG(net_revenue_headline), 2) AS net_revenue_per_order,
    ROUND(AVG(rider_cost), 2) AS rider_cost_per_order,
    ROUND(AVG(packaging_cost), 2) AS packaging_cost_per_order,
    ROUND(AVG(night_store_cost_alloc), 2) AS store_cost_alloc_per_order,
    ROUND(SUM(night_store_cost_alloc), 2) AS total_store_cost_alloc,
    ROUND(AVG(cm_pre_store_headline), 2) AS cm_pre_store_per_order,
    ROUND(SUM(cm_headline), 2) AS cm_headline,
    ROUND(AVG(cm_headline), 2) AS cm_headline_per_order,
    ROUND(AVG(cm_sens_22), 2) AS cm_sens_22_per_order,
    ROUND(AVG(cm_sens_100), 2) AS cm_sens_100_per_order
FROM fact_orders
WHERE is_post_launch AND is_night
GROUP BY experiment_group
ORDER BY experiment_group;

-- 6. Night break-even analysis: overall, by city, and by experiment group
CREATE OR REPLACE TABLE ue_night_breakeven AS
WITH params AS (
    SELECT night_store_cost_per_store_per_night_inr AS cost_per_store_night
    FROM raw_cost_sheet
),
overall_sn AS (
    SELECT COUNT(*) AS store_nights, SUM(store_night_cost_inr) AS total_store_cost
    FROM store_night_calendar
),
city_sn AS (
    SELECT city, COUNT(*) AS store_nights, SUM(store_night_cost_inr) AS total_store_cost
    FROM store_night_calendar
    GROUP BY city
),
segments AS (
    -- Overall
    SELECT
        1 AS sort_order,
        'Overall' AS segment_type,
        'All Night' AS segment,
        COUNT(*) AS orders,
        osn.store_nights,
        osn.total_store_cost,
        AVG(f.gmv) AS aov,
        AVG(f.delivery_fee) AS avg_delivery_fee,
        SUM(f.cm_pre_store_headline) / COUNT(*) AS cm_pre_store_per_order,
        (SUM(f.cm_pre_store_headline) - osn.total_store_cost) / COUNT(*) AS cm_headline_per_order,
        SUM(f.cm_pre_store_headline) - osn.total_store_cost AS total_cm_headline,
        SUM(f.cm_pre_store_sens_22) / COUNT(*) AS cm_pre_store_sens_22_per_order,
        (SUM(f.cm_pre_store_sens_22) - osn.total_store_cost) / COUNT(*) AS cm_sens_22_per_order
    FROM fact_orders f
    CROSS JOIN overall_sn osn
    WHERE f.is_post_launch AND f.is_night
    GROUP BY osn.store_nights, osn.total_store_cost

    UNION ALL

    -- By city
    SELECT
        2 AS sort_order,
        'City' AS segment_type,
        f.city AS segment,
        COUNT(*) AS orders,
        csn.store_nights,
        csn.total_store_cost,
        AVG(f.gmv),
        AVG(f.delivery_fee),
        SUM(f.cm_pre_store_headline) / COUNT(*),
        (SUM(f.cm_pre_store_headline) - csn.total_store_cost) / COUNT(*),
        SUM(f.cm_pre_store_headline) - csn.total_store_cost,
        SUM(f.cm_pre_store_sens_22) / COUNT(*),
        (SUM(f.cm_pre_store_sens_22) - csn.total_store_cost) / COUNT(*)
    FROM fact_orders f
    JOIN city_sn csn ON f.city = csn.city
    WHERE f.is_post_launch AND f.is_night
    GROUP BY f.city, csn.store_nights, csn.total_store_cost

    UNION ALL

    -- By experiment group (pro-rata store cost per order; orders/store-night shown
    -- as hypothetical 100%-rollout equivalent: total store cost / actual avg store-cost per order!)
    SELECT
        3 AS sort_order,
        'Experiment Group (at same store-night load)' AS segment_type,
        f.experiment_group AS segment,
        COUNT(*) AS orders,
        osn.store_nights,
        SUM(f.night_store_cost_alloc) AS total_store_cost,
        AVG(f.gmv),
        AVG(f.delivery_fee),
        SUM(f.cm_pre_store_headline) / COUNT(*),
        SUM(f.cm_headline) / COUNT(*),
        SUM(f.cm_headline),
        SUM(f.cm_pre_store_sens_22) / COUNT(*),
        SUM(f.cm_sens_22) / COUNT(*)
    FROM fact_orders f
    CROSS JOIN overall_sn osn
    WHERE f.is_post_launch AND f.is_night
    GROUP BY f.experiment_group, osn.store_nights
)
SELECT
    s.segment_type,
    s.segment,
    s.orders,
    ROUND(s.orders * 1.0 / s.store_nights, 2) AS actual_orders_per_store_night,
    ROUND(s.aov, 2) AS aov,
    ROUND(s.avg_delivery_fee, 2) AS current_avg_delivery_fee,
    ROUND(s.cm_pre_store_per_order, 2) AS cm_pre_store_per_order,
    ROUND(s.total_store_cost / s.orders, 2) AS store_cost_per_order,
    ROUND(s.cm_headline_per_order, 2) AS cm_headline_per_order,
    ROUND(s.total_cm_headline, 2) AS total_cm_headline,
    -- Orders/store-night needed to cover INR 2,300/store-night (only feasible if variable CM > 0)
    CASE
        WHEN s.cm_pre_store_per_order > 0
            THEN ROUND(p.cost_per_store_night / s.cm_pre_store_per_order, 2)
        ELSE NULL
    END AS breakeven_orders_per_store_night,
    CASE
        WHEN s.cm_pre_store_per_order > 0
            THEN ROUND((p.cost_per_store_night / s.cm_pre_store_per_order) / (s.orders * 1.0 / s.store_nights), 2)
        ELSE NULL
    END AS breakeven_volume_multiple,
    -- Delivery fee needed at CURRENT volume to reach CM = 0
    ROUND(GREATEST(0.0, -s.cm_headline_per_order), 2) AS extra_fee_needed_inr,
    ROUND(s.avg_delivery_fee - s.cm_headline_per_order, 2) AS breakeven_avg_delivery_fee_inr,
    -- 22% refund sensitivity break-even
    ROUND(s.cm_pre_store_sens_22_per_order, 2) AS cm_pre_store_sens_22_per_order,
    CASE
        WHEN s.cm_pre_store_sens_22_per_order > 0
            THEN ROUND(p.cost_per_store_night / s.cm_pre_store_sens_22_per_order, 2)
        ELSE NULL
    END AS breakeven_orders_sens_22,
    ROUND(s.avg_delivery_fee - s.cm_sens_22_per_order, 2) AS breakeven_fee_sens_22_inr
FROM segments s
CROSS JOIN params p
ORDER BY s.sort_order, s.cm_headline_per_order ASC;

-- 7. Causal Counterfactual: "No Waiver" (all assigned users behave like control,
--    paying INR 25 fee, same fixed store cost INR 2,300/store-night).
--    Scaled per city using city-specific (all_assigned_users / control_assigned_users).
--    Replaces naive pro-rata loss-allocation framing.
CREATE OR REPLACE TABLE ue_night_counterfactual_no_waiver AS
WITH params AS (
    SELECT night_store_cost_per_store_per_night_inr AS cost_per_store_night
    FROM raw_cost_sheet
),
city_users AS (
    SELECT
        c.city,
        COUNT(*) AS all_assigned_users,
        SUM(CASE WHEN e.experiment_group = 'control' THEN 1 ELSE 0 END) AS control_users
    FROM raw_experiment_assignment e
    JOIN raw_customers c ON e.customer_id = c.customer_id
    GROUP BY c.city
),
city_sn AS (
    SELECT city, COUNT(*) AS store_nights, SUM(store_night_cost_inr) AS total_store_cost
    FROM store_night_calendar
    GROUP BY city
),
actual_city AS (
    SELECT
        city,
        COUNT(*) AS actual_orders,
        SUM(cm_pre_store_headline) AS actual_var_cm,
        SUM(cm_pre_store_sens_22) AS actual_var_cm_22
    FROM fact_orders
    WHERE is_post_launch AND is_night
    GROUP BY city
),
ctrl_city AS (
    SELECT
        city,
        COUNT(*) AS ctrl_orders,
        AVG(cm_pre_store_headline) AS ctrl_var_cm_per_order,
        AVG(cm_pre_store_sens_22) AS ctrl_var_cm_22_per_order,
        AVG(delivery_fee) AS ctrl_avg_fee
    FROM fact_orders
    WHERE is_post_launch AND is_night AND experiment_group = 'control'
    GROUP BY city
),
city_cf AS (
    SELECT
        cu.city,
        csn.store_nights,
        csn.total_store_cost,
        cu.all_assigned_users,
        cu.control_users,
        ac.actual_orders,
        ac.actual_var_cm,
        ac.actual_var_cm - csn.total_store_cost AS actual_cm_headline,
        cc.ctrl_orders,
        cc.ctrl_orders * (cu.all_assigned_users * 1.0 / cu.control_users) AS cf_orders,
        cc.ctrl_var_cm_per_order,
        cc.ctrl_var_cm_22_per_order,
        cc.ctrl_avg_fee,
        (cc.ctrl_orders * (cu.all_assigned_users * 1.0 / cu.control_users)) * cc.ctrl_var_cm_per_order AS cf_var_cm,
        (cc.ctrl_orders * (cu.all_assigned_users * 1.0 / cu.control_users)) * cc.ctrl_var_cm_per_order - csn.total_store_cost AS cf_cm_headline,
        (cc.ctrl_orders * (cu.all_assigned_users * 1.0 / cu.control_users)) * cc.ctrl_var_cm_22_per_order - csn.total_store_cost AS cf_cm_sens_22
    FROM city_users cu
    JOIN city_sn csn ON cu.city = csn.city
    JOIN actual_city ac ON cu.city = ac.city
    JOIN ctrl_city cc ON cu.city = cc.city
),
all_cf AS (
    SELECT * FROM city_cf
    UNION ALL
    -- Overall row = sum of city counterfactuals (preserves exact city-mix scaling)
    SELECT
        'ALL CITIES' AS city,
        SUM(store_nights),
        SUM(total_store_cost),
        SUM(all_assigned_users),
        SUM(control_users),
        SUM(actual_orders),
        SUM(actual_var_cm),
        SUM(actual_cm_headline),
        SUM(ctrl_orders),
        SUM(cf_orders),
        SUM(cf_var_cm) / SUM(cf_orders),
        SUM(cf_cm_sens_22 + total_store_cost) / SUM(cf_orders),
        SUM(cf_orders * ctrl_avg_fee) / SUM(cf_orders),
        SUM(cf_var_cm),
        SUM(cf_cm_headline),
        SUM(cf_cm_sens_22)
    FROM city_cf
)
SELECT
    a.city,
    a.actual_orders,
    ROUND(a.actual_orders * 1.0 / a.store_nights, 2) AS actual_ord_per_sn,
    ROUND(a.actual_cm_headline, 2) AS actual_total_cm,
    ROUND(a.actual_cm_headline / a.actual_orders, 2) AS actual_cm_per_order,
    ROUND(a.cf_orders, 1) AS cf_orders_no_waiver,
    ROUND(a.cf_orders / a.store_nights, 2) AS cf_ord_per_sn,
    ROUND(p.cost_per_store_night / a.ctrl_var_cm_per_order, 2) AS be_ord_per_sn_at_25_fee,
    ROUND(a.cf_orders / a.store_nights - p.cost_per_store_night / a.ctrl_var_cm_per_order, 2) AS gap_vs_be_ord_per_sn,
    ROUND(a.ctrl_var_cm_per_order, 2) AS cf_var_cm_per_order,
    ROUND(a.cf_cm_headline, 2) AS cf_total_cm,
    ROUND(a.cf_cm_headline / a.cf_orders, 2) AS cf_cm_per_order,
    ROUND(a.cf_cm_headline - a.actual_cm_headline, 2) AS waiver_removal_gain_inr,
    ROUND(100.0 * (a.actual_cm_headline - a.cf_cm_headline) / a.actual_cm_headline, 2) AS pct_of_actual_loss_caused_by_waiver,
    ROUND(a.cf_cm_sens_22, 2) AS cf_total_cm_sens_22,
    ROUND(a.cf_cm_sens_22 / a.cf_orders, 2) AS cf_cm_per_order_sens_22
FROM all_cf a
CROSS JOIN params p
ORDER BY CASE WHEN a.city = 'ALL CITIES' THEN 0 ELSE 1 END, (a.cf_cm_headline / a.cf_orders) DESC;
