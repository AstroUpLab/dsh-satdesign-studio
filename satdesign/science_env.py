"""V0.9 Space Science Environment & Atmospheric Re-entry Verification Engine.

Models:
1. Microgravity Residual Acceleration Budget (ug): Gravity-gradient, LEO drag, rotation & wheel micro-vibration.
2. Space Radiation Environment (TID krad/yr & Biological Dose mGy/day) scaled by altitude, inclination (SAA/polar) & Al shielding.
3. Ballistic Re-entry Capsule Aerothermodynamics (De-orbit dV, Allen-Eggers peak g, Sutton-Graves heat flux, TPS & parachute).
"""

from __future__ import annotations

import math
from typing import Any, Dict, Optional

from .orbit import MU_EARTH_KM3_S2, R_EARTH_KM
from .schema import LayoutCandidate, SatelliteDesignResult

G0_M_S2 = 9.80665


def compute_deorbit_delta_v_m_s(altitude_km: float, entry_perigee_km: float = 65.0) -> float:
    """Exact Hohmann de-orbit retro-burn Delta-V from circular LEO to atmospheric entry interface."""
    r1 = R_EARTH_KM + altitude_km
    r2 = R_EARTH_KM + entry_perigee_km
    v_circ = math.sqrt(MU_EARTH_KM3_S2 / r1)
    a_trans = 0.5 * (r1 + r2)
    v_apo = math.sqrt(MU_EARTH_KM3_S2 * (2.0 / r1 - 1.0 / a_trans))
    return max(0.0, (v_circ - v_apo) * 1000.0)


def _estimate_leo_density_kg_m3(altitude_km: float) -> float:
    ref = [
        (350.0, 9.5e-12),
        (450.0, 1.9e-12),
        (500.0, 7.0e-13),
        (600.0, 1.5e-13),
        (700.0, 3.6e-14),
        (800.0, 1.2e-14),
    ]
    if altitude_km <= ref[0][0]:
        return ref[0][1]
    if altitude_km >= ref[-1][0]:
        return ref[-1][1]
    for (h0, r0), (h1, r1) in zip(ref[:-1], ref[1:]):
        if h0 <= altitude_km <= h1:
            t = (altitude_km - h0) / (h1 - h0)
            return math.exp(math.log(r0) * (1.0 - t) + math.log(r1) * t)
    return 7.0e-13


def analyze_microgravity(
    result: SatelliteDesignResult,
    layout: LayoutCandidate,
) -> Dict[str, Any]:
    """Compute quasi-steady & peak microgravity residual acceleration (micro-g) at the payload."""
    o = result.orbit
    b = result.budgets
    payload = next((p for p in layout.placements if p.spec.subsystem == "payload"), layout.placements[0])
    rw = next((p for p in layout.placements if p.spec.subsystem == "adcs"), None)

    # 3D offset from spacecraft CoM to payload center
    dx = payload.center_m[0] - layout.com_m[0]
    dy = payload.center_m[1] - layout.com_m[1]
    dz = payload.center_m[2] - layout.com_m[2]
    r_offset_m = math.sqrt(dx * dx + dy * dy + dz * dz)

    # 1. Orbital Gravity-Gradient acceleration: a_gg = 3 * omega_orb^2 * r
    omega_orb = 2.0 * math.pi / (o.period_min * 60.0)
    a_gg_ug = (3.0 * (omega_orb ** 2) * r_offset_m / G0_M_S2) * 1e6

    # 2. Atmospheric Drag quasi-steady deceleration: a_drag = 0.5 * rho * v^2 * Cd * A / m
    rho = _estimate_leo_density_kg_m3(o.altitude_km)
    v_m_s = o.velocity_km_s * 1000.0
    cross_area_m2 = b.bus_dims_m[0] * b.bus_dims_m[2] + 0.55 * b.solar_array_area_m2
    a_drag_ug = (0.5 * rho * (v_m_s ** 2) * 2.2 * cross_area_m2 / max(10.0, b.wet_mass_kg) / G0_M_S2) * 1e6

    # 3. Attitude rotation centrifugal term in quiet science mode (~0.02 deg/s drift)
    omega_body = math.radians(0.02)
    a_rot_ug = ((omega_body ** 2) * r_offset_m / G0_M_S2) * 1e6

    # 4. Reaction wheel micro-vibration jitter: F_unb = U_s * omega^2, a_rw = (F_unb * T_iso) / m_sat!
    # Typical commercial static unbalance U_s (kg*m) & quiet-science hold speed (RPM) + elastomer transmissibility 0.35
    sat_mass = max(20.0, b.wet_mass_kg)
    if rw and float(rw.spec.specs.get("momentum_nms", 0.5)) <= 0.25:
        u_static_kg_m = 1.6e-7  # ~0.16 g*mm micro-wheel balance grade
        omega_rw = 2.0 * math.pi * (1800.0 / 60.0)  # 1800 RPM quiet hold
        f_unb_n = u_static_kg_m * (omega_rw ** 2)
        a_rw_jitter_ug = (f_unb_n * 0.35 / sat_mass / G0_M_S2) * 1e6
        rw_note = f"{rw.spec.id} 低微振飞轮 (Us=0.16g·mm @ 1800rpm, m={sat_mass:.0f}kg)"
    else:
        u_static_kg_m = 7.5e-7  # ~0.75 g*mm agile wheel static unbalance
        omega_rw = 2.0 * math.pi * (2400.0 / 60.0)  # 2400 RPM nominal hold
        f_unb_n = u_static_kg_m * (omega_rw ** 2)
        a_rw_jitter_ug = (f_unb_n * 0.45 / sat_mass / G0_M_S2) * 1e6
        rw_note = f"{rw.spec.id if rw else 'ADCS'} 敏捷飞轮 (Us=0.75g·mm @ 2400rpm, m={sat_mass:.0f}kg)"

    quasi_steady_ug = a_gg_ug + a_drag_ug + a_rot_ug
    peak_total_ug = quasi_steady_ug + a_rw_jitter_ug
    req_ug = float(payload.spec.specs.get("micro_g_req_ug", 100.0))
    passed = peak_total_ug <= req_ug

    return {
        "payload_com_offset_mm": round(r_offset_m * 1000.0, 1),
        "gravity_gradient_ug": round(a_gg_ug, 3),
        "atmospheric_drag_ug": round(a_drag_ug, 3),
        "rotation_ug": round(a_rot_ug, 4),
        "rw_jitter_ug": round(a_rw_jitter_ug, 2),
        "quasi_steady_ug": round(quasi_steady_ug, 3),
        "peak_total_ug": round(peak_total_ug, 2),
        "requirement_ug": round(req_ug, 1),
        "rw_note": rw_note,
        "passed": passed,
    }


def analyze_radiation(
    result: SatelliteDesignResult,
    shielding_mm_al: float = 5.0,
) -> Dict[str, Any]:
    """Estimate LEO Total Ionizing Dose (krad Si) & Biological Absorbed Dose (mGy/day).

    Calibrated to ISS (~420 km, 51.6 deg -> ~0.32 mGy/day, ~0.8 krad/yr behind 5mm Al)
    and steep inner Van Allen proton belt rise above 550-800 km & polar cusp > 60 deg.
    """
    h = result.orbit.altitude_km
    inc = result.orbit.inclination_deg
    life_yr = result.requirements.lifetime_years

    # Altitude scaling through lower edge of inner Van Allen proton belt (AP8/AE8 curve fit)
    if h <= 450.0:
        alt_factor = 0.65 + 0.35 * ((h - 350.0) / 100.0)
    elif h <= 650.0:
        alt_factor = 1.0 * math.exp((h - 450.0) / 145.0)
    else:
        alt_factor = 3.97 * math.exp((h - 650.0) / 180.0)
    alt_factor = max(0.35, alt_factor)

    # Inclination factor: low-inc (<30 deg) misses polar horn & deep SAA; polar/SSO (>65 deg) adds polar electron/SPE dose
    if inc < 30.0:
        inc_factor = 0.65
    elif inc <= 55.0:
        inc_factor = 0.85 + 0.30 * ((inc - 30.0) / 25.0)
    else:
        inc_factor = 1.15 + 0.75 * ((inc - 55.0) / 43.0)

    # Aluminum shielding attenuation (exponential dose-depth curve around 5mm reference)
    shield_factor = math.exp(-0.22 * (shielding_mm_al - 5.0))

    # Annual silicon TID (krad/yr) & mission total TID
    tid_krad_yr = 0.78 * alt_factor * inc_factor * shield_factor
    total_tid_krad = tid_krad_yr * life_yr
    cots_limit_krad = 20.0  # Typical commercial rad-tolerant smallsat avionics limit (20 krad)

    # Biological absorbed dose rate calibrated to ISS benchmark (~0.28 mGy/day at 420km/51.6deg, 5mm Al)
    bio_mgy_day = 0.28 * alt_factor * inc_factor * shield_factor
    mission_bio_gy = (bio_mgy_day * 365.25 * life_yr) / 1000.0

    # For live mammalian cell / pharma experiments, < 1.0 mGy/day is ideal low-background LEO
    bio_dose_ok = bio_mgy_day <= 1.2
    electronics_ok = total_tid_krad <= cots_limit_krad

    return {
        "shielding_mm_al": round(shielding_mm_al, 1),
        "tid_krad_per_year": round(tid_krad_yr, 2),
        "mission_tid_krad": round(total_tid_krad, 2),
        "electronics_limit_krad": cots_limit_krad,
        "electronics_pass": electronics_ok,
        "bio_dose_mgy_day": round(bio_mgy_day, 3),
        "mission_bio_dose_gy": round(mission_bio_gy, 3),
        "bio_dose_pass": bio_dose_ok,
        "orbit_radiation_grade": (
            "优 (低辐射生物友好轨道)" if bio_mgy_day <= 0.6
            else ("良 (常规近地轨道)" if bio_mgy_day <= 1.2 else "偏高 (建议降低高度或倾角/增加局部屏蔽)")
        ),
    }


def analyze_reentry_capsule(
    result: SatelliteDesignResult,
) -> Optional[Dict[str, Any]]:
    """Verify de-orbit burn, atmospheric re-entry heating (Sutton-Graves), peak g-load & parachute landing."""
    payload = next((c for c in result.selected_components if c.subsystem == "payload"), result.selected_components[0])
    is_return = result.requirements.sample_return or bool(payload.specs.get("reentry_capable", False))
    if not is_return:
        return None

    h = result.orbit.altitude_km
    deorbit_dv = compute_deorbit_delta_v_m_s(h, entry_perigee_km=65.0)

    cap_mass_kg = payload.mass_kg
    shield_dia_m = float(payload.specs.get("heatshield_dia_m", max(payload.dimensions_m[0], payload.dimensions_m[1])))
    shield_area_m2 = math.pi * ((shield_dia_m * 0.5) ** 2)
    cd_entry = 1.35  # 45-deg blunt sphere-cone aeroshell
    ballistic_coeff = cap_mass_kg / (cd_entry * shield_area_m2)

    # Exact 120 km Entry Interface state derived from the Hohmann de-orbit ellipse (r_apo = R_e + h, r_peri = R_e + 65 km)!
    r_earth_m = R_EARTH_KM * 1000.0
    mu_m3_s2 = MU_EARTH_KM3_S2 * 1e9
    r_apo = r_earth_m + h * 1000.0
    r_peri = r_earth_m + 65000.0
    a_trans = 0.5 * (r_apo + r_peri)
    v_apo = math.sqrt(mu_m3_s2 * (2.0 / r_apo - 1.0 / a_trans))
    h_ang = r_apo * v_apo
    r_ei = r_earth_m + 120000.0
    v_ei = math.sqrt(mu_m3_s2 * (2.0 / r_ei - 1.0 / a_trans))
    cos_g_ei = max(-1.0, min(1.0, h_ang / (r_ei * v_ei)))
    gamma_rad = -math.acos(cos_g_ei)
    gamma_deg = round(math.degrees(gamma_rad), 2)

    # US Standard Atmosphere 1976 log-interpolated density table (0..120 km)
    atm_tab = [
        (0.0, 1.225), (10.0, 4.135e-1), (20.0, 8.891e-2), (30.0, 1.841e-2),
        (40.0, 3.996e-3), (50.0, 1.027e-3), (60.0, 3.097e-4), (70.0, 8.283e-5),
        (80.0, 1.846e-5), (90.0, 3.416e-6), (100.0, 5.604e-7), (120.0, 2.222e-8),
    ]

    def rho_us76(alt_km: float) -> float:
        if alt_km <= 0.0:
            return atm_tab[0][1]
        if alt_km >= 120.0:
            return atm_tab[-1][1] * math.exp(-(alt_km - 120.0) / 8.5)
        for (h0, r0), (h1, r1) in zip(atm_tab[:-1], atm_tab[1:]):
            if h0 <= alt_km <= h1:
                u = (alt_km - h0) / (h1 - h0)
                return math.exp(math.log(r0) * (1.0 - u) + math.log(r1) * u)
        return 1e-8

    # 2D Spherical-Earth Ballistic Re-entry RK4 Integration (includes curvature & centrifugal relief!)
    # Avoids Allen-Eggers ~35% overprediction at shallow LEO entry angles (|gamma| < 5 deg)
    nose_radius_m = max(0.12, shield_dia_m * 0.30)
    k_sg = 1.7415e-4  # Sutton-Graves Earth convective heating constant

    def deriv(r_m: float, v_m: float, gam: float) -> tuple[float, float, float]:
        alt_km = (r_m - r_earth_m) / 1000.0
        rho = rho_us76(alt_km)
        g_loc = mu_m3_s2 / (r_m * r_m)
        drag_acc = 0.5 * rho * (v_m * v_m) / max(1.0, ballistic_coeff)
        dr = v_m * math.sin(gam)
        dv = -drag_acc - g_loc * math.sin(gam)
        dg = ((v_m / r_m) - (g_loc / max(10.0, v_m))) * math.cos(gam)
        return dr, dv, dg

    r_cur, v_cur, g_cur = r_ei, v_ei, gamma_rad
    dt_re = 0.5
    peak_g = 0.0
    q_peak_w_m2 = 0.0
    total_heat_load_j_m2 = 0.0

    for _ in range(1800):  # up to 900s
        alt_km = (r_cur - r_earth_m) / 1000.0
        if alt_km <= 15.0 or v_cur < 150.0:
            break
        rho = rho_us76(alt_km)
        drag_g = (0.5 * rho * (v_cur * v_cur) / max(1.0, ballistic_coeff)) / G0_M_S2
        q_w_m2 = k_sg * math.sqrt(max(0.0, rho) / nose_radius_m) * (v_cur ** 3)
        if drag_g > peak_g:
            peak_g = drag_g
        if q_w_m2 > q_peak_w_m2:
            q_peak_w_m2 = q_w_m2
        total_heat_load_j_m2 += q_w_m2 * dt_re

        k1 = deriv(r_cur, v_cur, g_cur)
        k2 = deriv(r_cur + 0.5 * dt_re * k1[0], v_cur + 0.5 * dt_re * k1[1], g_cur + 0.5 * dt_re * k1[2])
        k3 = deriv(r_cur + 0.5 * dt_re * k2[0], v_cur + 0.5 * dt_re * k2[1], g_cur + 0.5 * dt_re * k2[2])
        k4 = deriv(r_cur + dt_re * k3[0], v_cur + dt_re * k3[1], g_cur + dt_re * k3[2])
        r_cur += (dt_re / 6.0) * (k1[0] + 2 * k2[0] + 2 * k3[0] + k4[0])
        v_cur = max(50.0, v_cur + (dt_re / 6.0) * (k1[1] + 2 * k2[1] + 2 * k3[1] + k4[1]))
        g_cur += (dt_re / 6.0) * (k1[2] + 2 * k2[2] + 2 * k3[2] + k4[2])

    q_peak_w_cm2 = q_peak_w_m2 / 1e4
    tps_limit_w_cm2 = 600.0
    total_heat_load_mj_m2 = total_heat_load_j_m2 / 1e6
    req_tps_mm = max(18.0, 14.0 + total_heat_load_mj_m2 * 0.16)

    # Main recovery parachute sizing for safe < 5.5 m/s touchdown speed (rho_sl = 1.225 kg/m^3, Cd_chute = 0.78)
    target_v_land = 5.2
    chute_area_m2 = (2.0 * cap_mass_kg * G0_M_S2) / (1.225 * 0.78 * (target_v_land ** 2))
    chute_dia_m = math.sqrt(4.0 * chute_area_m2 / math.pi)

    g_pass = peak_g <= 12.0
    tps_pass = q_peak_w_cm2 <= tps_limit_w_cm2
    return {
        "capsule_id": payload.id,
        "capsule_mass_kg": round(cap_mass_kg, 2),
        "heatshield_dia_m": round(shield_dia_m, 3),
        "ballistic_coeff_kg_m2": round(ballistic_coeff, 1),
        "deorbit_dv_m_s": round(deorbit_dv, 1),
        "entry_angle_deg": gamma_deg,
        "peak_decel_g": round(peak_g, 2),
        "peak_heat_flux_w_cm2": round(q_peak_w_cm2, 1),
        "tps_material": "PICA 酚醛浸渍碳烧蚀防热大底",
        "tps_limit_w_cm2": tps_limit_w_cm2,
        "req_tps_thickness_mm": round(req_tps_mm, 1),
        "total_heat_load_mj_m2": round(total_heat_load_mj_m2, 1),
        "chute_dia_m": round(chute_dia_m, 2),
        "touchdown_speed_m_s": target_v_land,
        "passed": g_pass and tps_pass,
    }


def analyze_science_environment(
    result: SatelliteDesignResult,
    layout: LayoutCandidate,
) -> Dict[str, Any]:
    """Bundle microgravity, radiation, and optional re-entry capsule verification."""
    return {
        "microgravity": analyze_microgravity(result, layout),
        "radiation": analyze_radiation(result, shielding_mm_al=5.0),
        "reentry": analyze_reentry_capsule(result),
    }
