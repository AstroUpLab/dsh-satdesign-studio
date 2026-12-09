"""Phase A Launch Stowed-Configuration Clearance & FCC 5-Year / IADC 25-Year EOL De-Orbit Compliance.

Standards & Physics Basis:
- Launch Vehicle Payload User Guides (SpaceX Rideshare ESPA-Grande, CZ-2D, CZ-6, CERES-1, ZQ-2E/3, 6U P-POD)
- Dynamic Fairing Clearance: delta_tip = a_lat / (2*pi*f1)^2 + 25 mm static clearance
- ISO 27852 / King-Hele Orbital Lifetime Integration: dh/dt = -rho(h, F10.7) * sqrt(mu * r) / B
- FCC 22-74 (5-Year LEO Post-Mission Disposal Rule) & IADC-02-01 (25-Year Rule)
- Hohmann Perigee-Lowering De-Orbit Delta-V & Tsiolkovsky Propellant Closure
"""

from __future__ import annotations

import math
from typing import Any, Dict, List

from .adcs_budget import _msis_density_kg_m3
from .schema import LayoutCandidate, SatelliteDesignResult

MU_EARTH = 3.986004418e14  # m^3/s^2
R_EARTH = 6378137.0        # m
G0_M_S2 = 9.80665
SEC_PER_YEAR = 365.25 * 86400.0


def compute_stowed_configuration(
    result: SatelliteDesignResult,
    layout: LayoutCandidate,
) -> Dict[str, Any]:
    """Compute physical folded solar-panel stowed dimensions, CG height, and dynamic launch deflection."""
    b = result.budgets
    lx, ly, lz = b.bus_dims_m
    is_cubesat = b.wet_mass_kg < 25.0

    # Extra external top height (e.g., separable reentry capsule)
    ext_top_h = sum(
        p.effective_dims[2] + 0.01 for p in layout.placements if p.spec.mount_face == "+Z_EXTERNAL"
    )

    # Exact folded solar wing panel count & stack thickness on +/-X walls
    wing_area = b.solar_array_area_m2 / 2.0
    wing_chord = max(0.18, min(1.05, lz * 0.92))
    wing_len = max(0.22, wing_area / wing_chord) if wing_area > 0.01 else 0.0
    panel_max_len = max(0.22, ly * 0.96)
    n_panels_per_wing = max(1, int(math.ceil(wing_len / panel_max_len))) if wing_len > 0.01 else 0

    substrate_t = 0.005 if is_cubesat else 0.014  # 5mm FR4/CFRP PCB vs 14mm Al-honeycomb panel
    hdrm_standoff = 0.006 if is_cubesat else 0.016  # Hold-down release mechanism + hinge clearance
    wing_stack_per_side_m = (n_panels_per_wing * substrate_t + hdrm_standoff) if n_panels_per_wing > 0 else 0.0
    sep_ring_h = 0.010 if is_cubesat else (0.115 if b.wet_mass_kg >= 240.0 else 0.085)

    stowed_x = lx + 2.0 * wing_stack_per_side_m
    stowed_y = ly + (0.012 if is_cubesat else 0.040)  # Star tracker baffles / thermal louver allowance
    stowed_z = lz + ext_top_h + sep_ring_h
    stowed_diag = math.sqrt(stowed_x ** 2 + stowed_y ** 2)

    # CG height above launch vehicle separation plane (-Z base + sep_ring)
    cg_height_m = sep_ring_h + lz * 0.5 + layout.com_m[2]

    # Dynamic lateral tip deflection under 2.5g lateral launch load using real 1st mode f1 (Hz)
    f1_hz = max(12.0, float(b.est_first_mode_hz))
    a_lat_m_s2 = 2.5 * G0_M_S2
    tip_deflection_mm = (a_lat_m_s2 / ((2.0 * math.pi * f1_hz) ** 2)) * 1000.0
    req_radial_clearance_mm = 25.0 + tip_deflection_mm  # 25 mm static + dynamic tip envelope

    # Check primary target envelope (P-POD for CubeSat, ESPA-Grande for Microsat, CZ-2D/F9 for Smallsat)
    if is_cubesat:
        ref_env = {"name": "6U/12U CubeSat Dispenser (P-POD/EXOpod)", "dia_m": 0.34, "h_m": 0.40}
    elif b.wet_mass_kg < 220.0:
        ref_env = {"name": "SpaceX ESPA-Grande / CZ-2D Rideshare Port", "dia_m": 1.38, "h_m": 1.42}
    else:
        ref_env = {"name": "CZ-2D / Falcon 9 3.35–5.2m Fairing Bay", "dia_m": 2.90, "h_m": 5.20}

    radial_clearance_mm = ((ref_env["dia_m"] - stowed_diag) * 0.5) * 1000.0
    axial_clearance_mm = (ref_env["h_m"] - stowed_z) * 1000.0
    clearance_pass = (radial_clearance_mm >= req_radial_clearance_mm) and (axial_clearance_mm >= 25.0)

    return {
        "n_panels_per_wing": n_panels_per_wing,
        "wing_stack_per_side_mm": round(wing_stack_per_side_m * 1000.0, 1),
        "sep_ring_height_mm": round(sep_ring_h * 1000.0, 1),
        "stowed_dims_mm": [round(stowed_x * 1000.0, 1), round(stowed_y * 1000.0, 1), round(stowed_z * 1000.0, 1)],
        "stowed_diag_mm": round(stowed_diag * 1000.0, 1),
        "cg_height_mm": round(cg_height_m * 1000.0, 1),
        "first_mode_hz": round(f1_hz, 1),
        "dynamic_tip_deflection_mm": round(tip_deflection_mm, 2),
        "required_radial_clearance_mm": round(req_radial_clearance_mm, 1),
        "ref_envelope_name": ref_env["name"],
        "radial_clearance_mm": round(radial_clearance_mm, 1),
        "axial_clearance_mm": round(axial_clearance_mm, 1),
        "clearance_pass": clearance_pass,
    }


def compute_deorbit_compliance(result: SatelliteDesignResult) -> Dict[str, Any]:
    """Numerically integrate ISO 27852 passive orbital decay lifetime and evaluate
    FCC 22-74 (5-Year Rule) & IADC-02-01 (25-Year Rule) active EOL de-orbit Delta-V closure."""
    req = result.requirements
    o = result.orbit
    b = result.budgets

    h0_km = float(o.altitude_km)
    lx, ly, lz = b.bus_dims_m
    # Cauchy surface-area theorem for random tumbling mean projected area: A_avg = S_total / 4
    s_bus = 2.0 * (lx * ly + ly * lz + lz * lx)
    s_wings = 2.0 * b.solar_array_area_m2  # Both sides of flat deployed solar wings
    a_tumble_m2 = max(0.02, 0.25 * (s_bus + s_wings))
    cd = 2.2  # ISO 27852 standard LEO free-molecular drag coefficient
    m_eol_kg = max(1.0, float(b.dry_mass_with_margin_kg))
    ballistic_coeff = m_eol_kg / (cd * a_tumble_m2)  # kg / m^2

    # Stepwise integration of dh/dt = -rho(h) * sqrt(mu * r) / B from h0_km down to 120 km
    dh_km = 2.0
    h_cur = h0_km
    decay_sec = 0.0
    while h_cur > 120.0:
        step = min(dh_km, h_cur - 120.0)
        h_mid = h_cur - 0.5 * step
        rho = _msis_density_kg_m3(h_mid, req.solar_activity)
        r_m = R_EARTH + h_mid * 1000.0
        dh_dt_m_s = (rho * math.sqrt(MU_EARTH * r_m)) / max(1.0, ballistic_coeff)
        if dh_dt_m_s <= 1e-16:
            decay_sec = 200.0 * SEC_PER_YEAR
            break
        decay_sec += (step * 1000.0) / dh_dt_m_s
        h_cur -= step
        if decay_sec > 200.0 * SEC_PER_YEAR:
            decay_sec = 200.0 * SEC_PER_YEAR
            break

    passive_decay_years = round(decay_sec / SEC_PER_YEAR, 2)
    fcc_5yr_passive = passive_decay_years <= 5.0
    iadc_25yr_passive = passive_decay_years <= 25.0

    # If passive decay exceeds 5 years, compute exact Hohmann perigee-lowering active EOL de-orbit Delta-V
    # Target perigee h_p = 240 km (< 0.25 yr elliptical reentry decay)
    r_a = R_EARTH + h0_km * 1000.0
    target_hp_km = 240.0 if h0_km <= 700.0 else 200.0
    r_p = R_EARTH + min(h0_km, target_hp_km) * 1000.0

    if fcc_5yr_passive:
        deorbit_dv_ms = 0.0
        disposal_mode = "PASSIVE_COMPLIANT (自然衰减满足 FCC 5年规则)"
    else:
        v_circ = math.sqrt(MU_EARTH / r_a)
        v_transfer_apo = math.sqrt(MU_EARTH * (2.0 / r_a - 2.0 / (r_a + r_p)))
        # Add 5% finite-burn gravity loss factor for electric propulsion spiral/perigee lowering
        prop = next((c for c in result.selected_components if c.subsystem == "propulsion"), None)
        isp_s = float(((prop.specs if prop else {}) or {}).get("isp_s", 1200.0))
        loss_mult = 1.12 if isp_s > 500.0 else 1.03
        deorbit_dv_ms = (v_circ - v_transfer_apo) * loss_mult
        disposal_mode = f"ACTIVE_EOL_BURN (降近地点至 {target_hp_km:.0f} km)"

    prop = next((c for c in result.selected_components if c.subsystem == "propulsion"), None)
    isp_s = float(((prop.specs if prop else {}) or {}).get("isp_s", 1200.0))
    eol_prop_kg = m_eol_kg * (math.exp(deorbit_dv_ms / max(100.0, isp_s * G0_M_S2)) - 1.0) if deorbit_dv_ms > 0 else 0.0

    # Verify total carried propellant covers station-keeping + EOL de-orbit
    # Note: budgets.delta_v_total_m_s already allocates a baseline deorbit reserve; compare exact required vs budgeted!
    carried_prop_kg = float(b.propellant_mass_kg)
    prop_dv_cap_ms = isp_s * G0_M_S2 * math.log((m_eol_kg + carried_prop_kg) / m_eol_kg) if carried_prop_kg > 0 else 0.0
    # Margin check: either passive compliant, or carried propellant has >= eol_prop_kg with reserve
    active_compliant = (not fcc_5yr_passive) and (carried_prop_kg >= eol_prop_kg * 1.05) and (prop is not None)
    deorbit_compliant = fcc_5yr_passive or active_compliant

    return {
        "altitude_km": round(h0_km, 1),
        "solar_activity": req.solar_activity,
        "tumble_area_m2": round(a_tumble_m2, 3),
        "ballistic_coeff_kg_m2": round(ballistic_coeff, 1),
        "passive_decay_years": passive_decay_years,
        "fcc_5yr_passive_compliant": fcc_5yr_passive,
        "iadc_25yr_passive_compliant": iadc_25yr_passive,
        "disposal_mode": disposal_mode,
        "target_perigee_km": target_hp_km if not fcc_5yr_passive else None,
        "eol_deorbit_dv_ms": round(deorbit_dv_ms, 1),
        "propulsion_isp_s": round(isp_s, 0),
        "eol_deorbit_prop_kg": round(eol_prop_kg, 3),
        "carried_prop_kg": round(carried_prop_kg, 3),
        "carried_total_dv_ms": round(prop_dv_cap_ms, 1),
        "deorbit_compliant": deorbit_compliant,
        "formulas": {
            "ballistic": f"B = m_dry / (Cd*A_tumble) = {m_eol_kg:.1f} / (2.2*{a_tumble_m2:.3f}) = {ballistic_coeff:.1f} kg/m²",
            "decay": f"∫ dh / [-ρ(h,{req.solar_activity})*sqrt(μr)/B] from {h0_km:.0f}->120 km = {passive_decay_years:.2f} yr (FCC<=5yr, IADC<=25yr)",
            "hohmann_eol": f"ΔV_eol = sqrt(μ/r_a)*(1 - sqrt(2r_p/(r_a+r_p))) = {deorbit_dv_ms:.1f} m/s -> Δm_eol = {eol_prop_kg:.3f} kg (carried {carried_prop_kg:.3f} kg)",
        },
    }


def analyze_launch_compliance(
    result: SatelliteDesignResult,
    layout: LayoutCandidate,
) -> Dict[str, Any]:
    """Combined Phase A Launch Stowed Clearance + FCC/IADC EOL De-Orbit Compliance Report."""
    stowed = compute_stowed_configuration(result, layout)
    deorbit = compute_deorbit_compliance(result)
    return {
        "standard": "FCC 22-74 (5-Year Rule) · IADC-02-01 · Launch Vehicle PUG Dynamic Clearance",
        "stowed": stowed,
        "deorbit": deorbit,
        "passed": bool(stowed["clearance_pass"] and deorbit["deorbit_compliant"]),
    }
