"""End-to-end automated verification tests for SatDesign Studio V0.6."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from satdesign.ai4s_trainer import run_ai4s_surrogate_training, solve_transient_orbit_thermal
from satdesign.cad_assets import fit_and_transform_mesh, get_mesh_stats, load_obj, load_raw_mesh, load_step
from satdesign.catalog import COTSCatalog
from satdesign.constellation import ConstellationConfig, evaluate_constellation
from satdesign.copilot import parse_natural_language_prompt
from satdesign.exporters import export_all_deliverables
from satdesign.orbit import analyze_orbit
from satdesign.pipeline import run_design_pipeline
from satdesign.schema import MissionRequirements
from satdesign.science_env import analyze_science_environment
from satdesign.solvers import detect_available_backends
from satdesign.solvers.orbit_rk4 import propagate_24h_rk4_and_access
from satdesign.solvers.rad_raytrace import solve_3d_sector_shielding
from satdesign.solvers.struct_fem import export_calculix_inp, solve_structural_fem
from satdesign.solvers.thermal_2d_fdm import solve_radiator_panels_2d_fdm
from satdesign.spatial import analyze_layout_spatial, find_collision_pairs


class TestSatDesignV06(unittest.TestCase):
    def test_sso_orbit_physics_500km(self) -> None:
        req = MissionRequirements(orbit_type="SSO", altitude_km=500.0)
        orb = analyze_orbit(req)
        self.assertAlmostEqual(orb.inclination_deg, 97.4, delta=0.3)
        self.assertAlmostEqual(orb.period_min, 94.6, delta=0.5)
        self.assertGreater(orb.eclipse_duration_min, 20.0)
        self.assertLess(orb.eclipse_duration_min, 42.0)

    def test_chinese_prompt_parsing(self) -> None:
        req, notes = parse_natural_language_prompt(
            "设计一颗 520km 太阳同步轨道、X波段 SAR 雷达卫星、寿命 5 年、湿重上限 220kg、成本优先"
        )
        self.assertEqual(req.mission_type, "sar")
        self.assertEqual(req.orbit_type, "SSO")
        self.assertAlmostEqual(req.altitude_km, 520.0)
        self.assertAlmostEqual(req.lifetime_years, 5.0)
        self.assertAlmostEqual(req.max_wet_mass_kg, 220.0)
        self.assertEqual(req.optimization_goal, "min_cost")
        self.assertTrue(len(notes) >= 3)

    def test_end_to_end_pipeline_and_thermal_gate(self) -> None:
        result = run_design_pipeline(
            prompt="设计一颗 500km 太阳同步轨道、分辨率 1m、5年寿命、带星上AI、湿重不超过180kg的遥感小卫星"
        )
        b = result.budgets
        self.assertTrue(b.mdo_iterations >= 3)
        self.assertTrue(b.mass_pass, f"Expected mass pass, got wet={b.wet_mass_kg}")
        self.assertTrue(b.power_pass, f"Expected power pass, got DOD={b.battery_dod_pct}")
        self.assertTrue(b.link_pass, f"Expected link pass, got margin={b.link_margin_db}")
        self.assertEqual(len(result.pareto_candidates), 3)

        rec = result.recommended_layout
        self.assertTrue(rec.collision_free, f"Expected collision-free layout, overlap={rec.overlap_volume_cm3}")
        self.assertLess(rec.thermal_report.surrogate_mae_c, 8.0)
        self.assertTrue(rec.thermal_report.verification_gate_passed)

    def test_human_in_the_loop_pinning(self) -> None:
        pinned_pos = (0.05, -0.04, 0.02)
        req = MissionRequirements(
            mission_type="eo_optical",
            altitude_km=500.0,
            pinned_components={"UNIBAP-IX5-106": pinned_pos},
        )
        result = run_design_pipeline(requirements=req)
        rec = result.recommended_layout
        obc = next(p for p in rec.placements if p.spec.id == "UNIBAP-IX5-106")
        self.assertTrue(obc.pinned)
        for got, exp in zip(obc.center_m, pinned_pos):
            self.assertAlmostEqual(got, exp, delta=0.01)

    def test_deliverable_exporters(self) -> None:
        result = run_design_pipeline()
        with tempfile.TemporaryDirectory() as tmp:
            files = export_all_deliverables(result, Path(tmp))
            step_txt = Path(files["step"]).read_text(encoding="utf-8")
            self.assertTrue(step_txt.startswith("ISO-10303-21;"))
            self.assertIn("FACETED_BREP", step_txt)
            self.assertIn("END-ISO-10303-21;", step_txt)

            stl_txt = Path(files["stl"]).read_text(encoding="utf-8")
            self.assertTrue(stl_txt.startswith("solid "))
            self.assertIn("endfacet", stl_txt)

            oem_txt = Path(files["oem"]).read_text(encoding="utf-8")
            self.assertIn("CCSDS_OEM_VERS = 2.0", oem_txt)

            bom_txt = Path(files["bom_csv"]).read_text(encoding="utf-8-sig")
            self.assertIn("Component_ID", bom_txt)
            self.assertIn("SATLANTIS-ISIM170", bom_txt)
            self.assertIn("SATLANTIS", bom_txt)

            rep_txt = Path(files["report_md"]).read_text(encoding="utf-8")
            self.assertIn("AI4S 热控代理与高保真终审门控", rep_txt)

    def test_catalog_crud_and_csv_roundtrip(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            ov_path = Path(tmp) / "overrides.json"
            cat = COTSCatalog(overrides_path=ov_path)
            base_count = len(cat.components)

            cat.upsert_component({
                "id": "CUSTOM-OBC-AI",
                "name": "Custom Edge AI Computer",
                "name_zh": "自研在轨AI星务",
                "subsystem": "obdh",
                "dimensions_m": [0.16, 0.14, 0.08],
                "mass_kg": 2.4,
                "power_nom_w": 12.0,
                "power_peak_w": 28.0,
                "heat_dissipation_w": 18.0,
                "temp_min_c": -20.0,
                "temp_max_c": 55.0,
                "cost_usd": 68000,
                "lead_time_weeks": 10,
                "trl": 8,
            })
            self.assertEqual(len(cat.components), base_count + 1)

            # Verify persistence across reload
            cat2 = COTSCatalog(overrides_path=ov_path)
            self.assertEqual(cat2.get("CUSTOM-OBC-AI").mass_kg, 2.4)

            # Verify CSV export + re-import
            csv_bytes = cat2.export_csv()
            cat2.delete_component("CUSTOM-OBC-AI")
            self.assertEqual(len(cat2.components), base_count)
            imported, errs = cat2.import_csv(csv_bytes.decode("utf-8-sig"))
            self.assertEqual(errs, [])
            self.assertGreaterEqual(imported, base_count + 1)
            self.assertIn("CUSTOM-OBC-AI", {c.id for c in cat2.components})

    def test_constellation_trade_and_walker_3d(self) -> None:
        result = run_design_pipeline()
        out = evaluate_constellation(result, ConstellationConfig(total_sats=12, num_planes=3, phasing_f=1))
        self.assertEqual(out["walker_notation"], "Walker 12/3/1")
        self.assertEqual(len(out["planes_3d"]), 3)
        self.assertEqual(len(out["sats_3d"]), 12)
        self.assertGreater(out["learning_discount_pct"], 15.0)
        self.assertEqual(len(out["trade_matrix"]), 5)
        # Revisit time strictly improves with larger constellation
        self.assertGreater(out["trade_matrix"][0]["mean_revisit_min"], out["trade_matrix"][-1]["mean_revisit_min"])

    def test_ai4s_transient_thermal_and_surrogate_training(self) -> None:
        result = run_design_pipeline()
        tr = solve_transient_orbit_thermal(
            result.recommended_layout.placements,
            result.budgets.bus_dims_m,
            result.orbit,
            num_steps=36,
            num_orbits=2,
        )
        self.assertEqual(len(tr["times_min"]), 36)
        self.assertTrue(any(tr["eclipse_flags"]))
        self.assertTrue(any(not f for f in tr["eclipse_flags"]))

        with tempfile.TemporaryDirectory() as tmp:
            rep = run_ai4s_surrogate_training(result, num_samples=20, out_dir=Path(tmp))
            self.assertEqual(rep["num_samples"], 20)
            self.assertLess(rep["val_peak_mae_c"], 6.0)
            self.assertTrue(Path(rep["saved_files"]["dataset_jsonl"]).exists())
            self.assertTrue(Path(rep["saved_files"]["checkpoint_json"]).exists())

    def test_real_3d_cad_assets_stl_obj_step(self) -> None:
        # 1. Built-in STL models auto-mounted for real COTS hardware
        stats = get_mesh_stats("data/cad_models/SATLANTIS-ISIM170.stl")
        self.assertTrue(stats["has_asset"])
        self.assertEqual(stats["format"], "STL")
        self.assertGreater(stats["triangles"], 100)

        # 2. Fit & transform strictly matches target envelope
        raw = load_raw_mesh("data/cad_models/BCT-RWP500-4X.stl")
        placed = fit_and_transform_mesh(raw, (0.24, 0.24, 0.12), (0.10, -0.05, 0.02))
        xs = [v[0] for t in placed for v in t]
        self.assertAlmostEqual(max(xs) - min(xs), 0.24, delta=1e-4)
        self.assertAlmostEqual(0.5 * (max(xs) + min(xs)), 0.10, delta=1e-4)

        # 3. OBJ & STEP roundtrip parsing
        with tempfile.TemporaryDirectory() as tmp:
            obj_p = Path(tmp) / "test_part.obj"
            obj_p.write_text(
                "v 0 0 0\nv 10 0 0\nv 10 10 0\nv 0 10 0\nf 1 2 3 4\n",
                encoding="utf-8",
            )
            self.assertEqual(len(load_obj(obj_p)), 2)

            res = run_design_pipeline()
            files = export_all_deliverables(res, Path(tmp))
            # Exported STL should contain full detailed meshes (> 800 facets vs ~200 for plain boxes)
            stl_facets = Path(files["stl"]).read_text(encoding="utf-8").count("endfacet")
            self.assertGreater(stl_facets, 800)
            # Exported STEP should be parseable back by native STEP loader
            step_tris = load_step(Path(files["step"]))
            self.assertGreater(len(step_tris), 500)

    def test_v08_spatial_fov_harness_and_fairings(self) -> None:
        res = run_design_pipeline()
        rec = res.recommended_layout
        sp = analyze_layout_spatial(res, rec, constellation_sats=12)

        # 1. Zero collisions on optimized layout
        self.assertEqual(sp["collision_pairs"], [])

        # 2. FOV cones generated for payload + star tracker & both clear
        self.assertGreaterEqual(len(sp["fov"]["cones"]), 2)
        self.assertTrue(sp["fov"]["all_clear"], f"Unexpected FOV blockage: {sp['fov']}")

        # 3. 3D A* obstacle-avoiding harness routes (Power + Data)
        hr = sp["harness"]
        self.assertGreater(hr["route_count"], 8)
        self.assertGreater(hr["total_length_m"], 2.0)
        self.assertTrue(all(len(rt["points"]) >= 2 for rt in hr["routes"]))

        # 4. Launch vehicle fairings (6 launchers evaluated, CZ-2D & Falcon 9 fit)
        fr = sp["fairings"]
        self.assertEqual(len(fr["vehicles"]), 6)
        cz2d = next(v for v in fr["vehicles"] if v["id"] == "CZ-2D")
        self.assertTrue(cz2d["fits_single"])
        self.assertGreaterEqual(cz2d["max_sats_per_launch"], 4)

    def test_v081_flush_mount_thruster_alignment_and_comms_bom(self) -> None:
        # 1. EO-1m: Every unit strictly bolted onto a structural deck (-Z, MID_DECK, or +Z), radiator units flush on +X/-X/+Y
        from satdesign.layout import compute_mid_deck_z
        eo = run_design_pipeline()
        rec = eo.recommended_layout
        bus = eo.budgets.bus_dims_m
        wt = eo.budgets.wall_thickness_m
        hx, hy, hz = bus[0] / 2 - wt, bus[1] / 2 - wt, bus[2] / 2 - wt
        z_mid = compute_mid_deck_z(eo.selected_components, bus, wt)
        self.assertIsNotNone(z_mid)

        for p in rec.placements:
            (x0, x1), (y0, y1), (z0, z1) = p.bounds
            deck_gaps = {
                "+Z": abs(hz - z1),
                "-Z": abs(z0 + hz),
                "MID_DECK": abs(z0 - (float(z_mid) + 0.008)),
            }
            wall_gaps = {
                "+X": abs(hx - x1), "-X": abs(x0 + hx),
                "+Y": abs(hy - y1), "-Y": abs(y0 + hy),
            }
            self.assertLess(min(deck_gaps.values()), 0.012, f"{p.spec.id} is not bolted to any structural deck! deck_gaps={deck_gaps}")
            if p.spec.mount_face == "radiator":
                rad_gap = min(wall_gaps["+X"], wall_gaps["-X"], wall_gaps["+Y"])
                self.assertLess(rad_gap, 0.010, f"Radiator unit {p.spec.id} not flush on radiator wall!")
            if p.spec.subsystem == "propulsion":
                self.assertLessEqual(abs(p.center_m[0]), 0.036)
                self.assertLessEqual(abs(p.center_m[1]), 0.036)

        # 2. Ka-Band Comms: no redundant EO X-band transmitter, link & thermal PASS
        comms = run_design_pipeline(
            prompt="设计一颗600km倾斜低轨Ka宽带通信小卫星、倾角53度、寿命5年、成本优先、湿重上限200kg"
        )
        comp_ids = {c.id for c in comms.selected_components}
        self.assertNotIn("IQ-XLINK-X-SSPA", comp_ids)
        self.assertNotIn("ENDURO-XTX-150", comp_ids)
        self.assertTrue(comms.budgets.link_pass, f"Comms link failed: margin={comms.budgets.link_margin_db}")
        self.assertTrue(comms.recommended_layout.thermal_report.verification_gate_passed)

    def test_space_biology_satellite_mission(self) -> None:
        bio = run_design_pipeline(
            prompt="设计一颗450km倾斜低轨（倾角42度）太空生物实验卫星，开展微重力细胞培养与蛋白结晶，带星上AI实时显微闭环调控，寿命2年，湿重上限120kg"
        )
        self.assertEqual(bio.requirements.mission_type, "bio_science")
        self.assertAlmostEqual(bio.orbit.altitude_km, 450.0)
        self.assertAlmostEqual(bio.orbit.inclination_deg, 42.0, delta=0.5)
        comp_ids = {c.id for c in bio.selected_components}
        self.assertIn("SPACEPHARMA-SPAC-LAB", comp_ids)
        self.assertIn("BCT-RWP100-4X", comp_ids)  # Low-microvibration ADCS
        self.assertTrue(bio.budgets.mass_pass)
        self.assertTrue(bio.budgets.power_pass)
        self.assertTrue(bio.budgets.link_pass)
        self.assertTrue(bio.recommended_layout.collision_free)
        self.assertTrue(
            bio.recommended_layout.thermal_report.verification_gate_passed,
            f"Bio thermal failed: {bio.recommended_layout.thermal_report.components}",
        )

    def test_returnable_bio_capsule_and_science_env(self) -> None:
        ret = run_design_pipeline(
            prompt="设计一颗450km倾斜低轨（倾角42度）返回式太空生物实验卫星，搭载微重力细胞培养再入返回舱，寿命2年，湿重上限150kg"
        )
        self.assertTrue(ret.requirements.sample_return)
        comp_ids = {c.id for c in ret.selected_components}
        self.assertIn("VARDA-REENTRY-CAP", comp_ids)
        self.assertIn("ECAPS-HPGP-1N-SYS", comp_ids)  # Chemical retro-burn required for de-orbit
        self.assertGreater(ret.budgets.total_delta_v_m_s, 140.0)  # Includes ~115 m/s Hohmann de-orbit burn
        self.assertTrue(ret.budgets.mass_pass)
        self.assertTrue(ret.recommended_layout.collision_free)
        self.assertTrue(ret.recommended_layout.thermal_report.verification_gate_passed)
        # Re-entry capsule must be physically top-mounted externally (+Z_EXTERNAL) above service bus!
        cap = next(p for p in ret.recommended_layout.placements if p.spec.id == "VARDA-REENTRY-CAP")
        self.assertGreater(cap.center_m[2], ret.budgets.bus_dims_m[2] * 0.5)

        env = analyze_science_environment(ret, ret.recommended_layout)
        self.assertTrue(env["microgravity"]["passed"])
        self.assertLess(env["microgravity"]["peak_total_ug"], 20.0)
        self.assertTrue(env["radiation"]["bio_dose_pass"])
        self.assertLess(env["radiation"]["bio_dose_mgy_day"], 0.6)
        self.assertIsNotNone(env["reentry"])
        self.assertTrue(env["reentry"]["passed"])
        self.assertGreater(env["reentry"]["peak_heat_flux_w_cm2"], 50.0)
        self.assertLess(env["reentry"]["peak_decel_g"], 12.0)

    def test_v10_high_fidelity_numerical_solvers(self) -> None:
        res = run_design_pipeline()
        rec = res.recommended_layout
        b = res.budgets

        # 0. Backend registry
        backends = detect_available_backends()
        self.assertIn("orbit", backends)
        self.assertIn("structure", backends)

        # 1. RK4 24h Numerical Orbit + Ground Station Access
        cross_area = b.bus_dims_m[0] * b.bus_dims_m[2] + 0.55 * b.solar_array_area_m2
        rk4 = propagate_24h_rk4_and_access(res.requirements, res.orbit, b.wet_mass_kg, cross_area, dt_s=60.0)
        self.assertGreaterEqual(rk4["num_passes_24h"], 8)
        self.assertGreater(rk4["total_contact_min_24h"], 40.0)
        self.assertGreater(rk4["orbital_decay_m_day"], 0.0)

        # 2. 3D Multi-DOF Structural FEM + CalculiX .inp export
        fem = solve_structural_fem(res, rec)
        self.assertTrue(fem["passed"], f"FEM failed: {fem}")
        self.assertGreater(fem["f1_axial_z_hz"], fem["f1_governing_hz"])
        self.assertGreater(fem["margin_of_safety"], 1.0)
        with tempfile.TemporaryDirectory() as tmp:
            inp_p = Path(tmp) / "sat.inp"
            export_calculix_inp(res, rec, inp_p)
            txt = inp_p.read_text(encoding="utf-8")
            self.assertIn("*FREQUENCY", txt)
            self.assertIn("*ELEMENT, TYPE=MASS", txt)

        # 3. 2D-FDM Radiator Thermal Field (8x8 x 3 = 192 nodes)
        fdm = solve_radiator_panels_2d_fdm(res, rec, grid_n=8)
        self.assertEqual(fdm["total_nodes"], 192)
        self.assertGreater(fdm["max_panel_gradient_c"], 0.5)

        # 4. 64-Ray 3D Sector-Shielding Radiation Transport
        rad3d = solve_3d_sector_shielding(res, rec, num_rays=64)
        self.assertTrue(rad3d["all_passed"])
        self.assertGreater(rad3d["payload"]["mean_shield_mm_al"], 4.0)

    def test_v11_rtm_and_conversational_copilot(self) -> None:
        from satdesign.copilot import build_requirements_traceability_matrix, plan_copilot_chat_action

        cat = COTSCatalog()
        self.assertGreaterEqual(len(cat.components), 45)
        res = run_design_pipeline(catalog=cat)

        # 1. Requirements Traceability Matrix (RTM)
        rtm = build_requirements_traceability_matrix(res)
        self.assertGreaterEqual(rtm["total_count"], 8)
        self.assertTrue(rtm["all_passed"])

        # 2. Conversational Copilot: clarify, qa, and incremental modify (patch + COTS swap + 3D move)
        cat_dicts = [c.to_dict() for c in cat.components]
        p_clarify = plan_copilot_chat_action("我想做一颗监测森林火灾的卫星", res, cat_dicts, [])
        self.assertEqual(p_clarify["action"], "clarify")
        self.assertGreaterEqual(len(p_clarify["quick_replies"]), 2)

        p_qa = plan_copilot_chat_action("目前哪台单机最重，热裕度是多少？", res, cat_dicts, [])
        self.assertEqual(p_qa["action"], "qa")

        p_mod = plan_copilot_chat_action("把轨道降到420km并换成FEEP电推，再把蓄电池往-X移30mm", res, cat_dicts, [])
        self.assertEqual(p_mod["action"], "modify")
        self.assertEqual(p_mod["requirements_patch"].get("altitude_km"), 420.0)
        self.assertEqual(p_mod["swap_components"].get("propulsion"), "ENPULSION-NANO-FEEP")
        self.assertEqual(len(p_mod["move_components"]), 1)

        # 3. Verify component_overrides actually swaps propulsion in BOM
        req_ov = MissionRequirements(altitude_km=420.0, component_overrides={"propulsion": "ENPULSION-NANO-FEEP"})
        res_ov = run_design_pipeline(requirements=req_ov, catalog=cat)
        self.assertIn("ENPULSION-NANO-FEEP", {c.id for c in res_ov.selected_components})

    def test_v12_icd_timeline_benchmarks_trade_study_and_wysiwyg_step(self) -> None:
        from satdesign.benchmarks import run_flight_benchmarks
        from satdesign.copilot import plan_copilot_chat_action, run_autonomous_trade_study
        from satdesign.exporters import export_step_ap214
        from satdesign.icd import audit_icd_compatibility
        from satdesign.timeline import simulate_mission_timeline

        cat = COTSCatalog()
        res = run_design_pipeline(catalog=cat)
        rec = res.recommended_layout

        # 1. Logical ICD audit: PASS on valid 28V bus, FAIL when tiny CubeSat OBC paired with high-speed EO camera
        icd_ok = audit_icd_compatibility(res.selected_components)
        self.assertTrue(icd_ok["passed"], f"Default EO ICD failed: {icd_ok['issues']}")
        res_bad = run_design_pipeline(requirements=MissionRequirements(component_overrides={"obdh": "PYCUBED-MINI-OBC"}), catalog=cat)
        icd_bad = audit_icd_compatibility(res_bad.selected_components)
        self.assertFalse(icd_bad["passed"])
        self.assertGreaterEqual(len(icd_bad["issues"]), 1)

        # 2. 24h EOL Mission Timeline + ADCS 3x3 Inertia Slew Closure
        tl = simulate_mission_timeline(res, rec)
        self.assertTrue(tl["passed"], f"Timeline/ADCS failed: {tl}")
        self.assertEqual(len(tl["series"]["soc_pct"]), 96)
        self.assertLess(tl["adcs"]["slew_30deg_sec"], tl["adcs"]["slew_target_sec"])

        # 3. Real-Flight Blind Benchmark Validation
        bm = run_flight_benchmarks(cat)
        self.assertEqual(bm["total_count"], 4)
        self.assertLess(bm["mean_abs_mass_error_pct"], 25.0)

        # 4. Copilot Autonomous 3-Path Trade Study
        cat_dicts = [c.to_dict() for c in cat.components]
        p_ts = plan_copilot_chat_action("帮我做一下降重权衡对比 3 种路径", res, cat_dicts, [])
        self.assertEqual(p_ts["action"], "trade_study")
        ts = run_autonomous_trade_study(res, focus="mass", catalog=cat)
        self.assertEqual(len(ts["options"]), 3)
        self.assertIn("apply_patch", ts["options"][0])

        # 5. WYSIWYG STEP AP214 Export includes mid-deck, longerons & PAF separation ring
        with tempfile.TemporaryDirectory() as tmp:
            step_p = Path(tmp) / "wysiwyg.step"
            export_step_ap214(res, rec, step_p)
            step_txt = step_p.read_text(encoding="utf-8")
            self.assertIn("MID_AVIONICS_HONEYCOMB_DECK", step_txt)
            self.assertIn("PAF_SEP_RING_PX", step_txt)
            self.assertIn("LONGERON_1", step_txt)

    def test_v13_ka_rain_fade_walker_phasing_solar_cycle_and_rk4_reentry(self) -> None:
        from satdesign.constellation import ConstellationConfig, evaluate_constellation
        from satdesign.mdo import _compute_link_budget_db

        # 1. ITU-R P.618 Ka-band rain fade must exceed X-band attenuation cleanly
        x_m = _compute_link_budget_db(8.2, 10.0, 14.0, 1500.0, 300.0, 28.0)
        ka_m = _compute_link_budget_db(20.7, 10.0, 14.0, 1500.0, 300.0, 28.0)
        # Difference = 20*log10(20.7/8.2) (~8.04 dB FSPL) + (6.8 - 2.2) (4.6 dB rain fade) ~= 12.6 dB
        self.assertGreater(x_m - ka_m, 12.0)

        # 2. Solar activity F10.7 regime must strongly impact 450 km LEO drag Delta-V
        r_low = run_design_pipeline(requirements=MissionRequirements(altitude_km=450.0, solar_activity="low"))
        r_hi = run_design_pipeline(requirements=MissionRequirements(altitude_km=450.0, solar_activity="high"))
        self.assertGreater(r_hi.budgets.total_delta_v_m_s, r_low.budgets.total_delta_v_m_s * 3.0)

        # 3. Walker constellation numerical 24h sampling must respond to phasing_f (no longer ignored!)
        eo = run_design_pipeline()
        c_f0 = evaluate_constellation(eo, ConstellationConfig(total_sats=12, num_planes=3, phasing_f=0))
        c_f1 = evaluate_constellation(eo, ConstellationConfig(total_sats=12, num_planes=3, phasing_f=1))
        self.assertNotEqual((c_f0["mean_revisit_min"], c_f0["max_revisit_min"]), (c_f1["mean_revisit_min"], c_f1["max_revisit_min"]))

        # 4. 2D Spherical RK4 re-entry computes physically linked shallow entry angle (not hardcoded -1.85)
        ret = run_design_pipeline(
            prompt="设计一颗450km倾斜低轨（倾角42度）返回式太空生物实验卫星，搭载微重力细胞培养再入返回舱，寿命2年，湿重上限150kg"
        )
        env = analyze_science_environment(ret, ret.recommended_layout)
        re_i = env["reentry"]
        self.assertIsNotNone(re_i)
        self.assertNotAlmostEqual(re_i["entry_angle_deg"], -1.85, places=1)
        self.assertGreater(re_i["peak_decel_g"], 4.0)
        self.assertLess(re_i["peak_decel_g"], 10.5)

    def test_v14_atomic_discipline_tool_endpoints(self) -> None:
        """Verify all discipline-level atomic physics HTTP endpoints (zero LLM duplication)."""
        import json as _json
        import threading
        import urllib.request
        from http.server import ThreadingHTTPServer
        from satdesign.server import SatDesignHandler, _STATE

        srv = ThreadingHTTPServer(("127.0.0.1", 0), SatDesignHandler)
        port = srv.server_address[1]
        t = threading.Thread(target=srv.serve_forever, daemon=True)
        t.start()
        base = f"http://127.0.0.1:{port}"

        def _req(path: str, payload=None):
            if payload is not None:
                r = urllib.request.Request(
                    base + path,
                    data=_json.dumps(payload).encode("utf-8"),
                    headers={"Content-Type": "application/json"},
                    method="POST",
                )
            else:
                r = urllib.request.Request(base + path, method="GET")
            with urllib.request.urlopen(r, timeout=20.0) as resp:
                return _json.loads(resp.read().decode("utf-8"))

        try:
            # 1. Stateful MDO commit
            m1 = _req("/api/tools/mdo", {"mission_type": "eo_optical", "altitude_km": 500.0, "apply_to_workspace": True, "incremental": False})
            self.assertTrue(m1["ok"])
            self.assertTrue(m1["applied_to_workspace"])
            active_id = m1["design_id"]
            ver_before = _STATE["state_version"]

            # 2. Stateless what-if MDO sweep must NOT overwrite active workspace
            m_whatif = _req("/api/tools/mdo", {"mission_type": "sar", "altitude_km": 550.0, "apply_to_workspace": False, "incremental": False})
            self.assertTrue(m_whatif["ok"])
            self.assertFalse(m_whatif["applied_to_workspace"])
            self.assertEqual(_STATE["latest_result"].design_id, active_id)
            self.assertEqual(_STATE["state_version"], ver_before)

            # 3. Thermal discipline (9 surfaces, non-null hot/cold min/max)
            th = _req("/api/tools/thermal", {"grid_n": 10})
            self.assertTrue(th["ok"])
            self.assertGreaterEqual(len(th["surface_fields_summary"]), 7)
            for skey, svals in th["surface_fields_summary"].items():
                self.assertIsNotNone(svals["hot_max_c"], f"Missing hot_max_c on {skey}")
                self.assertIsNotNone(svals["cold_min_c"], f"Missing cold_min_c on {skey}")

            # 4. Structure & packaging discipline
            st = _req("/api/tools/structure", {})
            self.assertTrue(st["ok"])
            self.assertGreater(st["struct_fem"]["f1_governing_hz"], 20.0)
            self.assertTrue(st["radiation_screening"]["all_passed"])
            self.assertGreater(len(st["placements"]), 5)

            # 5. Orbit, 24h EOL timeline & Walker constellation discipline
            orb = _req("/api/tools/orbit", {"total_sats": 12, "num_planes": 3, "phasing_f": 1})
            self.assertTrue(orb["ok"])
            self.assertGreater(orb["orbit_rk4_summary"]["total_contact_min_24h"], 20.0)
            self.assertGreater(orb["constellation"]["mean_revisit_min"], 0.0)
            self.assertIsNotNone(orb["mission_timeline"]["min_soc_pct"])

            # 6. Logical ICD discipline
            icd = _req("/api/tools/icd")
            self.assertTrue(icd["ok"])
            self.assertTrue(icd["icd_audit"]["passed"])
        finally:
            srv.shutdown()
            srv.server_close()

    def test_v15_multiscale_cots_alternatives_and_zip_bundle(self) -> None:
        """Verify CubeSat (3U-12U) & Smallsat (250-500 kg) sizing, second-source alternatives, and ZIP export."""
        import io
        import json
        import threading
        import urllib.request
        import zipfile
        from http.server import ThreadingHTTPServer
        from satdesign.server import SatDesignHandler

        cat = COTSCatalog()
        # 1. CubeSat class (<30 kg cap, optical EO)
        cube_req = MissionRequirements(
            mission_name="Test-6U-EO",
            mission_type="eo_optical",
            orbit_type="SSO",
            altitude_km=510.0,
            lifetime_years=3.0,
            target_resolution_m=4.5,
            max_wet_mass_kg=15.0,
            max_budget_usd=600000.0,
        )
        cube_res = run_design_pipeline(requirements=cube_req, catalog=cat)
        self.assertGreater(cube_res.budgets.wet_mass_kg, 3.0)
        self.assertLess(cube_res.budgets.wet_mass_kg, 15.0)
        self.assertTrue(cube_res.budgets.mass_pass)

        # 2. Smallsat class (250-500 kg, high-res EO)
        small_req = MissionRequirements(
            mission_name="Test-350kg-EO",
            mission_type="eo_optical",
            orbit_type="SSO",
            altitude_km=580.0,
            lifetime_years=5.0,
            target_resolution_m=0.75,
            max_wet_mass_kg=450.0,
            max_budget_usd=9500000.0,
        )
        small_res = run_design_pipeline(requirements=small_req, catalog=cat)
        self.assertGreater(small_res.budgets.wet_mass_kg, 260.0)
        self.assertLess(small_res.budgets.wet_mass_kg, 450.0)
        self.assertTrue(small_res.budgets.mass_pass)

        # 3. High-solar SAR thermal gate must now close cleanly via WCH OSR radiator sizing
        sar_hi = MissionRequirements(
            mission_name="Test-SAR-HighF107",
            mission_type="sar",
            orbit_type="SSO",
            altitude_km=520.0,
            lifetime_years=5.0,
            target_resolution_m=0.8,
            onboard_ai=True,
            solar_activity="high",
            max_wet_mass_kg=220.0,
            max_budget_usd=3500000.0,
        )
        sar_res = run_design_pipeline(requirements=sar_hi, catalog=cat)
        self.assertTrue(sar_res.overall_passed, f"Expected thermal closure, got min_margin={sar_res.recommended_layout.thermal_report.min_margin_c}")

        # 4. Second-source alternatives & one-click ZIP review bundle HTTP endpoints
        srv = ThreadingHTTPServer(("127.0.0.1", 0), SatDesignHandler)
        port = srv.server_address[1]
        t = threading.Thread(target=srv.serve_forever, daemon=True)
        t.start()
        try:
            with urllib.request.urlopen(f"http://127.0.0.1:{port}/api/catalog/alternatives?component_id=SATLANTIS-ISIM170", timeout=15) as r:
                alts = json.loads(r.read().decode("utf-8"))
            self.assertTrue(alts["ok"])
            self.assertGreaterEqual(len(alts["alternatives"]), 2)

            with urllib.request.urlopen(f"http://127.0.0.1:{port}/api/export?format=zip", timeout=30) as r:
                raw_zip = r.read()
            with zipfile.ZipFile(io.BytesIO(raw_zip), "r") as zf:
                names = zf.namelist()
            self.assertEqual(len(names), 8)
            self.assertTrue(any(n.endswith(".step") for n in names))
            self.assertTrue(any(n.endswith("_struct.inp") for n in names))
            self.assertTrue(any(n.endswith("_icd_audit.json") for n in names))
            self.assertTrue(any(n.endswith("_rtm.json") for n in names))
        finally:
            srv.shutdown()
            srv.server_close()

    def test_v16_phase_a_conops_launch_deorbit_and_adcs_budget(self) -> None:
        """Verify Milestone 1 (ECI/ECEF CONOPS), Milestone 2 (Stowed + FCC 5-yr De-Orbit), Milestone 3 (ADCS ECSS Pointing)."""
        from satdesign.adcs_budget import compute_adcs_budget
        from satdesign.launch_compliance import analyze_launch_compliance
        from satdesign.server import SatDesignHandler
        from satdesign.timeline import simulate_mission_timeline
        from http.server import ThreadingHTTPServer
        import json
        import threading
        import urllib.request

        cat = COTSCatalog()
        self.assertGreaterEqual(len(cat.components), 160)

        # 1. Standard 500 km EO microsat: CONOPS + Stowed Clearance + ADCS Pointing Budget
        eo_req = MissionRequirements(
            mission_name="Test-EO-500-PhaseA",
            mission_type="eo_optical",
            orbit_type="SSO",
            altitude_km=500.0,
            lifetime_years=5.0,
            target_resolution_m=0.8,
            onboard_ai=True,
            solar_activity="moderate",
            max_wet_mass_kg=160.0,
            max_budget_usd=2400000.0,
        )
        eo_res = run_design_pipeline(requirements=eo_req, catalog=cat)
        tl = simulate_mission_timeline(eo_res, eo_res.recommended_layout)
        self.assertGreater(tl["daily_contacts_count"], 0)
        self.assertGreater(tl["daily_contact_min"], 15)
        self.assertGreater(tl["daily_downlink_cap_gb"], tl["daily_data_gen_gb"])
        self.assertTrue(tl["soc_pass"])
        self.assertTrue(tl["storage_pass"])
        self.assertIn("ground_access", tl["formulas"])

        # 2. Launch Stowed Clearance + FCC 5-Year EOL De-Orbit (420 km passive vs 650 km active Hohmann burn)
        lc_500 = analyze_launch_compliance(eo_res, eo_res.recommended_layout)
        self.assertTrue(lc_500["stowed"]["clearance_pass"])
        self.assertGreater(lc_500["stowed"]["dynamic_tip_deflection_mm"], 0.0)
        self.assertGreater(lc_500["deorbit"]["ballistic_coeff_kg_m2"], 10.0)
        self.assertTrue(lc_500["deorbit"]["deorbit_compliant"])

        low_req = MissionRequirements(
            mission_name="Test-420km-Passive",
            mission_type="eo_optical",
            orbit_type="SSO",
            altitude_km=420.0,
            lifetime_years=3.0,
            solar_activity="moderate",
        )
        low_res = run_design_pipeline(requirements=low_req, catalog=cat)
        lc_low = analyze_launch_compliance(low_res, low_res.recommended_layout)
        self.assertLessEqual(lc_low["deorbit"]["passive_decay_years"], 5.0)
        self.assertTrue(lc_low["deorbit"]["fcc_5yr_passive_compliant"])
        self.assertEqual(lc_low["deorbit"]["eol_deorbit_dv_ms"], 0.0)

        hi_req = MissionRequirements(
            mission_name="Test-650km-ActiveDeorbit",
            mission_type="eo_optical",
            orbit_type="SSO",
            altitude_km=650.0,
            lifetime_years=5.0,
            solar_activity="moderate",
        )
        hi_res = run_design_pipeline(requirements=hi_req, catalog=cat)
        lc_hi = analyze_launch_compliance(hi_res, hi_res.recommended_layout)
        self.assertGreater(lc_hi["deorbit"]["passive_decay_years"], 5.0)
        self.assertFalse(lc_hi["deorbit"]["fcc_5yr_passive_compliant"])
        self.assertGreater(lc_hi["deorbit"]["eol_deorbit_dv_ms"], 80.0)
        self.assertGreater(lc_hi["deorbit"]["eol_deorbit_prop_kg"], 0.0)

        # 3. True-MoI ADCS 30/45-deg Bang-Coast-Bang Slew + ECSS-E-ST-60-10C Pointing Budget
        adcs = compute_adcs_budget(eo_res, eo_res.recommended_layout)
        self.assertGreater(adcs["slew_45deg_sec"], adcs["slew_30deg_sec"])
        self.assertGreaterEqual(adcs["mtq_authority_ratio"], 3.0)
        pb = adcs["pointing_budget"]
        self.assertGreater(pb["ape_3sigma_arcsec"], pb["ake_3sigma_arcsec"])
        self.assertGreater(pb["rpe_3sigma_arcsec"], 0.0)
        self.assertLessEqual(pb["pixel_jitter_px"], 0.35)
        self.assertTrue(adcs["passed"])

        # 4. Atomic HTTP API endpoints
        srv = ThreadingHTTPServer(("127.0.0.1", 0), SatDesignHandler)
        port = srv.server_address[1]
        t = threading.Thread(target=srv.serve_forever, daemon=True)
        t.start()
        try:
            for ep in ("/api/tools/conops", "/api/tools/launch_compliance", "/api/tools/adcs_budget"):
                with urllib.request.urlopen(f"http://127.0.0.1:{port}{ep}", timeout=15) as r:
                    body = json.loads(r.read().decode("utf-8"))
                self.assertTrue(body["ok"], f"{ep} failed")
        finally:
            srv.shutdown()
            srv.server_close()


if __name__ == "__main__":
    unittest.main()
