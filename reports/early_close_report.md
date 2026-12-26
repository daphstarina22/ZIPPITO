# Bonus 3 — Should Night Delivery Close Earlier?

> [!WARNING]
> **Key data limitation & assumption:** Store-cost savings from shorter night hours are **not** in the data (`₹2,300` is billed as a flat store-night cost). This analysis assumes orders in dropped hours are **lost** (not shifted earlier) and all earlier/daytime orders are **unaffected**.

Every night hour (`00:00`, `01:00`, `02:00`, `03:00` IST) earns **positive variable margin** before fixed store cost (~`₹48–₹50/order` at current blended fees; ~`₹62–₹66/order` under the no-waiver `₹25` model). Closing earlier therefore **reduces variable margin** and only pays off if shorter hours save at least the break-even store cost per store-night shown below.

- **Close at 03:00 (drop 03:00–04:00, ~10.1% of night orders):** breaks even if shorter hours save **`₹162.84`/store-night** (7.1% of `₹2,300`) at current fees, or **`₹196.31`/store-night** (8.5%) at `₹25` no-waiver.
- **Close at 02:00 (drop 02:00–04:00, ~28–29% of night orders):** requires **`₹452.45`/store-night** (19.7%) at current fees, or **`₹546.21`/store-night** (23.8%) at `₹25`.
- **Close at 01:00 (drop 01:00–04:00, ~58% of night orders):** requires **`₹925.59`/store-night** (40.2%) at current fees, or **`₹1,105.00`/store-night** (48.0%) at `₹25`.

## Scenario A — Current Fees (Blended, Post-Launch W9–W16)
| Close At | City | Orders Lost | % Night Ord Lost | Margin Lost Pre-Store (₹) | Var. CM / Lost Ord (₹) | Store-Nights | Save / Store-Night for BE (₹) | % of ₹2,300 |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 01:00 | ALL CITIES | 17,062 | 58.1% | ₹829,328.96 | ₹48.61 | 896 | ₹925.59 | 40.2% |
| 01:00 | Bengaluru | 5,847 | 58.1% | ₹287,652.63 | ₹49.20 | 224 | ₹1,284.16 | 55.8% |
| 01:00 | Mumbai | 5,166 | 57.6% | ₹246,985.23 | ₹47.81 | 224 | ₹1,102.61 | 47.9% |
| 01:00 | Hyderabad | 2,928 | 57.9% | ₹145,277.07 | ₹49.62 | 224 | ₹648.56 | 28.2% |
| 01:00 | Gurugram | 3,121 | 59.6% | ₹149,414.02 | ₹47.87 | 224 | ₹667.03 | 29.0% |
| 02:00 | ALL CITIES | 8,266 | 28.2% | ₹405,396.03 | ₹49.04 | 896 | ₹452.45 | 19.7% |
| 02:00 | Bengaluru | 2,822 | 28.0% | ₹140,757.10 | ₹49.88 | 224 | ₹628.38 | 27.3% |
| 02:00 | Mumbai | 2,460 | 27.4% | ₹117,187.33 | ₹47.64 | 224 | ₹523.16 | 22.8% |
| 02:00 | Hyderabad | 1,452 | 28.7% | ₹72,743.13 | ₹50.10 | 224 | ₹324.75 | 14.1% |
| 02:00 | Gurugram | 1,532 | 29.2% | ₹74,708.47 | ₹48.77 | 224 | ₹333.52 | 14.5% |
| 03:00 | ALL CITIES | 2,963 | 10.1% | ₹145,905.62 | ₹49.24 | 896 | ₹162.84 | 7.1% |
| 03:00 | Bengaluru | 1,015 | 10.1% | ₹50,348.73 | ₹49.60 | 224 | ₹224.77 | 9.8% |
| 03:00 | Mumbai | 863 | 9.6% | ₹42,422.19 | ₹49.16 | 224 | ₹189.38 | 8.2% |
| 03:00 | Hyderabad | 520 | 10.3% | ₹25,352.08 | ₹48.75 | 224 | ₹113.18 | 4.9% |
| 03:00 | Gurugram | 565 | 10.8% | ₹27,782.63 | ₹49.17 | 224 | ₹124.03 | 5.4% |

## Scenario B — No-Waiver ₹25 Model (Control Scaled to All Assigned Users)
| Close At | City | Orders Lost | % Night Ord Lost | Margin Lost Pre-Store (₹) | Var. CM / Lost Ord (₹) | Store-Nights | Save / Store-Night for BE (₹) | % of ₹2,300 |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 01:00 | ALL CITIES | 15,892.9 | 58.2% | ₹990,077.35 | ₹62.30 | 896 | ₹1,105.00 | 48.0% |
| 01:00 | Bengaluru | 5,518.2 | 57.8% | ₹344,729.22 | ₹62.47 | 224 | ₹1,538.97 | 66.9% |
| 01:00 | Mumbai | 4,758.1 | 57.9% | ₹295,415.36 | ₹62.09 | 224 | ₹1,318.82 | 57.3% |
| 01:00 | Hyderabad | 2,790.5 | 58.0% | ₹175,896.55 | ₹63.03 | 224 | ₹785.25 | 34.1% |
| 01:00 | Gurugram | 2,826.1 | 59.8% | ₹174,036.23 | ₹61.58 | 224 | ₹776.95 | 33.8% |
| 02:00 | ALL CITIES | 7,803.7 | 28.6% | ₹489,400.40 | ₹62.71 | 896 | ₹546.21 | 23.8% |
| 02:00 | Bengaluru | 2,709.6 | 28.4% | ₹169,074.23 | ₹62.40 | 224 | ₹754.80 | 32.8% |
| 02:00 | Mumbai | 2,265.8 | 27.6% | ₹140,470.97 | ₹62.00 | 224 | ₹627.10 | 27.3% |
| 02:00 | Hyderabad | 1,403.2 | 29.2% | ₹89,811.47 | ₹64.00 | 224 | ₹400.94 | 17.4% |
| 02:00 | Gurugram | 1,424.9 | 30.1% | ₹90,043.74 | ₹63.19 | 224 | ₹401.98 | 17.5% |
| 03:00 | ALL CITIES | 2,760.8 | 10.1% | ₹175,897.57 | ₹63.71 | 896 | ₹196.31 | 8.5% |
| 03:00 | Bengaluru | 977.2 | 10.2% | ₹61,556.56 | ₹62.99 | 224 | ₹274.81 | 11.9% |
| 03:00 | Mumbai | 812.5 | 9.9% | ₹50,860.45 | ₹62.59 | 224 | ₹227.06 | 9.9% |
| 03:00 | Hyderabad | 455.8 | 9.5% | ₹30,075.08 | ₹65.99 | 224 | ₹134.26 | 5.8% |
| 03:00 | Gurugram | 515.3 | 10.9% | ₹33,405.48 | ₹64.83 | 224 | ₹149.13 | 6.5% |

*No-waiver hourly figures scale each city's `control` orders and variable margin by `all_assigned_users / control_users`, matching `ue_night_counterfactual_no_waiver` to `₹0.00` across all 4 cities and `ALL CITIES`. No existing M1–M7 numbers or the CFO memo were modified.*
