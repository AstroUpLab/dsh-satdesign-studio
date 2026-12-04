"""Real Flight-Proven Spacecraft Blind Benchmark Validation Suite.

Validates SatDesign Studio's Phase 0/A MDO sizing accuracy blindly against publicly
documented orbiting commercial spacecraft (SkySat-C, Capella Whitney, ICEYE-X, Varda W-1)
so users can see honest, quantitative calibration accuracy rather than black-box claims.
"""

from __future__ import annotations

from typing import Any, Dict, List, Optional

from .catalog import COTSCatalog
from .mdo import run_coupled_mdo
from .orbit import analyze_orbit
from .schema import MissionRequirements

FLIGHT_BENCHMARKS: List[Dict[str, Any]] = [
    {
        "id": "SKYSAT-C",
        "name": "SkySat-C (Planet Labs)",
        "mission_class": "商业高分光学遥感 (0.65m EO)",
        "source": "Planet Labs / eoPortal Public Mission Specs",
        "real_wet_mass_kg": 110.0,
        "real_bus_dims_m": [0.60, 0.60, 0.95],
        "real_orbit_km": 500.0,
        "requirements": {
            "mission_name": "Benchmark-SkySat-C",
            "mission_type": "eo_optical",
            "orbit_type": "SSO",
            "altitude_km": 500.0,
            "lifetime_years": 5.0,
            "target_resolution_m": 0.65,
            "onboard_ai": False,
            "max_wet_mass_kg": 150.0,
            "max_budget_usd": 3500000.0,
        },
    },
    {
        "id": "CAPELLA-WHITNEY",
        "name": "Capella Whitney (Capella Space)",
        "mission_class": "商业 X 波段微纳 SAR 雷达",
        "source": "Capella Space / FCC Public Filings",
        "real_wet_mass_kg": 107.0,
        "real_bus_dims_m": [0.70, 0.70, 1.00],
        "real_orbit_km": 525.0,
        "requirements": {
            "mission_name": "Benchmark-Capella-SAR",
            "mission_type": "sar",
            "orbit_type": "SSO",
            "altitude_km": 525.0,
            "lifetime_years": 3.0,
            "target_resolution_m": 0.5,
            "onboard_ai": False,
            "max_wet_mass_kg": 150.0,
            "max_budget_usd": 4500000.0,
        },
    },
    {
        "id": "ICEYE-X",
        "name": "ICEYE-X Class (ICEYE)",
        "mission_class": "商业轻量化 X 波段 SAR",
        "source": "ICEYE / eoPortal Public Mission Specs",
        "real_wet_mass_kg": 92.0,
        "real_bus_dims_m": [0.70, 0.60, 0.85],
        "real_orbit_km": 570.0,
        "requirements": {
            "mission_name": "Benchmark-ICEYE-X",
            "mission_type": "sar",
            "orbit_type": "SSO",
            "altitude_km": 570.0,
            "lifetime_years": 3.0,
            "target_resolution_m": 1.0,
            "onboard_ai": False,
            "max_wet_mass_kg": 130.0,
            "max_budget_usd": 4000000.0,
        },
    },
    {
        "id": "VARDA-W1",
        "name": "Varda W-1 (Winnebago-1)",
        "mission_class": "太空制药可返回式卫星 (90kg 返回舱 + 紧凑平台)",
        "source": "Varda Space / Rocket Lab Photon Public Filings",
        "real_wet_mass_kg": 140.0,
        "real_bus_dims_m": [0.70, 0.70, 0.90],
        "real_orbit_km": 500.0,
        "requirements": {
            "mission_name": "Benchmark-Varda-W1",
            "mission_type": "bio_science",
            "orbit_type": "LEO",
            "altitude_km": 500.0,
            "inclination_deg": 97.4,
            "lifetime_years": 0.5,
            "sample_return": True,
            "onboard_ai": False,
            "max_wet_mass_kg": 220.0,
            "max_budget_usd": 4000000.0,
        },
    },
]


def run_flight_benchmarks(catalog: Optional[COTSCatalog] = None) -> Dict[str, Any]:
    """Run blind MDO sizing against all real flight benchmarks and compute honest % errors."""
    cat = catalog or COTSCatalog()
    rows: List[Dict[str, Any]] = []
    abs_errors: List[float] = []

    for bm in FLIGHT_BENCHMARKS:
        req = MissionRequirements.from_dict(bm["requirements"])
        orbit = analyze_orbit(req)
        comps = cat.select_bom(req)
        b = run_coupled_mdo(req, orbit, comps)

        real_m = float(bm["real_wet_mass_kg"])
        pred_m = float(b.wet_mass_kg)
        err_pct = ((pred_m - real_m) / real_m) * 100.0
        abs_errors.append(abs(err_pct))

        real_vol = bm["real_bus_dims_m"][0] * bm["real_bus_dims_m"][1] * bm["real_bus_dims_m"][2]
        pred_vol = b.bus_dims_m[0] * b.bus_dims_m[1] * b.bus_dims_m[2]
        vol_err_pct = ((pred_vol - real_vol) / max(1e-4, real_vol)) * 100.0

        within_band = abs(err_pct) <= 20.0
        rows.append(
            {
                "id": bm["id"],
                "name": bm["name"],
                "mission_class": bm["mission_class"],
                "source": bm["source"],
                "real_wet_mass_kg": real_m,
                "pred_wet_mass_kg": round(pred_m, 1),
                "mass_error_pct": round(err_pct, 1),
                "real_bus_dims_mm": [int(x * 1000) for x in bm["real_bus_dims_m"]],
                "pred_bus_dims_mm": [int(round(x * 1000)) for x in b.bus_dims_m],
                "vol_error_pct": round(vol_err_pct, 1),
                "pred_solar_m2": b.solar_array_area_m2,
                "pred_avg_power_w": b.orbit_avg_power_w,
                "status": "PASS" if within_band else "WARN",
            }
        )

    mean_abs_err = sum(abs_errors) / max(1, len(abs_errors))
    pass_count = sum(1 for r in rows if r["status"] == "PASS")
    return {
        "suite": "SatDesign Phase 0/A Real-Flight Benchmark Calibration",
        "target_tolerance_pct": 20.0,
        "mean_abs_mass_error_pct": round(mean_abs_err, 1),
        "pass_count": pass_count,
        "total_count": len(rows),
        "benchmarks": rows,
        "note": "盲测验证：仅输入公开任务指标（轨道/寿命/载荷类别/分辨率），对比 MDO 自动估算湿重与真实入轨型号差异（Phase 0/A 行业容忍区间 ±20%）。",
    }
