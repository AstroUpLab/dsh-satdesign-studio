"""Walker-Delta / Walker-Star Commercial Constellation Coverage & CAPEX Trade Engine.

Computes:
- Instantaneous sensor swath & ground access geometry
- Mean & worst-case revisit time at target latitude
- Batch manufacturing learning curve (Wright's Law, default 85% slope)
- Launch vehicle rideshare/dedicated sizing & total constellation CAPEX
- 3D multi-plane ECI Walker constellation state vectors for visualization
"""

from __future__ import annotations

import math
from dataclasses import asdict, dataclass
from typing import Any, Dict, List

from .orbit import R_EARTH_KM, propagate_eci_orbit
from .schema import OrbitSummary, SatelliteDesignResult


@dataclass
class ConstellationConfig:
    total_sats: int = 12
    num_planes: int = 3
    phasing_f: int = 1
    target_lat_deg: float = 35.0
    learning_curve_rate: float = 0.85   # 85% Wright learning curve for batch smallsat production
    launch_cost_per_kg_usd: float = 5500.0
    ground_segment_usd: float = 1200000.0

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


def evaluate_constellation(
    result: SatelliteDesignResult,
    cfg: ConstellationConfig,
) -> Dict[str, Any]:
    """Evaluate coverage, revisit time, manufacturing learning curve, and total CAPEX."""
    o: OrbitSummary = result.orbit
    b = result.budgets
    req = result.requirements

    total_sats = max(1, int(cfg.total_sats))
    num_planes = max(1, min(total_sats, int(cfg.num_planes)))
    sats_per_plane = max(1, math.ceil(total_sats / num_planes))

    # Effective sensor/comms half-angle cone
    payload = next((c for c in result.selected_components if c.subsystem == "payload"), result.selected_components[0])
    fov_deg = max(10.0, float(payload.fov_deg or 18.0))
    # Commercial agile smallsats slew +/- 30 deg off-nadir for revisit imaging
    access_half_angle_deg = min(55.0, fov_deg / 2.0 + (28.0 if req.mission_type != "comms" else 15.0))
    access_rad = math.radians(access_half_angle_deg)

    # Ground swath half-width (km) via spherical Earth geometry
    a = o.semi_major_axis_km
    sin_gamma = min(0.99, (a / R_EARTH_KM) * math.sin(access_rad))
    central_half_rad = max(0.01, math.asin(sin_gamma) - access_rad)
    swath_width_km = 2.0 * R_EARTH_KM * central_half_rad

    # True 24-hour 3D Numerical Walker Constellation Revisit Simulation (dt = 90 s, 960 steps!)
    # - Uses exact Walker (RAAN_p, u_{p,s}(t)) including phasing_f (so phasing_f genuinely matters!)
    # - For visible-light EO missions, rejects nighttime passes (target local Sun elevation < 10 deg)!
    inc_rad = math.radians(o.inclination_deg)
    raan_span = 180.0 if req.orbit_type.upper() == "SSO" else 360.0
    n_orb_rad_s = (2.0 * math.pi) / max(60.0, o.period_min * 60.0)
    omega_earth = 7.2921150e-5
    cos_inc, sin_inc = math.cos(inc_rad), math.sin(inc_rad)
    cos_central_thresh = math.cos(central_half_rad)
    is_daylight_only = (req.mission_type == "eo_optical")

    def _simulate_walker_revisit(t_sats: int, p_planes: int, f_phase: int) -> tuple[float, float, int]:
        s_per_p = max(1, math.ceil(t_sats / p_planes))
        sat_elems: List[tuple[float, float, float]] = []
        cnt = 0
        for pi in range(p_planes):
            raan = math.radians((raan_span * pi) / p_planes)
            co_r, so_r = math.cos(raan), math.sin(raan)
            for si in range(s_per_p):
                if cnt >= t_sats:
                    break
                u0 = math.radians((360.0 * si / s_per_p) + (360.0 * f_phase * pi / max(1, t_sats)))
                sat_elems.append((co_r, so_r, u0))
                cnt += 1

        lat_r = math.radians(cfg.target_lat_deg)
        cl_t, sl_t = math.cos(lat_r), math.sin(lat_r)
        # Sun ECI unit vector consistent with SSO LTAN (or equinox for LEO)
        sun_ra = math.radians(((req.ltan_hours - 12.0) * 15.0) % 360.0) if req.orbit_type.upper() == "SSO" else 0.0
        sun_x, sun_y, sun_z = math.cos(sun_ra), math.sin(sun_ra), 0.0

        dt_s = 90.0
        n_steps = 960  # 24 hours
        access_times_min: List[float] = []
        in_pass = False
        for step in range(n_steps):
            t = step * dt_s
            lon_eci = omega_earth * t
            tx, ty, tz = cl_t * math.cos(lon_eci), cl_t * math.sin(lon_eci), sl_t

            # Daylight illumination check for visible-light EO cameras (Sun elevation >= 10 deg)
            if is_daylight_only:
                cos_sun_z = tx * sun_x + ty * sun_y + tz * sun_z
                if cos_sun_z < 0.1736:  # sin(10 deg)
                    in_pass = False
                    continue

            visible = False
            du = n_orb_rad_s * t
            for co_r, so_r, u0 in sat_elems:
                u = u0 + du
                cu, su = math.cos(u), math.sin(u)
                sx = co_r * cu - so_r * su * cos_inc
                sy = so_r * cu + co_r * su * cos_inc
                sz = su * sin_inc
                if (sx * tx + sy * ty + sz * tz) >= cos_central_thresh:
                    visible = True
                    break

            if visible and not in_pass:
                access_times_min.append(t / 60.0)
                in_pass = True
            elif not visible:
                in_pass = False

        if len(access_times_min) >= 2:
            gaps = [access_times_min[i + 1] - access_times_min[i] for i in range(len(access_times_min) - 1)]
            # Include wrap-around 24h cyclic gap
            wrap_gap = (1440.0 - access_times_min[-1]) + access_times_min[0]
            gaps.append(wrap_gap)
            mean_min = sum(gaps) / len(gaps)
            max_min = max(gaps)
            return mean_min / 60.0, max_min / 60.0, len(access_times_min)
        if len(access_times_min) == 1:
            return 24.0, 24.0, 1
        # Sparse single-sat / narrow-swath fallback: analytical spherical estimate (daylight-halved for EO!)
        lat_f = max(0.35, math.cos(lat_r))
        circ_km = 2.0 * math.pi * R_EARTH_KM * lat_f
        day_mult = 0.5 if is_daylight_only else 1.0
        passes_d = max(0.15, (2.0 * swath_width_km / circ_km) * o.orbits_per_day * t_sats * day_mult)
        mean_hr = 24.0 / passes_d
        return mean_hr, mean_hr * 1.8, max(1, int(round(passes_d)))

    mean_revisit_hr, max_revisit_hr, num_passes_24h = _simulate_walker_revisit(total_sats, num_planes, cfg.phasing_f)

    # Instantaneous regional/global coverage fraction (capped at 100%)
    sat_cap_area_km2 = 2.0 * math.pi * (R_EARTH_KM ** 2) * (1.0 - math.cos(central_half_rad))
    earth_area_km2 = 4.0 * math.pi * (R_EARTH_KM ** 2)
    inst_coverage_pct = min(100.0, (1.0 - (1.0 - sat_cap_area_km2 / earth_area_km2) ** total_sats) * 100.0)

    # Commercial Economics: Wright's Law batch manufacturing learning curve
    nre_once_usd = 280000.0
    first_unit_recurring_usd = max(150000.0, b.total_satellite_cost_usd - 120000.0)
    slope_b = math.log(max(0.65, min(0.99, cfg.learning_curve_rate))) / math.log(2.0)

    total_mfg_usd = nre_once_usd
    for k in range(1, total_sats + 1):
        total_mfg_usd += first_unit_recurring_usd * (k ** slope_b)
    avg_unit_cost_usd = total_mfg_usd / total_sats

    # Launch cost estimation (rideshare per-kg pricing + 12% dispenser/adapter mass overhead)
    total_launch_mass_kg = total_sats * b.wet_mass_kg * 1.12
    est_launches = max(num_planes, math.ceil(total_launch_mass_kg / 1800.0))
    total_launch_usd = total_launch_mass_kg * cfg.launch_cost_per_kg_usd
    ground_usd = cfg.ground_segment_usd * (1.0 + 0.15 * math.log2(max(1, num_planes)))
    total_capex_usd = total_mfg_usd + total_launch_usd + ground_usd

    # Build multi-plane Walker trade comparison table (1, 6, 12, 24, 36 sats) using REAL numerical revisit!
    trade_scales = [
        (1, 1, 0),
        (6, 2, 1),
        (12, 3, 1),
        (24, 4, 1),
        (36, 6, 2),
    ]
    trade_matrix: List[Dict[str, Any]] = []
    for t_s, p_n, f_p in trade_scales:
        rev_hr, _, passes_24 = _simulate_walker_revisit(t_s, p_n, f_p)
        mfg = nre_once_usd + sum(first_unit_recurring_usd * (k ** slope_b) for k in range(1, t_s + 1))
        lnch = t_s * b.wet_mass_kg * 1.12 * cfg.launch_cost_per_kg_usd
        gnd = cfg.ground_segment_usd * (1.0 + 0.15 * math.log2(max(1, p_n)))
        capex = mfg + lnch + gnd
        trade_matrix.append({
            "walker": f"{t_s}/{p_n}/{f_p}",
            "total_sats": t_s,
            "num_planes": p_n,
            "mean_revisit_min": round(rev_hr * 60.0, 1),
            "avg_unit_cost_kusd": round(mfg / t_s / 1000.0, 1),
            "total_capex_musd": round(capex / 1e6, 2),
            "capex_per_pass_kusd": round((capex / max(0.5, float(passes_24))) / 1000.0, 1),
        })

    # Generate 3D Walker orbital planes & instantaneous satellite ECI positions for UI rendering
    base_track = propagate_eci_orbit(o, num_steps=48, num_orbits=1.0)
    planes_3d: List[Dict[str, Any]] = []
    sats_3d: List[Dict[str, Any]] = []

    sat_counter = 0
    for p_idx in range(num_planes):
        raan_deg = (raan_span * p_idx) / num_planes
        raan_rad = math.radians(raan_deg)
        cos_o, sin_o = math.cos(raan_rad), math.sin(raan_rad)

        # Rotate base ECI track around Z by raan_deg
        ring_pts = []
        for st in base_track:
            x = st["x_km"] * cos_o - st["y_km"] * sin_o
            y = st["x_km"] * sin_o + st["y_km"] * cos_o
            ring_pts.append([round(x / R_EARTH_KM, 4), round(y / R_EARTH_KM, 4), round(st["z_km"] / R_EARTH_KM, 4)])
        planes_3d.append({"plane": p_idx + 1, "raan_deg": round(raan_deg, 1), "points": ring_pts})

        # Place Walker-phased satellites on this plane
        for s_idx in range(sats_per_plane):
            if sat_counter >= total_sats:
                break
            u_deg = (360.0 * s_idx / sats_per_plane) + (360.0 * cfg.phasing_f * p_idx / total_sats)
            u_rad = math.radians(u_deg)
            x = a * (cos_o * math.cos(u_rad) - sin_o * math.sin(u_rad) * math.cos(inc_rad))
            y = a * (sin_o * math.cos(u_rad) + cos_o * math.sin(u_rad) * math.cos(inc_rad))
            z = a * (math.sin(u_rad) * math.sin(inc_rad))
            sats_3d.append({
                "id": f"SAT-P{p_idx + 1}-{s_idx + 1}",
                "plane": p_idx + 1,
                "pos_re": [round(x / R_EARTH_KM, 4), round(y / R_EARTH_KM, 4), round(z / R_EARTH_KM, 4)],
            })
            sat_counter += 1

    return {
        "config": cfg.to_dict(),
        "walker_notation": f"Walker {total_sats}/{num_planes}/{cfg.phasing_f}",
        "swath_width_km": round(swath_width_km, 1),
        "access_half_angle_deg": round(access_half_angle_deg, 1),
        "mean_revisit_min": round(mean_revisit_hr * 60.0, 1),
        "max_revisit_min": round(max_revisit_hr * 60.0, 1),
        "inst_coverage_pct": round(inst_coverage_pct, 2),
        "avg_unit_cost_usd": round(avg_unit_cost_usd, 0),
        "learning_discount_pct": round((1.0 - avg_unit_cost_usd / b.total_satellite_cost_usd) * 100.0, 1),
        "total_mfg_usd": round(total_mfg_usd, 0),
        "total_launch_usd": round(total_launch_usd, 0),
        "total_launch_mass_kg": round(total_launch_mass_kg, 1),
        "est_launches": est_launches,
        "ground_segment_usd": round(ground_usd, 0),
        "total_capex_usd": round(total_capex_usd, 0),
        "trade_matrix": trade_matrix,
        "planes_3d": planes_3d,
        "sats_3d": sats_3d,
    }
