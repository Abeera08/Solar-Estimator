# Pakistan Solar PV System Estimator (2026)

A GitHub-ready Streamlit web app for sizing residential, commercial, and industrial solar PV systems in Pakistan under **NEPRA Prosumer Regulations 2026 (Net Billing)**.

## Features
- **Deterministic `calculations.py` engine:** Accurate PV sizing, sanctioned-load capping, roof area spacing, battery autonomy (`critical_load_kw × backup_hours / (DoD × efficiency)`), BOM totals, and 25-year cashflow with battery replacement.
- **Realistic Dec 2026 Pakistan pricing:** Panel rates (~PKR 40–41.5/W incl. 10% GST), realistic inverter/LiFePO4 pricing, and Rs 1,000/kW NEPRA application fee.
- **Interactive Plotly visuals:** Monthly seasonal generation vs. consumption, cost breakdown donut chart, 25-year cumulative cashflow, and polar sun-path diagram.
- **Optional Groq AI notes:** Enriches cabling, earthing, and protection text without altering deterministic math.

## Local Setup
```bash
pip install -r requirements.txt
streamlit run app.py
```

## Streamlit Cloud Deployment
1. Push all files to a GitHub repository.
2. In Streamlit Community Cloud, select your repo and set the main file path to `app.py`.
3. Optionally add `GROQ_API_KEY = "gsk_..."` under **Settings → Secrets**.
