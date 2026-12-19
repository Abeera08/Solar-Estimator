"""Deterministic engineering, pricing, and financial engine for Pakistan (Dec 2026)."""

from __future__ import annotations

import math
from typing import Any

# Market panel pricing benchmarks (PKR/W, Tier-1 N-Type TOPCon/HJT/BC, Dec 2026)
PANEL_RATE_PER_W = {
    585: 40.0,
    615: 40.5,
    645: 41.5,
    700: 40.0,
}

# Realistic Pakistan market unit rates (PKR, Dec 2026)
BATTERY_COST_PER_5KWH = 310_000  # LiFePO4 51.2V 100Ah (5.12 kWh) module
BATTERY_COST_TUBULAR_2_4KWH = 75_000  # 12V ~200Ah tubular block (used if user chooses tubular)

SHADING_PR_FACTORS = {
    "None": 0.81,
    "Light": 0.77,
    "Moderate": 0.72,
    "Heavy": 0.65,
}

# Monthly seasonal irradiation multipliers relative to city annual average PSH
SEASONAL_FACTORS = [0.76, 0.86, 1.00, 1.12, 1.22, 1.24, 1.10, 1.04, 1.02, 0.96, 0.84, 0.74]
MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]


def _inverter_cost_pkr(inverter_kw: float, topology: str) -> int:
    """Approximate inverter market price in PKR (Dec 2026)."""
    if topology == "On-Grid":
        base_per_kw = 28_000 if inverter_kw <= 15 else 24_000
        return int(round(max(140_000, inverter_kw * base_per_kw), -3))
    if topology == "Hybrid":
        if inverter_kw <= 6:
            return 280_000
        if inverter_kw <= 10:
            return 480_000
        if inverter_kw <= 12:
            return 560_000
        return int(round(inverter_kw * 50_000, -3))
    # Off-Grid
    return int(round(max(160_000, inverter_kw * 34_000), -3))


def _mounting_cost_per_kw(sector: str) -> int:
    return 10_500 if sector == "Residential" else 9_500


def _cabling_earthing_cost(capacity_kw: float) -> int:
    if capacity_kw <= 6:
        return 65_000
    if capacity_kw <= 12:
        return 105_000
    if capacity_kw <= 25:
        return 175_000
    return int(round(175_000 + (capacity_kw - 25) * 4_500, -3))


def _protection_install_cost(capacity_kw: float, topology: str) -> int:
    base = 55_000 + capacity_kw * 11_000
    if topology == "Hybrid":
        base += 25_000
    return int(round(base, -3))


def _net_billing_cost(capacity_kw: float, topology: str) -> tuple[int, int]:
    """Returns (nepra_app_fee_pkr, total_metering_and_filing_pkr)."""
    if topology == "Off-Grid":
        return 0, 0
    nepra_fee = int(math.ceil(capacity_kw) * 1_000)
    # Bi-directional meter, SLD, DISCO file processing & earthing certification
    if capacity_kw <= 10:
        filing = 85_000
    elif capacity_kw <= 25:
        filing = 120_000
    else:
        filing = 220_000
    return nepra_fee, filing + nepra_fee


def _pick_inverter_kw(dc_kw: float, sanctioned_load_kw: float, topology: str) -> float:
    standard_sizes = [3, 5, 6, 8, 10, 12, 15, 20, 25, 30, 40, 50, 60, 80, 100, 125, 150, 200, 250]
    target = dc_kw / 1.15  # Allow modest DC/AC oversizing
    if topology != "Off-Grid":
        target = min(target, sanctioned_load_kw)
    for sz in standard_sizes:
        if sz >= target:
            return float(sz)
    return float(math.ceil(target / 10.0) * 10)


def compute_solar_estimate(params: dict[str, Any]) -> dict[str, Any]:
    sector = params["sector"]
    topology = params["topology"]
    city = params["city"]
    lat = float(params["latitude"])
    psh = float(params["peak_sun_hours"])
    monthly_kwh = float(params["monthly_kwh"])
    sanctioned_load_kw = float(params["sanctioned_load_kw"])
    daytime_share_pct = float(params["daytime_load_share_pct"])
    backup_hours = float(params["backup_hours"])
    critical_load_kw = float(params.get("critical_load_kw", 2.0))
    panel_watts = int(params["preferred_panel_watts"])
    shading_level = params["shading_level"]
    obstruction_deg = float(params["obstruction_angle_deg"])
    import_tariff = float(params["import_tariff_pkr_kwh"])
    export_rate = float(params["export_buyback_pkr_kwh"])
    available_roof_sqft = float(params.get("roof_area_sqft", 0))
    battery_chemistry = params.get("battery_chemistry", "LiFePO4 51.2V")

    # 1. Combined Performance Ratio (avoid double-counting shading & parapet angle)
    base_pr = SHADING_PR_FACTORS.get(shading_level, 0.78)
    horizon_loss = max(0.0, (obstruction_deg - 10.0) * 0.004)  # gentle penalty above 10 deg
    effective_pr = max(0.55, round(base_pr - horizon_loss, 3))

    # 2. Target DC capacity from energy demand
    daily_kwh_need = monthly_kwh / 30.0
    raw_dc_kw = daily_kwh_need / max(0.1, psh * effective_pr)

    # Cap grid-tied systems at sanctioned load (NEPRA 2026 rule)
    capped_by_sanctioned = False
    if topology in ("On-Grid", "Hybrid") and raw_dc_kw > sanctioned_load_kw:
        target_dc_kw = sanctioned_load_kw
        capped_by_sanctioned = True
    else:
        target_dc_kw = raw_dc_kw

    panel_count = max(2, int(math.ceil((target_dc_kw * 1000.0) / panel_watts)))
    system_capacity_kw = round((panel_count * panel_watts) / 1000.0, 2)

    # Ensure rounding up panel count does not exceed sanctioned load for net billing
    if topology in ("On-Grid", "Hybrid") and system_capacity_kw > sanctioned_load_kw and panel_count > 2:
        panel_count -= 1
        system_capacity_kw = round((panel_count * panel_watts) / 1000.0, 2)

    inverter_kw = _pick_inverter_kw(system_capacity_kw, sanctioned_load_kw, topology)
    dc_ac_ratio = round(system_capacity_kw / max(1.0, inverter_kw), 2)

    # Strings & realistic roof footprint (incl. walkways + inter-row spacing)
    if inverter_kw <= 6:
        phase = "Single-Phase"
        mppt_count = 2
        vdc_window = "120-500V"
        strings = 1 if panel_count <= 10 else 2
    else:
        phase = "Three-Phase"
        mppt_count = 2 if inverter_kw <= 15 else 3
        vdc_window = "200-850V"
        strings = max(2, math.ceil(panel_count / 12))

    per_string = math.ceil(panel_count / strings)
    strings_config = f"{strings} string(s) of ~{per_string} panels"

    # Typical 585W-700W panel footprint ~28-33 sq ft, with ~2.2x tilt/spacing/walkway factor
    module_sqft = 28.0 if panel_watts <= 615 else 33.0
    roof_area_sqft = int(round(panel_count * module_sqft * 2.1))
    roof_warning = bool(available_roof_sqft > 0 and roof_area_sqft > available_roof_sqft)

    # 3. Battery sizing (ONLY for Hybrid / Off-Grid)
    if topology == "On-Grid" or backup_hours <= 0:
        battery_backup = {
            "required": False,
            "chemistry": "None",
            "usable_kwh": 0.0,
            "nominal_kwh": 0.0,
            "dod_percent": 0,
            "module_count": 0,
            "autonomy_hours": 0.0,
            "critical_load_kw": 0.0,
        }
        battery_cost = 0
    else:
        if "Tubular" in battery_chemistry:
            dod = 0.50
            rt_eff = 0.80
            module_nom_kwh = 2.4
            mod_cost = BATTERY_COST_TUBULAR_2_4KWH
            chem_label = "Tubular Lead-Acid"
        else:
            dod = 0.85
            rt_eff = 0.94
            module_nom_kwh = 5.12
            mod_cost = BATTERY_COST_PER_5KWH
            chem_label = "LiFePO4 51.2V"

        required_usable_kwh = critical_load_kw * backup_hours
        required_nominal_kwh = required_usable_kwh / (dod * rt_eff)
        module_count = max(1, int(math.ceil(required_nominal_kwh / module_nom_kwh)))
        nominal_kwh = round(module_count * module_nom_kwh, 2)
        usable_kwh = round(nominal_kwh * dod * rt_eff, 2)
        actual_autonomy = round(usable_kwh / max(0.25, critical_load_kw), 1)
        battery_cost = module_count * mod_cost

        battery_backup = {
            "required": True,
            "chemistry": chem_label,
            "usable_kwh": usable_kwh,
            "nominal_kwh": nominal_kwh,
            "dod_percent": int(dod * 100),
            "module_count": module_count,
            "autonomy_hours": actual_autonomy,
            "critical_load_kw": critical_load_kw,
        }

    # 4. Energy generation (12-month seasonal curve)
    monthly_gen = [
        round(system_capacity_kw * psh * sf * 30.4 * effective_pr)
        for sf in SEASONAL_FACTORS
    ]
    annual_gen = sum(monthly_gen)
    daily_avg_gen = round(annual_gen / 365.0, 1)

    # 5. Deterministic Bill of Materials & Costing
    panel_rate_w = PANEL_RATE_PER_W.get(panel_watts, 40.0)
    panel_unit_price = int(round(panel_watts * panel_rate_w, -2))
    panels_cost = panel_count * panel_unit_price
    inverter_cost = _inverter_cost_pkr(inverter_kw, topology)
    structure_cost = int(round(system_capacity_kw * _mounting_cost_per_kw(sector), -3))
    cabling_cost = _cabling_earthing_cost(system_capacity_kw)
    protection_cost = _protection_install_cost(system_capacity_kw, topology)
    nepra_fee, total_metering_cost = _net_billing_cost(system_capacity_kw, topology)

    bom = [
        {
            "item": f"{panel_watts}W N-Type TOPCon Bifacial Panel",
            "spec": f"Tier-1 A-Grade, {panel_watts}W, 10% GST incl.",
            "qty": panel_count,
            "unit": "pcs",
            "est_cost_pkr": panels_cost,
        },
        {
            "item": f"{int(inverter_kw)} kW {phase} {topology} Inverter",
            "spec": f"{mppt_count} MPPT, {vdc_window}, IP65",
            "qty": 1,
            "unit": "pcs",
            "est_cost_pkr": inverter_cost,
        },
    ]
    if battery_backup["required"]:
        bom.append({
            "item": f"{battery_backup['chemistry']} Battery Module",
            "spec": f"{battery_backup['nominal_kwh'] / battery_backup['module_count']:.2f} kWh nominal, {battery_backup['dod_percent']}% DoD",
            "qty": battery_backup["module_count"],
            "unit": "pcs",
            "est_cost_pkr": battery_cost,
        })

    bom.extend([
        {
            "item": "Mounting Structure (L2/L3 GI / Aluminum)",
            "spec": f"Tilt {round(lat, 1)}°, corrosion-resistant",
            "qty": round(system_capacity_kw, 1),
            "unit": "kW",
            "est_cost_pkr": structure_cost,
        },
        {
            "item": "DC/AC Cabling & Earthing Kit",
            "spec": "UV-rated XLPE DC cable, AC cable, copper earthing rods",
            "qty": 1,
            "unit": "kit",
            "est_cost_pkr": cabling_cost,
        },
        {
            "item": "Protection, DBs & Installation",
            "spec": "DC/AC MCB/MCCB, Type II SPDs, isolators, commissioning",
            "qty": 1,
            "unit": "package",
            "est_cost_pkr": protection_cost,
        },
    ])

    if topology != "Off-Grid":
        bom.append({
            "item": "NEPRA Net Billing & Bi-Directional Metering",
            "spec": f"Rs 1,000/kW app fee ({nepra_fee:,} PKR) + meter/SLD/DISCO filing",
            "qty": int(math.ceil(system_capacity_kw)),
            "unit": "kW",
            "est_cost_pkr": total_metering_cost,
        })

    total_pkr = sum(item["est_cost_pkr"] for item in bom)
    breakdown_pkr = {
        "Solar Panels": panels_cost,
        "Inverter": inverter_cost,
        "Batteries": battery_cost,
        "Mounting Structure": structure_cost,
        "DC/AC Cabling & Earthing": cabling_cost,
        "Protection & Installation": protection_cost,
        "Net Billing / Metering": total_metering_cost,
    }

    # 6. Split-bucket NEPRA 2026 Net Billing Financials
    annual_consumption = monthly_kwh * 12.0
    daytime_frac = daytime_share_pct / 100.0
    direct_self_use_kwh = min(annual_gen, annual_consumption * daytime_frac)

    remaining_gen = max(0.0, annual_gen - direct_self_use_kwh)
    remaining_demand = max(0.0, annual_consumption - direct_self_use_kwh)

    if battery_backup["required"]:
        # One cycle/day max shifted through battery up to evening demand
        max_battery_shift_yr = battery_backup["usable_kwh"] * 300.0
        battery_shifted_kwh = min(remaining_gen, remaining_demand, max_battery_shift_yr)
    else:
        battery_shifted_kwh = 0.0

    self_consumed_kwh = direct_self_use_kwh + battery_shifted_kwh
    exported_kwh = max(0.0, annual_gen - self_consumed_kwh) if topology != "Off-Grid" else 0.0

    year1_savings = round(self_consumed_kwh * import_tariff + exported_kwh * export_rate)
    payback_years = round(total_pkr / max(1.0, year1_savings), 2)

    # 25-year cumulative cashflow with 0.5%/yr panel degradation, 5%/yr tariff escalation,
    # and battery replacement in Year 10 (LiFePO4) / Year 4, 8, 12, 16, 20 (Tubular)
    cum = -total_pkr
    cf_25yr = []
    repl_years = set()
    if battery_backup["required"]:
        repl_years = {10, 20} if "LiFePO4" in battery_backup["chemistry"] else {4, 8, 12, 16, 20}

    for yr in range(1, 26):
        deg = (1.0 - 0.005) ** (yr - 1)
        esc = (1.0 + 0.05) ** (yr - 1)
        om_cost = total_pkr * 0.008 * ((1.0 + 0.03) ** (yr - 1))
        bat_repl = battery_cost * 0.85 if yr in repl_years else 0.0
        net_yr = (year1_savings * deg * esc) - om_cost - bat_repl
        cum += net_yr
        cf_25yr.append(round(cum))

    roi_25yr_pct = round((cf_25yr[-1] / max(1.0, total_pkr)) * 100.0, 1)

    # 7. Sun-path & inter-row spacing
    optimal_tilt = round(lat, 1)
    # Row spacing for 2.2m tilted module portrait height at winter solstice noon elevation
    winter_noon_elev = max(15.0, 90.0 - lat - 23.44)
    tilt_rad = math.radians(optimal_tilt)
    row_height_m = 2.2 * math.sin(tilt_rad)
    spacing_m = row_height_m / math.tan(math.radians(winter_noon_elev))
    row_spacing_ft = round(spacing_m * 3.28084, 1)

    # 8. AC Breaker sizing (3-phase 400V or single-phase 230V)
    if phase == "Three-Phase":
        ac_current = (inverter_kw * 1000.0) / (1.732 * 400.0 * 0.95)
    else:
        ac_current = (inverter_kw * 1000.0) / (230.0 * 0.95)
    ac_breaker_a = next((b for b in [16, 20, 25, 32, 40, 50, 63, 80, 100, 125, 160, 200, 250] if b >= ac_current * 1.25), 250)

    return {
        "system_capacity_kw": system_capacity_kw,
        "dc_ac_ratio": dc_ac_ratio,
        "effective_pr": effective_pr,
        "capped_by_sanctioned": capped_by_sanctioned,
        "roof_warning": roof_warning,
        "solar_panels": {
            "panel_watts": panel_watts,
            "count": panel_count,
            "strings_config": strings_config,
            "roof_area_sqft": roof_area_sqft,
        },
        "inverter": {
            "capacity_kw": int(inverter_kw),
            "phase": phase,
            "topology": topology,
            "mppt_count": mppt_count,
            "vdc_window": vdc_window,
            "ac_breaker_a": ac_breaker_a,
        },
        "battery_backup": battery_backup,
        "energy_generation": {
            "daily_kwh": daily_avg_gen,
            "annual_kwh": annual_gen,
            "monthly_kwh": monthly_gen,
            "self_consumed_kwh_yr": round(self_consumed_kwh),
            "exported_kwh_yr": round(exported_kwh),
        },
        "cost_estimate": {
            "total_pkr": total_pkr,
            "net_metering_fee_pkr": total_metering_cost,
            "cost_per_watt_pkr": round(total_pkr / max(1.0, system_capacity_kw * 1000.0), 1),
            "breakdown_pkr": breakdown_pkr,
        },
        "financials": {
            "annual_savings_pkr": year1_savings,
            "payback_years": payback_years,
            "roi_25yr_percent": roi_25yr_pct,
            "cumulative_cashflow_25yr": cf_25yr,
        },
        "bom": bom,
        "sun_shading": {
            "optimal_tilt_deg": optimal_tilt,
            "azimuth_deg": 180,
            "row_spacing_ft": row_spacing_ft,
            "summer_max_elev_deg": round(90.0 - abs(lat - 23.44), 1),
            "equinox_max_elev_deg": round(90.0 - lat, 1),
            "winter_max_elev_deg": round(winter_noon_elev, 1),
            "shading_notes": (
                f"City: {city} | Effective PR: {effective_pr:.2f} | "
                f"Obstruction angle {obstruction_deg:.0f}° | Keep row spacing ≥ {row_spacing_ft} ft."
            ),
        },
        "default_nepra_checklist": [
            f"NEPRA Prosumer Regulations 2026 (Net Billing, S.R.O. 251(I)/2026): export credited at ~PKR {export_rate}/kWh vs import PKR {import_tariff}/kWh.",
            f"Sanctioned Load Check: PV {system_capacity_kw} kW vs sanctioned load {sanctioned_load_kw} kW ({'CAPPED' if capped_by_sanctioned else 'OK'}).",
            f"Connection Phase: 3-phase (400V/11kV) required for net billing ({phase} inverter selected).",
            f"Approval Path: {'NEPRA concurrence required (>25 kW)' if system_capacity_kw > 25 else 'Direct DISCO approval (≤25 kW)'}.",
            f"Load-Flow Study: {'Required (≥250 kW)' if system_capacity_kw >= 250 else 'Not required (<250 kW)'}.",
            f"Transformer Limit: Distribution transformer loading must stay ≤80%.",
            f"One-Time Application Fee: Rs 1,000/kW (PKR {nepra_fee:,}) + bi-directional meter & 5-year renewable agreement.",
        ],
    }
