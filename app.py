import json
import math
import re
import numpy as np
import pandas as pd
import plotly.graph_objects as go
import streamlit as st
from groq import Groq

from calculations import MONTHS, compute_solar_estimate
from prompts import CITIES, SYSTEM_PROMPT

st.set_page_config(page_title="Pakistan Solar PV Estimator", page_icon="☀️", layout="wide")


def get_groq_client(manual_key: str = "") -> Groq | None:
    api_key = manual_key.strip() or st.secrets.get("GROQ_API_KEY", "")
    if not api_key:
        return None
    return Groq(api_key=api_key)


def extract_json_object(text: str) -> dict:
    cleaned = text.strip()
    cleaned = re.sub(r"^```(?:json)?\s*|\s*```$", "", cleaned, flags=re.DOTALL)
    try:
        return json.loads(cleaned)
    except json.JSONDecodeError:
        match = re.search(r"\{.*\}", cleaned, flags=re.DOTALL)
        if not match:
            raise
        return json.loads(match.group(0))


def build_sun_path_df(lat_deg: float, obstruction_deg: float) -> pd.DataFrame:
    declinations = {
        "Summer Solstice (Jun 21)": 23.44,
        "Equinox (Mar/Sep 21)": 0.0,
        "Winter Solstice (Dec 21)": -23.44,
    }
    lat = math.radians(lat_deg)
    rows = []
    for label, decl_deg in declinations.items():
        dec = math.radians(decl_deg)
        for hour in np.linspace(5, 19, 57):
            ha = math.radians((hour - 12.0) * 15.0)
            sin_alt = math.sin(lat) * math.sin(dec) + math.cos(lat) * math.cos(dec) * math.cos(ha)
            alt = math.degrees(math.asin(max(-1.0, min(1.0, sin_alt))))
            if alt <= 0:
                continue
            cos_az = (math.sin(dec) - math.sin(lat) * sin_alt) / max(
                1e-6, math.cos(lat) * math.cos(math.asin(max(-1.0, min(1.0, sin_alt))))
            )
            az = math.degrees(math.acos(max(-1.0, min(1.0, cos_az))))
            if hour > 12:
                az = 360.0 - az
            rows.append({
                "Day": label,
                "Hour": round(float(hour), 1),
                "Azimuth": round(az, 1),
                "Elevation": round(alt, 1),
                "Shaded": alt < obstruction_deg,
            })
    return pd.DataFrame(rows)


def main() -> None:
    st.title("☀️ Pakistan Solar PV System Estimator")
    st.caption("Deterministic Engineering & 2026 NEPRA Net Billing Engine • Optional Groq AI Notes • Plotly")

    with st.sidebar:
        st.header("1. AI Engineering Notes (Optional)")
        manual_key = st.text_input("Groq API Key (optional)", type="password", placeholder="gsk_...")

        st.header("2. Site & System")
        sector = st.selectbox("Sector", ["Residential", "Commercial", "Industrial"])
        topology = st.selectbox("System Type", ["On-Grid", "Hybrid", "Off-Grid"])
        city = st.selectbox("City", list(CITIES.keys()))
        city_meta = CITIES[city]

        monthly_kwh = st.number_input("Monthly Consumption (kWh)", min_value=100, max_value=500000, value=1200, step=100)
        sanctioned_load = st.number_input("Sanctioned Load (kW)", min_value=1.0, max_value=2000.0, value=10.0, step=1.0)
        roof_area_sqft = st.number_input("Available Roof Area (sq. ft., 0 = skip check)", min_value=0, max_value=100000, value=0, step=50)
        daytime_share = st.slider("Daytime Load Share (%)", 10, 95, 45)

        backup_hours = st.slider(
            "Battery Backup Target (hrs)",
            0,
            24,
            6 if topology != "On-Grid" else 0,
            disabled=(topology == "On-Grid"),
        )
        critical_load_kw = st.number_input(
            "Critical / Backup Load (kW)",
            min_value=0.5,
            max_value=500.0,
            value=2.0,
            step=0.5,
            disabled=(topology == "On-Grid"),
        )
        battery_chemistry = st.selectbox(
            "Battery Chemistry",
            ["LiFePO4 51.2V", "Tubular Lead-Acid"],
            disabled=(topology == "On-Grid"),
        )

        panel_watts = st.selectbox("Panel Wattage (W)", [585, 615, 645, 700], index=1)
        shading = st.selectbox("Shading Level", ["None", "Light", "Moderate", "Heavy"])
        obstruction_deg = st.slider("Horizon / Parapet Shade Angle (°)", 0, 45, 12)

        st.header("3. Tariff & Net Billing (2026)")
        import_tariff = st.number_input("Grid Import Tariff (PKR/kWh)", min_value=15.0, max_value=120.0, value=58.0, step=1.0)
        export_rate = st.number_input("Export Buyback Rate (PKR/kWh)", min_value=1.0, max_value=50.0, value=11.0, step=0.5)

        run_btn = st.button("Generate Estimate", type="primary", use_container_width=True)

    if not run_btn and "estimate_data" not in st.session_state:
        st.info("Configure your site parameters in the sidebar and click **Generate Estimate**.")
        return

    if run_btn:
        params = {
            "sector": sector,
            "topology": topology,
            "city": city,
            "latitude": city_meta["lat"],
            "longitude": city_meta["lon"],
            "peak_sun_hours": city_meta["psh"],
            "monthly_kwh": monthly_kwh,
            "sanctioned_load_kw": sanctioned_load,
            "roof_area_sqft": roof_area_sqft,
            "daytime_load_share_pct": daytime_share,
            "backup_hours": backup_hours,
            "critical_load_kw": critical_load_kw,
            "battery_chemistry": battery_chemistry,
            "preferred_panel_watts": panel_watts,
            "shading_level": shading,
            "obstruction_angle_deg": obstruction_deg,
            "import_tariff_pkr_kwh": import_tariff,
            "export_buyback_pkr_kwh": export_rate,
        }

        calc_data = compute_solar_estimate(params)

        eng_notes = {
            "dc_cabling": (
                f"Use 4mm² or 6mm² UV-resistant double-insulated XLPE tinned copper DC cable per string "
                f"({calc_data['solar_panels']['strings_config']}), keeping voltage drop <2%."
            ),
            "earthing_system": (
                "Install separate DC, AC, and Lightning Arrestor (LA) earthing pits using 2.5m copper-clad rods, "
                "target earth resistance ≤5 Ω, bonded with green/yellow earthing conductor."
            ),
            "protection_and_distribution": (
                f"Per-string DC MCBs/fuses, Type II DC SPD, DC isolator switch, "
                f"{calc_data['inverter']['ac_breaker_a']}A AC MCCB/MCB main breaker, Type II AC SPD, RCCB/ELCB, "
                f"and ATS/changeover for backup circuits."
            ),
            "shading_advice": calc_data["sun_shading"]["shading_notes"],
            "net_metering_requirements": calc_data["default_nepra_checklist"],
        }

        client = get_groq_client(manual_key)
        if client is not None:
            try:
                ai_payload = {
                    "city": city,
                    "sector": sector,
                    "topology": topology,
                    "capacity_kw": calc_data["system_capacity_kw"],
                    "inverter": calc_data["inverter"],
                    "strings_config": calc_data["solar_panels"]["strings_config"],
                    "obstruction_deg": obstruction_deg,
                    "import_tariff": import_tariff,
                    "export_rate": export_rate,
                }
                resp = client.chat.completions.create(
                    model="llama-3.3-70b-versatile",
                    temperature=0.2,
                    max_tokens=1200,
                    response_format={"type": "json_object"},
                    messages=[
                        {"role": "system", "content": SYSTEM_PROMPT},
                        {"role": "user", "content": json.dumps(ai_payload)},
                    ],
                )
                parsed = extract_json_object(resp.choices[0].message.content or "")
                for k in ("dc_cabling", "earthing_system", "protection_and_distribution", "shading_advice"):
                    if parsed.get(k):
                        eng_notes[k] = parsed[k]
                if isinstance(parsed.get("net_metering_requirements"), list) and parsed["net_metering_requirements"]:
                    eng_notes["net_metering_requirements"] = parsed["net_metering_requirements"]
            except Exception as exc:
                st.warning(f"Showing deterministic engineering notes (Groq unavailable: {exc})")

        calc_data["engineering"] = eng_notes
        st.session_state["estimate_data"] = calc_data
        st.session_state["estimate_meta"] = {
            "city": city,
            "monthly_kwh": monthly_kwh,
            "obstruction_deg": obstruction_deg,
            "topology": topology,
            "sanctioned_load": sanctioned_load,
        }

    data = st.session_state["estimate_data"]
    meta = st.session_state["estimate_meta"]
    est_city = meta["city"]
    est_kwh = meta["monthly_kwh"]
    est_obs = meta["obstruction_deg"]

    st.caption(
        f"**Showing Estimate For:** {est_city} • {meta['topology']} • "
        f"{est_kwh:,} kWh/mo • Sanctioned Load {meta['sanctioned_load']} kW"
    )

    if data.get("capped_by_sanctioned"):
        st.warning(
            f"PV capacity was capped at **{data['system_capacity_kw']} kW** to comply with your "
            f"**{meta['sanctioned_load']} kW** sanctioned load (NEPRA 2026 limit)."
        )
    if data.get("roof_warning"):
        st.warning(
            f"Estimated roof area required (**{data['solar_panels']['roof_area_sqft']} sq. ft.**) "
            "exceeds your entered roof area."
        )

    panels = data["solar_panels"]
    inv = data["inverter"]
    bat = data["battery_backup"]
    gen = data["energy_generation"]
    cost = data["cost_estimate"]
    fin = data["financials"]
    eng = data["engineering"]
    sun = data["sun_shading"]

    c1, c2, c3, c4, c5, c6 = st.columns(6)
    c1.metric("Capacity", f"{data['system_capacity_kw']} kW")
    c2.metric("Panels", f"{panels['count']} × {panels['panel_watts']}W")
    c3.metric("Inverter", f"{inv['capacity_kw']} kW")
    c4.metric("Battery", f"{bat['usable_kwh']} kWh" if bat["required"] else "None")
    c5.metric("Est. Cost", f"PKR {cost['total_pkr']:,.0f}")
    c6.metric("Payback", f"{fin['payback_years']} yrs")

    tabs = st.tabs([
        "Graphs & Financials",
        "Sun Path & Shading",
        "Engineering Design",
        "BOM & CSV Export",
        "NEPRA Net Billing",
    ])

    with tabs[0]:
        fig_gen = go.Figure()
        fig_gen.add_bar(x=MONTHS, y=gen["monthly_kwh"], name="Generation (kWh)")
        fig_gen.add_scatter(x=MONTHS, y=[est_kwh] * 12, mode="lines", name="Consumption (kWh)")
        fig_gen.update_layout(title=f"Monthly Generation vs. Consumption ({est_city})", barmode="group")
        st.plotly_chart(fig_gen, use_container_width=True)

        col_l, col_r = st.columns(2)
        breakdown = {k: v for k, v in cost["breakdown_pkr"].items() if v > 0}
        fig_pie = go.Figure(data=[go.Pie(labels=list(breakdown.keys()), values=list(breakdown.values()), hole=0.4)])
        fig_pie.update_layout(title="Cost Breakdown (PKR)")
        col_l.plotly_chart(fig_pie, use_container_width=True)

        cf = fin["cumulative_cashflow_25yr"]
        years = list(range(1, len(cf) + 1))
        fig_cf = go.Figure(go.Scatter(x=years, y=cf, mode="lines+markers", name="Cumulative Cashflow (PKR)"))
        fig_cf.add_hline(y=0, line_dash="dash")
        fig_cf.update_layout(
            title=f"25-Year Cumulative Cashflow (Est. ROI: {fin['roi_25yr_percent']}%)",
            xaxis_title="Year",
            yaxis_title="PKR",
        )
        col_r.plotly_chart(fig_cf, use_container_width=True)

        st.info(
            f"**Annual Self-Consumed:** {gen['self_consumed_kwh_yr']:,} kWh (valued at retail tariff)  |  "
            f"**Annual Exported:** {gen['exported_kwh_yr']:,} kWh (valued at net billing rate)  |  "
            f"**Year-1 Savings:** PKR {fin['annual_savings_pkr']:,}"
        )

    with tabs[1]:
        lat = CITIES[est_city]["lat"]
        sun_df = build_sun_path_df(lat, est_obs)
        fig_sun = go.Figure()
        for day, grp in sun_df.groupby("Day"):
            fig_sun.add_trace(go.Scatterpolar(
                r=90 - grp["Elevation"],
                theta=grp["Azimuth"],
                mode="lines+markers",
                name=day,
            ))
        ring_theta = list(range(0, 361, 10))
        fig_sun.add_trace(go.Scatterpolar(
            r=[90 - est_obs] * len(ring_theta),
            theta=ring_theta,
            mode="lines",
            name=f"Shade Limit ({est_obs}° elev)",
            line=dict(dash="dash"),
        ))
        fig_sun.update_layout(
            title=f"Polar Sun-Path Diagram — {est_city} (Center = Zenith, Outer = Horizon)",
            polar=dict(
                radialaxis=dict(range=[0, 90], tickvals=[0, 30, 60, 90], ticktext=["90°", "60°", "30°", "0°"]),
                angularaxis=dict(direction="clockwise", rotation=90),
            ),
        )
        st.plotly_chart(fig_sun, use_container_width=True)

        sc1, sc2, sc3 = st.columns(3)
        sc1.metric("Optimal Tilt", f"{sun['optimal_tilt_deg']}°")
        sc2.metric("Azimuth", f"{sun['azimuth_deg']}° (South)")
        sc3.metric("Min Row Spacing", f"{sun['row_spacing_ft']} ft")
        st.write(eng["shading_advice"])

    with tabs[2]:
        st.subheader("Array & Inverter")
        st.write(f"- **Strings / Layout:** {panels['strings_config']} | **Roof Area (incl. spacing):** {panels['roof_area_sqft']} sq. ft.")
        st.write(f"- **Inverter:** {inv['phase']} {inv['topology']}, {inv['mppt_count']} MPPTs, Window: {inv['vdc_window']}, AC Breaker: **{inv['ac_breaker_a']}A**")
        if bat["required"]:
            st.write(
                f"- **Battery Bank:** {bat['chemistry']} • {bat['module_count']} module(s) • "
                f"{bat['nominal_kwh']} kWh nominal / {bat['usable_kwh']} kWh usable • "
                f"{bat['autonomy_hours']} hrs @ {bat['critical_load_kw']} kW ({bat['dod_percent']}% DoD)"
            )

        st.subheader("DC Cabling")
        st.write(eng["dc_cabling"])

        st.subheader("Earthing System")
        st.write(eng["earthing_system"])

        st.subheader("Protection & Distribution")
        st.write(eng["protection_and_distribution"])

    with tabs[3]:
        bom_df = pd.DataFrame(data["bom"])
        st.dataframe(bom_df, use_container_width=True)
        st.metric("BOM Sum (Verified)", f"PKR {bom_df['est_cost_pkr'].sum():,.0f}")
        st.download_button(
            "Download BOM as CSV",
            data=bom_df.to_csv(index=False).encode("utf-8"),
            file_name=f"solar_bom_{est_city.lower()}.csv",
            mime="text/csv",
        )

    with tabs[4]:
        for item in eng["net_metering_requirements"]:
            st.markdown(f"- {item}")


if __name__ == "__main__":
    main()
