"""City irradiance defaults and Groq engineering-notes prompt (Pakistan, Dec 2026)."""

CITIES = {
    "Karachi": {"lat": 24.8607, "lon": 67.0011, "psh": 5.4},
    "Lahore": {"lat": 31.5204, "lon": 74.3587, "psh": 5.0},
    "Islamabad": {"lat": 33.6844, "lon": 73.0479, "psh": 4.8},
    "Rawalpindi": {"lat": 33.5651, "lon": 73.0169, "psh": 4.8},
    "Faisalabad": {"lat": 31.4504, "lon": 73.1350, "psh": 5.0},
    "Multan": {"lat": 30.1575, "lon": 71.5249, "psh": 5.2},
    "Peshawar": {"lat": 34.0151, "lon": 71.5249, "psh": 4.7},
    "Quetta": {"lat": 30.1798, "lon": 66.9750, "psh": 6.0},
    "Hyderabad": {"lat": 25.3960, "lon": 68.3578, "psh": 5.5},
    "Sukkur": {"lat": 27.7052, "lon": 68.8574, "psh": 5.5},
    "Sialkot": {"lat": 32.4945, "lon": 74.5229, "psh": 4.9},
    "Gujranwala": {"lat": 32.1877, "lon": 74.1945, "psh": 5.0},
}

SYSTEM_PROMPT = """
You are a Senior Solar PV Systems Engineer in Pakistan.
All numeric sizing, BOM pricing, generation, and financial cashflows are already computed deterministically in Python.
Your ONLY job is to return concise, accurate engineering design prose in STRICT JSON (no markdown fences):
{
  "dc_cabling": "string (recommended 4mm2/6mm2/10mm2 UV XLPE tinned copper cable, voltage drop <2%, MC4 notes)",
  "earthing_system": "string (separate DC, AC, and LA pits, copper rod depth, <2-5 ohm target)",
  "protection_and_distribution": "string (match the exact inverter AC breaker rating provided, DC MCBs, Type II SPDs, isolator, ATS for Hybrid/Off-Grid)",
  "shading_advice": "string (site-specific note referencing the selected city and obstruction angle)",
  "net_metering_requirements": ["string", "..."]
}
"""
