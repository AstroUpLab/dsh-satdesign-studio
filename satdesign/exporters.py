"""Engineering Deliverable Exporters (STEP AP214, STL, OBJ, CCSDS OEM, BOM CSV, Phase A-B Report).

- STEP AP214: Uses CadQuery (OpenCASCADE) if installed; otherwise emits a native, standards-compliant
  ISO-10303-21 STEP AP214 FACETED_BREP assembly openable in FreeCAD / SolidWorks / NX / Fusion 360.
- STL / OBJ: Watertight triangulated 3D meshes (bus chassis + solar wings + placed internal units).
- CCSDS OEM 2.0: Industry-standard orbit ephemeris compatible with STK / GMAT / Orekit.
- BOM CSV & Phase A-B Markdown Report: Ready for design reviews & commercial proposals.
"""

from __future__ import annotations

import csv
import datetime as dt
import io
from pathlib import Path
from typing import Dict, List, Sequence, Tuple

from . import __version__
from .cad_assets import fit_and_transform_mesh, load_raw_mesh, triangle_normal
from .launch_compliance import analyze_launch_compliance
from .layout import compute_mid_deck_z
from .orbit import propagate_eci_orbit
from .schema import LayoutCandidate, SatelliteDesignResult
from .science_env import analyze_science_environment
from .solvers.orbit_rk4 import propagate_24h_rk4_and_access
from .solvers.rad_raytrace import solve_3d_sector_shielding
from .solvers.struct_fem import export_calculix_inp, solve_structural_fem
from .solvers.thermal_2d_fdm import solve_radiator_panels_2d_fdm
from .spatial import analyze_layout_spatial
from .timeline import simulate_mission_timeline


def _box_vertices_and_quads(
    center: Tuple[float, float, float],
    dims: Tuple[float, float, float],
    scale: float = 1000.0,  # m -> mm for STEP
) -> Tuple[List[Tuple[float, float, float]], List[Tuple[int, int, int, int]]]:
    """Return 8 vertices and 6 outward-oriented quad faces for an axis-aligned box."""
    cx, cy, cz = center[0] * scale, center[1] * scale, center[2] * scale
    hx, hy, hz = dims[0] * scale * 0.5, dims[1] * scale * 0.5, dims[2] * scale * 0.5
    verts = [
        (cx - hx, cy - hy, cz - hz),  # 0
        (cx + hx, cy - hy, cz - hz),  # 1
        (cx + hx, cy + hy, cz - hz),  # 2
        (cx - hx, cy + hy, cz - hz),  # 3
        (cx - hx, cy - hy, cz + hz),  # 4
        (cx + hx, cy - hy, cz + hz),  # 5
        (cx + hx, cy + hy, cz + hz),  # 6
        (cx - hx, cy + hy, cz + hz),  # 7
    ]
    # Counter-clockwise outward normals
    quads = [
        (0, 3, 2, 1),  # -Z
        (4, 5, 6, 7),  # +Z
        (0, 1, 5, 4),  # -Y
        (2, 3, 7, 6),  # +Y
        (0, 4, 7, 3),  # -X
        (1, 2, 6, 5),  # +X
    ]
    return verts, quads


def _collect_structure_boxes(
    result: SatelliteDesignResult,
    layout: LayoutCandidate | None = None,
) -> List[Tuple[str, Tuple[float, float, float], Tuple[float, float, float]]]:
    """Collect WYSIWYG structural assembly matching WebGL PBR: panels, longerons, mid-deck, PAF ring & wings."""
    lx, ly, lz = result.budgets.bus_dims_m
    wt = result.budgets.wall_thickness_m
    boxes: List[Tuple[str, Tuple[float, float, float], Tuple[float, float, float]]] = [
        ("BUS_PANEL_MZ", (0.0, 0.0, -lz / 2.0 + wt / 2.0), (lx, ly, wt)),
        ("BUS_PANEL_PZ", (0.0, 0.0, lz / 2.0 - wt / 2.0), (lx, ly, wt)),
        ("BUS_PANEL_MX", (-lx / 2.0 + wt / 2.0, 0.0, 0.0), (wt, ly, lz - 2 * wt)),
        ("BUS_PANEL_PX", (lx / 2.0 - wt / 2.0, 0.0, 0.0), (wt, ly, lz - 2 * wt)),
        ("BUS_PANEL_MY", (0.0, -ly / 2.0 + wt / 2.0, 0.0), (lx - 2 * wt, wt, lz - 2 * wt)),
        ("BUS_PANEL_PY", (0.0, ly / 2.0 - wt / 2.0, 0.0), (lx - 2 * wt, wt, lz - 2 * wt)),
    ]
    # 4 corner primary load-bearing longerons
    for idx, (sx, sy) in enumerate(((-1, -1), (1, -1), (1, 1), (-1, 1)), 1):
        boxes.append((
            f"LONGERON_{idx}",
            (sx * (lx * 0.5 - 0.011), sy * (ly * 0.5 - 0.011), 0.0),
            (0.022, 0.022, lz),
        ))

    # Solid 12 mm Aluminum Honeycomb Mid-Avionics Deck + 4 vertical shear posts (Single Source of Truth)
    mid_z = compute_mid_deck_z(result.selected_components, result.budgets.bus_dims_m, wt)
    if mid_z is not None:
        deck_t = 0.012
        boxes.append((
            "MID_AVIONICS_HONEYCOMB_DECK",
            (0.0, 0.0, mid_z - deck_t * 0.5),
            (max(0.1, lx - 2 * wt - 0.008), max(0.1, ly - 2 * wt - 0.008), deck_t),
        ))
        post_h = max(0.04, (mid_z - deck_t) - (-lz * 0.5 + wt))
        post_zc = -lz * 0.5 + wt + post_h * 0.5
        for idx, (sx, sy) in enumerate(((-1, -1), (1, -1), (1, 1), (-1, 1)), 1):
            boxes.append((
                f"MID_DECK_SHEAR_POST_{idx}",
                (sx * (lx * 0.5 - wt - 0.020), sy * (ly * 0.5 - wt - 0.020), post_zc),
                (0.018, 0.018, post_h),
            ))

    # Launch Vehicle Separation Ring (PAF / Lightband 8-segment octagonal adapter underneath -Z)
    paf_r = min(lx, ly) * 0.34
    ring_seg_len = paf_r * 0.78
    ring_t = max(0.024, paf_r * 0.16)
    ring_z = -lz * 0.5 - 0.022
    boxes.append(("PAF_SEP_RING_PX", (paf_r - ring_t * 0.5, 0.0, ring_z), (ring_t, ring_seg_len, 0.044)))
    boxes.append(("PAF_SEP_RING_MX", (-(paf_r - ring_t * 0.5), 0.0, ring_z), (ring_t, ring_seg_len, 0.044)))
    boxes.append(("PAF_SEP_RING_PY", (0.0, paf_r - ring_t * 0.5, ring_z), (ring_seg_len, ring_t, 0.044)))
    boxes.append(("PAF_SEP_RING_MY", (0.0, -(paf_r - ring_t * 0.5), ring_z), (ring_seg_len, ring_t, 0.044)))

    # Deployable solar wings + root yokes
    wing_area = result.budgets.solar_array_area_m2 / 2.0
    wing_width = min(1.0, max(0.45, lz * 0.92))
    wing_len = max(0.55, wing_area / wing_width)
    boxes.append(("SOLAR_YOKE_PX", (lx / 2.0 + 0.042, 0.0, 0.0), (0.084, 0.034, 0.034)))
    boxes.append(("SOLAR_YOKE_MX", (-(lx / 2.0 + 0.042), 0.0, 0.0), (0.084, 0.034, 0.034)))
    boxes.append(("SOLAR_WING_PX", (lx / 2.0 + 0.08 + wing_len / 2.0, 0.0, 0.0), (wing_len, 0.016, wing_width)))
    boxes.append(("SOLAR_WING_MX", (-(lx / 2.0 + 0.08 + wing_len / 2.0), 0.0, 0.0), (wing_len, 0.016, wing_width)))
    return boxes


def _collect_satellite_boxes(
    result: SatelliteDesignResult,
    layout: LayoutCandidate,
) -> List[Tuple[str, Tuple[float, float, float], Tuple[float, float, float]]]:
    """Collect bus frame walls + mid-deck + PAF ring + solar wings + all placed components."""
    boxes = _collect_structure_boxes(result, layout)
    for p in layout.placements:
        safe_name = p.spec.id.replace("-", "_")
        boxes.append((safe_name, p.center_m, p.effective_dims))
    return boxes


def export_step_ap214(
    result: SatelliteDesignResult,
    layout: LayoutCandidate,
    out_path: Path,
) -> str:
    """Export ISO 10303-21 STEP AP214 assembly (uses CadQuery if installed, else native FACETED_BREP)."""
    boxes = _collect_satellite_boxes(result, layout)

    try:
        import cadquery as cq  # type: ignore

        assy = cq.Assembly(name=result.requirements.mission_name)
        for name, (cx, cy, cz), (dx, dy, dz) in boxes:
            solid = cq.Workplane("XY").box(dx * 1000.0, dy * 1000.0, dz * 1000.0).translate(
                (cx * 1000.0, cy * 1000.0, cz * 1000.0)
            )
            assy.add(solid, name=name)
        assy.save(str(out_path))
        return "CadQuery (OpenCASCADE B-Rep STEP AP214)"
    except ImportError:
        pass

    # Native ISO-10303-21 STEP AP214 FACETED_BREP generator (mm units)
    now_iso = dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%S")
    lines: List[str] = [
        "ISO-10303-21;",
        "HEADER;",
        f"FILE_DESCRIPTION(('SatDesign Studio V0.5 Satellite Assembly - {result.requirements.mission_name}'),'2;1');",
        f"FILE_NAME('{out_path.name}','{now_iso}',('SatDesign Studio'),('SatDesign'),'Native STEP AP214','','');",
        "FILE_SCHEMA(('AUTOMOTIVE_DESIGN { 1 0 10303 214 1 1 1 1 }'));",
        "ENDSEC;",
        "DATA;",
        "#1=APPLICATION_CONTEXT('automotive design');",
        "#2=APPLICATION_PROTOCOL_DEFINITION('international standard','automotive_design',2000,#1);",
        "#3=PRODUCT_CONTEXT('',#1,'mechanical');",
        f"#4=PRODUCT('{result.design_id}','{result.requirements.mission_name}','SatDesign V0.5',(#3));",
        "#5=PRODUCT_DEFINITION_FORMATION('1','',#4);",
        "#6=PRODUCT_DEFINITION_CONTEXT('part definition',#1,'design');",
        "#7=PRODUCT_DEFINITION('design','',#5,#6);",
        "#8=PRODUCT_DEFINITION_SHAPE('','',#7);",
        "#9=(LENGTH_UNIT()NAMED_UNIT(*)SI_UNIT(.MILLI.,.METRE.));",
        "#10=(NAMED_UNIT(*)PLANE_ANGLE_UNIT()SI_UNIT($,.RADIAN.));",
        "#11=(NAMED_UNIT(*)SI_UNIT($,.STERADIAN.)SOLID_ANGLE_UNIT());",
        "#12=UNCERTAINTY_MEASURE_WITH_UNIT(LENGTH_MEASURE(0.01),#9,'distance_accuracy_value','');",
        "#13=(GEOMETRIC_REPRESENTATION_CONTEXT(3)GLOBAL_UNCERTAINTY_ASSIGNED_CONTEXT((#12))GLOBAL_UNIT_ASSIGNED_CONTEXT((#9,#10,#11))REPRESENTATION_CONTEXT('Context3D','3D Context'));",
        "#14=CARTESIAN_POINT('Origin',(0.,0.,0.));",
        "#15=DIRECTION('Z',(0.,0.,1.));",
        "#16=DIRECTION('X',(1.,0.,0.));",
        "#17=AXIS2_PLACEMENT_3D('World',#14,#15,#16);",
    ]

    eid = 20
    brep_ids: List[int] = []

    def _emit_box_brep(name: str, center: Tuple[float, float, float], dims: Tuple[float, float, float]) -> None:
        nonlocal eid
        verts, quads = _box_vertices_and_quads(center, dims, scale=1000.0)
        pt_ids: List[int] = []
        for vx, vy, vz in verts:
            lines.append(f"#{eid}=CARTESIAN_POINT('',({vx:.3f},{vy:.3f},{vz:.3f}));")
            pt_ids.append(eid)
            eid += 1
        face_ids: List[int] = []
        for q0, q1, q2, q3 in quads:
            loop_id = eid
            lines.append(f"#{loop_id}=POLY_LOOP('',(#{pt_ids[q0]},#{pt_ids[q1]},#{pt_ids[q2]},#{pt_ids[q3]}));")
            eid += 1
            bound_id = eid
            lines.append(f"#{bound_id}=FACE_OUTER_BOUND('',#{loop_id},.T.);")
            eid += 1
            face_id = eid
            lines.append(f"#{face_id}=FACE('',(#{bound_id}));")
            face_ids.append(face_id)
            eid += 1
        shell_id = eid
        lines.append(f"#{shell_id}=CLOSED_SHELL('{name}',({','.join(f'#{f}' for f in face_ids)}));")
        eid += 1
        brep_id = eid
        lines.append(f"#{brep_id}=FACETED_BREP('{name}',#{shell_id});")
        brep_ids.append(brep_id)
        eid += 1

    # Emit structural bus panels + solar wings
    for name, center, dims in _collect_structure_boxes(result):
        _emit_box_brep(name, center, dims)

    # Emit each internal component using its real mounted 3D mesh (if available) or fallback box
    for p in layout.placements:
        safe_name = p.spec.id.replace("-", "_")
        raw_tris = load_raw_mesh(p.spec.cad_asset_path) if p.spec.cad_asset_path else []
        if raw_tris:
            tris = fit_and_transform_mesh(raw_tris, p.effective_dims, p.center_m, p.orientation)
            # Deduplicate vertices to keep STEP compact and clean
            vert_map: Dict[Tuple[float, float, float], int] = {}
            face_ids = []
            for tri in tris:
                tri_pids = []
                for vx, vy, vz in tri:
                    key = (round(vx * 1000.0, 2), round(vy * 1000.0, 2), round(vz * 1000.0, 2))
                    if key not in vert_map:
                        lines.append(f"#{eid}=CARTESIAN_POINT('',({key[0]:.2f},{key[1]:.2f},{key[2]:.2f}));")
                        vert_map[key] = eid
                        eid += 1
                    tri_pids.append(vert_map[key])
                loop_id = eid
                lines.append(f"#{loop_id}=POLY_LOOP('',(#{tri_pids[0]},#{tri_pids[1]},#{tri_pids[2]}));")
                eid += 1
                bound_id = eid
                lines.append(f"#{bound_id}=FACE_OUTER_BOUND('',#{loop_id},.T.);")
                eid += 1
                face_id = eid
                lines.append(f"#{face_id}=FACE('',(#{bound_id}));")
                face_ids.append(face_id)
                eid += 1
            shell_id = eid
            lines.append(f"#{shell_id}=CLOSED_SHELL('{safe_name}',({','.join(f'#{f}' for f in face_ids)}));")
            eid += 1
            brep_id = eid
            lines.append(f"#{brep_id}=FACETED_BREP('{safe_name}',#{shell_id});")
            brep_ids.append(brep_id)
            eid += 1
        else:
            _emit_box_brep(safe_name, p.center_m, p.effective_dims)

    b_refs = ",".join(["#17"] + [f"#{b}" for b in brep_ids])
    rep_id = eid
    lines.append(f"#{rep_id}=FACETED_BREP_SHAPE_REPRESENTATION('{result.requirements.mission_name}',({b_refs}),#13);")
    eid += 1
    lines.append(f"#{eid}=SHAPE_DEFINITION_REPRESENTATION(#8,#{rep_id});")
    lines.append("ENDSEC;")
    lines.append("END-ISO-10303-21;")

    out_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return "Native ISO-10303-21 STEP AP214 (FACETED_BREP)"


def export_stl_ascii(
    result: SatelliteDesignResult,
    layout: LayoutCandidate,
    out_path: Path,
) -> None:
    """Export watertight ASCII STL mesh (mm) using real mounted 3D component meshes where available."""
    normals = [
        (0.0, 0.0, -1.0),
        (0.0, 0.0, 1.0),
        (0.0, -1.0, 0.0),
        (0.0, 1.0, 0.0),
        (-1.0, 0.0, 0.0),
        (1.0, 0.0, 0.0),
    ]
    out: List[str] = [f"solid {result.requirements.mission_name}"]

    def _emit_box_stl(center: Tuple[float, float, float], dims: Tuple[float, float, float]) -> None:
        verts, quads = _box_vertices_and_quads(center, dims, scale=1000.0)
        for (q0, q1, q2, q3), (nx, ny, nz) in zip(quads, normals):
            for tri in ((q0, q1, q2), (q0, q2, q3)):
                out.append(f"  facet normal {nx:.1f} {ny:.1f} {nz:.1f}")
                out.append("    outer loop")
                for vi in tri:
                    vx, vy, vz = verts[vi]
                    out.append(f"      vertex {vx:.3f} {vy:.3f} {vz:.3f}")
                out.append("    endloop")
                out.append("  endfacet")

    for _, center, dims in _collect_structure_boxes(result):
        _emit_box_stl(center, dims)

    for p in layout.placements:
        raw_tris = load_raw_mesh(p.spec.cad_asset_path) if p.spec.cad_asset_path else []
        if raw_tris:
            tris = fit_and_transform_mesh(raw_tris, p.effective_dims, p.center_m, p.orientation)
            for tri in tris:
                nx, ny, nz = triangle_normal(tri)
                out.append(f"  facet normal {nx:.5f} {ny:.5f} {nz:.5f}")
                out.append("    outer loop")
                for vx, vy, vz in tri:
                    out.append(f"      vertex {vx*1000.0:.3f} {vy*1000.0:.3f} {vz*1000.0:.3f}")
                out.append("    endloop")
                out.append("  endfacet")
        else:
            _emit_box_stl(p.center_m, p.effective_dims)

    out.append(f"endsolid {result.requirements.mission_name}")
    out_path.write_text("\n".join(out) + "\n", encoding="utf-8")


def export_ccsds_oem(result: SatelliteDesignResult, out_path: Path) -> None:
    """Export CCSDS OEM 2.0 orbit ephemeris (STK / GMAT / Orekit compatible)."""
    states = propagate_eci_orbit(result.orbit, num_steps=96, num_orbits=1.0)
    epoch = dt.datetime(2026, 12, 1, 0, 0, 0, tzinfo=dt.timezone.utc)
    end_epoch = epoch + dt.timedelta(seconds=states[-1]["t_s"])

    lines = [
        "CCSDS_OEM_VERS = 2.0",
        f"CREATION_DATE  = {dt.datetime.now(dt.timezone.utc).strftime('%Y-%m-%dT%H:%M:%S')}",
        "ORIGINATOR     = SATDESIGN_STUDIO_V05",
        "",
        "META_START",
        f"OBJECT_NAME          = {result.requirements.mission_name}",
        f"OBJECT_ID            = {result.design_id}",
        "CENTER_NAME          = EARTH",
        "REF_FRAME            = EME2000",
        "TIME_SYSTEM          = UTC",
        f"START_TIME           = {epoch.strftime('%Y-%m-%dT%H:%M:%S.000')}",
        f"STOP_TIME            = {end_epoch.strftime('%Y-%m-%dT%H:%M:%S.000')}",
        "INTERPOLATION        = LAGRANGE",
        "INTERPOLATION_DEGREE = 5",
        "META_STOP",
        "",
    ]
    for st in states:
        t_cur = epoch + dt.timedelta(seconds=st["t_s"])
        lines.append(
            f"{t_cur.strftime('%Y-%m-%dT%H:%M:%S.000')} "
            f"{st['x_km']:12.4f} {st['y_km']:12.4f} {st['z_km']:12.4f} "
            f"{st['vx_km_s']:10.5f} {st['vy_km_s']:10.5f} {st['vz_km_s']:10.5f}"
        )
    out_path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def export_bom_csv(result: SatelliteDesignResult, layout: LayoutCandidate, out_path: Path) -> None:
    """Export Excel-ready UTF-8-SIG BOM & placement table."""
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow([
        "Component_ID", "Vendor", "Name_ZH", "Subsystem", "Mass_kg", "Power_Nom_W", "Power_Peak_W",
        "Heat_W", "Dim_X_m", "Dim_Y_m", "Dim_Z_m", "Pos_X_m", "Pos_Y_m", "Pos_Z_m",
        "Temp_Min_C", "Temp_Max_C", "Est_Unit_Cost_USD", "Lead_Time_Weeks", "TRL", "Pinned", "Datasheet_Source",
    ])
    for p in layout.placements:
        s = p.spec
        d = p.effective_dims
        c = p.center_m
        writer.writerow([
            s.id, s.vendor, s.name_zh, s.subsystem, s.mass_kg, s.power_nom_w, s.power_peak_w,
            s.heat_dissipation_w, round(d[0], 3), round(d[1], 3), round(d[2], 3),
            round(c[0], 4), round(c[1], 4), round(c[2], 4),
            s.temp_min_c, s.temp_max_c, s.cost_usd, s.lead_time_weeks, s.trl, p.pinned, s.datasheet_source,
        ])
    # UTF-8 with BOM for clean Chinese display in Microsoft Excel
    out_path.write_bytes(buf.getvalue().encode("utf-8-sig"))


def export_phase_ab_report_md(
    result: SatelliteDesignResult,
    layout: LayoutCandidate,
    out_path: Path,
) -> None:
    """Generate a Phase A-B Engineering Design Proposal & Verification Report (Markdown)."""
    req = result.requirements
    o = result.orbit
    b = result.budgets
    tr = layout.thermal_report
    sp = analyze_layout_spatial(result, layout)
    hr = sp["harness"]
    fov = sp["fov"]
    fr = sp["fairings"]

    status_badge = "PASS (满足立项/方案约束)" if result.overall_passed else "WARNING (存在超限项需调整)"
    lines = [
        f"# 商业小卫星总体方案论证报告 — {req.mission_name}",
        "",
        f"- **工具版本**：SatDesign Studio `v{__version__}`",
        f"- **方案编号**：`{result.design_id}`",
        f"- **生成时间 (UTC)**：`{result.timestamp_utc}`",
        f"- **综合结论**：**{status_badge}**",
        f"- **MDO 引擎**：{b.mdo_backend}（{b.mdo_iterations} 次迭代收敛）",
        f"- **推荐布局**：{layout.label_zh} (`{layout.candidate_id}`)",
        "",
        "---",
        "",
        "## 1. 任务需求与轨道特性",
        "",
        "| 参数项 | 数值 | 备注 / 依据 |",
        "| :--- | :--- | :--- |",
        f"| 任务类型 | `{req.mission_type}` | 目标分辨率 {req.target_resolution_m} m，寿命 {req.lifetime_years} 年 |",
        f"| 轨道类型与高度 | {req.orbit_type} @ **{o.altitude_km} km** | 倾角 {o.inclination_deg}°，LTAN {req.ltan_hours} h |",
        f"| 轨道周期 / 速度 | {o.period_min} min / {o.velocity_km_s} km/s | 每日 {o.orbits_per_day} 圈 |",
        f"| 最长地影 / 光照 | {o.eclipse_duration_min} min ({o.eclipse_fraction*100:.1f}%) / {o.sunlight_duration_min} min | 决定能源与热控最严酷工况 |",
        f"| 最大斜距 / 日过境时长 | {o.max_slant_range_km} km / {o.avg_daily_contact_min} min | 最小仰角 {req.ground_station_min_elev_deg}° |",
        "",
        "## 2. 总体多学科预算闭环 (Mass / Power / Link / Cost)",
        "",
        "| 学科预算 | 设计结果 | 约束/门限 | 判定 |",
        "| :--- | :--- | :--- | :--- |",
        f"| **整星湿重** | **{b.wet_mass_kg} kg** (干重含20%余量 {b.dry_mass_with_margin_kg} kg + 推进剂 {b.propellant_mass_kg} kg) | ≤ {req.max_wet_mass_kg} kg (余量 {b.mass_margin_pct:+.1f}%) | {'PASS' if b.mass_pass else 'FAIL'} |",
        f"| **整星包络 (L×W×H)** | `{b.bus_dims_m[0]:.3f} × {b.bus_dims_m[1]:.3f} × {b.bus_dims_m[2]:.3f} m` | 估算基频 {b.est_first_mode_hz} Hz (≥ 40 Hz) | {'PASS' if b.structure_pass else 'FAIL'} |",
        f"| **能源系统** | 轨道平均功耗 {b.orbit_avg_power_w} W，太阳翼 {b.solar_array_area_m2} m²，电池 DOD {b.battery_dod_pct}% | DOD ≤ 30% | {'PASS' if b.power_pass else 'FAIL'} |",
        f"| **数传链路** | 下行速率 {b.downlink_rate_mbps} Mbps，链路余量 {b.link_margin_db:+.2f} dB，日容量 {b.downlink_capacity_gb_day} GB / 需求 {b.daily_data_volume_gb} GB | ≥ {req.link_margin_min_db} dB | {'PASS' if b.link_pass else 'FAIL'} |",
        f"| **商业成本与周期** | 硬件 BOM ${b.hardware_bom_usd:,.0f}，总成本预估 **${b.total_satellite_cost_usd:,.0f}**，关键交期 {b.critical_lead_time_weeks} 周 | ≤ ${req.max_budget_usd:,.0f} | {'PASS' if b.budget_pass else 'FAIL'} |",
        "",
        "### 白盒公式追溯 (Audit Trail)",
        "",
    ]
    for k, v in {**o.formulas, **b.formulas}.items():
        lines.append(f"- `{k}`: `{v}`")

    lines.extend([
        "",
        "## 3. 3D 星内布局与质量特性",
        "",
        f"- **几何干涉检查**：{'PASS (0.0 cm³ 重叠)' if layout.collision_free else f'FAIL ({layout.overlap_volume_cm3:.2f} cm³)'}",
        f"- **整星质心 (CoM)**：`({layout.com_m[0]*1000:.1f}, {layout.com_m[1]*1000:.1f}, {layout.com_m[2]*1000:.1f}) mm`，偏移总量 **{layout.com_offset_mm:.1f} mm**",
        f"- **主转动惯量 (Ixx, Iyy, Izz)**：`({layout.moi_kg_m2[0]:.3f}, {layout.moi_kg_m2[1]:.3f}, {layout.moi_kg_m2[2]:.3f})` kg·m²",
        f"- **惯量积 (Ixy, Ixz, Iyz)**：`({layout.moi_products_kg_m2[0]:.4f}, {layout.moi_products_kg_m2[1]:.4f}, {layout.moi_products_kg_m2[2]:.4f})` kg·m²",
        f"- **3D A\\* 避障线束**：总长 **{hr['total_length_m']} m**（{hr['route_count']} 条回路，{hr['total_bends']} 处正交拐点，估算电缆重 {hr['est_harness_mass_kg']} kg）",
        f"- **视场防遮挡校核**：{'PASS (全部无遮挡)' if fov['all_clear'] else 'FAIL (存在遮挡)'}",
        "",
        "### 单机选型与布置清单 (Real COTS BOM)",
        "",
        "| 型号 ID | 厂商 | 单机名称 | 质量 (kg) | 热耗 (W) | 布置坐标 (mm) | 数据源 |",
        "| :--- | :--- | :--- | :---: | :---: | :---: | :--- |",
    ])
    for p in layout.placements:
        s = p.spec
        pos_str = f"({p.center_m[0]*1000:.0f}, {p.center_m[1]*1000:.0f}, {p.center_m[2]*1000:.0f})"
        lines.append(
            f"| `{s.id}` | {s.vendor} | {s.name_zh} | {s.mass_kg:.2f} | {s.heat_dissipation_w:.1f} | `{pos_str}` | {s.datasheet_source} |"
        )

    lines.extend([
        "",
        "### 商业运载火箭整流罩适配 (发射收拢包络 "
        + "×".join(f"{int(round(v*1000))}" for v in fr["stowed_dims_m"])
        + " mm)",
        "",
        "| 火箭型号 | 整流罩净包络 (m) | 单星适配 | 一箭最多星数 | 受限因素 |",
        "| :--- | :---: | :---: | :---: | :--- |",
    ])
    for v in fr["vehicles"]:
        lines.append(
            f"| {v['name']} | Ø{v['fairing_dia_m']}×{v['fairing_cyl_h_m']} | "
            f"{'PASS' if v['fits_single'] else 'FAIL'} | {v['max_sats_per_launch']} 星 | {v['limiting_factor']} |"
        )

    lines.extend([
        "",
        "## 4. AI4S 热控代理与高保真终审门控 (Thermal Verification Gate)",
        "",
        f"- **求解框架**：{tr.solver_method}",
        f"- **AI4S 代理精度审计**：MAE = `{tr.surrogate_mae_c}°C`，Max Error = `{tr.surrogate_max_error_c}°C`，推理加速比 ≈ `{tr.surrogate_speedup_x}x`",
        f"- **全星最小热裕度**：**{tr.min_margin_c:+.1f}°C**（{'PASS' if tr.verification_gate_passed else 'FAIL'}）",
        "",
        "| 单机编号 | 名称 | 高温工况 (°C) | 低温工况 (°C) | AI代理高温预测 (°C) | 允许温区 (°C) | 热裕度 (°C) | 状态 |",
        "| :--- | :--- | :---: | :---: | :---: | :---: | :---: | :---: |",
    ])
    for tc in tr.components:
        margin = min(tc.hot_margin_c, tc.cold_margin_c)
        lines.append(
            f"| `{tc.component_id}` | {tc.name_zh} | {tc.temp_hot_c:.1f} | {tc.temp_cold_c:.1f} | "
            f"{tc.surrogate_hot_c:.1f} ± {tc.surrogate_uncertainty_c:.1f} | "
            f"[{tc.temp_min_c:.0f}, {tc.temp_max_c:.0f}] | {margin:+.1f} | {'PASS' if tc.passed else 'FAIL'} |"
        )

    lines.extend([
        "",
        "## 5. 微重力环境、空间辐射与再入返回校核 (Micro-g / TID / Re-entry)",
        "",
    ])
    env = analyze_science_environment(result, layout)
    mg = env["microgravity"]
    rad = env["radiation"]
    re = env["reentry"]
    lines.extend([
        f"- **微重力残余加速度**：准稳态 `{mg['quasi_steady_ug']} µg`（重力梯度 `{mg['gravity_gradient_ug']} µg` + 气动阻力 `{mg['atmospheric_drag_ug']} µg`），叠加飞轮微振后峰值 **`{mg['peak_total_ug']} µg`**（目标 ≤ `{mg['requirement_ug']} µg`，**{'PASS' if mg['passed'] else 'FAIL'}**；{mg['rw_note']}）",
        f"- **空间辐射剂量（{rad['shielding_mm_al']} mm Al 屏蔽）**：单机总电离剂量 `{rad['mission_tid_krad']} krad`（{rad['tid_krad_per_year']} krad/yr，上限 {rad['electronics_limit_krad']} krad，{'PASS' if rad['electronics_pass'] else 'FAIL'}）；生物吸收剂量率 **`{rad['bio_dose_mgy_day']} mGy/day`**（{rad['orbit_radiation_grade']}）",
    ])
    if re:
        lines.extend([
            f"- **再入返回舱热防护与回收校核 (`{re['capsule_id']}`)**: 离轨制动 $\\Delta V$ = `{re['deorbit_dv_m_s']} m/s`，弹道系数 `{re['ballistic_coeff_kg_m2']} kg/m²`，再入峰值过载 **`{re['peak_decel_g']} g`**，驻点峰值热流 **`{re['peak_heat_flux_w_cm2']} W/cm²`**（{re['tps_material']}，推荐防热厚度 `{re['req_tps_thickness_mm']} mm`），主降落伞直径 `{re['chute_dia_m']} m`（着陆速度 `{re['touchdown_speed_m_s']} m/s`，**{'PASS' if re['passed'] else 'FAIL'}**）",
        ])

    lines.extend([
        "",
        "## 6. V1.0 高精度数值求解器终审校核 (RK4 / 3D-FEM / 2D-FDM / 64-Ray)",
        "",
    ])
    cross_area_m2 = b.bus_dims_m[0] * b.bus_dims_m[2] + 0.55 * b.solar_array_area_m2
    rk4 = propagate_24h_rk4_and_access(req, o, b.wet_mass_kg, cross_area_m2, dt_s=45.0)
    fem = solve_structural_fem(result, layout)
    fdm = solve_radiator_panels_2d_fdm(result, layout, grid_n=8)
    rad3d = solve_3d_sector_shielding(result, layout, num_rays=64)
    lines.extend([
        f"- **RK4 数值轨道外推 (J2+J3+J4+旋转大气阻力)**：24h 商业测控网（{'/'.join(rk4['stations_used'])}）共过境 **{rk4['num_passes_24h']} 圈**，累计精确可见时长 **`{rk4['total_contact_min_24h']} min`**，轨道日衰减 `{rk4['orbital_decay_m_day']} m/day`",
        f"- **3D 多自由度结构有限元 (Timoshenko FEM)**：一阶横向基频 X/Y = **`{fem['f1_lat_x_hz']} / {fem['f1_lat_y_hz']} Hz`**，一阶轴向基频 = **`{fem['f1_axial_z_hz']} Hz`**，发射静载峰值应力 `{fem['peak_launch_stress_mpa']} MPa`（安全裕度 MoS = `{fem['margin_of_safety']:+.2f}`），Miles 3σ 随机振动响应 `{fem['random_vib_3sigma_g']} g`（**{'PASS' if fem['passed'] else 'FAIL'}**）",
        f"- **2D 有限差分散热板温度场 ({fdm['total_nodes']} 节点)**：最热散热面 `{fdm['hottest_panel']}` 局部热点峰值 **`{fdm['peak_hotspot_c']}°C`**，最大面内温差 ΔT = `{fdm['max_panel_gradient_c']}°C`",
        f"- **64 射线 3D 扇区屏蔽辐射**：载荷等效平均屏蔽 `{rad3d['payload']['mean_shield_mm_al']} mm Al`（最小 `{rad3d['payload']['min_shield_mm_al']} mm Al`），3D 屏蔽后 TID = `{rad3d['payload']['mission_tid_krad']} krad`，生物剂量率 **`{rad3d['payload']['bio_dose_mgy_day']} mGy/day`**",
        "",
        "## 7. Phase A 任务时序 (CONOPS)、收拢态/离轨合规与 ADCS 指向预算",
        "",
    ])
    tl = simulate_mission_timeline(result, layout)
    lc = analyze_launch_compliance(result, layout)
    ad = tl["adcs"]
    pb = ad["pointing_budget"]
    st = lc["stowed"]
    de = lc["deorbit"]
    lines.extend([
        f"- **24h ECI→ECEF 任务剖面与能源/固存闭环 (ECSS-E-ST-20C)**：地面站网（{'/'.join(tl['ground_stations'])}）24h 过境 **`{tl['daily_contacts_count']} 圈 / {tl['daily_contact_min']} min`**，日下传能力 `{tl['daily_downlink_cap_gb']} GB` vs 产出 `{tl['daily_data_gen_gb']} GB`；最恶劣电池 SOC = **`{tl['min_soc_pct']}%`**（最大 DOD `{tl['max_dod_pct']}%` ≤ `{tl['max_dod_limit_pct']}%`），峰值固存 `{tl['peak_storage_gb']}/{tl['storage_cap_gb']} GB`（**{'PASS' if (tl['soc_pass'] and tl['storage_pass']) else 'WARN'}**）",
        f"- **发射收拢态动态净空校核**：太阳翼单侧 `{st['n_panels_per_wing']} 折`（堆叠厚 `{st['wing_stack_per_side_mm']} mm`），收拢包络 `{st['stowed_dims_mm'][0]}×{st['stowed_dims_mm'][1]}×{st['stowed_dims_mm'][2]} mm`（质心高 `{st['cg_height_mm']} mm`），2.5g 侧载动挠度 `{st['dynamic_tip_deflection_mm']} mm`，相对 `{st['ref_envelope_name']}` 径向净空 **`{st['radial_clearance_mm']} mm`** ≥ `{st['required_radial_clearance_mm']} mm`（**{'PASS' if st['clearance_pass'] else 'FAIL'}**）",
        f"- **FCC 5年 / IADC 25年离轨合规 (ISO 27852)**：翻滚弹道系数 B = `{de['ballistic_coeff_kg_m2']} kg/m²`，自然衰减寿命 **`{de['passive_decay_years']} yr`**；处置模式 `{de['disposal_mode']}`，主动离轨 ΔV = `{de['eol_deorbit_dv_ms']} m/s`（需 `{de['eol_deorbit_prop_kg']} kg` / 携 `{de['carried_prop_kg']} kg`，**{'PASS' if de['deorbit_compliant'] else 'FAIL'}**）",
        f"- **真实惯量 ADCS 敏捷度与 ECSS-E-ST-60-10C 指向预算**：30° / 45° 侧摆含稳定时间 = **`{ad['slew_30deg_sec']} s / {ad['slew_45deg_sec']} s`**（`{ad['slew_30_detail']['profile']}`），环境扰动力矩 `{ad['disturbance_torque_unm']} µNm`（磁卸载裕度 `{ad['mtq_authority_ratio']}×` ≥ `3×`，卸载周期 `{ad['desat_interval_orbits']} 轨`）；3σ 指向误差 **AKE = `{pb['ake_3sigma_arcsec']}\"`, APE = `{pb['ape_3sigma_arcsec']}\"`, RPE = `{pb['rpe_3sigma_arcsec']}\"`**，地面像元抖动 **`{pb['pixel_jitter_px']} px`**，地理定位误差 `{pb['geolocation_err_m']} m`（**{'PASS' if ad['passed'] else 'WARN'}**）",
        "",
        "## 8. 总体智能评审意见",
        "",
    ])
    for note in result.copilot_notes:
        lines.append(f"- {note}")

    out_path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def export_all_deliverables(
    result: SatelliteDesignResult,
    out_dir: Path,
    candidate_index: int | None = None,
) -> Dict[str, str]:
    """Export complete engineering package (STEP, STL, OEM, BOM CSV, Report MD, JSON)."""
    out_dir.mkdir(parents=True, exist_ok=True)
    idx = result.recommended_index if candidate_index is None else candidate_index
    layout = result.pareto_candidates[idx]
    prefix = f"{result.requirements.mission_name.lower().replace(' ', '_')}_{layout.candidate_id}"

    step_path = out_dir / f"{prefix}.step"
    stl_path = out_dir / f"{prefix}.stl"
    oem_path = out_dir / f"{prefix}.oem"
    bom_path = out_dir / f"{prefix}_bom.csv"
    report_path = out_dir / f"{prefix}_report.md"
    calculix_path = out_dir / f"{prefix}_struct.inp"
    json_path = out_dir / f"{prefix}_design.json"

    step_engine = export_step_ap214(result, layout, step_path)
    export_stl_ascii(result, layout, stl_path)
    export_ccsds_oem(result, oem_path)
    export_bom_csv(result, layout, bom_path)
    export_phase_ab_report_md(result, layout, report_path)
    export_calculix_inp(result, layout, calculix_path)

    import json
    json_path.write_text(json.dumps(result.to_dict(), ensure_ascii=False, indent=2), encoding="utf-8")

    return {
        "step": str(step_path),
        "step_engine": step_engine,
        "stl": str(stl_path),
        "oem": str(oem_path),
        "bom_csv": str(bom_path),
        "calculix_inp": str(calculix_path),
        "report_md": str(report_path),
        "design_json": str(json_path),
    }
