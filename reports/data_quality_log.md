# M1 — Data Quality Log (Zippto Night Owl)

> Generated programmatically by `src/build.py` directly from DuckDB SQL tables (`sql/00_load_raw.sql`, `sql/01_clean.sql`). No hand-typed numbers.

## 1. Row-Count Reconciliation Waterfall

| step_order | step_name | row_count | rows_removed | notes |
| --- | --- | --- | --- | --- |
| 1 | raw_orders (as loaded) | 340,249 | 0 | All raw CSV rows from data/raw/orders.csv |
| 2 | After deduplication on order_id (clean_orders_all) | 336,547 | 3,702 | Removed duplicate order_id rows (exact + cross-system + city-variant duplicates) |
| 3 | After removing test/QA orders (clean_orders) | 335,647 | 900 | Removed is_test=TRUE / customer_id=C_TEST_QA |
| 4 | After removing CANCELLED rows | 326,986 | 8,661 | Excluded status=CANCELLED (retained in clean_cancelled_orders for audit) |
| 5 | Separate REFUNDED rows linked by base_order_id | 316,981 | 10,005 | Refund rows joined onto original DELIVERED orders (clean_delivered_orders = 1 row/order) |

## 2. Summary of Data Quality Issues & Fixes

| issue_id | issue | rows_affected | fix_and_impact |
| --- | --- | --- | --- |
| DQ-01 | Mixed UTC & IST timestamps | 102,224 | source_system=legacy_pos rows end in Z (UTC). Converted explicitly UTC -> Asia/Kolkata BEFORE hour/date/week logic. 15484 delivered orders flip day/night band if unconverted. |
| DQ-02 | Duplicate order_id rows (exact + cross-system + city variant) | 3,702 | Exact-row dedup catches only 1133 rows; 2569 more differ in city spelling and/or UTC vs IST timestamp. Deduped by order_id after standardization (0 business-column conflicts). |
| DQ-03 | Non-canonical city spellings / case / trailing spaces | 102,359 | 13 raw city values mapped to 4 canonical cities (Bengaluru, Mumbai, Gurugram, Hyderabad). |
| DQ-04 | Test / QA orders | 917 | Raw rows with is_test=TRUE (all customer_id=C_TEST_QA, order_id LIKE T%); 900 unique after dedup (870 DELIVERED, 30 CANCELLED) excluded. |
| DQ-05 | Cancelled orders | 8,661 | Unique non-test CANCELLED orders (delivered_minutes NULL) excluded from sales/margin/SLA. |
| DQ-06 | Refund rows (-R suffix, negative GMV, +6h lag) | 10,005 | Unique non-test REFUNDED rows (raw=10128, 123 duplicate refund rows removed). All 100% link to a DELIVERED order; 4303 flip day/night band and 33 flip pre/post-launch if using refund timestamp. Attributed to original order time & band. |
| DQ-07 | Store-night calendar spine (zero-order coverage) | 0 | Built full 16 night-enabled stores x 56 post-launch nights = 896 store-nights spine so fixed cost (INR 2,300/store-night) covers all store-nights by design. |

## 3. Dimension & Cleaned Table Counts

| table_name | rows | unique_pk | cities |
| --- | --- | --- | --- |
| raw_customers | 42,000 | 42,000 | 4 |
| raw_stores | 28 | 28 | 4 |
| raw_riders | 240 | 240 | 4 |
| raw_experiment_assignment | 42,000 | 42,000 | — |
| clean_delivered_orders | 316,981 | 316,981 | 4 |
| clean_refunds | 10,005 | 10,005 | 4 |
| clean_cancelled_orders | 8,661 | 8,661 | 4 |
| store_night_calendar | 896 | 896 | 4 |

## 4. Duplicate `order_id` Breakdown

### By status & `is_test`
| status | is_test | dup_order_ids | excess_rows_removed |
| --- | --- | --- | --- |
| CANCELLED | False | 101 | 101 |
| CANCELLED | True | 1 | 1 |
| DELIVERED | False | 3,461 | 3,461 |
| DELIVERED | True | 16 | 16 |
| REFUNDED | False | 123 | 123 |

### By `source_system` pair
| source_system_pair | duplicate_order_ids |
| --- | --- |
| app+app | 1,845 |
| app+legacy_pos | 1,547 |
| legacy_pos+legacy_pos | 310 |

## 5. City Variant Mapping (13 Raw Spellings → 4 Canonical Cities)

| raw_city | canonical_city | raw_rows | action |
| --- | --- | --- | --- |
| `Bengaluru` | Bengaluru | 80,300 | canonical |
| `bengaluru ` | Bengaluru | 11,624 | normalized |
| `Bangalore` | Bengaluru | 11,578 | normalized |
| `BLR` | Bengaluru | 11,501 | normalized |
| `Gurugram` | Gurugram | 42,640 | canonical |
| `Gurgaon` | Gurugram | 9,228 | normalized |
| `gurugram` | Gurugram | 9,088 | normalized |
| `Hyderabad` | Hyderabad | 42,111 | canonical |
| `hyderabad ` | Hyderabad | 9,041 | normalized |
| `Hyd` | Hyderabad | 9,035 | normalized |
| `Mumbai` | Mumbai | 72,839 | canonical |
| `Bombay` | Mumbai | 15,687 | normalized |
| `mumbai` | Mumbai | 15,577 | normalized |

## 6. Delivered Order Time & Period Coverage (IST)

| min_ist | max_ist | pre_launch_delivered | post_launch_day_delivered | post_launch_night_delivered | pre_launch_night_delivered |
| --- | --- | --- | --- | --- | --- |
| 2026-08-03 06:00:31 | 2026-11-22 23:59:33 | 143,255 | 144,383 | 29,343 | 0 |

## 7. Refund Linkage & Timing Audit

| unique_refunds | min_lag_hr | max_lag_hr | min_refund_pct | median_refund_pct | max_refund_pct | full_refunds | partial_refunds | band_flip_count | launch_flip_count |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 10,005 | 6 | 6 | 20 | 60 | 100 | 66 | 9,939 | 4,303 | 33 |

## 8. Fee-Waiver Sanity Check (Delivery Fee by Period, Band, Group)

| period | day_night_band | experiment_group | delivery_fee | orders |
| --- | --- | --- | --- | --- |
| post_launch | day | control | 15 | 71,512 |
| post_launch | day | free_delivery | 15 | 72,871 |
| post_launch | night | control | 25 | 13,589 |
| post_launch | night | free_delivery | 0 | 15,754 |
| pre_launch | day | control | 15 | 71,362 |
| pre_launch | day | free_delivery | 15 | 71,893 |
