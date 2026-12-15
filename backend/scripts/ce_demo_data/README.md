# DataSpeakAI Showcase CSV Fixtures (`HP2-0.1-B-T01`)

These three curated business datasets in `showcase_csvs/` replace tautological/leaky demo fixtures (`HP2-I08`) with realistic, decision-driven tabular datasets for live demos and automated AutoML verification.

## Datasets

### 1. `retail_subscription_churn.csv`
- **Rows:** 500 | **Problem Type:** Binary Classification | **Target:** `churned` (`0` = retained, `1` = churned)
- **Business Story:** Subscription e-commerce customer retention analysis—identifying accounts at risk of canceling based on tenure, engagement, support load, and billing preferences.
- **Columns:**
  - `tenure_months` (int): Months since initial subscription
  - `monthly_spend_usd` (float): Average monthly recurring spend
  - `support_tickets_90d` (int): Support tickets opened in the last 90 days
  - `login_days_30d` (int): Active portal login days in the last 30 days
  - `plan_tier` (str): `Basic`, `Plus`, `Pro`
  - `auto_renew` (int): `1` if auto-renew enabled, `0` otherwise
  - `nps_score` (int): Latest Net Promoter Score (`1`–`10`)
  - `region` (str): `North America`, `Europe`, `APAC`
  - `churned` (int): Target outcome (`0` / `1`)

### 2. `clinic_appointment_noshows.csv`
- **Rows:** 600 | **Problem Type:** Binary Classification | **Target:** `no_show` (`0` = attended, `1` = missed)
- **Business Story:** Outpatient clinic scheduling optimization—predicting missed appointments from booking lead time, SMS reminders, prior attendance, and travel distance.
- **Columns:**
  - `lead_time_days` (int): Days between booking and appointment
  - `prior_no_shows` (int): Historical missed appointments
  - `sms_reminder_sent` (int): `1` if SMS reminder delivered, `0` otherwise
  - `appointment_hour` (int): Scheduled hour (`8`–`17`)
  - `day_of_week` (str): `Mon`–`Fri`
  - `distance_km` (float): Patient travel distance in kilometers
  - `insurance_type` (str): `Private`, `Medicare`, `Self-Pay`
  - `patient_age_group` (str): `18-29`, `30-49`, `50-64`, `65+`
  - `no_show` (int): Target outcome (`0` / `1`)

### 3. `saas_expansion_pipeline.csv`
- **Rows:** 500 | **Problem Type:** Regression | **Target:** `expansion_arr_usd` (USD)
- **Business Story:** B2B SaaS account expansion forecasting—estimating net expansion ARR from seat utilization, executive sponsorship, QBR cadence, and module adoption.
- **Columns:**
  - `current_arr_usd` (float): Existing Annual Recurring Revenue
  - `active_seats` (int): Provisioned active user seats
  - `seat_utilization_pct` (float): Percentage of licensed seats actively used
  - `exec_sponsor_engaged` (int): `1` if executive sponsor is active, `0` otherwise
  - `qbr_completed` (int): `1` if quarterly business review completed, `0` otherwise
  - `product_modules_adopted` (int): Count of adopted product modules (`1`–`5`)
  - `industry` (str): `FinTech`, `Healthcare`, `Retail`, `Logistics`
  - `account_tenure_months` (int): Account age in months
  - `expansion_arr_usd` (float): Target expansion ARR in USD

## Verification
Run `python -m pytest tests/test_hp2_showcase_csvs.py -v` to confirm all three datasets load cleanly, contain no deterministic target-leakage formulas, and achieve realistic `0.76–0.88` holdout scores.
