# M7 — AI Judgment Log (Zippto Night Owl)

Honest record of analytical judgment, verification steps, and **only real mistakes** encountered during this project — who caught each mistake and how it was fixed. No invented entries.

## Cross-Checking Protocol
- Every phase was rebuilt from raw files via DuckDB SQL (`python src/build.py`).
- Key metrics in Phases 1–3 were independently recomputed directly from `data/raw/` in pure `pandas`/`scipy` (`verify_phase1_pandas.py`, `verify_phase2_pandas.py`, `verify_phase3_pandas.py`), and Phase 4 dashboard KPIs were verified against DuckDB SQL across 8 filter combinations (`tests/test_phase4_dashboard.py`, **37/37 tests passing**).
- **Second AI assistant cross-check:** Key answers, counterfactual logic, statistical interpretations, and CFO memo framing were also independently cross-checked with a second AI assistant during user review.
- **Ask the Data tab (Bonus Chat):** Added deterministic, zero-API-key query matcher (`dashboard/ask_data.py`, 21 tested intents) mirroring compact bonus Parquets into `dashboard/data/`, verified by `tests/test_ask_data.py` (12 verbatim questions, 21 rephrasings, 12 out-of-scope refusals, live number checks) and headless Streamlit `AppTest`.

---

## Real Mistakes Caught & Fixed

| # | Phase | What Went Wrong | Caught By | Root Cause & Fix |
| --- | --- | --- | --- | --- |
| 1 | Phase 1 | `utc_band_flip_delivered` reported `15,534` in SQL vs `15,484` in pandas (+50). | **AI self-check** (`verify_phase1_pandas.py` / `test_phase1.py`) | The audit subquery joined `clean_delivered_orders` back to the *un-deduplicated* `stg_orders_enriched` on `(order_id, source_system)`, double-counting 50 of the 310 `legacy_pos+legacy_pos` duplicate orders. Fixed to query `clean_orders` directly; re-run matched `15,484`. |
| 2 | Phase 1 | Boolean `is_test` printed as `0`/`1`, and trailing spaces in `raw_city` (`'bengaluru '`, `'hyderabad '`) were invisible in `data_quality_log.md`. | **AI visual review** of generated markdown | Python `bool` subclasses `int` (and numpy uses `np.bool_`). Updated `md_table()` in `src/build.py` to handle `pd.isna` and `(bool, np.bool_)` explicitly, and wrapped `raw_city` in backticks. |
| 3 | Phase 2 | Commentary claimed *"the fee waiver drives 82% of night loss"* (`₹518.5k / ₹631.5k`). | **User (in review, cross-checked with a second AI assistant)** | **SQL was right; interpretation was wrong.** The 82% figure is a *pro-rata store-cost allocation*, not a causal effect — removing the waiver also loses incremental orders that help absorb fixed store cost. Replaced with `ue_night_counterfactual_no_waiver` (all users behave like `control`, ₹25 fee, same `₹20.61L` store cost): removing the waiver cuts the loss by **41.72%** (`−₹6.32L → −₹3.68L`), not 82%. |
| 4 | Phase 2 | Commentary claimed *"Mumbai already exceeds break-even at ₹25"* (`40.06` vs `37.11`). | **User (in review, cross-checked with a second AI assistant)** | Compared *blended* volume (inflated by free-delivery lift) against `control`'s break-even threshold. Under the no-waiver counterfactual, Mumbai drops to **36.70 ord/store-night** (below `37.14` needed, **−₹0.74/order**); only **Bengaluru** (`42.64` vs `37.20`) turns profitable. |
| 5 | Phase 3 | SQL syntax error in `ue_night_counterfactual_no_waiver`: `ORDER BY a.cf_cm_per_order` failed in DuckDB. | **Pipeline run error** (`src/build.py`) | Qualified an output alias against CTE `a`. Changed to `ORDER BY (a.cf_cm_headline / a.cf_orders)`. |
| 6 | Phase 3 | `verify_phase3_pandas.py` crashed with `TypeError: float() argument must be a string or a real number, not 'Series'`. | **Verification run error** | `exp_treatment_effects` contains `post_night_orders` twice (ITT row + conditional buyer-frequency row). Filtered `NOT ENDS_WITH(metric, '*')` to select the ITT row cleanly. |
| 7 | Phase 3 | Early prose summarized the novelty fade as *"completely vanishes / zero by week 16"* (overstated). | **User (in review, cross-checked with a second AI assistant)** | Single-week W16 point estimate was `−0.03%`, but weekly estimates carry sampling noise. Tightened wording across `analyze_experiment.py`, `experiment_report.md`, dashboard chart title, and CFO memo to: **lift faded from `+31.9%` (W9–W10) to `+3.7%` (W15–W16, not significant, `p = 0.2287`)**. |
| 8 | Phase 4 | Dashboard Parquet export drifted by **₹0.08** on the 13,589-row `control` night slice (`955,309.55` vs `955,309.47` SQL). | **AI test suite** (`test_phase4_dashboard.py`) | `export_dashboard_data.py` applied `ROUND(..., 4)` to `night_store_cost_alloc` and `cm_pre_store_*`. Removed the 4-decimal rounding to keep full double precision in ZSTD Parquet; all 37/37 tests passed. |
| 9 | Phase 4 | Streamlit 1.63 logged deprecation warnings for `use_container_width=True`. | **AI smoke test** (`AppTest`) | Replaced all 17 occurrences in `dashboard/app.py` with `width="stretch"` and bumped `streamlit>=1.50` in `requirements.txt`. |
| 10 | Bonus (Ask the Data) | `E_TOTAL_CM` displayed `₹-7.46` instead of `₹-7.47`. | **AI test suite** (`tests/test_ask_data.py`) | `exp_treatment_effects.abs_diff` was rounded to 4 decimals (`-7.4650`), so Python's banker's rounding (`:.2f`) gave `-7.46` instead of the exact unrounded `-7.46503 → -7.47`. Fixed display formatting with `Decimal.quantize(ROUND_HALF_UP)` so it matches `cfo_memo.md` and `experiment_report.md` without altering any stored numbers. |

---

## Key Judgment Calls Made With User Approval
- **Refunds & margin ambiguity:** Presented 0%, 22%, and 100% refund-deduction options side-by-side before proceeding. User chose **0% (literal `cost_sheet.json`)** as headline with **22% and 100%** as sensitivities.
- **Q10 & Q11 definitions:** Reported **3,702** (all duplicate rows removed, breakdown in note) and **102,224** (raw UTC rows before cleaning).
- **Pre-launch balance flags:** Transparently reported small significant imbalances (`tenure`: `−2.95d`, `p = 0.0088`; `pre_converted`: `+1.05 pp`, `p = 0.0017`) while `pre_orders/user` (`p = 0.83`) and `pre_cm/user` (`p = 0.48`) balanced; confirmed conclusions hold with covariate-adjusted OLS (`−₹7.11/user`, `p = 0.0071`, `R² = 0.328`).
- **Scope discipline:** Explicitly documented that both arms had night delivery, so the experiment tests only the **₹25 fee waiver** — not whether night delivery itself adds daytime habit.
