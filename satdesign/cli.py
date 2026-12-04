"""CLI entrypoint for SatDesign Studio V0.5."""

from __future__ import annotations

import argparse
from pathlib import Path

from . import __version__
from .exporters import export_all_deliverables
from .pipeline import run_design_pipeline
from .schema import MissionRequirements


def main() -> None:
    parser = argparse.ArgumentParser(
        prog="satdesign",
        description=f"SatDesign Studio v{__version__} - AI4S Small Satellite Rapid Design & MDO CLI",
    )
    parser.add_argument(
        "--prompt",
        type=str,
        default=None,
        help="Natural language mission requirement (CN/EN), e.g. '设计一颗500km太阳同步轨道1m分辨率5年寿命遥感小卫星'",
    )
    parser.add_argument("--mission-type", choices=["eo_optical", "sar", "comms", "bio_science"], default="eo_optical")
    parser.add_argument("--altitude-km", type=float, default=500.0)
    parser.add_argument("--lifetime-years", type=float, default=5.0)
    parser.add_argument("--resolution-m", type=float, default=1.0)
    parser.add_argument(
        "--goal",
        choices=["balanced", "min_cost", "min_mass", "max_thermal_margin"],
        default="balanced",
    )
    parser.add_argument("--no-ai", action="store_true", help="Disable on-board AI processing board")
    parser.add_argument("--out-dir", type=str, default="outputs", help="Output directory for STEP/STL/OEM/BOM/Report")
    args = parser.parse_args()

    req = MissionRequirements(
        mission_type=args.mission_type,
        altitude_km=args.altitude_km,
        lifetime_years=args.lifetime_years,
        target_resolution_m=args.resolution_m,
        onboard_ai=not args.no_ai,
        optimization_goal=args.goal,
    )

    result = run_design_pipeline(requirements=req, prompt=args.prompt)
    files = export_all_deliverables(result, Path(args.out_dir))

    b = result.budgets
    rec = result.recommended_layout
    tr = rec.thermal_report

    print("=" * 72)
    print(f"SatDesign Studio v{__version__} | Design ID: {result.design_id} | Status: {'PASS' if result.overall_passed else 'WARN'}")
    print("=" * 72)
    print(f"Mission : {result.requirements.mission_name} ({result.requirements.mission_type})")
    print(f"Orbit   : {result.requirements.orbit_type} {result.orbit.altitude_km} km, i={result.orbit.inclination_deg} deg, T={result.orbit.period_min} min")
    print(f"Bus     : {b.bus_dims_m[0]:.3f} x {b.bus_dims_m[1]:.3f} x {b.bus_dims_m[2]:.3f} m | f1={b.est_first_mode_hz} Hz")
    print(f"Mass    : Wet={b.wet_mass_kg} kg (Dry+20%={b.dry_mass_with_margin_kg} kg, Prop={b.propellant_mass_kg} kg)")
    print(f"Power   : Avg={b.orbit_avg_power_w} W | Solar={b.solar_array_area_m2} m^2 | Bat DOD={b.battery_dod_pct}%")
    print(f"Link    : {b.downlink_rate_mbps} Mbps | Margin={b.link_margin_db:+.2f} dB | Cap={b.downlink_capacity_gb_day}/{b.daily_data_volume_gb} GB/d")
    print(f"Cost    : Total=${b.total_satellite_cost_usd:,.0f} (BOM=${b.hardware_bom_usd:,.0f}) | Lead={b.critical_lead_time_weeks}w")
    print(f"Layout  : [{rec.label_zh}] CoM offset={rec.com_offset_mm:.1f} mm | CollisionFree={rec.collision_free} | Harness={rec.est_harness_length_m:.1f} m")
    print(f"Thermal : MinMargin={tr.min_margin_c:+.1f} C | AI4S Surrogate MAE={tr.surrogate_mae_c} C ({tr.surrogate_speedup_x}x speedup)")
    print("-" * 72)
    print("Exported Deliverables:")
    for k, v in files.items():
        print(f"  - {k:12s}: {v}")
    if result.warnings:
        print("-" * 72)
        print("Warnings:")
        for w in result.warnings:
            print(f"  ! {w}")


if __name__ == "__main__":
    main()
