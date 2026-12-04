"""Orbital Mechanics Discipline (SSO/LEO Geometry, Eclipse, Contact, Ephemeris)."""

from __future__ import annotations

import math
from typing import Dict, List, Tuple

from .schema import MissionRequirements, OrbitSummary

# WGS-84 / IAU constants
MU_EARTH_KM3_S2 = 398600.4418
R_EARTH_KM = 6378.137
J2_EARTH = 1.08262668e-3
SSO_RAAN_RATE_RAD_S = 2.0 * math.pi / (365.242199 * 86400.0)  # ~0.9856 deg/day


def compute_sso_inclination_deg(altitude_km: float) -> float:
    """Solve J2 sun-synchronous inclination for a circular orbit."""
    a = R_EARTH_KM + altitude_km
    n = math.sqrt(MU_EARTH_KM3_S2 / (a ** 3))
    cos_i = -SSO_RAAN_RATE_RAD_S / (1.5 * n * J2_EARTH * ((R_EARTH_KM / a) ** 2))
    cos_i = max(-0.9999, min(0.9999, cos_i))
    return math.degrees(math.acos(cos_i))


def compute_raan_drift_deg_day(altitude_km: float, inclination_deg: float) -> float:
    """First-order J2 secular RAAN drift rate (deg/day)."""
    a = R_EARTH_KM + altitude_km
    n = math.sqrt(MU_EARTH_KM3_S2 / (a ** 3))
    omega_dot_rad_s = -1.5 * n * J2_EARTH * ((R_EARTH_KM / a) ** 2) * math.cos(math.radians(inclination_deg))
    return math.degrees(omega_dot_rad_s) * 86400.0


def analyze_orbit(req: MissionRequirements) -> OrbitSummary:
    """Run Phase A-B orbital mechanics analysis with white-box formula traceability."""
    h = max(250.0, min(2000.0, float(req.altitude_km)))
    a = R_EARTH_KM + h

    if req.orbit_type.upper() == "SSO" or req.inclination_deg is None:
        inc_deg = compute_sso_inclination_deg(h) if req.orbit_type.upper() == "SSO" else 53.0
    else:
        inc_deg = float(req.inclination_deg)

    period_s = 2.0 * math.pi * math.sqrt((a ** 3) / MU_EARTH_KM3_S2)
    period_min = period_s / 60.0
    velocity_km_s = math.sqrt(MU_EARTH_KM3_S2 / a)
    orbits_per_day = 86400.0 / period_s

    # Worst-case (beta = 0 for LEO, or LTAN-adjusted beta for SSO) cylindrical shadow eclipse
    rho = math.asin(R_EARTH_KM / a)  # angular radius of Earth from spacecraft
    if req.orbit_type.upper() == "SSO":
        # Approximate worst-case seasonal solar beta angle from LTAN (noon=12h -> beta~0, dawn/dusk=6/18h -> high beta)
        ltan_offset_hr = abs(((req.ltan_hours - 12.0 + 12.0) % 24.0) - 12.0)
        beta_min_deg = max(0.0, ltan_offset_hr * 15.0 - 23.44)
    else:
        beta_min_deg = 0.0

    beta_rad = math.radians(beta_min_deg)
    beta_crit_rad = rho
    if beta_rad >= beta_crit_rad:
        eclipse_fraction = 0.0
    else:
        arg = math.sqrt(max(0.0, (R_EARTH_KM / a) ** 2 - math.sin(beta_rad) ** 2)) / math.cos(beta_rad)
        arg = max(0.0, min(1.0, arg))
        eclipse_fraction = math.asin(arg) / math.pi

    eclipse_min = period_min * eclipse_fraction
    sunlight_min = period_min - eclipse_min

    # Maximum slant range at minimum ground station elevation angle
    elev_rad = math.radians(req.ground_station_min_elev_deg)
    sin_eta = (R_EARTH_KM / a) * math.cos(elev_rad)
    eta = math.asin(min(1.0, sin_eta))
    central_angle = (math.pi / 2.0) - elev_rad - eta
    max_slant_range_km = math.sqrt(
        R_EARTH_KM ** 2 + a ** 2 - 2.0 * R_EARTH_KM * a * math.cos(central_angle)
    )

    # Approximate daily access time to a mid-latitude single ground station network (2 stations commercial avg)
    # Single overhead pass ~ (2 * central_angle / (2*pi)) * period_min; avg chord factor ~ 0.72, ~4.5 passes/day for 2 stations
    max_pass_min = (central_angle / math.pi) * period_min
    est_passes_per_day = 4.2 if inc_deg >= 70.0 else 3.5
    avg_daily_contact_min = max_pass_min * 0.72 * est_passes_per_day

    raan_drift = compute_raan_drift_deg_day(h, inc_deg)

    formulas = {
        "orbital_period": f"T = 2*pi*sqrt(a^3/mu) = {period_min:.2f} min (a={a:.1f} km)",
        "sso_inclination": f"cos(i) = -2*Omega_dot*a^(7/2)/(3*J2*Re^2*sqrt(mu)) -> i = {inc_deg:.2f} deg",
        "eclipse_fraction": f"f_ecl = (1/pi)*arcsin(sqrt((Re/a)^2 - sin^2(beta))/cos(beta)) = {eclipse_fraction*100:.1f}%",
        "slant_range": f"S_max(elev={req.ground_station_min_elev_deg}deg) = {max_slant_range_km:.1f} km",
    }

    return OrbitSummary(
        altitude_km=round(h, 2),
        semi_major_axis_km=round(a, 2),
        inclination_deg=round(inc_deg, 3),
        period_min=round(period_min, 2),
        velocity_km_s=round(velocity_km_s, 3),
        eclipse_fraction=round(eclipse_fraction, 4),
        eclipse_duration_min=round(eclipse_min, 2),
        sunlight_duration_min=round(sunlight_min, 2),
        max_slant_range_km=round(max_slant_range_km, 1),
        avg_daily_contact_min=round(avg_daily_contact_min, 1),
        orbits_per_day=round(orbits_per_day, 2),
        raan_drift_deg_day=round(raan_drift, 4),
        formulas=formulas,
    )


def propagate_eci_orbit(
    orbit: OrbitSummary,
    num_steps: int = 96,
    num_orbits: float = 1.0,
) -> List[Dict[str, float]]:
    """Generate ECI position & velocity samples for OEM export and 3D visualization."""
    a = orbit.semi_major_axis_km
    inc = math.radians(orbit.inclination_deg)
    period_s = orbit.period_min * 60.0
    total_s = period_s * num_orbits
    v = orbit.velocity_km_s
    raan_rate_rad_s = math.radians(orbit.raan_drift_deg_day) / 86400.0

    states: List[Dict[str, float]] = []
    for k in range(num_steps + 1):
        t = (total_s * k) / num_steps
        u = 2.0 * math.pi * (t / period_s)  # argument of latitude (circular)
        raan = raan_rate_rad_s * t

        cos_u, sin_u = math.cos(u), math.sin(u)
        cos_o, sin_o = math.cos(raan), math.sin(raan)
        cos_i, sin_i = math.cos(inc), math.sin(inc)

        x = a * (cos_o * cos_u - sin_o * sin_u * cos_i)
        y = a * (sin_o * cos_u + cos_o * sin_u * cos_i)
        z = a * (sin_u * sin_i)

        vx = v * (-cos_o * sin_u - sin_o * cos_u * cos_i)
        vy = v * (-sin_o * sin_u + cos_o * cos_u * cos_i)
        vz = v * (cos_u * sin_i)

        states.append({
            "t_s": round(t, 2),
            "x_km": round(x, 4),
            "y_km": round(y, 4),
            "z_km": round(z, 4),
            "vx_km_s": round(vx, 5),
            "vy_km_s": round(vy, 5),
            "vz_km_s": round(vz, 5),
        })
    return states
