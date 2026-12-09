"""True-MoI ADCS Agility (Bang-Coast-Bang Slew & Magnetorquer Desaturation)
and ECSS-E-ST-60-10C Pointing Error Budget (AKE / APE / RPE -> Ground Pixel Jitter).

Standards & References:
- ECSS-E-ST-60-10C: Control Performance (APE, AKE, RPE 3-sigma Error Budgeting)
- ECSS-E-ST-60-30C: Satellite Attitude and Orbit Control System (20% Torque Authority Margin)
- Wertz SMAD Ch. 11: Environmental Disturbance Torques (Gravity Gradient, Aero, SRP, Residual Dipole)
- NASA SP-8018: Spacecraft Magnetic Torques
"""

from __future__ import annotations

import math
from typing import Any, Dict

from .mdo import _solar_activity_density_mult
from .schema import LayoutCandidate, SatelliteDesignResult

MU_EARTH = 3.986004418e14  # m^3/s^2
R_EARTH = 6378137.0        # m
B0_EARTH_T = 3.12e-5       # Equatorial surface geomagnetic field (Tesla)
SOLAR_PRESSURE_N_M2 = 4.54e-6  # F_s / c at 1 AU (N/m^2)
ARCSEC_PER_RAD = 206264.806


def _msis_density_kg_m3(altitude_km: float, solar_activity: str) -> float:
    """Piecewise log-linear MSIS-00 moderate-solar density scaled by F10.7 regime."""
    table = [
        (200.0, 2.78e-10),
        (250.0, 7.25e-11),
        (300.0, 2.42e-11),
        (350.0, 9.52e-12),
        (400.0, 3.72e-12),
        (450.0, 1.58e-12),
        (500.0, 6.97e-13),
        (550.0, 3.20e-13),
        (600.0, 1.45e-13),
        (700.0, 3.61e-14),
        (800.0, 1.17e-14),
        (900.0, 5.25e-15),
    ]
    if altitude_km <= table[0][0]:
        rho = table[0][1]
    elif altitude_km >= table[-1][0]:
        rho = table[-1][1]
    else:
        rho = table[6][1]
        for (h0, r0), (h1, r1) in zip(table[:-1], table[1:]):
            if h0 <= altitude_km <= h1:
                t = (altitude_km - h0) / (h1 - h0)
                rho = math.exp(math.log(r0) * (1.0 - t) + math.log(r1) * t)
                break
    return rho * _solar_activity_density_mult(solar_activity)


def _bang_coast_bang_slew(
    angle_deg: float,
    inertia_kg_m2: float,
    tau_eff_nm: float,
    omega_max_rad_s: float,
    settle_s: float,
) -> Dict[str, Any]:
    """Exact rest-to-rest triangular or trapezoidal (bang-coast-bang) slew time."""
    theta = math.radians(angle_deg)
    theta_tri = (inertia_kg_m2 * (omega_max_rad_s ** 2)) / max(1e-6, tau_eff_nm)
    if theta <= theta_tri:
        t_maneuver = 2.0 * math.sqrt((theta * inertia_kg_m2) / max(1e-6, tau_eff_nm))
        omega_peak = math.sqrt((theta * tau_eff_nm) / max(1e-6, inertia_kg_m2))
        profile = "bang-bang"
    else:
        t_maneuver = (theta / omega_max_rad_s) + (inertia_kg_m2 * omega_max_rad_s) / max(1e-6, tau_eff_nm)
        omega_peak = omega_max_rad_s
        profile = "bang-coast-bang"
    return {
        "angle_deg": angle_deg,
        "maneuver_sec": round(t_maneuver, 1),
        "settle_sec": round(settle_s, 1),
        "total_sec": round(t_maneuver + settle_s, 1),
        "peak_rate_deg_s": round(math.degrees(omega_peak), 2),
        "profile": profile,
    }


def compute_adcs_budget(result: SatelliteDesignResult, layout: LayoutCandidate) -> Dict[str, Any]:
    """Compute true-MoI 30/45-deg slew agility, environmental disturbance & magnetorquer
    desaturation authority, and ECSS-E-ST-60-10C APE/AKE/RPE pointing error budget."""
    req = result.requirements
    o = result.orbit
    b = result.budgets

    ixx, iyy, izz = layout.moi_kg_m2
    i_slew = max(ixx, iyy, 0.04)  # Cross-track roll/pitch slew principal inertia
    i_max = max(ixx, iyy, izz, 0.04)
    i_min = min(ixx, iyy, izz)

    rw = next((c for c in result.selected_components if c.subsystem == "adcs"), None)
    st = next((c for c in result.selected_components if c.subsystem == "adcs_sensor"), None)
    payload = next((c for c in result.selected_components if c.subsystem == "payload"), None)
    rw_specs = (rw.specs if rw else {}) or {}
    st_specs = (st.specs if st else {}) or {}
    bus_cls = str(rw_specs.get("bus_class", "cubesat" if b.wet_mass_kg < 25.0 else ("smallsat" if b.wet_mass_kg >= 240.0 else "microsat")))

    # 1. Reaction Wheel Torque & Momentum Authority
    if "max_torque_nm" in rw_specs:
        tau_nm = float(rw_specs["max_torque_nm"])
    elif "torque_nm" in rw_specs:
        tau_nm = float(rw_specs["torque_nm"])
    elif rw:
        if bus_cls == "cubesat":
            tau_nm = 0.004 if rw.mass_kg < 0.8 else 0.008
        elif bus_cls == "smallsat":
            tau_nm = 0.085
        else:
            tau_nm = 0.018 if rw.mass_kg < 2.0 else (0.040 if rw.mass_kg < 4.5 else 0.080)
    else:
        tau_nm = 0.030

    if "momentum_nms" in rw_specs:
        h_cap_nms = float(rw_specs["momentum_nms"])
    elif rw:
        h_cap_nms = 0.025 if bus_cls == "cubesat" else (8.0 if bus_cls == "smallsat" else 0.50)
    else:
        h_cap_nms = 0.50

    # ECSS-E-ST-60-30C: 80% torque authority margin; 75% wheel momentum ceiling capped at 3.5 deg/s star tracker rate
    tau_eff = 0.80 * tau_nm
    omega_max_rad_s = min((0.75 * h_cap_nms) / max(0.02, i_slew), math.radians(3.5))
    omega_max_rad_s = max(math.radians(0.4), omega_max_rad_s)
    # Closed-loop settling time (f_bw = 0.14 Hz, zeta = 0.707 -> t_s = 4 / (zeta * 2*pi*f_bw) ~ 6.4 s)
    settle_s = 5.5 if bus_cls == "cubesat" else (6.5 if bus_cls == "microsat" else 8.0)

    slew_30 = _bang_coast_bang_slew(30.0, i_slew, tau_eff, omega_max_rad_s, settle_s)
    slew_45 = _bang_coast_bang_slew(45.0, i_slew, tau_eff, omega_max_rad_s, settle_s)

    target_slew_30_s = 40.0 if req.mission_type in ("eo_optical", "sar") else 75.0
    if bus_cls == "smallsat":
        target_slew_30_s = 55.0
    slew_pass = slew_30["total_sec"] <= target_slew_30_s

    # 2. Environmental Disturbance Torques (Wertz SMAD Ch. 11)
    r_m = R_EARTH + o.altitude_km * 1000.0
    v_orb = math.sqrt(MU_EARTH / r_m)
    # Gravity gradient at 30-deg worst off-nadir imaging angle: sin(60 deg) = 0.866
    t_gg = (3.0 * MU_EARTH / (2.0 * (r_m ** 3))) * abs(i_max - i_min) * math.sin(math.radians(60.0))

    # Aerodynamic torque using MSIS-00 solar-cycle density & real CoM-CoP lever arm
    rho = _msis_density_kg_m3(o.altitude_km, req.solar_activity)
    lx, ly, lz = b.bus_dims_m
    area_cross = lx * lz + b.solar_array_area_m2 * 0.35
    cp_cm_arm_m = max(0.025, layout.com_offset_mm / 1000.0 + 0.020)
    t_aero = 0.5 * rho * (v_orb ** 2) * 2.2 * area_cross * cp_cm_arm_m

    # Solar radiation pressure torque (q = 0.4 reflectance)
    t_srp = SOLAR_PRESSURE_N_M2 * (lx * ly + b.solar_array_area_m2) * 1.4 * cp_cm_arm_m

    # Residual magnetic dipole torque (NASA SP-8018)
    b_min_t = B0_EARTH_T / ((r_m / R_EARTH) ** 3)
    b_max_t = 2.0 * b_min_t
    d_res_am2 = 0.04 if bus_cls == "cubesat" else (0.80 if bus_cls == "smallsat" else 0.35)
    t_mag = d_res_am2 * b_max_t

    t_dist_total = t_gg + t_aero + t_srp + t_mag
    period_s = o.period_min * 60.0
    h_orbit_nms = t_dist_total * period_s
    wheel_usage_pct = (h_orbit_nms / max(1e-4, h_cap_nms)) * 100.0
    desat_interval_orbits = round((0.70 * h_cap_nms) / max(1e-7, h_orbit_nms), 1)

    # Magnetorquer desaturation control authority (SMAD Ch. 11: >= 3x disturbance torque)
    d_mtq_am2 = float(rw_specs.get("dipole_am2", 0.5 if bus_cls == "cubesat" else (30.0 if bus_cls == "smallsat" else 15.0)))
    t_mtq_nm = d_mtq_am2 * b_min_t
    mtq_authority_ratio = t_mtq_nm / max(1e-9, t_dist_total)
    momentum_pass = (wheel_usage_pct <= 70.0) and (mtq_authority_ratio >= 3.0)

    # 3. ECSS-E-ST-60-10C Pointing Error Budget (3-sigma, arcsec)
    st_acc_arcsec = float(st_specs.get("accuracy_arcsec", 30.0 if bus_cls == "cubesat" else (2.0 if bus_cls == "smallsat" else 5.0)))
    # Couple thermo-elastic alignment drift directly to real thermal panel temperature swing!
    tr = layout.thermal_report
    hot_vals = list(tr.panel_hot_temps_c.values()) if tr.panel_hot_temps_c else [35.0]
    cold_vals = list(tr.panel_cold_temps_c.values()) if tr.panel_cold_temps_c else [5.0]
    struct_dt_c = max(10.0, min(65.0, max(hot_vals) - min(cold_vals)))
    # Optical bench thermo-elastic drift: ~0.12 arcsec/C (smallsat CFRP) / 0.20 (microsat Al-6061) / 0.35 (cubesat)
    te_coeff = 0.35 if bus_cls == "cubesat" else (0.12 if bus_cls == "smallsat" else 0.20)
    sigma_te_arcsec = te_coeff * struct_dt_c
    sigma_gyro_arcsec = 3.0 if bus_cls == "cubesat" else (0.8 if bus_cls == "smallsat" else 1.5)

    # AKE (Attitude Knowledge Error, 3-sigma)
    ake_3s = math.sqrt(st_acc_arcsec ** 2 + sigma_te_arcsec ** 2 + sigma_gyro_arcsec ** 2)

    # APE (Absolute Pointing Error, 3-sigma)
    sigma_ctrl_arcsec = 12.0 if bus_cls == "cubesat" else (1.5 if bus_cls == "smallsat" else 3.0)
    sigma_align_arcsec = 15.0 if bus_cls == "cubesat" else (3.0 if bus_cls == "smallsat" else 5.0)
    ape_3s = math.sqrt(ake_3s ** 2 + sigma_ctrl_arcsec ** 2 + sigma_align_arcsec ** 2)

    # RPE (Relative Pointing Error / Jitter over optical line exposure window t_exp = 5 ms, 3-sigma)
    # Control stability smear: omega_stab (deg/s) * 3600 * t_exp; plus balanced RW micro-vibration
    t_exp_s = 0.005 if req.mission_type == "eo_optical" else 0.05
    omega_stab_deg_s = 0.010 if bus_cls == "cubesat" else (0.001 if bus_cls == "smallsat" else 0.002)
    sigma_ctrl_jitter = omega_stab_deg_s * 3600.0 * t_exp_s
    sigma_rw_vib_arcsec = 0.30 if bus_cls == "cubesat" else (0.030 if bus_cls == "smallsat" else 0.055)
    rpe_3s = math.sqrt(sigma_rw_vib_arcsec ** 2 + sigma_ctrl_jitter ** 2)

    # Project onto Ground Pixel Jitter & Geolocation Accuracy
    h_m = o.altitude_km * 1000.0
    gsd_m = float(((payload.specs if payload else {}) or {}).get("gsd_at_500km_m", req.target_resolution_m)) * (o.altitude_km / 500.0)
    gsd_m = max(0.25, gsd_m)
    ifov_arcsec = (gsd_m / h_m) * ARCSEC_PER_RAD
    pixel_jitter_px = rpe_3s / max(1e-3, ifov_arcsec)
    geolocation_err_m = h_m * (ape_3s / ARCSEC_PER_RAD)

    if req.mission_type == "eo_optical":
        pointing_req_desc = f"像元抖动 ≤ 0.35 px (IFOV={ifov_arcsec:.2f}\")"
        pointing_pass = pixel_jitter_px <= 0.35
    else:
        # SAR / Comms / Bio: APE <= 180 arcsec (0.05 deg)
        pointing_req_desc = "APE (3σ) ≤ 180\" (0.05°)"
        pointing_pass = ape_3s <= 180.0

    return {
        "wheel_id": rw.id if rw else "N/A",
        "star_tracker_id": st.id if st else "N/A",
        "moi_kg_m2": [round(ixx, 3), round(iyy, 3), round(izz, 3)],
        "moi_products_kg_m2": [round(v, 4) for v in layout.moi_products_kg_m2],
        "wheel_torque_nm": round(tau_nm, 4),
        "wheel_momentum_cap_nms": round(h_cap_nms, 3),
        "slew_30deg_sec": slew_30["total_sec"],
        "slew_45deg_sec": slew_45["total_sec"],
        "slew_30_detail": slew_30,
        "slew_45_detail": slew_45,
        "slew_target_sec": target_slew_30_s,
        "slew_pass": slew_pass,
        "disturbance_breakdown_unm": {
            "gravity_gradient": round(t_gg * 1e6, 2),
            "aerodynamic": round(t_aero * 1e6, 2),
            "solar_pressure": round(t_srp * 1e6, 2),
            "magnetic_dipole": round(t_mag * 1e6, 2),
        },
        "disturbance_torque_unm": round(t_dist_total * 1e6, 2),
        "orbit_momentum_nms": round(h_orbit_nms, 4),
        "wheel_usage_per_orbit_pct": round(wheel_usage_pct, 1),
        "desat_interval_orbits": desat_interval_orbits,
        "mtq_dipole_am2": round(d_mtq_am2, 1),
        "mtq_authority_ratio": round(mtq_authority_ratio, 1),
        "momentum_pass": momentum_pass,
        "pointing_budget": {
            "standard": "ECSS-E-ST-60-10C (3σ RSS)",
            "star_tracker_nea_arcsec": round(st_acc_arcsec, 2),
            "thermo_elastic_arcsec": round(sigma_te_arcsec, 2),
            "struct_dt_c": round(struct_dt_c, 1),
            "ake_3sigma_arcsec": round(ake_3s, 2),
            "ape_3sigma_arcsec": round(ape_3s, 2),
            "rpe_3sigma_arcsec": round(rpe_3s, 3),
            "ifov_arcsec": round(ifov_arcsec, 2),
            "pixel_jitter_px": round(pixel_jitter_px, 3),
            "geolocation_err_m": round(geolocation_err_m, 1),
            "requirement": pointing_req_desc,
            "passed": pointing_pass,
        },
        "formulas": {
            "slew": f"t_30={slew_30['total_sec']}s ({slew_30['profile']}, ω_pk={slew_30['peak_rate_deg_s']}°/s), t_45={slew_45['total_sec']}s (I_slew={i_slew:.2f} kg·m², τ_eff={tau_eff:.4f} N·m)",
            "disturbance": f"τ_tot={t_dist_total*1e6:.2f} μN·m (GG={t_gg*1e6:.1f}, Aero={t_aero*1e6:.1f}, SRP={t_srp*1e6:.1f}, Mag={t_mag*1e6:.1f}); MTQ authority={mtq_authority_ratio:.1f}× (>=3×)",
            "pointing": f"ECSS-E-ST-60-10C: AKE={ake_3s:.1f}\", APE={ape_3s:.1f}\" ({geolocation_err_m:.1f}m), RPE={rpe_3s:.2f}\" -> Jitter={pixel_jitter_px:.3f} px",
        },
        "passed": slew_pass and momentum_pass and pointing_pass,
    }
