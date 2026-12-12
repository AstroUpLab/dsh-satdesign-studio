"""Zero-Dependency Local HTTP API & Web 3D Studio Server (V0.6 Commercial Prototype)."""

from __future__ import annotations

import argparse
import base64
import json
import re
import tempfile
import zipfile
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, Dict, Optional
from urllib.parse import parse_qs, urlparse

from . import __version__
from .ai4s_trainer import run_ai4s_surrogate_training, solve_transient_orbit_thermal
from .benchmarks import run_flight_benchmarks
from .cad_assets import build_web_mesh_payload, get_mesh_stats, load_raw_mesh
from .catalog import COTSCatalog
from .constellation import ConstellationConfig, evaluate_constellation
from .copilot import (
    _sanitize_llm_extraction,
    build_requirements_traceability_matrix,
    get_llm_public_config,
    get_llm_status,
    plan_copilot_chat_action,
    run_autonomous_trade_study,
    save_llm_config,
    test_llm_connection,
)
from .exporters import (
    export_bom_csv,
    export_ccsds_oem,
    export_phase_ab_report_md,
    export_step_ap214,
    export_stl_ascii,
)
from .icd import audit_icd_compatibility
from .layout import _clamp_center, _inner_cavity, compute_mass_properties, compute_mid_deck_z, optimize_pareto_layouts, total_overlap_volume_m3
from .orbit import propagate_eci_orbit
from .pipeline import run_design_pipeline
from .schema import MissionRequirements, PlacedComponent, SatelliteDesignResult
from .science_env import analyze_science_environment
from .solvers import detect_available_backends
from .solvers.orbit_rk4 import propagate_24h_rk4_and_access
from .solvers.rad_raytrace import solve_3d_sector_shielding
from .solvers.struct_fem import export_calculix_inp, solve_structural_fem
from .solvers.thermal_2d_fdm import solve_full_spacecraft_thermal_fields, solve_radiator_panels_2d_fdm
from .adcs_budget import compute_adcs_budget
from .launch_compliance import analyze_launch_compliance
from .spatial import analyze_layout_spatial
from .thermal import AI4SThermalSurrogate, verify_thermal_with_gate
from .timeline import simulate_mission_timeline

ROOT_DIR = Path(__file__).resolve().parent.parent
WEB_DIR = ROOT_DIR / "web"
PROJECT_STATE_PATH = ROOT_DIR / "outputs" / "project_state.json"

_STATE: Dict[str, Any] = {
    "catalog": COTSCatalog(),
    "latest_result": None,
    "latest_surrogate": None,
    "constellation_cfg": ConstellationConfig(),
    "design_history": [],
    "chat_history": [],
    "snapshots": [],
    "benchmarks_cache": None,
    "state_version": 1,
}


def _save_project_state() -> None:
    """Persist active requirements, chat history, and baseline snapshots to local disk."""
    _STATE["state_version"] = int(_STATE.get("state_version", 1)) + 1
    try:
        res: Optional[SatelliteDesignResult] = _STATE.get("latest_result")
        PROJECT_STATE_PATH.parent.mkdir(parents=True, exist_ok=True)
        payload = {
            "requirements": res.requirements.to_dict() if res else None,
            "chat_history": _STATE["chat_history"][-40:],
            "snapshots": _STATE["snapshots"][-12:],
        }
        tmp = PROJECT_STATE_PATH.with_suffix(".tmp")
        tmp.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
        tmp.replace(PROJECT_STATE_PATH)
    except Exception:
        pass


def _load_project_state() -> Optional[MissionRequirements]:
    """Restore persisted project requirements, chat history, and baseline snapshots if present."""
    if not PROJECT_STATE_PATH.is_file():
        return None
    try:
        data = json.loads(PROJECT_STATE_PATH.read_text(encoding="utf-8"))
        if isinstance(data.get("chat_history"), list):
            _STATE["chat_history"] = data["chat_history"][-40:]
        if isinstance(data.get("snapshots"), list):
            _STATE["snapshots"] = data["snapshots"][-12:]
        if isinstance(data.get("requirements"), dict):
            return MissionRequirements.from_dict(data["requirements"])
    except Exception:
        return None
    return None


def _build_snapshot_record(res: SatelliteDesignResult, label: str = "") -> Dict[str, Any]:
    b = res.budgets
    rec = res.recommended_layout
    icd = audit_icd_compatibility(res.selected_components)
    tl = simulate_mission_timeline(res, rec)
    import datetime as dt
    return {
        "id": f"SNAP-{len(_STATE['snapshots']) + 1:02d}",
        "label": label.strip() or f"{res.requirements.mission_name} ({b.wet_mass_kg:.1f}kg)",
        "timestamp": dt.datetime.now().strftime("%H:%M:%S"),
        "requirements": res.requirements.to_dict(),
        "metrics": {
            "wet_mass_kg": round(b.wet_mass_kg, 2),
            "cost_usd": round(b.total_satellite_cost_usd),
            "solar_m2": b.solar_array_area_m2,
            "avg_power_w": b.orbit_avg_power_w,
            "min_thermal_c": round(rec.thermal_report.min_margin_c, 1),
            "com_offset_mm": round(rec.com_offset_mm, 1),
            "min_soc_pct": tl["min_soc_pct"],
            "slew_30deg_sec": tl["adcs"]["slew_30deg_sec"],
            "icd_passed": icd["passed"],
            "bus_dims_mm": [round(x * 1000) for x in b.bus_dims_m],
        },
        "bom_ids": {c.subsystem: c.id for c in res.selected_components},
    }


def _push_history(res: Optional[SatelliteDesignResult]) -> None:
    if res is None:
        return
    hist: List[SatelliteDesignResult] = _STATE["design_history"]
    hist.append(res)
    if len(hist) > 15:
        del hist[:-15]


def _compute_design_diff(old_res: SatelliteDesignResult, new_res: SatelliteDesignResult) -> Dict[str, Any]:
    ob, nb = old_res.budgets, new_res.budgets
    ol, nl = old_res.recommended_layout, new_res.recommended_layout
    old_bom = {c.subsystem: c.id for c in old_res.selected_components}
    new_bom = {c.subsystem: c.id for c in new_res.selected_components}
    bom_changes = [
        {"subsystem": sub, "before": old_bom.get(sub, "-"), "after": new_bom.get(sub, "-")}
        for sub in sorted(set(old_bom) | set(new_bom))
        if old_bom.get(sub) != new_bom.get(sub)
    ]
    return {
        "wet_mass_before_kg": round(ob.wet_mass_kg, 2),
        "wet_mass_after_kg": round(nb.wet_mass_kg, 2),
        "wet_mass_delta_kg": round(nb.wet_mass_kg - ob.wet_mass_kg, 2),
        "cost_before_usd": round(ob.total_satellite_cost_usd),
        "cost_after_usd": round(nb.total_satellite_cost_usd),
        "cost_delta_usd": round(nb.total_satellite_cost_usd - ob.total_satellite_cost_usd),
        "thermal_before_c": round(ol.thermal_report.min_margin_c, 2),
        "thermal_after_c": round(nl.thermal_report.min_margin_c, 2),
        "thermal_delta_c": round(nl.thermal_report.min_margin_c - ol.thermal_report.min_margin_c, 2),
        "com_before_mm": round(ol.com_offset_mm, 1),
        "com_after_mm": round(nl.com_offset_mm, 1),
        "bus_before_mm": [round(x * 1000) for x in ob.bus_dims_m],
        "bus_after_mm": [round(x * 1000) for x in nb.bus_dims_m],
        "overall_before": old_res.overall_passed,
        "overall_after": new_res.overall_passed,
        "bom_changes": bom_changes,
    }


def _ensure_latest() -> SatelliteDesignResult:
    if _STATE["latest_result"] is None:
        _STATE["latest_result"] = run_design_pipeline(catalog=_STATE["catalog"])
        _STATE["latest_surrogate"] = getattr(optimize_pareto_layouts, "last_surrogate", None)
    return _STATE["latest_result"]


def _design_payload(result: SatelliteDesignResult) -> Dict[str, Any]:
    data = result.to_dict()
    const_sats = _STATE["constellation_cfg"].total_sats
    b = result.budgets
    cross_area_m2 = b.bus_dims_m[0] * b.bus_dims_m[2] + 0.55 * b.solar_array_area_m2

    # V1.0 High-Fidelity RK4 Numerical Orbit + 4-Station Access Schedule
    data["solver_backends"] = detect_available_backends()
    data["llm_status"] = get_llm_status()
    data["orbit_rk4"] = propagate_24h_rk4_and_access(
        result.requirements, result.orbit, b.wet_mass_kg, cross_area_m2, dt_s=45.0
    )

    mid_deck_z = compute_mid_deck_z(result.selected_components, b.bus_dims_m, b.wall_thickness_m)
    icd_audit = audit_icd_compatibility(result.selected_components)
    data["icd_audit"] = icd_audit

    # Attach 3D CAD meshes + V0.8 spatial + V0.9 science env + Phase 0/A solvers + Timeline + ICD
    for cand_idx, (cand_dict, cand_obj) in enumerate(zip(data["pareto_candidates"], result.pareto_candidates)):
        cand_dict["mid_deck_z_m"] = mid_deck_z
        cand_dict["spatial"] = analyze_layout_spatial(result, cand_obj, constellation_sats=const_sats)
        cand_dict["science_env"] = analyze_science_environment(result, cand_obj)
        fem = solve_structural_fem(result, cand_obj)
        fdm = solve_radiator_panels_2d_fdm(result, cand_obj, grid_n=8)
        rad3d = solve_3d_sector_shielding(result, cand_obj, num_rays=256)
        cand_dict["thermal_fields_3d"] = solve_full_spacecraft_thermal_fields(
            result, cand_obj, mid_deck_z_m=mid_deck_z,
            grid_n=16 if cand_idx == result.recommended_index else 12,
        )
        cand_dict["high_fidelity"] = {
            "struct_fem": fem,
            "thermal_2d_fdm": fdm,
            "rad_3d": rad3d,
        }
        if cand_idx == result.recommended_index:
            data["budgets"]["est_first_mode_hz"] = fem["f1_governing_hz"]
            data["budgets"]["structure_pass"] = fem["passed"]
            tl = simulate_mission_timeline(result, cand_obj)
            cand_dict["mission_timeline"] = tl
            cand_dict["icd_audit"] = icd_audit
            data["mission_timeline"] = tl
        cand_dict["est_harness_length_m"] = cand_dict["spatial"]["harness"]["total_length_m"]
        for p_dict, p_obj in zip(cand_dict["placements"], cand_obj.placements):
            cad_path = p_obj.spec.cad_asset_path
            p_dict["mesh_stats"] = get_mesh_stats(cad_path)
            if cad_path:
                p_dict["mesh_tris"] = build_web_mesh_payload(
                    cad_path,
                    p_obj.effective_dims,
                    p_obj.center_m,
                    p_obj.orientation,
                    max_tris=12000,
                )
            else:
                p_dict["mesh_tris"] = None

    data["orbit_track"] = propagate_eci_orbit(result.orbit, num_steps=72, num_orbits=1.0)
    data["constellation"] = evaluate_constellation(result, _STATE["constellation_cfg"])
    data["transient_thermal"] = solve_transient_orbit_thermal(
        result.recommended_layout.placements,
        result.budgets.bus_dims_m,
        result.orbit,
        num_steps=40,
        num_orbits=2,
    )
    rec_cand_dict = data["pareto_candidates"][result.recommended_index]
    data["rtm"] = build_requirements_traceability_matrix(result, rec_cand_dict, data["orbit_rk4"])
    data["fidelity_disclosures"] = [
        {"discipline": "总体质量/功率 MDO", "tier": "Phase 0/A 耦合参数化", "uncertainty": "±15% ~ ±20%（含 20% 干重裕度）", "note": "已对接 SkySat/Capella/ICEYE/Varda 盲测对标"},
        {"discipline": "结构基频与过载", "tier": "Phase 0/A 1D 6站梁模型", "uncertainty": "±15% ~ ±20%", "note": "未含蜂窝板局部模态/扭转/随机振动细化，详设需转 CalculiX/Nastran"},
        {"discipline": "热控与搜索代理", "tier": "Phase 0/A 集总热网络", "uncertainty": "±10°C（概念不确定度）", "note": "代理 MAE 仅为拟合集总网络的优化加速误差，非在轨实测误差"},
        {"discipline": "辐射屏蔽摸底", "tier": "256射线经验剂量曲线", "uncertainty": "仅定性/量级摸底", "note": "非 NASA AE9/AP9 或 Geant4 输运，未含 SEU/SPE"},
        {"discipline": "24h 时序与 ICD 审查", "tier": "60s步长 EOL + 逻辑接口", "uncertainty": "Phase 0/A 闭环校核", "note": "校核母线电压/高速总线/SOC/固存/30°机动，未含接插件物理选型与 EMC"},
    ]
    data["can_undo"] = len(_STATE["design_history"]) > 0
    data["snapshots"] = _STATE["snapshots"]
    data["chat_history"] = _STATE["chat_history"][-30:]
    return data


class SatDesignHandler(BaseHTTPRequestHandler):
    def log_message(self, format: str, *args: Any) -> None:
        print(f"[SatDesign] {self.address_string()} - {format % args}")

    def _read_json_body(self) -> Optional[Dict[str, Any]]:
        length = int(self.headers.get("Content-Length", "0"))
        raw = self.rfile.read(length) if length > 0 else b"{}"
        try:
            return json.loads(raw.decode("utf-8"))
        except json.JSONDecodeError:
            self._send_json({"error": "Invalid JSON body"}, status=HTTPStatus.BAD_REQUEST)
            return None

    def _send_json(self, payload: Dict[str, Any], status: int = HTTPStatus.OK) -> None:
        raw = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def _send_bytes(self, raw: bytes, content_type: str, download_name: Optional[str] = None) -> None:
        self.send_response(HTTPStatus.OK)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(raw)))
        if download_name:
            self.send_header("Content-Disposition", f'attachment; filename="{download_name}"')
        self.end_headers()
        self.wfile.write(raw)

    def _send_file(self, path: Path, content_type: str, download_name: Optional[str] = None) -> None:
        self._send_bytes(path.read_bytes(), content_type, download_name=download_name)

    def _send_media_file(self, path: Path, content_type: str, download_name: Optional[str] = None) -> None:
        file_size = path.stat().st_size
        range_hdr = self.headers.get("Range")
        if range_hdr and range_hdr.startswith("bytes="):
            spec = range_hdr[len("bytes="):].split(",", 1)[0].strip()
            s_str, _, e_str = spec.partition("-")
            try:
                start = int(s_str) if s_str else 0
                end = int(e_str) if e_str else file_size - 1
            except ValueError:
                start, end = 0, file_size - 1
            start = max(0, min(start, file_size - 1))
            end = max(start, min(end, file_size - 1))
            length = end - start + 1
            self.send_response(HTTPStatus.PARTIAL_CONTENT)
            self.send_header("Content-Type", content_type)
            self.send_header("Accept-Ranges", "bytes")
            self.send_header("Content-Range", f"bytes {start}-{end}/{file_size}")
            self.send_header("Content-Length", str(length))
            self.send_header("Cache-Control", "no-store")
            if download_name:
                self.send_header("Content-Disposition", f'attachment; filename="{download_name}"')
            self.end_headers()
            with path.open("rb") as fh:
                fh.seek(start)
                remaining = length
                while remaining > 0:
                    chunk = fh.read(min(262144, remaining))
                    if not chunk:
                        break
                    self.wfile.write(chunk)
                    remaining -= len(chunk)
            return
        self.send_response(HTTPStatus.OK)
        self.send_header("Content-Type", content_type)
        self.send_header("Accept-Ranges", "bytes")
        self.send_header("Content-Length", str(file_size))
        self.send_header("Cache-Control", "no-store")
        if download_name:
            self.send_header("Content-Disposition", f'attachment; filename="{download_name}"')
        self.end_headers()
        with path.open("rb") as fh:
            while True:
                chunk = fh.read(262144)
                if not chunk:
                    break
                self.wfile.write(chunk)

    def do_GET(self) -> None:
        parsed = urlparse(self.path)
        path = parsed.path

        if path == "/" or path == "/index.html":
            self._send_file(WEB_DIR / "index.html", "text/html; charset=utf-8")
            return
        if path == "/showcase" or path == "/showcase/":
            self._send_file(ROOT_DIR / "docs" / "index.html", "text/html; charset=utf-8")
            return
        if path == "/landing" or path == "/landing/":
            self._send_file(ROOT_DIR / "docs" / "landing.html", "text/html; charset=utf-8")
            return
        if path == "/home" or path == "/home/":
            self._send_file(ROOT_DIR / "docs" / "home.html", "text/html; charset=utf-8")
            return
        if path == "/briefing" or path == "/briefing/":
            self._send_file(ROOT_DIR / "docs" / "briefing.html", "text/html; charset=utf-8")
            return
        if path == "/demo" or path == "/demo/":
            self._send_file(ROOT_DIR / "docs" / "demo.html", "text/html; charset=utf-8")
            return
        if path == "/demo.mp4":
            mp4_fp = ROOT_DIR / "docs" / "SatDesign_Studio_Demo_ZH.mp4"
            if mp4_fp.is_file():
                self._send_media_file(mp4_fp, "video/mp4")
                return
        if path == "/briefing.pptx":
            pptx_fp = ROOT_DIR / "docs" / "SatDesign_Studio_Executive_Briefing.pptx"
            if pptx_fp.is_file():
                self._send_file(
                    pptx_fp,
                    "application/vnd.openxmlformats-officedocument.presentationml.presentation",
                )
                return
        if path == "/media-kit.zip":
            kit_fp = ROOT_DIR / "docs" / "SatDesign_Studio_Website_Media_Kit_v1.6.zip"
            if kit_fp.is_file():
                self._send_media_file(
                    kit_fp,
                    "application/zip",
                    download_name="SatDesign_Studio_Website_Media_Kit_v1.6.zip",
                )
                return
        if path.startswith("/showcase/images/") or path.startswith("/images/"):
            fname = path.rsplit("/", 1)[-1]
            if "/" not in fname and "\\" not in fname and ".." not in fname:
                img_fp = ROOT_DIR / "docs" / "images" / fname
                if img_fp.is_file():
                    mime = {".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".png": "image/png", ".svg": "image/svg+xml"}.get(img_fp.suffix.lower())
                    if mime:
                        self._send_file(img_fp, mime)
                        return
        if path == "/styles.css":
            self._send_file(WEB_DIR / "styles.css", "text/css; charset=utf-8")
            return
        if path == "/app.js":
            self._send_file(WEB_DIR / "app.js", "application/javascript; charset=utf-8")
            return
        if path == "/pbr_renderer.js":
            self._send_file(WEB_DIR / "pbr_renderer.js", "application/javascript; charset=utf-8")
            return
        if path.startswith("/assets/"):
            fname = path[len("/assets/"):]
            if "/" not in fname and "\\" not in fname and ".." not in fname:
                asset_fp = WEB_DIR / "assets" / fname
                if asset_fp.is_file():
                    ext = asset_fp.suffix.lower()
                    mime = {
                        ".jpg": "image/jpeg",
                        ".jpeg": "image/jpeg",
                        ".png": "image/png",
                        ".webp": "image/webp",
                    }.get(ext)
                    if mime:
                        self._send_file(asset_fp, mime)
                        return

        if path == "/api/catalog":
            cat: COTSCatalog = _STATE["catalog"]
            comps = []
            for c in cat.components:
                d = c.to_dict()
                d["mesh_stats"] = get_mesh_stats(c.cad_asset_path)
                comps.append(d)
            self._send_json({"components": comps})
            return

        if path == "/api/catalog/export-csv":
            cat = _STATE["catalog"]
            self._send_bytes(cat.export_csv(), "text/csv; charset=utf-8", download_name="satdesign_cots_catalog.csv")
            return

        if path == "/api/catalog/alternatives":
            qs = parse_qs(parsed.query)
            comp_id = (qs.get("component_id") or [""])[0].strip()
            limit = max(1, min(12, int((qs.get("limit") or ["5"])[0])))
            cat = _STATE["catalog"]
            alts = cat.find_alternatives(comp_id, limit=limit) if comp_id else []
            self._send_json({"ok": True, "component_id": comp_id, "alternatives": alts})
            return

        if path == "/api/llm/config":
            self._send_json(get_llm_public_config())
            return

        if path == "/api/state-version":
            res = _STATE.get("latest_result")
            self._send_json({
                "ok": True,
                "version": int(_STATE.get("state_version", 1)),
                "design_id": res.design_id if res else "",
            })
            return

        if path == "/api/latest":
            res = _ensure_latest()
            self._send_json(_design_payload(res))
            return

        if path == "/api/benchmarks":
            if _STATE.get("benchmarks_cache") is None:
                _STATE["benchmarks_cache"] = run_flight_benchmarks(_STATE["catalog"])
            self._send_json(_STATE["benchmarks_cache"])
            return

        if path == "/api/tools/conops":
            res = _ensure_latest()
            tl = simulate_mission_timeline(res, res.recommended_layout)
            self._send_json({"ok": True, "discipline": "conops_timeline", "design_id": res.design_id, "conops": tl})
            return

        if path == "/api/tools/launch_compliance":
            res = _ensure_latest()
            lc = analyze_launch_compliance(res, res.recommended_layout)
            self._send_json({"ok": True, "discipline": "launch_compliance", "design_id": res.design_id, "launch_compliance": lc})
            return

        if path == "/api/tools/adcs_budget":
            res = _ensure_latest()
            ab = compute_adcs_budget(res, res.recommended_layout)
            self._send_json({"ok": True, "discipline": "adcs_budget", "design_id": res.design_id, "adcs_budget": ab})
            return

        if path == "/api/tools/icd":
            res = _ensure_latest()
            icd = audit_icd_compatibility(res.selected_components)
            self._send_json({
                "ok": True,
                "discipline": "icd",
                "fidelity": "phase_a_logical_icd",
                "design_id": res.design_id,
                "bom": [
                    {
                        "id": c.id,
                        "subsystem": c.subsystem,
                        "name": c.name,
                        "mass_kg": c.mass_kg,
                        "power_nom_w": c.power_nom_w,
                        "specs": c.specs,
                    }
                    for c in res.selected_components
                ],
                "icd_audit": icd,
            })
            return

        if path == "/api/project/snapshots":
            self._send_json({"snapshots": _STATE["snapshots"]})
            return

        if path == "/api/export":
            res = _ensure_latest()
            qs = parse_qs(parsed.query)
            fmt = qs.get("format", ["step"])[0].lower()
            cand_idx = int(qs.get("candidate", [str(res.recommended_index)])[0])
            cand_idx = max(0, min(len(res.pareto_candidates) - 1, cand_idx))
            layout = res.pareto_candidates[cand_idx]
            prefix = f"{res.requirements.mission_name.lower()}_{layout.candidate_id}"

            with tempfile.TemporaryDirectory() as tmp:
                tmp_dir = Path(tmp)
                if fmt == "step":
                    fp = tmp_dir / f"{prefix}.step"
                    export_step_ap214(res, layout, fp)
                    self._send_file(fp, "application/step", fp.name)
                elif fmt == "stl":
                    fp = tmp_dir / f"{prefix}.stl"
                    export_stl_ascii(res, layout, fp)
                    self._send_file(fp, "model/stl", fp.name)
                elif fmt == "oem":
                    fp = tmp_dir / f"{prefix}.oem"
                    export_ccsds_oem(res, fp)
                    self._send_file(fp, "text/plain; charset=utf-8", fp.name)
                elif fmt == "bom":
                    fp = tmp_dir / f"{prefix}_bom.csv"
                    export_bom_csv(res, layout, fp)
                    self._send_file(fp, "text/csv; charset=utf-8", fp.name)
                elif fmt == "report":
                    fp = tmp_dir / f"{prefix}_report.md"
                    export_phase_ab_report_md(res, layout, fp)
                    self._send_file(fp, "text/markdown; charset=utf-8", fp.name)
                elif fmt == "calculix":
                    fp = tmp_dir / f"{prefix}_struct.inp"
                    export_calculix_inp(res, layout, fp)
                    self._send_file(fp, "text/plain; charset=utf-8", fp.name)
                elif fmt == "zip":
                    # One-click complete Phase 0/A engineering review bundle (STEP+STL+CalculiX+OEM+BOM+Report+ICD+RTM)
                    step_fp = tmp_dir / f"{prefix}.step"
                    stl_fp = tmp_dir / f"{prefix}.stl"
                    inp_fp = tmp_dir / f"{prefix}_struct.inp"
                    oem_fp = tmp_dir / f"{prefix}.oem"
                    bom_fp = tmp_dir / f"{prefix}_bom.csv"
                    rpt_fp = tmp_dir / f"{prefix}_report.md"
                    icd_fp = tmp_dir / f"{prefix}_icd_audit.json"
                    rtm_fp = tmp_dir / f"{prefix}_rtm.json"
                    export_step_ap214(res, layout, step_fp)
                    export_stl_ascii(res, layout, stl_fp)
                    export_calculix_inp(res, layout, inp_fp)
                    export_ccsds_oem(res, oem_fp)
                    export_bom_csv(res, layout, bom_fp)
                    export_phase_ab_report_md(res, layout, rpt_fp)
                    icd_fp.write_text(
                        json.dumps(audit_icd_compatibility(res.selected_components), ensure_ascii=False, indent=2),
                        encoding="utf-8",
                    )
                    rtm_fp.write_text(
                        json.dumps(build_requirements_traceability_matrix(res), ensure_ascii=False, indent=2),
                        encoding="utf-8",
                    )
                    zip_fp = tmp_dir / f"{prefix}_engineering_bundle.zip"
                    with zipfile.ZipFile(zip_fp, "w", compression=zipfile.ZIP_DEFLATED) as zf:
                        for f_item in (step_fp, stl_fp, inp_fp, oem_fp, bom_fp, rpt_fp, icd_fp, rtm_fp):
                            zf.write(f_item, arcname=f_item.name)
                    self._send_file(zip_fp, "application/zip", zip_fp.name)
                else:
                    fp = tmp_dir / f"{prefix}_design.json"
                    fp.write_text(json.dumps(res.to_dict(), ensure_ascii=False, indent=2), encoding="utf-8")
                    self._send_file(fp, "application/json; charset=utf-8", fp.name)
            return

        self.send_error(HTTPStatus.NOT_FOUND, "Not Found")

    def do_POST(self) -> None:
        parsed = urlparse(self.path)
        path = parsed.path

        if path == "/api/design":
            body = self._read_json_body()
            if body is None:
                return
            prompt = body.get("prompt")
            req_dict = body.get("requirements")
            seed = int(body.get("seed", 42))
            base_req = MissionRequirements.from_dict(req_dict) if isinstance(req_dict, dict) else None
            if _STATE["latest_result"] is not None:
                _push_history(_STATE["latest_result"])
            result = run_design_pipeline(
                requirements=base_req,
                prompt=prompt if isinstance(prompt, str) and prompt.strip() else None,
                catalog=_STATE["catalog"],
                seed=seed,
            )
            _STATE["latest_result"] = result
            _STATE["latest_surrogate"] = getattr(optimize_pareto_layouts, "last_surrogate", None)
            _save_project_state()
            self._send_json(_design_payload(result))
            return

        if path == "/api/copilot/chat":
            body = self._read_json_body()
            if body is None:
                return
            message = str(body.get("message", "")).strip()
            if not message:
                self._send_json({"ok": False, "error": "请输入对话内容"}, status=HTTPStatus.BAD_REQUEST)
                return

            cur_res = _ensure_latest()
            cat: COTSCatalog = _STATE["catalog"]
            cat_dicts = [c.to_dict() for c in cat.components]

            # Build lightweight extra snapshot (spatial fairings + science env) for accurate Q&A
            sp_now = analyze_layout_spatial(cur_res, cur_res.recommended_layout, constellation_sats=_STATE["constellation_cfg"].total_sats)
            sci_now = analyze_science_environment(cur_res, cur_res.recommended_layout)
            extra_snap = {
                "fitting_launchers": [v["name"] for v in sp_now["fairings"]["vehicles"] if v["fits_single"]],
                "fov_all_clear": sp_now["fov"]["all_clear"],
                "microgravity": sci_now["microgravity"],
                "radiation": sci_now["radiation"],
                "reentry": sci_now["reentry"],
            }

            plan = plan_copilot_chat_action(
                message=message,
                current_result=cur_res,
                catalog_components=cat_dicts,
                chat_history=_STATE["chat_history"],
                extra_snapshot=extra_snap,
            )
            action = plan["action"]
            reply_zh = plan["reply_zh"]
            quick_replies = plan.get("quick_replies", [])

            _STATE["chat_history"].append({"role": "user", "content": message})

            if action in ("clarify", "qa"):
                _STATE["chat_history"].append({"role": "assistant", "content": reply_zh})
                _save_project_state()
                self._send_json({
                    "ok": True,
                    "action": action,
                    "reply_zh": reply_zh,
                    "quick_replies": quick_replies,
                    "diff": None,
                    "design": None,
                    "can_undo": len(_STATE["design_history"]) > 0,
                    "llm_status": get_llm_status(),
                })
                return

            if action == "trade_study":
                focus = str(plan.get("trade_focus", "mass")).strip().lower()
                ts = run_autonomous_trade_study(cur_res, focus=focus, catalog=cat)
                reply_ts = f"已并行跑完 3 条【{ts['focus_label_zh']}】真实求解路径，点击下方任意方案即可一键应用并重算："
                _STATE["chat_history"].append({"role": "assistant", "content": reply_ts})
                _save_project_state()
                self._send_json({
                    "ok": True,
                    "action": "trade_study",
                    "reply_zh": reply_ts,
                    "trade_study": ts,
                    "quick_replies": ["对比一下降成本方案", "对比一下热控优化方案"],
                    "diff": None,
                    "design": None,
                    "can_undo": len(_STATE["design_history"]) > 0,
                    "llm_status": get_llm_status(),
                })
                return

            # Execute real solver update for 'modify' or 'new_design'
            _push_history(cur_res)
            if action == "new_design":
                new_res = run_design_pipeline(prompt=message, catalog=cat, seed=42)
            else:
                # Incremental modification preserving untouched requirements, overrides & pins!
                base_req = MissionRequirements.from_dict(cur_res.requirements.to_dict())
                patch = plan.get("requirements_patch") or {}
                if patch:
                    base_req, _ = _sanitize_llm_extraction(patch, base_req)

                # Apply COTS component swaps (subsystem -> component_id)
                swaps = plan.get("swap_components") or {}
                for sub_k, comp_id in swaps.items():
                    cid_clean = str(comp_id).strip()
                    if cid_clean in {c.id for c in cat.components}:
                        spec = cat.get(cid_clean)
                        base_req.component_overrides[spec.subsystem] = cid_clean

                # Handle unpinning
                unpins = plan.get("unpin_components") or []
                if any(str(u).upper() == "ALL" for u in unpins):
                    base_req.pinned_components = {}
                else:
                    for u in unpins:
                        base_req.pinned_components.pop(str(u), None)

                # Apply relative/absolute 3D moves & pin locks
                cur_pos_map = {p.spec.id: p.center_m for p in cur_res.recommended_layout.placements}
                for mv in (plan.get("move_components") or []):
                    cid = str(mv.get("component_id", "")).strip()
                    if cid not in cur_pos_map:
                        continue
                    cx, cy, cz = cur_pos_map[cid]
                    if "x_mm" in mv or "y_mm" in mv or "z_mm" in mv:
                        nx = float(mv.get("x_mm", cx * 1000.0)) / 1000.0
                        ny = float(mv.get("y_mm", cy * 1000.0)) / 1000.0
                        nz = float(mv.get("z_mm", cz * 1000.0)) / 1000.0
                    else:
                        nx = cx + float(mv.get("dx_mm", 0.0)) / 1000.0
                        ny = cy + float(mv.get("dy_mm", 0.0)) / 1000.0
                        nz = cz + float(mv.get("dz_mm", 0.0)) / 1000.0
                    base_req.pinned_components[cid] = (round(nx, 4), round(ny, 4), round(nz, 4))

                new_res = run_design_pipeline(requirements=base_req, prompt=None, catalog=cat, seed=42)

            _STATE["latest_result"] = new_res
            _STATE["latest_surrogate"] = getattr(optimize_pareto_layouts, "last_surrogate", None)
            diff = _compute_design_diff(cur_res, new_res)
            payload = _design_payload(new_res)

            summary_line = (
                f"{reply_zh}\n"
                f"【实测变更】湿重 {diff['wet_mass_before_kg']}→{diff['wet_mass_after_kg']} kg "
                f"({diff['wet_mass_delta_kg']:+.2f} kg)，"
                f"成本 ${diff['cost_before_usd']/1e6:.2f}M→${diff['cost_after_usd']/1e6:.2f}M，"
                f"热裕度 {diff['thermal_before_c']:+.1f}→{diff['thermal_after_c']:+.1f}°C。"
            )
            _STATE["chat_history"].append({"role": "assistant", "content": summary_line})
            _save_project_state()
            self._send_json({
                "ok": True,
                "action": action,
                "reply_zh": reply_zh,
                "quick_replies": quick_replies,
                "diff": diff,
                "design": payload,
                "can_undo": len(_STATE["design_history"]) > 0,
                "llm_status": get_llm_status(),
            })
            return

        if path == "/api/copilot/apply_patch":
            body = self._read_json_body()
            if body is None:
                return
            cur_res = _ensure_latest()
            cat: COTSCatalog = _STATE["catalog"]
            _push_history(cur_res)
            base_req = MissionRequirements.from_dict(cur_res.requirements.to_dict())
            patch = body.get("requirements_patch") or {}
            if patch:
                base_req, _ = _sanitize_llm_extraction(patch, base_req)
            swaps = body.get("swap_components") or {}
            for _, comp_id in swaps.items():
                cid_clean = str(comp_id).strip()
                if cid_clean in {c.id for c in cat.components}:
                    spec = cat.get(cid_clean)
                    base_req.component_overrides[spec.subsystem] = cid_clean
            new_res = run_design_pipeline(requirements=base_req, prompt=None, catalog=cat, seed=42)
            _STATE["latest_result"] = new_res
            _STATE["latest_surrogate"] = getattr(optimize_pareto_layouts, "last_surrogate", None)
            diff = _compute_design_diff(cur_res, new_res)
            payload = _design_payload(new_res)
            label = str(body.get("title_zh", "权衡方案")).strip()
            msg = f"已采用【{label}】并完成整星重算。"
            _STATE["chat_history"].append({"role": "assistant", "content": msg})
            _save_project_state()
            self._send_json({
                "ok": True,
                "reply_zh": msg,
                "diff": diff,
                "design": payload,
                "can_undo": len(_STATE["design_history"]) > 0,
            })
            return

        if path == "/api/project/snapshot":
            body = self._read_json_body()
            if body is None:
                return
            res = _ensure_latest()
            snap = _build_snapshot_record(res, label=str(body.get("label", "")))
            _STATE["snapshots"].append(snap)
            if len(_STATE["snapshots"]) > 12:
                del _STATE["snapshots"][:-12]
            _save_project_state()
            self._send_json({"ok": True, "snapshot": snap, "snapshots": _STATE["snapshots"]})
            return

        if path == "/api/copilot/undo":
            hist: List[SatelliteDesignResult] = _STATE["design_history"]
            if not hist:
                self._send_json({"ok": False, "error": "没有可撤销的历史方案"}, status=HTTPStatus.BAD_REQUEST)
                return
            prev_res = hist.pop()
            _STATE["latest_result"] = prev_res
            payload = _design_payload(prev_res)
            _STATE["chat_history"].append({"role": "assistant", "content": f"已撤销上一步微调，恢复至方案 [{prev_res.requirements.mission_name}]。"})
            self._send_json({
                "ok": True,
                "reply_zh": f"已撤销上一步修改，恢复至方案 [{prev_res.requirements.mission_name}]（湿重 {prev_res.budgets.wet_mass_kg:.2f} kg）。",
                "design": payload,
                "can_undo": len(hist) > 0,
            })
            return

        if path == "/api/copilot/clear":
            _STATE["chat_history"] = []
            _save_project_state()
            self._send_json({"ok": True})
            return

        if path == "/api/llm/config":
            body = self._read_json_body()
            if body is None:
                return
            try:
                cfg = save_llm_config(
                    enabled=bool(body.get("enabled", True)),
                    base_url=str(body.get("base_url", "")),
                    model=str(body.get("model", "deepseek-chat")),
                    api_key=body.get("api_key"),
                    clear_api_key=bool(body.get("clear_api_key", False)),
                )
                self._send_json({"ok": True, "config": cfg})
            except Exception as exc:
                self._send_json({"ok": False, "error": str(exc)}, status=HTTPStatus.BAD_REQUEST)
            return

        if path == "/api/llm/test":
            body = self._read_json_body()
            if body is None:
                return
            res_test = test_llm_connection(
                base_url=body.get("base_url"),
                model=body.get("model"),
                api_key=body.get("api_key"),
            )
            self._send_json(res_test)
            return

        if path == "/api/catalog/component":
            body = self._read_json_body()
            if body is None:
                return
            try:
                cat: COTSCatalog = _STATE["catalog"]
                spec = cat.upsert_component(body, persist=True)
                self._send_json({"ok": True, "component": spec.to_dict(), "total": len(cat.components)})
            except Exception as exc:
                self._send_json({"error": str(exc)}, status=HTTPStatus.BAD_REQUEST)
            return

        if path == "/api/catalog/import-csv":
            body = self._read_json_body()
            if body is None:
                return
            csv_text = str(body.get("csv_text", ""))
            cat = _STATE["catalog"]
            count, errors = cat.import_csv(csv_text, persist=True)
            self._send_json({"ok": True, "imported": count, "errors": errors, "total": len(cat.components)})
            return

        if path == "/api/catalog/upload-mesh":
            body = self._read_json_body()
            if body is None:
                return
            comp_id = str(body.get("id", "")).strip()
            filename = str(body.get("filename", "")).strip()
            b64 = str(body.get("content_base64", "")).strip()
            ext = Path(filename).suffix.lower()
            if ext not in (".stl", ".obj", ".step", ".stp"):
                self._send_json({"error": "仅支持 .stl / .obj / .step / .stp 格式 3D 模型"}, status=HTTPStatus.BAD_REQUEST)
                return
            cat = _STATE["catalog"]
            try:
                raw_bytes = base64.b64decode(b64)
                safe_id = re.sub(r"[^A-Za-z0-9_-]", "_", comp_id)
                custom_dir = ROOT_DIR / "data" / "cad_models" / "custom"
                custom_dir.mkdir(parents=True, exist_ok=True)
                dest = custom_dir / f"{safe_id}{ext}"
                dest.write_bytes(raw_bytes)
                rel_path = f"data/cad_models/custom/{safe_id}{ext}"
                tris = load_raw_mesh(rel_path)
                if not tris:
                    dest.unlink(missing_ok=True)
                    self._send_json({"error": "无法从该 3D 文件解析有效三角面片，请确认文件格式有效"}, status=HTTPStatus.BAD_REQUEST)
                    return
                cat.attach_cad_asset(comp_id, rel_path, persist=True)
                stats = get_mesh_stats(rel_path)
                self._send_json({"ok": True, "id": comp_id, "cad_asset_path": rel_path, "mesh_stats": stats})
            except Exception as exc:
                self._send_json({"error": str(exc)}, status=HTTPStatus.BAD_REQUEST)
            return

        if path == "/api/constellation":
            body = self._read_json_body()
            if body is None:
                return
            res = _ensure_latest()
            cfg = ConstellationConfig(
                total_sats=int(body.get("total_sats", 12)),
                num_planes=int(body.get("num_planes", 3)),
                phasing_f=int(body.get("phasing_f", 1)),
                target_lat_deg=float(body.get("target_lat_deg", 35.0)),
                learning_curve_rate=float(body.get("learning_curve_rate", 0.85)),
                launch_cost_per_kg_usd=float(body.get("launch_cost_per_kg_usd", 5500.0)),
                ground_segment_usd=float(body.get("ground_segment_usd", 1200000.0)),
            )
            _STATE["constellation_cfg"] = cfg
            self._send_json(evaluate_constellation(res, cfg))
            return

        if path == "/api/ai4s/train":
            body = self._read_json_body()
            if body is None:
                return
            res = _ensure_latest()
            num_samples = max(12, min(120, int(body.get("num_samples", 30))))
            out_dir = ROOT_DIR / "outputs" / "ai4s_models"
            report = run_ai4s_surrogate_training(res, num_samples=num_samples, out_dir=out_dir)
            self._send_json(report)
            return

        if path == "/api/layout/update-component":
            body = self._read_json_body()
            if body is None:
                return
            res = _ensure_latest()
            cand_idx = max(0, min(len(res.pareto_candidates) - 1, int(body.get("candidate_index", res.recommended_index))))
            comp_id = str(body.get("component_id", "")).strip()
            cand = res.pareto_candidates[cand_idx]
            cavity = _inner_cavity(res.budgets.bus_dims_m, res.budgets.wall_thickness_m)

            target_idx = next((i for i, p in enumerate(cand.placements) if p.spec.id == comp_id), None)
            if target_idx is None:
                self._send_json({"error": f"Component {comp_id} not found in layout"}, status=HTTPStatus.BAD_REQUEST)
                return

            old = cand.placements[target_idx]
            new_ori = old.orientation
            if body.get("rotate_xy"):
                new_ori = (1, 0, 2) if old.orientation == (0, 1, 2) else (0, 1, 2)
            raw_center = body.get("center_m", list(old.center_m))
            center_tuple = (float(raw_center[0]), float(raw_center[1]), float(raw_center[2]))
            temp_p = PlacedComponent(old.spec, center_tuple, new_ori, bool(body.get("pinned", True)))
            # Clamp inside bus cavity walls (free internal positioning so user can freely inspect/adjust)
            clamped = _clamp_center(center_tuple, temp_p.effective_dims, cavity, "internal", free_move=True)
            cand.placements[target_idx] = PlacedComponent(old.spec, clamped, new_ori, bool(body.get("pinned", True)))

            # Recompute exact CoM, MoI, overlap & ground-truth thermal verification gate
            import math
            com, moi, prod = compute_mass_properties(cand.placements, res.budgets.bus_dims_m, res.budgets.structure_mass_kg)
            cand.com_m = com
            cand.com_offset_mm = math.sqrt(com[0] ** 2 + com[1] ** 2 + com[2] ** 2) * 1000.0
            cand.moi_kg_m2 = moi
            cand.moi_products_kg_m2 = prod
            cand.overlap_volume_cm3 = total_overlap_volume_m3(cand.placements, gap=0.0) * 1e6
            cand.collision_free = cand.overlap_volume_cm3 < 1e-3

            # Reuse the trained AI4S surrogate from the active design (prevents MAE jump!)
            active_sur = _STATE.get("latest_surrogate") or AI4SThermalSurrogate()
            cand.thermal_report = verify_thermal_with_gate(cand.placements, res.budgets.bus_dims_m, res.orbit, active_sur)

            score = 100.0
            if not cand.collision_free:
                score -= min(40.0, cand.overlap_volume_cm3 * 0.5)
            score -= min(22.0, cand.com_offset_mm * 0.22)
            if cand.thermal_report.min_margin_c < 0.0:
                score -= min(35.0, abs(cand.thermal_report.min_margin_c) * 3.0)
            else:
                score += min(8.0, cand.thermal_report.min_margin_c * 0.35)
            cand.overall_score = max(0.0, min(100.0, score))

            payload = _design_payload(res)
            payload["active_candidate_index"] = cand_idx
            _save_project_state()
            self._send_json(payload)
            return

        # --- Discipline-Level Atomic Physics Tool Endpoints (Zero LLM / Pure Deterministic Solvers) ---
        if path == "/api/tools/mdo":
            body = self._read_json_body()
            if body is None:
                return
            apply_ws = bool(body.get("apply_to_workspace", True))
            patch = body.get("requirements") if isinstance(body.get("requirements"), dict) else body
            base_dict = _ensure_latest().requirements.to_dict() if body.get("incremental", True) else {}
            merged = dict(base_dict)
            for k, v in patch.items():
                if k in MissionRequirements.__dataclass_fields__ and v is not None:
                    if k == "component_overrides" and isinstance(v, dict) and isinstance(merged.get(k), dict):
                        ov = dict(merged[k])
                        ov.update(v)
                        merged[k] = ov
                    else:
                        merged[k] = v
            req = MissionRequirements.from_dict(merged)
            seed = int(body.get("seed", 42))
            old_res = _STATE.get("latest_result")
            new_res = run_design_pipeline(requirements=req, catalog=_STATE["catalog"], seed=seed)
            rec = new_res.recommended_layout
            b = new_res.budgets
            icd = audit_icd_compatibility(new_res.selected_components)
            fem = solve_structural_fem(new_res, rec)
            tl = simulate_mission_timeline(new_res, rec)
            diff = _compute_design_diff(old_res, new_res) if (apply_ws and old_res is not None) else None
            if apply_ws:
                if old_res is not None:
                    _push_history(old_res)
                _STATE["latest_result"] = new_res
                _STATE["latest_surrogate"] = getattr(optimize_pareto_layouts, "last_surrogate", None)
                _save_project_state()
            self._send_json({
                "ok": True,
                "discipline": "mdo",
                "fidelity": "phase_a_coupled_mdo",
                "applied_to_workspace": apply_ws,
                "design_id": new_res.design_id,
                "requirements": new_res.requirements.to_dict(),
                "budgets": {
                    "wet_mass_kg": round(b.wet_mass_kg, 2),
                    "dry_mass_with_margin_kg": round(b.dry_mass_with_margin_kg, 2),
                    "propellant_mass_kg": round(b.propellant_mass_kg, 2),
                    "solar_array_area_m2": b.solar_array_area_m2,
                    "orbit_avg_power_w": b.orbit_avg_power_w,
                    "total_delta_v_m_s": b.total_delta_v_m_s,
                    "link_margin_db": b.link_margin_db,
                    "bus_dims_mm": [round(x * 1000) for x in b.bus_dims_m],
                    "total_satellite_cost_usd": round(b.total_satellite_cost_usd),
                    "mass_pass": b.mass_pass,
                    "power_pass": b.power_pass,
                    "link_pass": b.link_pass,
                    "budget_pass": b.budget_pass,
                },
                "gates": {
                    "overall_passed": bool(new_res.overall_passed and fem["passed"] and icd["passed"]),
                    "thermal_passed": rec.thermal_report.verification_gate_passed,
                    "thermal_min_margin_c": round(rec.thermal_report.min_margin_c, 2),
                    "structure_passed": fem["passed"],
                    "first_mode_hz": fem["f1_governing_hz"],
                    "icd_passed": icd["passed"],
                    "min_soc_pct": tl["min_soc_pct"],
                    "overlap_cm3": round(rec.overlap_volume_cm3, 3),
                },
                "bom": {c.subsystem: c.id for c in new_res.selected_components},
                "warnings": new_res.warnings,
                "diff": diff,
            })
            return

        if path == "/api/tools/thermal":
            body = self._read_json_body()
            if body is None:
                return
            res = _ensure_latest()
            cand_idx = max(0, min(len(res.pareto_candidates) - 1, int(body.get("candidate_index", res.recommended_index))))
            grid_n = max(8, min(24, int(body.get("grid_n", 16))))
            cand = res.pareto_candidates[cand_idx]
            mid_deck_z = compute_mid_deck_z(res.selected_components, res.budgets.bus_dims_m, res.budgets.wall_thickness_m)
            fields = solve_full_spacecraft_thermal_fields(res, cand, mid_deck_z_m=mid_deck_z, grid_n=grid_n)
            hot_surfs = fields.get("hot", {}).get("surfaces", {})
            cold_surfs = fields.get("cold", {}).get("surfaces", {})
            surface_summary = {}
            for skey, hdata in hot_surfs.items():
                cdata = cold_surfs.get(skey, {})
                surface_summary[skey] = {
                    "hot_min_c": hdata.get("t_min_c"),
                    "hot_avg_c": hdata.get("t_avg_c"),
                    "hot_max_c": hdata.get("t_max_c"),
                    "cold_min_c": cdata.get("t_min_c"),
                    "cold_avg_c": cdata.get("t_avg_c"),
                    "cold_max_c": cdata.get("t_max_c"),
                }
            self._send_json({
                "ok": True,
                "discipline": "thermal",
                "fidelity": "phase_a_ecss_lumped_plus_2d_fdm",
                "uncertainty_c": 10.0,
                "design_id": res.design_id,
                "candidate_id": cand.candidate_id,
                "grid_n": grid_n,
                "thermal_report": cand.thermal_report.to_dict(),
                "surface_fields_summary": surface_summary,
            })
            return

        if path == "/api/tools/structure":
            body = self._read_json_body()
            if body is None:
                return
            res = _ensure_latest()
            cand_idx = max(0, min(len(res.pareto_candidates) - 1, int(body.get("candidate_index", res.recommended_index))))
            cand = res.pareto_candidates[cand_idx]
            fem = solve_structural_fem(res, cand)
            spatial = analyze_layout_spatial(res, cand, constellation_sats=_STATE["constellation_cfg"].total_sats)
            rad3d = solve_3d_sector_shielding(res, cand, num_rays=256)
            self._send_json({
                "ok": True,
                "discipline": "structure_and_packaging",
                "fidelity": "phase_a_timoshenko_1d_beam",
                "available_backends": detect_available_backends(),
                "design_id": res.design_id,
                "candidate_id": cand.candidate_id,
                "struct_fem": fem,
                "mass_properties": {
                    "com_m": [round(v, 4) for v in cand.com_m],
                    "com_offset_mm": round(cand.com_offset_mm, 2),
                    "moi_kg_m2": [round(v, 3) for v in cand.moi_kg_m2],
                    "moi_products_kg_m2": [round(v, 4) for v in cand.moi_products_kg_m2],
                    "overlap_volume_cm3": round(cand.overlap_volume_cm3, 3),
                    "collision_free": cand.collision_free,
                },
                "placements": [
                    {
                        "id": p.spec.id,
                        "subsystem": p.spec.subsystem,
                        "center_m": [round(v, 4) for v in p.center_m],
                        "dims_m": [round(v, 4) for v in p.effective_dims],
                        "pinned": p.pinned,
                    }
                    for p in cand.placements
                ],
                "spatial": spatial,
                "radiation_screening": {
                    "all_passed": rad3d.get("all_passed"),
                    "payload": rad3d.get("payload"),
                    "obc": rad3d.get("obc"),
                },
            })
            return

        if path == "/api/tools/orbit":
            body = self._read_json_body()
            if body is None:
                return
            res = _ensure_latest()
            rec = res.recommended_layout
            b = res.budgets
            cross_area = b.bus_dims_m[0] * b.bus_dims_m[2] + 0.55 * b.solar_array_area_m2
            rk4 = propagate_24h_rk4_and_access(res.requirements, res.orbit, b.wet_mass_kg, cross_area, dt_s=45.0)
            tl = simulate_mission_timeline(res, rec)
            sci = analyze_science_environment(res, rec)
            const_cfg = _STATE["constellation_cfg"]
            if any(k in body for k in ("total_sats", "num_planes", "phasing_f", "target_lat_deg", "launch_cost_per_kg_usd")):
                const_cfg = ConstellationConfig(
                    total_sats=int(body.get("total_sats", const_cfg.total_sats)),
                    num_planes=int(body.get("num_planes", const_cfg.num_planes)),
                    phasing_f=int(body.get("phasing_f", const_cfg.phasing_f)),
                    target_lat_deg=float(body.get("target_lat_deg", const_cfg.target_lat_deg)),
                    learning_curve_rate=float(body.get("learning_curve_rate", const_cfg.learning_curve_rate)),
                    launch_cost_per_kg_usd=float(body.get("launch_cost_per_kg_usd", const_cfg.launch_cost_per_kg_usd)),
                    ground_segment_usd=float(body.get("ground_segment_usd", const_cfg.ground_segment_usd)),
                )
                if body.get("apply_to_workspace", True):
                    _STATE["constellation_cfg"] = const_cfg
            const_eval = evaluate_constellation(res, const_cfg)
            self._send_json({
                "ok": True,
                "discipline": "orbit_and_mission_ops",
                "fidelity": "phase_a_rk4_j2_j4_and_24h_eol",
                "design_id": res.design_id,
                "orbit": res.orbit.to_dict(),
                "orbit_rk4_summary": {
                    "total_contact_min_24h": rk4.get("total_contact_min_24h"),
                    "num_passes_24h": rk4.get("num_passes_24h"),
                    "orbital_decay_m_day": rk4.get("orbital_decay_m_day"),
                },
                "mission_timeline": {
                    "passed": tl["passed"],
                    "min_soc_pct": tl["min_soc_pct"],
                    "end_soc_pct": tl["end_soc_pct"],
                    "energy_balance_ratio": tl["energy_balance_ratio"],
                    "peak_storage_gb": tl["peak_storage_gb"],
                    "storage_cap_gb": tl["storage_cap_gb"],
                    "storage_pass": tl["storage_pass"],
                    "adcs": tl["adcs"],
                },
                "constellation": {
                    "walker_notation": const_eval.get("walker_notation"),
                    "mean_revisit_min": const_eval.get("mean_revisit_min"),
                    "max_revisit_min": const_eval.get("max_revisit_min"),
                    "inst_coverage_pct": const_eval.get("inst_coverage_pct"),
                    "total_capex_usd": const_eval.get("total_capex_usd"),
                },
                "reentry": sci.get("reentry"),
                "microgravity": sci.get("microgravity"),
            })
            return

        self.send_error(HTTPStatus.NOT_FOUND, "Not Found")

    def do_DELETE(self) -> None:
        parsed = urlparse(self.path)
        if parsed.path == "/api/catalog/component":
            qs = parse_qs(parsed.query)
            comp_id = qs.get("id", [""])[0]
            cat: COTSCatalog = _STATE["catalog"]
            ok = cat.delete_component(comp_id, persist=True)
            self._send_json({"ok": ok, "deleted_id": comp_id, "total": len(cat.components)})
            return
        self.send_error(HTTPStatus.NOT_FOUND, "Not Found")


def main() -> None:
    parser = argparse.ArgumentParser(description=f"SatDesign Studio v{__version__} Local Web 3D Server")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8785)
    args = parser.parse_args()

    restored_req = _load_project_state()
    _STATE["latest_result"] = run_design_pipeline(requirements=restored_req, catalog=_STATE["catalog"])
    _STATE["latest_surrogate"] = getattr(optimize_pareto_layouts, "last_surrogate", None)
    _save_project_state()

    server = ThreadingHTTPServer((args.host, args.port), SatDesignHandler)
    print(f"SatDesign Studio v{__version__} running at http://{args.host}:{args.port}")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nShutting down SatDesign Studio.")
        server.server_close()


if __name__ == "__main__":
    main()
