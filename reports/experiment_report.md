# M4 — Night Free-Delivery Experiment Report (Zippto Night Owl)

> Generated programmatically by `src/analyze_experiment.py` from DuckDB tables (`sql/04_experiment.sql`).
> **Denominator:** ALL **42,000** assigned users (`free_delivery`: **21,098**, `control`: **20,902**), including users with zero orders.

> [!IMPORTANT]
> **Critical scope limitation — what this experiment CANNOT tell us:**
> Both `free_delivery` and `control` had access to **night delivery (`00:00–04:00 IST`)**.
> Therefore, this A/B test isolates the causal effect of the **₹25 night delivery fee waiver** — it does **NOT** test whether launching night delivery itself builds a habit or adds net-new orders vs daytime. Likewise, the **85.72% night repeat rate** shows night buyers come back, **not** that those night orders are incremental over daytime orders.

## 1. Randomisation & Fee-Waiver Compliance Checks

### Sample Ratio Mismatch (SRM) & City Balance
- **Assignment split:** `free_delivery` = **21,098** (50.23%), `control` = **20,902** (49.77%) vs expected 50/50.
  - Chi-square = `0.9147`, **p = `0.3389`** (PASS — no SRM).
- **City balance:** Chi-square = `2.4062` (df = 3), **p = `0.4925`** (PASS).

| city | control | free_delivery | free_delivery_pct |
| --- | --- | --- | --- |
| Bengaluru | 7,119 | 7,255 | 50.47 |
| Gurugram | 3,798 | 3,729 | 49.54 |
| Hyderabad | 3,731 | 3,727 | 49.97 |
| Mumbai | 6,254 | 6,387 | 50.53 |

### Pre-Launch Balance Checks (Weeks 1–8, before 28 Sep 2026)
| metric | control_mean | treatment_mean | abs_diff | ci95_low | ci95_high | p_value | significant_5pct | note |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Tenure at launch (days) | 256.57 | 253.62 | -2.9516 | -5.1614 | -0.7419 | 0.0088 | True | All assigned users |
| Pre-launch conversion rate (W1-W8) | 0.8577 | 0.8682 | 0.0105 | 0.0039 | 0.0171 | 0.0017 | True | All assigned users |
| Pre-launch orders / user (W1-W8) | 3.4141 | 3.4076 | -0.0065 | -0.0648 | 0.0517 | 0.8257 | False | All assigned users |
| Pre-launch GMV / user (W1-W8) | 1,972.91 | 1,961.78 | -11.13 | -46.19 | 23.93 | 0.5337 | False | All assigned users |
| Pre-launch CM / user (W1-W8) | 333.57 | 331.40 | -2.1710 | -8.2574 | 3.9154 | 0.4845 | False | All assigned users |
| Pre-launch refund orders / user | 0.1021 | 0.1039 | 0.0018 | -0.0045 | 0.0081 | 0.5763 | False | All assigned users |
| Pre-launch order AOV (order-level) | 577.87 | 575.71 | -2.1560 | -5.0054 | 0.6934 | 0.1381 | False | All pre-launch orders |
| Pre-launch order refund rate | 0.0299 | 0.0305 | 0.0006 | -0.0012 | 0.0024 | 0.5172 | False | All pre-launch orders |
| Pre-launch order on-time rate | 0.6673 | 0.6630 | -0.0043 | -0.0092 | 0.0005 | 0.0815 | False | All pre-launch orders |

### Fee-Waiver Compliance (100% Check)
| period | day_night_band | experiment_group | delivery_fee | orders | pct_within_cell |
| --- | --- | --- | --- | --- | --- |
| pre_launch | day | control | 15.00 | 71,362 | 100.00 |
| pre_launch | day | free_delivery | 15.00 | 71,893 | 100.00 |
| post_launch | night | control | 25.00 | 13,589 | 100.00 |
| post_launch | night | free_delivery | 0.00 | 15,754 | 100.00 |
| post_launch | day | control | 15.00 | 71,512 | 100.00 |
| post_launch | day | free_delivery | 15.00 | 72,871 | 100.00 |

## 2. Treatment Effects (Post-Launch Weeks 9–16)

> **Primary estimand:** Intention-to-Treat (ITT) across **all 42,000 assigned users** (Welch two-sample t-test, 95% CIs). Rows marked `*` are conditional on buyers/orders and shown for diagnostics only (not causal ITT).

| metric | control_mean | treatment_mean | abs_diff | ci95_low | ci95_high | lift_pct | p_value | significant_5pct | note |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Night conversion (0->1+ orders) | 0.2118 | 0.2153 | 0.0035 | -0.0043 | 0.0114 | 1.6700 | 0.3773 | False | ITT: all 42,000 users |
| Night orders / assigned user (Q12) | 0.6501 | 0.7467 | 0.0966 | 0.0670 | 0.1262 | 14.85 | 1.66e-10 | True | ITT: all 42,000 users |
| Night GMV / assigned user | 308.51 | 355.09 | 46.57 | 32.03 | 61.11 | 15.10 | 3.47e-10 | True | ITT: all 42,000 users |
| Night margin / user (headline, pre-fixed) | 40.30 | 27.82 | -12.48 | -14.16 | -10.80 | -30.96 | 5.50e-48 | True | ITT: fixed store cost invariant across arms |
| Night full CM / user (incl. equal store share) | -8.7682 | -21.25 | -12.48 | -14.16 | -10.80 | -142.30 | 5.50e-48 | True | ITT: same diff as var CM by construction |
| Night margin / user (sens 22% refund) | 38.44 | 25.71 | -12.73 | -14.35 | -11.12 | -33.13 | 7.31e-54 | True | ITT: all 42,000 users |
| Night margin / user (sens 100% refund) | 31.86 | 18.22 | -13.64 | -15.38 | -11.90 | -42.82 | 3.45e-53 | True | ITT: all 42,000 users |
| Day conversion (0->1+ orders) | 0.8653 | 0.8657 | 0.0004 | -0.0061 | 0.0069 | 0.0500 | 0.9049 | False | Spillover/cannibalization check |
| Day orders / assigned user | 3.4213 | 3.4539 | 0.0326 | -0.0260 | 0.0912 | 0.9500 | 0.2752 | False | Spillover/cannibalization check |
| Day GMV / assigned user | 1,963.94 | 1,991.34 | 27.40 | -7.6892 | 62.48 | 1.3900 | 0.1259 | False | Spillover/cannibalization check |
| Day margin / user (headline) | 331.54 | 336.55 | 5.0124 | -1.0687 | 11.09 | 1.5100 | 0.1062 | False | Spillover/cannibalization check |
| TOTAL (Day+Night) conversion | 0.8946 | 0.8950 | 0.0004 | -0.0055 | 0.0063 | 0.0500 | 0.8909 | False | ITT: all 42,000 users |
| TOTAL (Day+Night) orders / user | 4.0714 | 4.2006 | 0.1292 | 0.0635 | 0.1949 | 3.1700 | 0.0001 | True | ITT: all 42,000 users |
| TOTAL (Day+Night) GMV / user | 2,272.46 | 2,346.43 | 73.97 | 35.99 | 111.95 | 3.2500 | 0.0001 | True | ITT: all 42,000 users |
| TOTAL (Day+Night) margin / user (headline) | 371.84 | 364.37 | -7.4650 | -13.77 | -1.1580 | -2.0100 | 0.0204 | True | ITT: primary economic effect of waiver |
| TOTAL (Day+Night) full CM / user (incl. store) | 322.77 | 315.30 | -7.4650 | -13.77 | -1.1580 | -2.3100 | 0.0204 | True | ITT: same diff as var CM by construction |
| TOTAL (Day+Night) margin / user (sens 22%) | 362.12 | 354.37 | -7.7527 | -13.93 | -1.5712 | -2.1400 | 0.0140 | True | ITT: all 42,000 users |
| TOTAL (Day+Night) margin / user (sens 100%) | 327.66 | 318.89 | -8.7727 | -15.02 | -2.5288 | -2.6800 | 0.0059 | True | ITT: all 42,000 users |
| Night frequency (orders / night buyer)* | 3.0703 | 3.4685 | 0.3982 | 0.3291 | 0.4674 | 12.97 | 2.17e-29 | True | *Conditional on buying >=1 night order |
| Night AOV (GMV / night order)* | 474.54 | 475.54 | 0.9932 | -4.1892 | 6.1756 | 0.2100 | 0.7072 | False | *Conditional on order placed |
| Night var CM / order* | 61.99 | 37.26 | -24.73 | -25.86 | -23.59 | -39.89 | 0.00e+00 | True | *Conditional on order placed |
| Day AOV (GMV / day order)* | 574.03 | 576.54 | 2.5086 | -0.3019 | 5.3191 | 0.4400 | 0.0802 | False | *Conditional on order placed |
| TOTAL frequency (orders / active buyer)* | 4.5513 | 4.6936 | 0.1423 | 0.0754 | 0.2091 | 3.1300 | 3.03e-05 | True | *Conditional on buying >=1 order |

### Headline Rupee Impact of the Fee Waiver (Per Assigned User & Scaled)
- **Night variable CM / user effect:** `₹-12.48` (95% CI `[₹-14.16, ₹-10.80]`) → on 21,098 treated users: **`₹-263,248`**; extrapolated to all 42,000 users: **`₹-524,051`**.
- **TOTAL (Day + Night) CM / user effect:** `₹-7.46` (95% CI `[₹-13.77, ₹-1.16]`) → on 21,098 treated users: **`₹-157,497`**; extrapolated to all 42,000 users: **`₹-313,530`**.
  *(Fixed night store cost of ₹2,060,800 does not change between arms, so Δ(variable CM/user) = Δ(full CM/user) identically.)*

### Robustness Check: Covariate-Adjusted Estimates (OLS, HC3 Robust SEs, All 42,000 Users)
| specification | coef | se_hc3 | ci95_low | ci95_high | p_value | r_squared |
| --- | --- | --- | --- | --- | --- | --- |
| Night orders/user — unadjusted (Welch) | 0.0966 | 0.0151 | 0.0670 | 0.1262 | 1.65e-10 | 0.0010 |
| Night orders/user — adj (pre_cm, pre_orders, tenure) | 0.0969 | 0.0151 | 0.0672 | 0.1265 | 1.46e-10 | 0.0011 |
| Night orders/user — adj (+ city, pre_converted) | 0.0969 | 0.0151 | 0.0672 | 0.1265 | 1.51e-10 | 0.0012 |
| TOTAL margin/user (headline) — unadjusted (Welch) | -7.4650 | 3.2179 | -13.77 | -1.1580 | 0.0204 | 0.0001 |
| TOTAL margin/user (headline) — adj (pre_cm, pre_orders, tenure) | -7.1109 | 2.6396 | -12.28 | -1.9375 | 0.0071 | 0.3278 |
| TOTAL margin/user (headline) — adj (+ city, pre_converted) | -7.1288 | 2.6410 | -12.31 | -1.9525 | 0.0069 | 0.3278 |
| TOTAL margin/user (sens 22%) — adj (pre_cm, pre_orders, tenure) | -7.4133 | 2.5918 | -12.49 | -2.3334 | 0.0042 | 0.3252 |
| TOTAL margin/user (sens 100%) — adj (pre_cm, pre_orders, tenure) | -8.4854 | 2.7297 | -13.84 | -3.1352 | 0.0019 | 0.2662 |

> Adjusting for pre-launch margin (`pre_cm_headline`), pre-launch orders (`pre_orders`), and `tenure_days_at_launch` (plus `city` and `pre_converted` as an extra check) confirms whether the small pre-launch imbalance in tenure/conversion affects our estimate.

## 3. Heterogeneity by City (ITT on All Assigned Users per City)

| city | assigned_users | night_opu_ctrl | night_opu_trt | night_lift_pct | night_opu_p | day_opu_diff | day_opu_p | night_cm_user_diff | night_cm_user_ci95 | total_cm_user_diff | total_cm_user_ci95 | total_cm_user_p |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Bengaluru | 14,374 | 0.6646 | 0.7359 | 10.74 | 0.0057 | 0.1008 | 0.0457 | -12.85 | [-15.73, -9.98] | 1.8756 | [-8.76, 12.51] | 0.7296 |
| Gurugram | 7,527 | 0.6280 | 0.7654 | 21.88 | 0.0001 | 0.0511 | 0.4638 | -10.43 | [-14.38, -6.47] | -5.1514 | [-19.93, 9.63] | 0.4945 |
| Mumbai | 12,641 | 0.6503 | 0.7681 | 18.12 | 2.05e-05 | 0.0327 | 0.5585 | -12.26 | [-15.31, -9.22] | -10.35 | [-22.10, 1.40] | 0.0843 |
| Hyderabad | 7,458 | 0.6449 | 0.7124 | 10.47 | 0.0558 | -0.1183 | 0.0942 | -14.23 | [-18.24, -10.22] | -22.99 | [-37.90, -8.08] | 0.0025 |

## 4. Weekly Novelty-Effect Check (Weeks 9–16)

| week_num | night_opu_ctrl | night_opu_trt | night_opu_diff | ci95_low | ci95_high | night_lift_pct | p_value | night_conv_ctrl_pct | night_conv_trt_pct | day_opu_diff | total_cm_diff_per_user | total_cm_p |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 9 | 0.0794 | 0.1084 | 0.0290 | 0.0222 | 0.0358 | 36.57 | 5.61e-17 | 6.6100 | 8.5700 | 0.0020 | -0.0420 | 0.9593 |
| 10 | 0.0789 | 0.1003 | 0.0214 | 0.0149 | 0.0280 | 27.19 | 1.31e-10 | 6.7500 | 8.1400 | -0.0019 | -1.1921 | 0.1441 |
| 11 | 0.0851 | 0.0954 | 0.0103 | 0.0037 | 0.0169 | 12.05 | 0.0023 | 7.0900 | 7.6700 | 0.0018 | -1.3959 | 0.0857 |
| 12 | 0.0790 | 0.0904 | 0.0114 | 0.0051 | 0.0177 | 14.42 | 0.0004 | 6.7500 | 7.4800 | 0.0039 | -0.3548 | 0.6660 |
| 13 | 0.0801 | 0.0883 | 0.0082 | 0.0019 | 0.0145 | 10.19 | 0.0112 | 6.7800 | 7.3100 | 0.0112 | -0.1854 | 0.8190 |
| 14 | 0.0815 | 0.0917 | 0.0102 | 0.0038 | 0.0166 | 12.51 | 0.0017 | 6.8900 | 7.5400 | 0.0003 | -1.6361 | 0.0431 |
| 15 | 0.0819 | 0.0880 | 0.0061 | -0.0003 | 0.0125 | 7.4700 | 0.0620 | 6.7700 | 7.1900 | 0.0176 | -0.3863 | 0.6386 |
| 16 | 0.0843 | 0.0842 | -0.00 | -0.0063 | 0.0063 | -0.0300 | 0.9940 | 7.1700 | 6.9200 | -0.0023 | -2.2723 | 0.0054 |

### Novelty Trend Regression (User-Clustered SEs, `wk_idx = week_num - 9`)
- **Night orders/user** (`is_treatment × wk_idx`): coef = **`-0.00337` orders/user/week** (95% CI `[-0.00425, -0.00250]`), **p = `5.37e-14`**
- **Night conversion/user** (`is_treatment × wk_idx`): coef = **`-0.00242` /week**, **p = `3.73e-13`**
- **TOTAL CM/user** (`is_treatment × wk_idx`): coef = **`₹-0.1444` /user/week**, **p = `0.2170`**
- **Early (W9–W10) vs Late (W15–W16) lift on night orders/user:** W9–W10 = **`+31.90%`** (p = `7.33e-21`) vs W15–W16 = **`+3.67%`** (p = `0.2287`).
- **Interpretation:** Statistically significant downward trend in lift detected (p = 5.37e-14): lift faded from about +31.9% (W9–W10) to +3.7% (W15–W16, not significant, p = 0.2287).

## 5. Counterfactual Link to Unit Economics (No Waiver vs Actual)

| city | actual_ord_per_sn | actual_total_cm | actual_cm_per_order | cf_ord_per_sn | be_ord_per_sn_at_25_fee | cf_total_cm | cf_cm_per_order | pct_of_actual_loss_caused_by_waiver |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| ALL CITIES | 32.75 | -631,513.43 | -21.52 | 30.48 | 37.11 | -368,028.92 | -13.48 | 41.72 |
| Bengaluru | 44.96 | -17,815.72 | -1.7700 | 42.64 | 37.20 | 75,430.20 | 7.9000 | turns profitable |
| Mumbai | 40.06 | -84,421.58 | -9.4100 | 36.70 | 37.14 | -6,085.75 | -0.7400 | 92.79 |
| Hyderabad | 22.59 | -263,896.17 | -52.14 | 21.47 | 36.35 | -210,871.10 | -43.85 | 20.09 |
| Gurugram | 23.39 | -265,379.95 | -50.65 | 21.10 | 37.66 | -226,502.28 | -47.92 | 14.65 |
