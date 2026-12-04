"""High-Fidelity Numerical Orbit Propagator (RK4: J2+J3+J4 + Rotating Atmosphere Drag + Real GS Access).

Replaces analytical circular contact estimates with 24-hour RK4 numerical integration in ECI,
Earth rotation (GMST), exact topocentric elevation angles, and real commercial ground station pass windows.
"""

from __future__ import annotations

import math
from typing import Any, Dict, List, Tuple

from ..orbit import J2_EARTH, MU_EARTH_KM3_S2, R_EARTH_KM
from ..schema import MissionRequirements, OrbitSummary

J3_EARTH = -2.53265648e-6
J4_EARTH = -1.61962159e-6
OMEGA_EARTH_RAD_S = 7.2921150e-5  # WGS-84 Earth sidereal rotation rate

# Representative Commercial Ground Station Network (CN + Polar High-Latitude)
DEFAULT_GROUND_STATIONS: List[Dict[str, Any]] = [
    {"id": "GS-MIYUN", "name": "北京密云站", "lat_deg": 40.45, "lon_deg": 116.86},
    {"id": "GS-KASHI", "name": "新疆喀什站", "lat_deg": 39.50, "lon_deg": 75.93},
    {"id": "GS-SANYA", "name": "海南三亚站", "lat_deg": 18.31, "lon_deg": 109.31},
    {"id": "GS-SVALBARD", "name": "挪威斯瓦尔巴 (KSAT)", "lat_deg": 78.23, "lon_deg": 15.41},
]


def _atm_density_kg_m3(alt_km: float) -> float:
    ref = [
        (300.0, 2.4e-11), (350.0, 9.5e-12), (400.0, 3.8e-12),
        (450.0, 1.9e-12), (500.0, 7.0e-13), (600.0, 1.5e-13),
        (700.0, 3.6e-14), (800.0, 1.2e-14), (1000.0, 3.0e-15),
    ]
    if alt_km <= ref[0][0]:
        return ref[0][1]
    if alt_km >= ref[-1][0]:
        return ref[-1][1]
    for (h0, r0), (h1, r1) in zip(ref[:-1], ref[1:]):
        if h0 <= alt_km <= h1:
            t = (alt_km - h0) / (h1 - h0)
            return math.exp(math.log(r0) * (1.0 - t) + math.log(r1) * t)
    return 7.0e-13


def _accel_eci(
    x: float, y: float, z: float,
    vx: float, vy: float, vz: float,
    b_star_m2_kg: float,
) -> Tuple[float, float, float]:
    """Total ECI acceleration (km/s^2): 2-body + J2 + J3 + J4 + rotating atmosphere drag."""
    r2 = x * x + y * y + z * z
    r = math.sqrt(r2)
    r3 = r2 * r
    inv_r = 1.0 / r
    re_r = R_EARTH_KM * inv_r
    z_r = z * inv_r
    z2 = z_r * z_r

    # Central two-body
    mu_r3 = -MU_EARTH_KM3_S2 / r3
    ax = mu_r3 * x
    ay = mu_r3 * y
    az = mu_r3 * z

    # J2 zonal harmonic
    j2_c = -1.5 * J2_EARTH * MU_EARTH_KM3_S2 * (re_r ** 2) / r3
    f_j2_xy = 1.0 - 5.0 * z2
    f_j2_z = 3.0 - 5.0 * z2
    ax += j2_c * x * f_j2_xy
    ay += j2_c * y * f_j2_xy
    az += j2_c * z * f_j2_z

    # J3 zonal harmonic
    j3_c = -2.5 * J3_EARTH * MU_EARTH_KM3_S2 * (re_r ** 3) / r3
    ax += j3_c * x * (3.0 * z_r - 7.0 * z2 * z_r)
    ay += j3_c * y * (3.0 * z_r - 7.0 * z2 * z_r)
    az += j3_c * (6.0 * z2 - 7.0 * (z2 ** 2) - 0.6) * r

    # J4 zonal harmonic
    j4_c = (5.0 / 8.0) * J4_EARTH * MU_EARTH_KM3_S2 * (re_r ** 4) / r3
    ax += j4_c * x * (3.0 - 42.0 * z2 + 63.0 * z2 * z2)
    ay += j4_c * y * (3.0 - 42.0 * z2 + 63.0 * z2 * z2)
    az += j4_c * z * (15.0 - 70.0 * z2 + 63.0 * z2 * z2)

    # Rotating atmospheric drag (convert km/s -> m/s -> km/s^2)
    alt_km = max(120.0, r - R_EARTH_KM)
    rho = _atm_density_kg_m3(alt_km)
    vrel_x = vx + OMEGA_EARTH_RAD_S * y
    vrel_y = vy - OMEGA_EARTH_RAD_S * x
    vrel_z = vz
    vrel = math.sqrt(vrel_x * vrel_x + vrel_y * vrel_y + vrel_z * vrel_z)
    # a_drag (km/s^2) = -0.5 * rho(kg/m^3) * (Cd*A/m)(m^2/kg) * vrel(km/s)*1000 * vrel_vec(km/s)
    drag_c = -0.5 * rho * b_star_m2_kg * (vrel * 1000.0)
    ax += drag_c * vrel_x
    ay += drag_c * vrel_y
    az += drag_c * vrel_z

    return (ax, ay, az)


def _rk4_step(
    state: Tuple[float, float, float, float, float, float],
    dt: float,
    b_star_m2_kg: float,
) -> Tuple[float, float, float, float, float, float]:
    def deriv(s: Tuple[float, float, float, float, float, float]) -> Tuple[float, float, float, float, float, float]:
        ax, ay, az = _accel_eci(s[0], s[1], s[2], s[3], s[4], s[5], b_star_m2_kg)
        return (s[3], s[4], s[5], ax, ay, az)

    k1 = deriv(state)
    s2 = tuple(state[i] + 0.5 * dt * k1[i] for i in range(6))
    k2 = deriv(s2)  # type: ignore[arg-type]
    s3 = tuple(state[i] + 0.5 * dt * k2[i] for i in range(6))
    k3 = deriv(s3)  # type: ignore[arg-type]
    s4 = tuple(state[i] + dt * k3[i] for i in range(6))
    k4 = deriv(s4)  # type: ignore[arg-type]
    return tuple(state[i] + (dt / 6.0) * (k1[i] + 2.0 * k2[i] + 2.0 * k3[i] + k4[i]) for i in range(6))  # type: ignore[return-value]


def _gs_elevation_and_range(
    r_eci: Tuple[float, float, float],
    t_s: float,
    lat_deg: float,
    lon_deg: float,
) -> Tuple[float, float]:
    """Compute spacecraft topocentric elevation (deg) & slant range (km) from a ground station."""
    # ECI -> ECEF rotation by GMST = omega_E * t
    theta = OMEGA_EARTH_RAD_S * t_s
    ct, st = math.cos(theta), math.sin(theta)
    xe = r_eci[0] * ct + r_eci[1] * st
    ye = -r_eci[0] * st + r_eci[1] * ct
    ze = r_eci[2]

    lat = math.radians(lat_deg)
    lon = math.radians(lon_deg)
    cl, sl = math.cos(lat), math.sin(lat)
    co, so = math.cos(lon), math.sin(lon)

    # Ground station ECEF vector
    gx = R_EARTH_KM * cl * co
    gy = R_EARTH_KM * cl * so
    gz = R_EARTH_KM * sl

    rx, ry, rz = xe - gx, ye - gy, ze - gz
    rng = math.sqrt(rx * rx + ry * ry + rz * rz)
    # Local zenith unit vector = (cl*co, cl*so, sl)
    up = rx * (cl * co) + ry * (cl * so) + rz * sl
    elev_deg = math.degrees(math.asin(max(-1.0, min(1.0, up / max(1e-6, rng)))))
    return elev_deg, rng


def propagate_24h_rk4_and_access(
    req: MissionRequirements,
    orbit: OrbitSummary,
    wet_mass_kg: float,
    cross_area_m2: float,
    stations: List[Dict[str, Any]] | None = None,
    dt_s: float = 45.0,
) -> Dict[str, Any]:
    """Propagate 24 hours via RK4 (J2+J3+J4+Drag) and compute exact ground-station pass windows."""
    gs_list = stations or DEFAULT_GROUND_STATIONS
    a0 = orbit.semi_major_axis_km
    inc = math.radians(orbit.inclination_deg)
    v0 = math.sqrt(MU_EARTH_KM3_S2 / a0)
    # Solar activity density multiplier (NASA MSIS-00 F10.7 regime: low 0.38x / moderate 1.0x / high 2.65x)
    sa_mode = str(getattr(req, "solar_activity", "moderate") or "moderate").strip().lower()
    sa_mult = 0.38 if sa_mode == "low" else (2.65 if sa_mode == "high" else 1.0)
    b_star = (2.2 * cross_area_m2 / max(10.0, wet_mass_kg)) * sa_mult

    # Initial ECI state at ascending node (RAAN = 0)
    state: Tuple[float, float, float, float, float, float] = (
        a0, 0.0, 0.0,
        0.0, v0 * math.cos(inc), v0 * math.sin(inc),
    )

    # Sun direction (unit ECI): oriented by LTAN for SSO with realistic seasonal declination (summer solstice worst-case or equinox)
    sun_ra = math.radians(((req.ltan_hours - 12.0) * 15.0) % 360.0) if req.orbit_type.upper() == "SSO" else 0.0
    sun_dec = math.radians(23.44 if req.orbit_type.upper() == "SSO" else 0.0)
    sun_vec = (math.cos(sun_dec) * math.cos(sun_ra), math.cos(sun_dec) * math.sin(sun_ra), math.sin(sun_dec))
    s_mag = math.sqrt(sum(c * c for c in sun_vec))
    sun_u = tuple(c / s_mag for c in sun_vec)

    total_s = 86400.0
    steps = int(total_s / dt_s)
    min_elev = req.ground_station_min_elev_deg

    eclipse_steps = 0
    active_pass: Dict[str, Dict[str, Any] | None] = {gs["id"]: None for gs in gs_list}
    passes: List[Dict[str, Any]] = []
    min_alt_km = 1e9
    max_alt_km = 0.0
    drag_energy_loss_km2_s2 = 0.0  # Exact non-conservative drag work integral (decoupled from J2 oscillation)

    for k in range(steps + 1):
        t_s = k * dt_s
        r_eci = (state[0], state[1], state[2])
        r_mag = math.sqrt(r_eci[0] ** 2 + r_eci[1] ** 2 + r_eci[2] ** 2)
        alt_km = r_mag - R_EARTH_KM
        min_alt_km = min(min_alt_km, alt_km)
        max_alt_km = max(max_alt_km, alt_km)

        # Accumulate instantaneous specific orbital energy dissipated by rotating atmospheric drag
        if k < steps:
            rho_k = _atm_density_kg_m3(max(120.0, alt_km))
            vrx = state[3] + OMEGA_EARTH_RAD_S * state[1]
            vry = state[4] - OMEGA_EARTH_RAD_S * state[0]
            vrz = state[5]
            vr_mag = math.sqrt(vrx * vrx + vry * vry + vrz * vrz)
            # dE/dt = a_drag . v (km^2/s^3)
            drag_c = 0.5 * rho_k * b_star * (vr_mag * 1000.0)
            p_drag = drag_c * (vrx * state[3] + vry * state[4] + vrz * state[5])
            drag_energy_loss_km2_s2 += max(0.0, p_drag) * dt_s

        # Cylindrical Earth shadow check
        proj = r_eci[0] * sun_u[0] + r_eci[1] * sun_u[1] + r_eci[2] * sun_u[2]
        if proj < 0.0:
            perp2 = max(0.0, r_mag * r_mag - proj * proj)
            if perp2 < R_EARTH_KM * R_EARTH_KM:
                eclipse_steps += 1

        # Ground station elevation & pass tracking
        for gs in gs_list:
            elev, rng = _gs_elevation_and_range(r_eci, t_s, gs["lat_deg"], gs["lon_deg"])
            cur = active_pass[gs["id"]]
            if elev >= min_elev:
                if cur is None:
                    active_pass[gs["id"]] = {
                        "station_id": gs["id"],
                        "station_name": gs["name"],
                        "start_min": round(t_s / 60.0, 1),
                        "end_min": round(t_s / 60.0, 1),
                        "max_elev_deg": round(elev, 1),
                        "min_range_km": round(rng, 1),
                    }
                else:
                    cur["end_min"] = round(t_s / 60.0, 1)
                    if elev > cur["max_elev_deg"]:
                        cur["max_elev_deg"] = round(elev, 1)
                    if rng < cur["min_range_km"]:
                        cur["min_range_km"] = round(rng, 1)
            elif cur is not None:
                dur = max(dt_s / 60.0, cur["end_min"] - cur["start_min"] + dt_s / 60.0)
                cur["duration_min"] = round(dur, 1)
                passes.append(cur)
                active_pass[gs["id"]] = None

        if k < steps:
            state = _rk4_step(state, dt_s, b_star)

    # Close any open pass at 24h boundary
    for gs_id, cur in active_pass.items():
        if cur is not None:
            dur = max(dt_s / 60.0, cur["end_min"] - cur["start_min"] + dt_s / 60.0)
            cur["duration_min"] = round(dur, 1)
            passes.append(cur)

    # Exact secular altitude decay from non-conservative drag energy dissipation: da = (2 * a0^2 / mu) * dE_drag
    decay_m_day = (2.0 * (a0 ** 2) / MU_EARTH_KM3_S2) * drag_energy_loss_km2_s2 * 1000.0

    total_contact_min = sum(p["duration_min"] for p in passes)
    passes.sort(key=lambda p: p["start_min"])

    return {
        "solver": "Native RK4 Numerical Propagator (J2+J3+J4 + Rotating Drag)",
        "step_s": dt_s,
        "duration_hours": 24.0,
        "num_passes_24h": len(passes),
        "total_contact_min_24h": round(total_contact_min, 1),
        "eclipse_fraction_24h": round(eclipse_steps / max(1, steps + 1), 4),
        "orbital_decay_m_day": round(decay_m_day, 2),
        "min_alt_km": round(min_alt_km, 2),
        "max_alt_km": round(max_alt_km, 2),
        "stations_used": [g["name"] for g in gs_list],
        "passes": passes[:14],  # Top 14 chronological passes for UI display
    }
