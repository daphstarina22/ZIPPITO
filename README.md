# Zippto Night Owl — Data Analyst Build (India AI Open, Round 2)

End-to-end, reproducible analytics pipeline evaluating Zippto's `00:00–04:00 IST` night grocery launch across 4 cities (`Bengaluru`, `Mumbai`, `Gurugram`, `Hyderabad`) and its randomised night free-delivery experiment (`42,000` assigned users, 16 weeks: `3 Aug – 22 Nov 2026`, launch `28 Sep 2026` / Week 9).

- **Live Dashboard (Streamlit Community Cloud):** https://zippito-y8z7lmgha8issnyvcfzcx4.streamlit.app
- **Full Report PDF (M1–M4, M6, M7, Bonus):** [reports/zippto_report.pdf](reports/zippto_report.pdf)
- **One-Page CFO Memo (M6):** [reports/cfo_memo.md](reports/cfo_memo.md)

---

## Executive Snapshot

| Metric | Value | Source Table / Query |
| --- | --- | --- |
| Cleaned delivered orders (W1–W16) | **316,981** *(from 340,249 raw)* | `q01_delivered_orders`, `dq_audit_waterfall` |
| Duplicate rows removed / Raw UTC rows | **3,702** / **102,224** | `q10_duplicate_rows_removed`, `q11_utc_raw_rows` |
| Post-launch Night share / On-time % | **16.89%** (29,343) / **80.31%** vs 66.58% day | `q03_night_share`, `q05_ontime_pct` |
| Night vs Day CM/order (headline, 0% refund ded.) | **−₹21.52** vs **+₹97.17** | `ue_waterfall_day_vs_night` |
| No-waiver counterfactual (all pay ₹25) | **−₹3.68L** vs −₹6.32L actual *(−41.7% loss)* | `ue_night_counterfactual_no_waiver` |
| Waiver ITT effect on TOTAL (Day+Night) margin/user | **−₹7.47** (`p = 0.0204`); adj. **−₹7.11** (`p = 0.0071`) | `exp_treatment_effects`, `exp_robustness_checks` |
| Weekly waiver lift (novelty check) | **+31.9%** (W9–10) → **+3.7%** (W15–16, NS) | `exp_weekly_effects`, `exp_diagnostics` |

---

## Deliverables Index

| ID | Deliverable | File |
| --- | --- | --- |
| M1 | Data quality log & row-count waterfall | [reports/data_quality_log.md](reports/data_quality_log.md) |
| M2 | Unit economics waterfall, hour band × city, break-even, counterfactual | [reports/unit_economics.md](reports/unit_economics.md) |
| M3 | Answers to all 12 binding questions with exact SQL | [reports/questions_answers.md](reports/questions_answers.md) |
| M4 | Experiment report (SRM, balance, ITT, robustness, novelty) | [reports/experiment_report.md](reports/experiment_report.md) |
| M5 | Interactive Streamlit dashboard + **Guided Question Tool** (not a chat AI; exact match, zero API key) | [dashboard/app.py](dashboard/app.py) ([live](https://zippito-y8z7lmgha8issnyvcfzcx4.streamlit.app)) |
| M6 | One-page CFO memo (decision first, 3 evidence points, risks) | [reports/cfo_memo.md](reports/cfo_memo.md) |
| M7 | AI judgment log (real mistakes & cross-checks) | [reports/ai_log.md](reports/ai_log.md) |
| PDF | Combined report PDF (CFO memo on page 1 + M1–M4, Bonus, M7) | [reports/zippto_report.pdf](reports/zippto_report.pdf) |
| Bonus | Day-ordering behavior & 4-week night demand forecast | [reports/bonus_report.md](reports/bonus_report.md) ([src/bonus_analysis.py](src/bonus_analysis.py)) |

---

## Repository Structure

```text
zippto_night_owl/
├── data/
│   ├── raw/                  # Read-only source CSVs, JSON, README, questions.md
│   └── processed/            # Generated DuckDB database (zippto.duckdb)
├── sql/
│   ├── 00_load_raw.sql       # String-typed raw loads (prevents silent coercion)
│   ├── 01_clean.sql          # UTC->IST, city map, dedup, test filter, refunds, spine
│   ├── 02_unit_economics.sql # Order P&L, waterfall, city/band, break-even, counterfactual
│   ├── 03_questions.sql      # Q1–Q12 views + consolidated questions_answers table
│   └── 04_experiment.sql     # Compliance, 42k user table, 336k weekly panel
├── src/
│   ├── build.py              # Single-command end-to-end rebuild
│   ├── analyze_experiment.py # SRM, Welch t-tests, CIs, OLS robustness, novelty check
│   ├── export_dashboard_data.py # Exports compact ZSTD Parquet to dashboard/data/
│   ├── bonus_analysis.py     # Bonus 1 (day ordering) & Bonus 2 (4-wk forecast)
│   ├── build_pdf.py          # Generates reports/zippto_report.pdf via headless Chromium
│   ├── profile_raw.py / profile_deep.py # Initial raw trap verification
│   └── verify_phase{1,2,3}_pandas.py    # Independent pure-pandas/scipy cross-checks
├── dashboard/
│   ├── app.py                # Streamlit app entrypoint (incl. Guided Question Tool & What-If tabs)
│   ├── ask_data.py           # Exact-match Guided Question Tool (21 verified questions, zero API key)
│   ├── metrics.py            # Pure-Python KPI, filter, store-cost, drill-down, & What-If engine
│   └── data/                 # Compact ZSTD Parquet bundle (no raw CSVs)
├── reports/                  # M1–M4, M6, M7, Bonus markdown reports & zippto_report.pdf
├── tests/                    # 74 pytest checks (core M1–M5, bonus, Guided Question Tool + 100 stress Qs, What-If)
├── .streamlit/config.toml    # Theme config
├── requirements.txt          # Streamlit Community Cloud dependencies
└── README.md
```

---

## Dataset Setup (Raw Files)

Download the **Zippto Night Owl (v1.1)** dataset and place all files inside `data/raw/`:
- `orders.csv` *(if your download names it `orders_2.csv`, rename it to `orders.csv` — that is the exact filename expected by `sql/00_load_raw.sql` and the verification scripts)*
- `customers.csv`
- `stores.csv`
- `riders.csv`
- `experiment_assignment.csv`
- `cost_sheet.json`
- `cost_rider_by_hour.csv`
- `questions.md`, `README.md` (optional reference)

## Rebuild Everything From Raw (One Command)

```powershell
# 1. Install dependencies (pipeline + tests + dashboard)
pip install -r requirements.txt
pip install duckdb scipy statsmodels pytest

# 2. Rebuild DuckDB, all SQL layers, experiment stats, M1–M4 reports, and dashboard Parquet
python src/build.py

# 3. Run Bonus 1, 2 & 3 (read-only on M1–M7)
python src/bonus_analysis.py
python src/early_close_analysis.py

# 4. Run full automated test suite (core + bonus + Guided Question Tool + What-If)
python -m pytest -v

# 5. Run independent pure-pandas/scipy cross-checks directly from data/raw/
python src/verify_phase1_pandas.py
python src/verify_phase2_pandas.py
python src/verify_phase3_pandas.py

# 6. Rebuild combined PDF report (requires Edge or Chrome)
python src/build_pdf.py
```

## Run & Deploy the Dashboard

- **Local:**
  ```powershell
  streamlit run dashboard/app.py
  ```
- **Streamlit Community Cloud:** Point the app to this repository with main file path `dashboard/app.py`. It reads only the **5.64 MB** ZSTD Parquet bundle in `dashboard/data/` (no raw CSVs or DuckDB file needed).

## Key Methodological Notes

- **Headline contribution margin** follows `cost_sheet.json` literally (`0.22 × (GMV − discount) + delivery_fee − rider_cost − ₹7 − night_store_cost`), with **22%** and **100%** refund deductions reported as sensitivities.
- **Night store cost** (`₹2,300/store-night` across `16` night-enabled stores × `56` post-launch nights = `₹20.61L`) uses the exact calendar spine when full night scope is shown, and pro-rata per-order allocation only when filtering to a single experiment group or partial night hours (labeled clearly in the UI).
- **Experiment scope:** Both groups had night delivery, so the A/B test isolates the **₹25 fee waiver** — not whether night delivery itself creates habit.
