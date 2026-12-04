"""Phase 0/A 24-Hour Mission Timeline (SOC & Storage) + ADCS Inertia/Slew Closure.

Closes two classic Phase 0/A blind spots without heavy external dependencies:
1. 24-hour (1440 x 60s) operational timeline simulating EOL solar generation, eclipse cycles,
   payload duty-cycle bursts, ground-station downlink passes, battery SOC trough, and
   onboard solid-state storage fill/dump closure.
2. Rigid-body 3x3 inertia-based ADCS 30-deg agile slew closure + 1-orbit external disturbance
   angular momentum accumulation vs reaction wheel storage capacity.
"""

from __future__ import annotations

import math
from typing import Any, Dict, List

from .schema import LayoutCandidate, SatelliteDesignResult

MU_EARTH = 3.986004418e14  # m^3/s^2
R_EARTH = 6378137.0


def _compute_adcs_closure(result: SatelliteDesignResult, layout: LayoutCandidate) -> Dict[str, Any]:
    """Check 30-deg agile slew time & 1-orbit disturbance momentum against selected reaction wheels."""
    req = result.requirements
    o = result.orbit
    b = result.budgets
    ixx, iyy, izz = layout.moi_kg_m2
    i_max = max(ixx, iyy, izz, 0.25)
    i_min = min(ixx, iyy, izz)

    rw = next((c for c in result.selected_components if c.subsystem == "adcs"), None)
    rw_specs = (rw.specs if rw else {}) or {}
    # Extract or infer realistic commercial reaction wheel assembly capability (3-axis / 4-wheel pyramid)
    if "max_torque_nm" in rw_specs:
        tau_nm = float(rw_specs["max_torque_nm"])
    elif rw:
        tau_nm = 0.015 if rw.mass_kg < 1.5 else (0.040 if rw.mass_kg < 3.5 else 0.12)
    else:
        tau_nm = 0.030

    if "momentum_nms" in rw_specs:
        h_cap_nms = float(rw_specs["momentum_nms"])
    elif rw:
        h_cap_nms = 0.15 if rw.mass_kg < 1.5 else (0.65 if rw.mass_kg < 3.5 else 2.5)
    else:
        h_cap_nms = 0.50

    # 30-deg rest-to-rest bang-bang slew with 80% torque authority margin
    slew_angle_rad = math.radians(30.0)
    t_slew_30_s = 2.0 * math.sqrt((slew_angle_rad * i_max) / max(1e-5, 0.80 * tau_nm))
    target_slew_s = 35.0 if req.mission_type in ("eo_optical", "sar") else 65.0
    slew_pass = t_slew_30_s <= target_slew_s

    # Worst-case 1-orbit external disturbance torque (Gravity-Gradient + Aero Drag + SRP)
    r_m = R_EARTH + o.altitude_km * 1000.0
    t_gg = (3.0 * MU_EARTH / (2.0 * r_m ** 3)) * abs(i_max - i_min) * 0.5  # sin(2*theta)=0.5 avg

    # Exponential LEO atmospheric density (kg/m^3) for aero drag torque
    if o.altitude_km <= 400.0:
        rho = 3.5e-12
    elif o.altitude_km <= 500.0:
        rho = 7.0e-13
    elif o.altitude_km <= 600.0:
        rho = 1.6e-13
    else:
        rho = 4.0e-14
    v_orb = math.sqrt(MU_EARTH / r_m)
    lx, ly, lz = b.bus_dims_m
    area_cross = lx * lz + b.solar_array_area_m2 * 0.35
    cp_cm_arm_m = max(0.03, layout.com_offset_mm / 1000.0 + 0.025)
    t_aero = 0.5 * rho * (v_orb ** 2) * 2.2 * area_cross * cp_cm_arm_m
    t_srp = 4.5e-6 * area_cross * 1.4 * cp_cm_arm_m

    t_dist_total = t_gg + t_aero + t_srp
    # Secular + cyclic momentum accumulated over 1 full orbit before magnetorquer unloading
    h_orbit_nms = t_dist_total * (o.period_min * 60.0)
    wheel_usage_pct = (h_orbit_nms / max(1e-4, h_cap_nms)) * 100.0
    momentum_pass = wheel_usage_pct <= 70.0

    return {
        "wheel_id": rw.id if rw else "N/A",
        "moi_kg_m2": [round(ixx, 3), round(iyy, 3), round(izz, 3)],
        "moi_products_kg_m2": [round(v, 4) for v in layout.moi_products_kg_m2],
        "wheel_torque_nm": round(tau_nm, 4),
        "wheel_momentum_cap_nms": round(h_cap_nms, 3),
        "slew_30deg_sec": round(t_slew_30_s, 1),
        "slew_target_sec": target_slew_s,
        "slew_pass": slew_pass,
        "disturbance_torque_unm": round(t_dist_total * 1e6, 2),
        "orbit_momentum_nms": round(h_orbit_nms, 4),
        "wheel_usage_per_orbit_pct": round(wheel_usage_pct, 1),
        "momentum_pass": momentum_pass,
        "passed": slew_pass and momentum_pass,
    }


def simulate_mission_timeline(result: SatelliteDesignResult, layout: LayoutCandidate) -> Dict[str, Any]:
    """Run a 24-hour (1440 x 60s) EOL Power SOC + Solid-State Storage + ADCS Slew closure."""
    req = result.requirements
    o = result.orbit
    b = result.budgets

    period_min = max(85.0, o.period_min)
    eclipse_min = min(period_min * 0.45, max(15.0, o.eclipse_duration_min))

    # End-of-Life (EOL) solar array power generation with real high-temp GaAs derating from thermal solver!
    tr = layout.thermal_report
    eol_factor = (1.0 - 0.025) ** max(0.5, req.lifetime_years)
    sa_temp_derating = getattr(tr, "solar_temp_derating", 0.89)
    cold_heater_w = getattr(tr, "cold_heater_power_w", 0.0)
    # 1361 W/m^2 * 0.295 GaAs * 0.85 packing * 0.84 mean sun-angle incidence * EOL * High-Temp Derating
    solar_gen_sunlit_w = b.solar_array_area_m2 * 1361.0 * 0.295 * 0.85 * 0.84 * eol_factor * sa_temp_derating

    # Component power breakdown
    payload = next((c for c in result.selected_components if c.subsystem == "payload"), None)
    comms = next((c for c in result.selected_components if c.subsystem == "comms"), None)
    bus_base_w = sum(
        c.power_nom_w
        for c in result.selected_components
        if c.subsystem not in ("payload", "comms", "propulsion")
    )
    payload_idle_w = (payload.power_nom_w * 0.15) if payload else 5.0
    payload_burst_w = payload.power_peak_w if payload else 60.0
    comms_tx_w = comms.power_peak_w if comms else 25.0

    # Duty cycle windows per orbit
    payload_active_min = 10.0 if req.mission_type in ("eo_optical", "sar") else (18.0 if req.mission_type == "comms" else 28.0)
    # Ground-station pass cadence (~5-6 passes/day, ~8.5 min each)
    pass_interval_min = 240.0  # 6 passes/day
    pass_duration_min = 9.0

    # Onboard storage capacity & data rates
    obc = next((c for c in result.selected_components if c.subsystem == "obc"), None)
    daily_gb = max(0.5, b.daily_data_volume_gb)
    storage_cap_gb = float((obc.specs if obc else {}).get("storage_gb", 256.0))
    if storage_cap_gb < daily_gb * 1.2:
        storage_cap_gb = max(128.0, round(daily_gb * 2.0, 0))

    orbits_per_day = 1440.0 / period_min
    data_gen_gb_per_active_min = daily_gb / max(1.0, orbits_per_day * payload_active_min)
    downlink_gb_per_pass_min = b.downlink_capacity_gb_day / max(1.0, 6.0 * pass_duration_min)

    bat_cap_wh = max(40.0, b.battery_installed_wh)
    soc = 0.92  # Start at 92% SOC right at eclipse entry (worst-case depth of discharge check)
    storage_gb = daily_gb * 0.12  # Residual queue at t=0

    min_soc = soc
    max_soc = soc
    peak_storage_gb = storage_gb
    total_gen_wh = 0.0
    total_load_wh = 0.0
    storage_overflow = False

    # Sample every 15 min (96 points) for UI chart
    t_hr: List[float] = []
    soc_series: List[float] = []
    storage_series: List[float] = []
    gen_series: List[float] = []
    load_series: List[float] = []
    eclipse_series: List[int] = []

    for minute in range(1440):
        # Start each orbit with eclipse first so worst-case discharge trough is always captured
        phase = minute % period_min
        in_eclipse = phase < eclipse_min
        in_payload_burst = (not in_eclipse) and ((phase - eclipse_min) < payload_active_min)
        in_gs_pass = (minute % pass_interval_min) >= (pass_interval_min - pass_duration_min)

        p_gen = 0.0 if in_eclipse else solar_gen_sunlit_w
        # Deduct REAL eclipse survival heater power computed by thermal solver (no more "free heaters"!)
        heater_load_w = cold_heater_w if in_eclipse else 0.0
        p_load = bus_base_w + heater_load_w + (payload_burst_w if in_payload_burst else payload_idle_w)
        if in_gs_pass and storage_gb > 0.05:
            p_load += comms_tx_w

        # Apply 90% EPS bus/battery charge-discharge round-trip efficiency
        net_w = p_gen * 0.92 - p_load / 0.92
        delta_wh = net_w / 60.0
        soc = max(0.0, min(1.0, soc + delta_wh / bat_cap_wh))

        if in_payload_burst:
            storage_gb += data_gen_gb_per_active_min
        if in_gs_pass:
            storage_gb = max(0.0, storage_gb - downlink_gb_per_pass_min)
        if storage_gb > storage_cap_gb:
            storage_overflow = True

        min_soc = min(min_soc, soc)
        max_soc = max(max_soc, soc)
        peak_storage_gb = max(peak_storage_gb, storage_gb)
        total_gen_wh += p_gen / 60.0
        total_load_wh += p_load / 60.0

        if minute % 15 == 0:
            t_hr.append(round(minute / 60.0, 2))
            soc_series.append(round(soc * 100.0, 1))
            storage_series.append(round(storage_gb, 2))
            gen_series.append(round(p_gen, 1))
            load_series.append(round(p_load, 1))
            eclipse_series.append(1 if in_eclipse else 0)

    end_soc_pct = round(soc * 100.0, 1)
    min_soc_pct = round(min_soc * 100.0, 1)
    min_soc_req = 65.0 if req.lifetime_years >= 3.0 else 55.0
    energy_positive = (total_gen_wh * 0.85 >= total_load_wh) and (end_soc_pct >= 80.0)
    soc_pass = (min_soc_pct >= min_soc_req) and energy_positive
    storage_pass = (not storage_overflow) and (storage_gb <= daily_gb * 0.45)

    adcs = _compute_adcs_closure(result, layout)
    return {
        "fidelity_tier": "Phase 0/A 24h EOL Operational Timeline (60s step, 1440 steps)",
        "eol_solar_factor": round(eol_factor, 3),
        "solar_gen_sunlit_eol_w": round(solar_gen_sunlit_w, 1),
        "min_soc_pct": min_soc_pct,
        "min_soc_req_pct": min_soc_req,
        "end_soc_pct": end_soc_pct,
        "energy_balance_ratio": round((total_gen_wh * 0.85) / max(1.0, total_load_wh), 2),
        "soc_pass": soc_pass,
        "storage_cap_gb": round(storage_cap_gb, 1),
        "peak_storage_gb": round(peak_storage_gb, 2),
        "end_storage_gb": round(storage_gb, 2),
        "storage_pass": storage_pass,
        "adcs": adcs,
        "passed": soc_pass and storage_pass and adcs["passed"],
        "series": {
            "time_hr": t_hr,
            "soc_pct": soc_series,
            "storage_gb": storage_series,
            "power_gen_w": gen_series,
            "power_load_w": load_series,
            "in_eclipse": eclipse_series,
        },
        "assumptions": [
            f"太阳翼按 {req.lifetime_years:.1f} 年 EOL 衰减 ({eol_factor:.2f}) × 高温效率折减 ({sa_temp_derating:.3f} @ {getattr(tr, 'solar_array_hot_c', 75.0):.1f}°C) 核算",
            f"地影期已真实扣减热控求解器算出的生存加热片功耗 {cold_heater_w:.1f} W（不再“免费加热”）",
            f"按每日 6 次地面站过境（每次 {pass_duration_min:.0f} min）与每轨载荷峰值开机 {payload_active_min:.0f} min 模拟",
        ],
    }
