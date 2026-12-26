# M2 — Unit Economics (Zippto Night Owl, Post-Launch)

> Generated programmatically by `src/build.py` directly from DuckDB SQL tables (`sql/02_unit_economics.sql`). No hand-typed numbers.
>
> **Headline formula** (approved, per `cost_sheet.json` as written):
> `Net revenue = 22% × (GMV − discount) + delivery fee`
> `Contribution margin = Net revenue − rider cost − packaging (₹7) − night store cost (₹2,300/store-night across all 896 post-launch store-nights)`
>
> **Refund sensitivities** (refund rows are negative GMV linked to original order):
> - `22% refund deduction`: `0.22 × (GMV + refund_gmv − discount) + delivery_fee − costs`
> - `100% refund deduction`: `Net revenue + refund_gmv − costs`

## 1. Day vs Night P&L Waterfall — Post-Launch Totals (INR)

| day_night_band | orders | gmv | discount | goods_net_of_discount | goods_margin_22pct | delivery_fee | net_revenue_headline | rider_cost | packaging_cost | night_store_cost | cm_pre_store_headline | cm_headline | refund_gmv | cm_sens_22 | cm_sens_100 |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| night | 29,343 | 13940154.26 | 318078.94 | 13622075.32 | 2996856.57 | 339,725 | 3336581.57 | 1,701,894 | 205,401 | 2,060,800 | 1429286.57 | -631513.43 | -378998.28 | -714893.05 | -1010511.71 |
| day | 144,383 | 83063651.18 | 1693106.82 | 81370544.36 | 17901519.76 | 2,165,745 | 20067264.76 | 5,026,270 | 1,010,681 | 0 | 14030313.76 | 14030313.76 | -1503782.75 | 13699481.55 | 12526531.01 |

## 2. Day vs Night P&L Waterfall — Per Order (INR)

| day_night_band | orders | gmv_per_order | discount_per_order | goods_margin_per_order | delivery_fee_per_order | net_revenue_per_order | rider_cost_per_order | packaging_cost_per_order | night_store_cost_per_order | cm_pre_store_per_order | cm_headline_per_order | cm_sens_22_per_order | cm_sens_100_per_order |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| night | 29,343 | 475.08 | 10.84 | 102.13 | 11.58 | 113.71 | 58 | 7 | 70.23 | 48.71 | -21.52 | -24.36 | -34.44 |
| day | 144,383 | 575.3 | 11.73 | 123.99 | 15 | 138.99 | 34.81 | 7 | 0 | 97.17 | 97.17 | 94.88 | 86.76 |

## 3. Day vs Night by City (Post-Launch)

| day_night_band | city | orders | store_nights | orders_per_store_night | gmv | aov | net_revenue_per_order | rider_cost_per_order | packaging_cost_per_order | store_cost_per_order | cm_pre_store_per_order | cm_headline | cm_headline_per_order | cm_sens_22_per_order | cm_sens_100_per_order |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| night | Hyderabad | 5,061 | 224 | 22.59 | 2420228.8 | 478.21 | 114.65 | 58 | 7 | 101.8 | 49.65 | -263896.17 | -52.14 | -54.67 | -63.64 |
| night | Gurugram | 5,239 | 224 | 23.39 | 2469618.56 | 471.39 | 112.68 | 58 | 7 | 98.34 | 47.68 | -265379.95 | -50.65 | -53.49 | -63.53 |
| night | Mumbai | 8,973 | 224 | 40.06 | 4243680.65 | 472.94 | 113.01 | 58 | 7 | 57.42 | 48.01 | -84421.58 | -9.41 | -12.34 | -22.73 |
| night | Bengaluru | 10,070 | 224 | 44.96 | 4806626.25 | 477.32 | 114.39 | 58 | 7 | 51.16 | 49.39 | -17815.72 | -1.77 | -4.69 | -15.06 |
| day | Bengaluru | 48,679 | — | — | 27962302.45 | 574.42 | 138.8 | 34.81 | 7 | 0 | 96.98 | 4721095.36 | 96.98 | 94.67 | 86.48 |
| day | Hyderabad | 25,581 | — | — | 14712791.02 | 575.15 | 138.94 | 34.8 | 7 | 0 | 97.14 | 2484849.01 | 97.14 | 94.91 | 87.01 |
| day | Mumbai | 44,353 | — | — | 25506509.35 | 575.08 | 138.96 | 34.82 | 7 | 0 | 97.14 | 4308567.26 | 97.14 | 94.83 | 86.62 |
| day | Gurugram | 25,770 | — | — | 14882048.36 | 577.5 | 139.44 | 34.81 | 7 | 0 | 97.63 | 2515802.12 | 97.63 | 95.35 | 87.27 |

## 4. Hour Band × City Breakdown (Post-Launch)

| hour_band | city | orders | aov | discount_per_order | goods_margin_per_order | delivery_fee_per_order | net_revenue_per_order | rider_cost_per_order | packaging_cost_per_order | store_cost_per_order | cm_pre_store_per_order | cm_headline | cm_headline_per_order | cm_sens_22_per_order | cm_sens_100_per_order | refund_rate_pct | on_time_pct |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 00:00-04:00 (Night) | Bengaluru | 10,070 | 477.32 | 10.74 | 102.65 | 11.75 | 114.39 | 58 | 7 | 51.16 | 49.39 | -17815.72 | -1.77 | -4.69 | -15.06 | 2.78 | 80.26 |
| 00:00-04:00 (Night) | Gurugram | 5,239 | 471.39 | 10.92 | 101.3 | 11.38 | 112.68 | 58 | 7 | 98.34 | 47.68 | -265379.95 | -50.65 | -53.49 | -63.53 | 2.73 | 79.92 |
| 00:00-04:00 (Night) | Hyderabad | 5,061 | 478.21 | 11.08 | 102.77 | 11.89 | 114.65 | 58 | 7 | 101.8 | 49.65 | -263896.17 | -52.14 | -54.67 | -63.64 | 2.4 | 80.08 |
| 00:00-04:00 (Night) | Mumbai | 8,973 | 472.94 | 10.77 | 101.68 | 11.33 | 113.01 | 58 | 7 | 57.42 | 48.01 | -84421.58 | -9.41 | -12.34 | -22.73 | 2.82 | 80.73 |
| 06:00-22:00 (Daytime) | Bengaluru | 43,722 | 574.87 | 11.66 | 123.91 | 15 | 138.91 | 34 | 7 | 0 | 97.91 | 4280655.1 | 97.91 | 95.6 | 87.43 | 1.82 | 66.44 |
| 06:00-22:00 (Daytime) | Gurugram | 23,159 | 577.67 | 11.97 | 124.46 | 15 | 139.46 | 34 | 7 | 0 | 98.46 | 2280125.89 | 98.46 | 96.15 | 87.97 | 1.82 | 65.98 |
| 06:00-22:00 (Daytime) | Hyderabad | 23,025 | 574.43 | 11.81 | 123.78 | 15 | 138.78 | 34 | 7 | 0 | 97.78 | 2251309.39 | 97.78 | 95.55 | 87.64 | 1.76 | 66.73 |
| 06:00-22:00 (Daytime) | Mumbai | 39,821 | 574.83 | 11.6 | 123.91 | 15 | 138.91 | 34 | 7 | 0 | 97.91 | 3898850.87 | 97.91 | 95.62 | 87.52 | 1.81 | 66.73 |
| 22:00-24:00 (Late PM) | Bengaluru | 4,957 | 570.44 | 12.02 | 122.85 | 15 | 137.85 | 42 | 7 | 0 | 88.85 | 440440.26 | 88.85 | 86.48 | 78.07 | 1.89 | 66.61 |
| 22:00-24:00 (Late PM) | Gurugram | 2,611 | 575.9 | 11.07 | 124.26 | 15 | 139.26 | 42 | 7 | 0 | 90.26 | 235676.23 | 90.26 | 88.24 | 81.07 | 1.6 | 68.17 |
| 22:00-24:00 (Late PM) | Hyderabad | 2,556 | 581.59 | 11.73 | 125.37 | 15 | 140.37 | 42 | 7 | 0 | 91.37 | 233539.62 | 91.37 | 89.17 | 81.36 | 1.72 | 67.57 |
| 22:00-24:00 (Late PM) | Mumbai | 4,532 | 577.3 | 11.82 | 124.41 | 15 | 139.41 | 42 | 7 | 0 | 90.41 | 409716.39 | 90.41 | 87.84 | 78.77 | 2.02 | 67.52 |

## 5. Night Unit Economics by Hour (00:00–04:00 IST)

| hour_ist | hour_label | orders | aov | discount_per_order | delivery_fee_per_order | net_revenue_per_order | rider_cost_per_order | packaging_cost_per_order | store_cost_alloc_per_order | cm_pre_store_per_order | cm_headline | cm_headline_per_order | cm_sens_22_per_order | cm_sens_100_per_order |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 0 | 00:00-01:00 | 12,281 | 475.64 | 10.69 | 11.56 | 113.85 | 58 | 7 | 70.09 | 48.85 | -260846.4 | -21.24 | -24.17 | -34.55 |
| 1 | 01:00-02:00 | 8,796 | 473.46 | 10.93 | 11.44 | 113.2 | 58 | 7 | 70.04 | 48.2 | -192128.45 | -21.84 | -24.41 | -33.52 |
| 2 | 02:00-03:00 | 5,303 | 475.11 | 11.02 | 11.83 | 113.93 | 58 | 7 | 70.49 | 48.93 | -114295.3 | -21.55 | -24.32 | -34.12 |
| 3 | 03:00-04:00 | 2,963 | 477.45 | 10.86 | 11.59 | 114.24 | 58 | 7 | 70.92 | 49.24 | -64243.27 | -21.68 | -25.1 | -37.23 |

## 6. Night Unit Economics Split by Experiment Group (Pro-Rata Allocation — NOT Causal!)

| experiment_group | orders | share_of_night_orders_pct | gmv | aov | discount_per_order | goods_margin_per_order | avg_delivery_fee | total_delivery_fee | net_revenue_per_order | rider_cost_per_order | packaging_cost_per_order | store_cost_alloc_per_order | total_store_cost_alloc | cm_pre_store_per_order | cm_headline | cm_headline_per_order | cm_sens_22_per_order | cm_sens_100_per_order |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| control | 13,589 | 46.31 | 6448561.05 | 474.54 | 10.97 | 101.99 | 25 | 339,725 | 126.99 | 58 | 7 | 70.3 | 955309.47 | 61.99 | -112991.48 | -8.31 | -11.17 | -21.29 |
| free_delivery | 15,754 | 53.69 | 7491593.21 | 475.54 | 10.73 | 102.26 | 0 | 0 | 102.26 | 58 | 7 | 70.17 | 1105490.53 | 37.26 | -518521.94 | -32.91 | -35.74 | -45.78 |

> **Important:** The table above allocates fixed store cost pro-rata per order (`₹2,300 / night_orders_that_store_night`) so the two groups sum to `₹2,060,800`. Do **NOT** interpret `free_delivery`'s share of this loss as the causal effect of the waiver — removing the waiver also drops incremental orders that help absorb fixed store cost. See Section 8 for the causal no-waiver counterfactual.

## 7. Night Break-Even Analysis (Orders/Store-Night & Delivery Fee Needed for CM = 0)

| segment_type | segment | orders | actual_orders_per_store_night | aov | current_avg_delivery_fee | cm_pre_store_per_order | store_cost_per_order | cm_headline_per_order | total_cm_headline | breakeven_orders_per_store_night | breakeven_volume_multiple | extra_fee_needed_inr | breakeven_avg_delivery_fee_inr | cm_pre_store_sens_22_per_order | breakeven_orders_sens_22 | breakeven_fee_sens_22_inr |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Overall | All Night | 29,343 | 32.75 | 475.08 | 11.58 | 48.71 | 70.23 | -21.52 | -631513.43 | 47.22 | 1.44 | 21.52 | 33.1 | 45.87 | 50.14 | 35.94 |
| City | Hyderabad | 5,061 | 22.59 | 478.21 | 11.89 | 49.65 | 101.8 | -52.14 | -263896.17 | 46.32 | 2.05 | 52.14 | 64.03 | 47.12 | 48.81 | 66.56 |
| City | Gurugram | 5,239 | 23.39 | 471.39 | 11.38 | 47.68 | 98.34 | -50.65 | -265379.95 | 48.23 | 2.06 | 50.65 | 62.04 | 44.85 | 51.28 | 64.87 |
| City | Mumbai | 8,973 | 40.06 | 472.94 | 11.33 | 48.01 | 57.42 | -9.41 | -84421.58 | 47.91 | 1.2 | 9.41 | 20.74 | 45.08 | 51.02 | 23.67 |
| City | Bengaluru | 10,070 | 44.96 | 477.32 | 11.75 | 49.39 | 51.16 | -1.77 | -17815.72 | 46.57 | 1.04 | 1.77 | 13.51 | 46.47 | 49.49 | 16.44 |
| Experiment Group (at same store-night load) | free_delivery | 15,754 | 17.58 | 475.54 | 0 | 37.26 | 70.17 | -32.91 | -518521.94 | 61.73 | 3.51 | 32.91 | 32.91 | 34.43 | 66.8 | 35.74 |
| Experiment Group (at same store-night load) | control | 13,589 | 15.17 | 474.54 | 25 | 61.99 | 70.3 | -8.31 | -112991.48 | 37.11 | 2.45 | 8.31 | 33.31 | 59.13 | 38.9 | 36.17 |

> Where `cm_pre_store_per_order <= 0`, `breakeven_orders_per_store_night` is shown as `—` (mathematically impossible to break even on volume alone while every additional order loses money before fixed store cost!).

## 8. Causal Counterfactual: "No Waiver" (All Assigned Users Behave Like Control, ₹25 Fee)

| city | actual_orders | actual_ord_per_sn | actual_total_cm | actual_cm_per_order | cf_orders_no_waiver | cf_ord_per_sn | be_ord_per_sn_at_25_fee | gap_vs_be_ord_per_sn | cf_var_cm_per_order | cf_total_cm | cf_cm_per_order | waiver_removal_gain_inr | pct_of_actual_loss_caused_by_waiver | cf_total_cm_sens_22 | cf_cm_per_order_sens_22 |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| ALL CITIES | 29,343 | 32.75 | -631513.43 | -21.52 | 27,309 | 30.48 | 37.11 | -6.63 | 61.99 | -368028.92 | -13.48 | 263484.51 | 41.72 | -446021.36 | -16.33 |
| Bengaluru | 10,070 | 44.96 | -17815.72 | -1.77 | 9552.4 | 42.64 | 37.2 | 5.45 | 61.83 | 75430.2 | 7.9 | 93245.93 | turns profitable | 46640.4 | 4.88 |
| Mumbai | 8,973 | 40.06 | -84421.58 | -9.41 | 8220.5 | 36.7 | 37.14 | -0.44 | 61.93 | -6085.75 | -0.74 | 78335.83 | 92.79 | -30530.25 | -3.71 |
| Hyderabad | 5,061 | 22.59 | -263896.17 | -52.14 | 4809.4 | 21.47 | 36.35 | -14.88 | 63.28 | -210871.1 | -43.85 | 53025.08 | 20.09 | -221347.21 | -46.02 |
| Gurugram | 5,239 | 23.39 | -265379.95 | -50.65 | 4726.7 | 21.1 | 37.66 | -16.56 | 61.08 | -226502.28 | -47.92 | 38877.68 | 14.65 | -240784.3 | -50.94 |

> Scales each city's `control` night orders up to all assigned users in that city (`all_assigned_users / control_assigned_users`), applies `control`'s actual ₹25 fee and variable CM/order, and keeps fixed night store cost unchanged (`₹2,300/store-night`, `₹2,060,800` total). This ignores any daytime spillover/cannibalization — see `reports/experiment_report.md` (Phase 3) for the total Day + Night causal effect.
