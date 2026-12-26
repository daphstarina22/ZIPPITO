# M3 — Answers to the 12 Business Questions (Zippto Night Owl)

> Generated programmatically by `src/build.py` from DuckDB SQL views (`sql/03_questions.sql`). Definitions follow `data/raw/questions.md`.

## Summary Answer Table

| q_num | question | answer | sql_query |
| --- | --- | --- | --- |
| 1 | How many delivered orders are there after cleaning (all 16 weeks)? | 316,981 delivered orders | `SELECT COUNT(*) AS delivered_orders FROM clean_delivered_orders;` |
| 2 | What is the net GMV (GMV minus refunds) by city since launch? Rank the cities. | #1 Bengaluru: INR 32,123,771.74; #2 Mumbai: INR 29,164,027.49; #3 Gurugram: INR 17,017,372.66; #4 Hyderabad: INR 16,815,852.52 | `SELECT city, ROUND(SUM(gmv), 2) AS gross_gmv, ROUND(SUM(refund_gmv), 2) AS refund_gmv, ROUND(SUM(net_gmv), 2) AS net_gmv, RANK() OVER (ORDER BY SUM(net_gmv) DESC) AS city_rank FROM clean_delivered_orders WHERE is_post_launch GROUP BY city ORDER BY city_rank;` |
| 3 | What share of orders since launch are night orders (%)? | 16.89% (29,343 / 173,726) | `SELECT SUM(CASE WHEN is_night THEN 1 ELSE 0 END) AS night_orders, COUNT(*) AS total_orders, ROUND(100.0 * SUM(CASE WHEN is_night THEN 1 ELSE 0 END) / COUNT(*), 2) AS night_share_pct FROM clean_delivered_orders WHERE is_post_launch;` |
| 4 | What is the average order value (GMV) of night orders and of day orders since launch? | night: INR 475.08; day: INR 575.30 | `SELECT day_night_band, COUNT(*) AS orders, ROUND(AVG(gmv), 2) AS aov_gmv FROM clean_delivered_orders WHERE is_post_launch GROUP BY day_night_band ORDER BY day_night_band DESC;` |
| 5 | What is the on-time % (delivered within promised minutes) for night and day orders since launch? | night: 80.31%; day: 66.58% | `SELECT day_night_band, SUM(CASE WHEN is_on_time THEN 1 ELSE 0 END) AS on_time_orders, COUNT(*) AS total_orders, ROUND(100.0 * AVG(CASE WHEN is_on_time THEN 1.0 ELSE 0.0 END), 2) AS on_time_pct FROM clean_delivered_orders WHERE is_post_launch GROUP BY day_night_band ORDER BY day_night_band DESC;` |
| 6 | What is the contribution margin per order for night and day orders since launch (headline, no refund deduction; sensitivities in note)? | night: INR -21.52 [sens 22%: -24.36, 100%: -34.44]; day: INR 97.17 [sens 22%: 94.88, 100%: 86.76] | `SELECT day_night_band, orders, cm_headline_per_order, cm_sens_22_per_order, cm_sens_100_per_order FROM ue_waterfall_day_vs_night ORDER BY day_night_band DESC;` |
| 7 | Which city has the most negative contribution margin per night order? | Hyderabad (INR -52.14/order; 22.59 orders/store-night) | `SELECT city, orders, store_nights, orders_per_store_night, cm_headline, cm_headline_per_order FROM ue_by_day_night_city WHERE day_night_band = 'night' ORDER BY cm_headline_per_order ASC;` |
| 8 | What is the night repeat rate: of customers with >=1 night order since launch, what % placed 2+? | 85.72% (7,687 / 8,968) | `WITH cust_night AS (SELECT customer_id, COUNT(*) AS night_orders FROM clean_delivered_orders WHERE is_post_launch AND is_night GROUP BY customer_id) SELECT COUNT(*) AS night_customers, SUM(CASE WHEN night_orders >= 2 THEN 1 ELSE 0 END) AS repeat_customers, ROUND(100.0 * SUM(CASE WHEN night_orders >= 2 THEN 1 ELSE 0 END) / COUNT(*), 2) AS repeat_rate_pct FROM cust_night;` |
| 9 | What is the refund rate (refunded GMV as % of GMV) for night and day orders since launch? | night: 2.72%; day: 1.81% | `SELECT day_night_band, ROUND(SUM(gmv), 2) AS gross_gmv, ROUND(-SUM(refund_gmv), 2) AS refunded_gmv, ROUND(100.0 * (-SUM(refund_gmv)) / SUM(gmv), 2) AS refund_rate_gmv_pct FROM clean_delivered_orders WHERE is_post_launch GROUP BY day_night_band ORDER BY day_night_band DESC;` |
| 10 | How many duplicate order rows did you remove? | 3,702 duplicate rows (all statuses/test; see M1 breakdown) | `SELECT (SELECT COUNT(*) FROM raw_orders) - (SELECT COUNT(*) FROM clean_orders_all) AS duplicate_rows_removed;` |
| 11 | How many raw rows have timestamps stamped in UTC? | 102,224 raw rows | `SELECT COUNT(*) AS raw_utc_rows FROM raw_orders WHERE ENDS_WITH(created_at, 'Z');` |
| 12 | Experiment: night orders per assigned user for free_delivery vs control since launch, and % lift? | free_delivery: 0.7467, control: 0.6501, lift: +14.85% | `WITH user_night AS (SELECT e.customer_id, e.experiment_group, COUNT(d.order_id) AS night_orders FROM raw_experiment_assignment e LEFT JOIN clean_delivered_orders d ON e.customer_id = d.customer_id AND d.is_post_launch AND d.is_night GROUP BY e.customer_id, e.experiment_group), grp AS (SELECT experiment_group, COUNT(*) AS assigned_users, SUM(night_orders) AS total_night_orders, AVG(night_orders) AS night_orders_per_user FROM user_night GROUP BY experiment_group) SELECT experiment_group, assigned_users, total_night_orders, ROUND(night_orders_per_user, 4) AS night_orders_per_user FROM grp ORDER BY experiment_group;` |

## Supporting Detail Tables

### Q2 — Net GMV by City Since Launch (Ranked)
| city | gross_gmv | refund_gmv | net_gmv | city_rank |
| --- | --- | --- | --- | --- |
| Bengaluru | 32768928.7 | -645156.96 | 32123771.74 | 1 |
| Mumbai | 29,750,190 | -586162.51 | 29164027.49 | 2 |
| Gurugram | 17351666.92 | -334294.26 | 17017372.66 | 3 |
| Hyderabad | 17133019.82 | -317167.3 | 16815852.52 | 4 |

### Q6 — Contribution Margin per Order (Headline + Refund Sensitivities)
| day_night_band | orders | cm_headline_per_order | cm_sens_22_per_order | cm_sens_100_per_order |
| --- | --- | --- | --- | --- |
| night | 29,343 | -21.52 | -24.36 | -34.44 |
| day | 144,383 | 97.17 | 94.88 | 86.76 |

### Q7 — Night Contribution Margin per Order by City (Worst First)
| city | orders | store_nights | orders_per_store_night | cm_headline | cm_headline_per_order | cm_sens_22_per_order | cm_sens_100_per_order |
| --- | --- | --- | --- | --- | --- | --- | --- |
| Hyderabad | 5,061 | 224 | 22.59 | -263896.17 | -52.14 | -54.67 | -63.64 |
| Gurugram | 5,239 | 224 | 23.39 | -265379.95 | -50.65 | -53.49 | -63.53 |
| Mumbai | 8,973 | 224 | 40.06 | -84421.58 | -9.41 | -12.34 | -22.73 |
| Bengaluru | 10,070 | 224 | 44.96 | -17815.72 | -1.77 | -4.69 | -15.06 |

### Q9 — Refund Rate (GMV % and Order %)
| day_night_band | gross_gmv | refunded_gmv | refund_rate_gmv_pct | refund_rate_orders_pct |
| --- | --- | --- | --- | --- |
| night | 13940154.26 | 378998.28 | 2.72 | 4.62 |
| day | 83063651.18 | 1503782.75 | 1.81 | 2.99 |

### Q10 — Duplicate Rows Breakdown Note
| duplicate_rows_removed | delivered_non_test_dups_removed |
| --- | --- |
| 3,702 | 3,461 |

> Headline Q10 answer is **3,702** (all duplicate `order_id` rows removed across raw data: 3,461 delivered non-test + 16 delivered test + 101 cancelled non-test + 1 cancelled test + 123 refunded non-test).

### Q12 — Experiment Night Orders per Assigned User (All 42,000 Assigned Users)
| experiment_group | assigned_users | total_night_orders | night_orders_per_user | lift_pct |
| --- | --- | --- | --- | --- |
| control | 20,902 | 13,589 | 0.6501 | 14.85 |
| free_delivery | 21,098 | 15,754 | 0.7467 | 14.85 |
