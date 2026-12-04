"""Unified Satellite System Data Model (Single Source of Truth / MBSE Schema)."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any, Dict, List, Optional, Tuple


@dataclass
class MissionRequirements:
    """Top-level stakeholder & mission requirements (Phase 0/A input)."""

    mission_name: str = "Commercial-EO-100"
    mission_type: str = "eo_optical"  # eo_optical | sar | comms
    orbit_type: str = "SSO"           # SSO | LEO
    altitude_km: float = 500.0
    inclination_deg: Optional[float] = None  # Auto-solved if SSO
    ltan_hours: float = 10.5          # Local Time of Ascending Node (for SSO)
    lifetime_years: float = 5.0
    target_resolution_m: float = 1.0
    onboard_ai: bool = True
    sample_return: bool = False  # Enable separable re-entry return capsule (de-orbit burn + TPS + parachute)
    optimization_goal: str = "balanced"  # balanced | min_cost | min_mass | max_thermal_margin
    max_wet_mass_kg: float = 180.0
    max_budget_usd: float = 2000000.0
    ground_station_min_elev_deg: float = 10.0
    system_mass_margin: float = 0.20  # Phase A-B standard 20% margin
    power_margin: float = 0.20
    link_margin_min_db: float = 3.0
    solar_activity: str = "moderate"  # low (F10.7~70) | moderate (F10.7~140) | high (F10.7~210)
    pinned_components: Dict[str, Tuple[float, float, float]] = field(default_factory=dict)
    component_overrides: Dict[str, str] = field(default_factory=dict)  # subsystem -> COTS component id

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "MissionRequirements":
        valid = {k: v for k, v in data.items() if k in cls.__dataclass_fields__}
        if "pinned_components" in valid and isinstance(valid["pinned_components"], dict):
            valid["pinned_components"] = {
                k: tuple(float(x) for x in v)
                for k, v in valid["pinned_components"].items()
                if isinstance(v, (list, tuple)) and len(v) == 3
            }
        if "component_overrides" in valid and isinstance(valid["component_overrides"], dict):
            valid["component_overrides"] = {
                str(k).strip(): str(v).strip()
                for k, v in valid["component_overrides"].items()
                if str(k).strip() and str(v).strip()
            }
        return cls(**valid)


@dataclass
class ComponentSpec:
    """COTS hardware component specification."""

    id: str
    name: str
    name_zh: str
    subsystem: str
    dimensions_m: Tuple[float, float, float]  # (lx, ly, lz)
    mass_kg: float
    power_nom_w: float
    power_peak_w: float
    heat_dissipation_w: float
    temp_min_c: float
    temp_max_c: float
    cost_usd: float
    lead_time_weeks: int
    trl: int
    mount_face: str = "internal"  # +Z, -Z, +X, -X, +Y, -Y, radiator, internal
    fov_deg: float = 0.0
    mission_types: List[str] = field(default_factory=list)
    specs: Dict[str, Any] = field(default_factory=dict)
    vendor: str = "Generic / Custom"
    datasheet_source: str = "User / Private Catalog"
    cost_note: str = "est_commercial_band"
    cad_asset_path: str = ""

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


@dataclass
class PlacedComponent:
    """A component placed inside the satellite bus cavity."""

    spec: ComponentSpec
    center_m: Tuple[float, float, float]  # (x, y, z) relative to bus geometric center
    orientation: Tuple[int, int, int] = (0, 1, 2)  # axis permutation of (lx, ly, lz)
    pinned: bool = False

    @property
    def effective_dims(self) -> Tuple[float, float, float]:
        d = self.spec.dimensions_m
        return (d[self.orientation[0]], d[self.orientation[1]], d[self.orientation[2]])

    @property
    def bounds(self) -> Tuple[Tuple[float, float], Tuple[float, float], Tuple[float, float]]:
        cx, cy, cz = self.center_m
        lx, ly, lz = self.effective_dims
        return (
            (cx - lx / 2.0, cx + lx / 2.0),
            (cy - ly / 2.0, cy + ly / 2.0),
            (cz - lz / 2.0, cz + lz / 2.0),
        )

    def to_dict(self) -> Dict[str, Any]:
        return {
            "id": self.spec.id,
            "name": self.spec.name,
            "name_zh": self.spec.name_zh,
            "vendor": self.spec.vendor,
            "datasheet_source": self.spec.datasheet_source,
            "cad_asset_path": self.spec.cad_asset_path,
            "subsystem": self.spec.subsystem,
            "center_m": [round(v, 4) for v in self.center_m],
            "dimensions_m": [round(v, 4) for v in self.effective_dims],
            "orientation": list(self.orientation),
            "mass_kg": self.spec.mass_kg,
            "heat_dissipation_w": self.spec.heat_dissipation_w,
            "temp_min_c": self.spec.temp_min_c,
            "temp_max_c": self.spec.temp_max_c,
            "mount_face": self.spec.mount_face,
            "fov_deg": self.spec.fov_deg,
            "pinned": self.pinned,
        }


@dataclass
class OrbitSummary:
    """Outputs of orbital mechanics analysis."""

    altitude_km: float
    semi_major_axis_km: float
    inclination_deg: float
    period_min: float
    velocity_km_s: float
    eclipse_fraction: float
    eclipse_duration_min: float
    sunlight_duration_min: float
    max_slant_range_km: float
    avg_daily_contact_min: float
    orbits_per_day: float
    raan_drift_deg_day: float
    formulas: Dict[str, str] = field(default_factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


@dataclass
class SubsystemBudgets:
    """Coupled MDO sizing budgets (Mass, Power, Link, Propulsion, Structure, Cost)."""

    # Mass (kg)
    cots_equipment_mass_kg: float
    structure_mass_kg: float
    thermal_hardware_mass_kg: float
    harness_mass_kg: float
    solar_array_mass_kg: float
    dry_mass_no_margin_kg: float
    dry_mass_with_margin_kg: float
    propellant_mass_kg: float
    wet_mass_kg: float
    mass_margin_pct: float
    mass_pass: bool

    # Power (W & Wh)
    orbit_avg_power_w: float
    peak_power_w: float
    required_solar_eol_w: float
    required_solar_bol_w: float
    solar_array_area_m2: float
    battery_required_wh: float
    battery_installed_wh: float
    battery_dod_pct: float
    power_pass: bool

    # Link & Data
    downlink_rate_mbps: float
    daily_data_volume_gb: float
    downlink_capacity_gb_day: float
    link_margin_db: float
    link_pass: bool

    # Propulsion & Delta-V
    total_delta_v_m_s: float
    propulsion_isp_s: float

    # Bus Geometry & Structural
    bus_dims_m: Tuple[float, float, float]  # (Lx, Ly, Lz) outer bus dimensions
    wall_thickness_m: float
    est_first_mode_hz: float
    structure_pass: bool

    # Commercial Cost & Schedule
    hardware_bom_usd: float
    ait_and_nre_est_usd: float
    total_satellite_cost_usd: float
    critical_lead_time_weeks: int
    budget_pass: bool

    # MDO Convergence & Traceability
    mdo_backend: str
    mdo_iterations: int
    convergence_history: List[Dict[str, float]] = field(default_factory=list)
    formulas: Dict[str, str] = field(default_factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


@dataclass
class ComponentThermalResult:
    """Hot & cold steady-state temperature verification for one component."""

    component_id: str
    name_zh: str
    temp_hot_c: float
    temp_cold_c: float
    surrogate_hot_c: float
    surrogate_uncertainty_c: float
    temp_min_c: float
    temp_max_c: float
    hot_margin_c: float
    cold_margin_c: float
    passed: bool

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


@dataclass
class ThermalReport:
    """Full thermal analysis + AI4S surrogate verification gate."""

    components: List[ComponentThermalResult]
    panel_hot_temps_c: Dict[str, float]
    panel_cold_temps_c: Dict[str, float]
    min_margin_c: float
    surrogate_mae_c: float
    surrogate_max_error_c: float
    surrogate_speedup_x: float
    verification_gate_passed: bool
    solver_method: str
    cold_heater_power_w: float = 0.0
    solar_array_hot_c: float = 75.0
    solar_array_cold_c: float = -85.0
    solar_temp_derating: float = 0.89
    physics_basis: List[str] = field(default_factory=list)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "components": [c.to_dict() for c in self.components],
            "panel_hot_temps_c": {k: round(v, 2) for k, v in self.panel_hot_temps_c.items()},
            "panel_cold_temps_c": {k: round(v, 2) for k, v in self.panel_cold_temps_c.items()},
            "min_margin_c": round(self.min_margin_c, 2),
            "surrogate_mae_c": round(self.surrogate_mae_c, 2),
            "surrogate_max_error_c": round(self.surrogate_max_error_c, 2),
            "surrogate_speedup_x": round(self.surrogate_speedup_x, 1),
            "verification_gate_passed": self.verification_gate_passed,
            "solver_method": self.solver_method,
            "cold_heater_power_w": round(self.cold_heater_power_w, 1),
            "solar_array_hot_c": round(self.solar_array_hot_c, 1),
            "solar_array_cold_c": round(self.solar_array_cold_c, 1),
            "solar_temp_derating": round(self.solar_temp_derating, 3),
            "physics_basis": list(self.physics_basis),
        }


@dataclass
class LayoutCandidate:
    """One Pareto-optimal 3D layout solution."""

    candidate_id: str
    label: str
    label_zh: str
    placements: List[PlacedComponent]
    com_m: Tuple[float, float, float]
    com_offset_mm: float
    moi_kg_m2: Tuple[float, float, float]        # (Ixx, Iyy, Izz)
    moi_products_kg_m2: Tuple[float, float, float]  # (Ixy, Ixz, Iyz)
    overlap_volume_cm3: float
    est_harness_length_m: float
    thermal_dispersion_score: float
    thermal_report: ThermalReport
    overall_score: float
    collision_free: bool

    def to_dict(self) -> Dict[str, Any]:
        return {
            "candidate_id": self.candidate_id,
            "label": self.label,
            "label_zh": self.label_zh,
            "placements": [p.to_dict() for p in self.placements],
            "com_m": [round(v, 4) for v in self.com_m],
            "com_offset_mm": round(self.com_offset_mm, 2),
            "moi_kg_m2": [round(v, 3) for v in self.moi_kg_m2],
            "moi_products_kg_m2": [round(v, 4) for v in self.moi_products_kg_m2],
            "overlap_volume_cm3": round(self.overlap_volume_cm3, 3),
            "est_harness_length_m": round(self.est_harness_length_m, 2),
            "thermal_dispersion_score": round(self.thermal_dispersion_score, 3),
            "thermal_report": self.thermal_report.to_dict(),
            "overall_score": round(self.overall_score, 3),
            "collision_free": self.collision_free,
        }


@dataclass
class SatelliteDesignResult:
    """Complete end-to-end Phase A-B design package."""

    design_id: str
    timestamp_utc: str
    requirements: MissionRequirements
    orbit: OrbitSummary
    selected_components: List[ComponentSpec]
    budgets: SubsystemBudgets
    pareto_candidates: List[LayoutCandidate]
    recommended_index: int
    overall_passed: bool
    warnings: List[str] = field(default_factory=list)
    copilot_notes: List[str] = field(default_factory=list)

    @property
    def recommended_layout(self) -> LayoutCandidate:
        return self.pareto_candidates[self.recommended_index]

    def to_dict(self) -> Dict[str, Any]:
        return {
            "design_id": self.design_id,
            "timestamp_utc": self.timestamp_utc,
            "requirements": self.requirements.to_dict(),
            "orbit": self.orbit.to_dict(),
            "selected_components": [c.to_dict() for c in self.selected_components],
            "budgets": self.budgets.to_dict(),
            "pareto_candidates": [c.to_dict() for c in self.pareto_candidates],
            "recommended_index": self.recommended_index,
            "overall_passed": self.overall_passed,
            "warnings": self.warnings,
            "copilot_notes": self.copilot_notes,
        }
