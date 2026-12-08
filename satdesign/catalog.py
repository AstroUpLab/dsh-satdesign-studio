"""COTS Component Catalog Loader, Private Enterprise CRUD/CSV Manager & Intelligent BOM Selector."""

from __future__ import annotations

import csv
import io
import json
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from .schema import ComponentSpec, MissionRequirements

DEFAULT_CATALOG_PATH = Path(__file__).resolve().parent.parent / "data" / "cots_catalog.json"
DEFAULT_OVERRIDES_PATH = Path(__file__).resolve().parent.parent / "data" / "private_cots_overrides.json"

CSV_COLUMNS = [
    "id", "name", "name_zh", "vendor", "datasheet_source", "cad_asset_path", "subsystem", "dim_x_m", "dim_y_m", "dim_z_m",
    "mass_kg", "power_nom_w", "power_peak_w", "heat_dissipation_w",
    "temp_min_c", "temp_max_c", "cost_usd", "lead_time_weeks", "trl",
    "mount_face", "fov_deg", "mission_types", "specs_json",
]


def _spec_from_dict(item: Dict[str, Any]) -> ComponentSpec:
    dims = item.get("dimensions_m")
    if dims is None:
        dims = (float(item["dim_x_m"]), float(item["dim_y_m"]), float(item["dim_z_m"]))
    mtypes = item.get("mission_types", [])
    if isinstance(mtypes, str):
        mtypes = [s.strip() for s in mtypes.split("|") if s.strip()]
    specs = item.get("specs", {})
    if isinstance(specs, str):
        specs = json.loads(specs) if specs.strip() else {}
    comp_id = str(item["id"]).strip()
    cad_path = str(item.get("cad_asset_path", "")).strip()
    if not cad_path:
        default_stl = Path(__file__).resolve().parent.parent / "data" / "cad_models" / f"{comp_id}.stl"
        if default_stl.exists():
            cad_path = f"data/cad_models/{comp_id}.stl"
    return ComponentSpec(
        id=comp_id,
        name=str(item.get("name", comp_id)).strip(),
        name_zh=str(item.get("name_zh", item.get("name", comp_id))).strip(),
        vendor=str(item.get("vendor", "Generic / Custom")).strip() or "Generic / Custom",
        datasheet_source=str(item.get("datasheet_source", "User / Private Catalog")).strip() or "User / Private Catalog",
        cost_note=str(item.get("cost_note", "est_commercial_band")).strip() or "est_commercial_band",
        cad_asset_path=cad_path,
        subsystem=str(item.get("subsystem", "obdh")).strip(),
        dimensions_m=tuple(float(x) for x in dims),  # type: ignore[arg-type]
        mass_kg=float(item["mass_kg"]),
        power_nom_w=float(item.get("power_nom_w", 5.0)),
        power_peak_w=float(item.get("power_peak_w", item.get("power_nom_w", 5.0))),
        heat_dissipation_w=float(item.get("heat_dissipation_w", item.get("power_nom_w", 5.0))),
        temp_min_c=float(item.get("temp_min_c", -20.0)),
        temp_max_c=float(item.get("temp_max_c", 55.0)),
        cost_usd=float(item.get("cost_usd", 50000.0)),
        lead_time_weeks=int(float(item.get("lead_time_weeks", 12))),
        trl=int(float(item.get("trl", 9))),
        mount_face=str(item.get("mount_face", "internal")).strip() or "internal",
        fov_deg=float(item.get("fov_deg", 0.0)),
        mission_types=list(mtypes),
        specs=dict(specs),
    )


class COTSCatalog:
    """Manages commercial off-the-shelf satellite components with private overrides & CSV import."""

    def __init__(
        self,
        catalog_path: Optional[Path] = None,
        overrides_path: Optional[Path] = None,
    ) -> None:
        self.path = catalog_path or DEFAULT_CATALOG_PATH
        self.overrides_path = overrides_path if overrides_path is not None else (
            DEFAULT_OVERRIDES_PATH if catalog_path is None else catalog_path.parent / "private_cots_overrides.json"
        )
        self.components: List[ComponentSpec] = []
        self._by_id: Dict[str, ComponentSpec] = {}
        self._custom_ids: set[str] = set()
        self.load(self.path)

    def load(self, path: Path) -> None:
        raw = json.loads(path.read_text(encoding="utf-8"))
        self.components = []
        self._by_id = {}
        self._custom_ids = set()
        for item in raw.get("components", []):
            spec = _spec_from_dict(item)
            self.components.append(spec)
            self._by_id[spec.id] = spec

        # Merge persisted enterprise private overrides if present
        if self.overrides_path and self.overrides_path.exists():
            try:
                ov = json.loads(self.overrides_path.read_text(encoding="utf-8"))
                for item in ov.get("components", []):
                    spec = _spec_from_dict(item)
                    self._apply_upsert_in_memory(spec, mark_custom=True)
                for del_id in ov.get("deleted_ids", []):
                    self._apply_delete_in_memory(del_id)
            except Exception:
                pass

    def _apply_upsert_in_memory(self, spec: ComponentSpec, mark_custom: bool = True) -> None:
        if spec.id in self._by_id:
            self.components = [spec if c.id == spec.id else c for c in self.components]
        else:
            self.components.append(spec)
        self._by_id[spec.id] = spec
        if mark_custom:
            self._custom_ids.add(spec.id)

    def _apply_delete_in_memory(self, comp_id: str) -> bool:
        if comp_id not in self._by_id:
            return False
        del self._by_id[comp_id]
        self.components = [c for c in self.components if c.id != comp_id]
        self._custom_ids.discard(comp_id)
        return True

    def _save_overrides(self, deleted_ids: Optional[List[str]] = None) -> None:
        if not self.overrides_path:
            return
        existing_del: List[str] = []
        if self.overrides_path.exists():
            try:
                existing_del = list(json.loads(self.overrides_path.read_text(encoding="utf-8")).get("deleted_ids", []))
            except Exception:
                existing_del = []
        if deleted_ids:
            for d in deleted_ids:
                if d not in existing_del:
                    existing_del.append(d)
        # Remove any re-added id from deleted_ids
        existing_del = [d for d in existing_del if d not in self._by_id]
        payload = {
            "components": [self._by_id[cid].to_dict() for cid in sorted(self._custom_ids) if cid in self._by_id],
            "deleted_ids": existing_del,
        }
        self.overrides_path.parent.mkdir(parents=True, exist_ok=True)
        self.overrides_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")

    def upsert_component(self, data: Dict[str, Any], persist: bool = True) -> ComponentSpec:
        spec = _spec_from_dict(data)
        self._apply_upsert_in_memory(spec, mark_custom=True)
        if persist:
            self._save_overrides()
        return spec

    def delete_component(self, comp_id: str, persist: bool = True) -> bool:
        removed = self._apply_delete_in_memory(comp_id)
        if removed and persist:
            self._save_overrides(deleted_ids=[comp_id])
        return removed

    def attach_cad_asset(self, comp_id: str, rel_asset_path: str, persist: bool = True) -> ComponentSpec:
        spec = self._by_id[comp_id]
        updated = _spec_from_dict({**spec.to_dict(), "cad_asset_path": rel_asset_path})
        self._apply_upsert_in_memory(updated, mark_custom=True)
        if persist:
            self._save_overrides()
        return updated

    def export_csv(self) -> bytes:
        buf = io.StringIO()
        writer = csv.writer(buf)
        writer.writerow(CSV_COLUMNS)
        for c in self.components:
            writer.writerow([
                c.id, c.name, c.name_zh, c.vendor, c.datasheet_source, c.cad_asset_path, c.subsystem,
                c.dimensions_m[0], c.dimensions_m[1], c.dimensions_m[2],
                c.mass_kg, c.power_nom_w, c.power_peak_w, c.heat_dissipation_w,
                c.temp_min_c, c.temp_max_c, c.cost_usd, c.lead_time_weeks, c.trl,
                c.mount_face, c.fov_deg, "|".join(c.mission_types),
                json.dumps(c.specs, ensure_ascii=False),
            ])
        return buf.getvalue().encode("utf-8-sig")

    def import_csv(self, csv_text: str, persist: bool = True) -> Tuple[int, List[str]]:
        """Bulk import COTS hardware rows from CSV text (UTF-8 / UTF-8-SIG)."""
        cleaned = csv_text.lstrip("\ufeff")
        reader = csv.DictReader(io.StringIO(cleaned))
        imported = 0
        errors: List[str] = []
        for row_idx, row in enumerate(reader, start=2):
            try:
                if not row.get("id"):
                    continue
                payload = dict(row)
                payload["specs"] = row.get("specs_json", "{}")
                self.upsert_component(payload, persist=False)
                imported += 1
            except Exception as exc:
                errors.append(f"Row {row_idx}: {exc}")
        if imported > 0 and persist:
            self._save_overrides()
        return imported, errors

    def get(self, comp_id: str) -> ComponentSpec:
        return self._by_id[comp_id]

    def by_subsystem(self, subsystem: str) -> List[ComponentSpec]:
        return [c for c in self.components if c.subsystem == subsystem]

    @staticmethod
    def _infer_bus_class(req: MissionRequirements) -> str:
        """Infer spacecraft bus scale strictly from mission RFP mass-class envelope."""
        if req.max_wet_mass_kg <= 30.0 and not req.sample_return and req.mission_type != "sar":
            return "cubesat"
        if req.max_wet_mass_kg >= 350.0 and not req.sample_return:
            return "smallsat"
        return "microsat"

    @staticmethod
    def _filter_bus_class(candidates: List[ComponentSpec], bus_class: str) -> List[ComponentSpec]:
        if bus_class == "cubesat":
            matched = [c for c in candidates if str(c.specs.get("bus_class", "microsat")) == "cubesat"]
        elif bus_class == "smallsat":
            matched = [c for c in candidates if str(c.specs.get("bus_class", "microsat")) == "smallsat"]
        else:
            matched = [c for c in candidates if str(c.specs.get("bus_class", "microsat")) == "microsat"]
        return matched or candidates

    def find_alternatives(self, comp_id: str, limit: int = 5) -> List[Dict[str, Any]]:
        """Rank compatible second-source / alternative COTS units in the same subsystem & class."""
        if comp_id not in self._by_id:
            return []
        ref = self._by_id[comp_id]
        ref_cls = str(ref.specs.get("bus_class", "microsat"))
        ref_mtypes = set(ref.mission_types)
        alts: List[Dict[str, Any]] = []
        for c in self.by_subsystem(ref.subsystem):
            if c.id == ref.id:
                continue
            if ref_mtypes and c.mission_types and not (ref_mtypes & set(c.mission_types)):
                continue
            c_cls = str(c.specs.get("bus_class", "microsat"))
            d_mass = round(c.mass_kg - ref.mass_kg, 3)
            d_pwr = round(c.power_nom_w - ref.power_nom_w, 2)
            d_cost = round(c.cost_usd - ref.cost_usd, 0)
            d_lead = int(c.lead_time_weeks - ref.lead_time_weeks)
            tags: List[str] = []
            if d_mass < -0.05:
                tags.append("lighter")
            if d_cost < -1000:
                tags.append("lower_cost")
            if d_lead < 0:
                tags.append("faster_lead")
            if c.trl >= 9:
                tags.append("flight_proven_trl9")
            if not tags:
                tags.append("second_source")
            # Score: prioritize same bus_class, flight heritage (TRL), mass/cost savings, and lead time
            score = (
                (40.0 if c_cls == ref_cls else 0.0)
                + c.trl * 5.0
                - (d_mass / max(0.5, ref.mass_kg)) * 12.0
                - (d_cost / max(10000.0, ref.cost_usd)) * 10.0
                - d_lead * 0.4
            )
            alts.append({
                "id": c.id,
                "name": c.name,
                "name_zh": c.name_zh,
                "vendor": c.vendor,
                "bus_class": c_cls,
                "mass_kg": c.mass_kg,
                "power_nom_w": c.power_nom_w,
                "cost_usd": c.cost_usd,
                "lead_time_weeks": c.lead_time_weeks,
                "trl": c.trl,
                "delta_mass_kg": d_mass,
                "delta_power_w": d_pwr,
                "delta_cost_usd": d_cost,
                "delta_lead_weeks": d_lead,
                "tags": tags,
                "compatibility_score": round(score, 1),
                "datasheet_source": c.datasheet_source,
            })
        alts.sort(key=lambda x: (-x["compatibility_score"], x["cost_usd"]))
        return alts[:limit]

    def _pick_best(self, candidates: List[ComponentSpec], goal: str, prefer_oem: bool = False) -> ComponentSpec:
        pool = candidates
        if prefer_oem:
            oem_pool = [c for c in candidates if bool(c.specs.get("oem_cad_verified", False))]
            if oem_pool:
                pool = oem_pool
        if goal == "min_cost":
            return min(pool, key=lambda c: c.cost_usd)
        if goal == "min_mass":
            return min(pool, key=lambda c: c.mass_kg)
        return pool[0]

    def select_bom(self, req: MissionRequirements) -> List[ComponentSpec]:
        """Select a physically consistent, scale-aware COTS BOM tailored to mission & optimization goal."""
        selected: List[ComponentSpec] = []
        mname_low = (req.mission_name or "").lower()
        prefer_oem = any(k in mname_low for k in ("oresat", "pycubed", "opensource", "open-source", "oem"))
        bus_class = self._infer_bus_class(req)

        def sub_pool(sub: str) -> List[ComponentSpec]:
            return self._filter_bus_class(self.by_subsystem(sub), bus_class)

        # 1. Payload selection (supports custom imported payloads matching mission_type)
        payloads = [
            c for c in sub_pool("payload")
            if not c.mission_types or req.mission_type in c.mission_types
        ]
        if not payloads:
            payloads = [
                c for c in self.by_subsystem("payload")
                if not c.mission_types or req.mission_type in c.mission_types
            ] or self.by_subsystem("payload")

        if req.mission_type == "eo_optical":
            if prefer_oem:
                payload = self._pick_best(payloads, req.optimization_goal, prefer_oem=True)
            elif bus_class != "microsat":
                payload = self._pick_best(payloads, req.optimization_goal)
            elif req.target_resolution_m <= 1.2:
                high_res = [p for p in payloads if float(p.specs.get("gsd_at_500km_m", 1.0)) <= 1.2]
                payload = self._pick_best(high_res or payloads, req.optimization_goal)
            else:
                mid_res = [p for p in payloads if float(p.specs.get("gsd_at_500km_m", 1.5)) >= 1.2]
                payload = self._pick_best(mid_res or payloads, req.optimization_goal)
        elif req.mission_type == "sar":
            payload = self._pick_best(payloads, req.optimization_goal, prefer_oem=prefer_oem)
        elif req.mission_type == "comms":
            payload = self._pick_best(payloads, req.optimization_goal, prefer_oem=prefer_oem)
        elif req.mission_type == "bio_science":
            if req.sample_return:
                ret_caps = [p for p in payloads if bool(p.specs.get("reentry_capable", False))]
                payload = self._pick_best(ret_caps or payloads, req.optimization_goal, prefer_oem=prefer_oem)
            else:
                orb_labs = [p for p in payloads if not bool(p.specs.get("reentry_capable", False))]
                payload = self._pick_best(orb_labs or payloads, req.optimization_goal, prefer_oem=prefer_oem)
        else:
            payload = self._pick_best(payloads, req.optimization_goal, prefer_oem=prefer_oem)
        selected.append(payload)

        # 2. OBC / On-board AI selection
        obcs = sub_pool("obdh")
        if bus_class == "microsat" and (req.onboard_ai or req.mission_type in ("sar", "comms", "bio_science")):
            ai_obcs = [c for c in obcs if float(c.specs.get("tops", 0)) > 0]
            selected.append(self._pick_best(ai_obcs or obcs, req.optimization_goal, prefer_oem=prefer_oem))
        else:
            selected.append(self._pick_best(obcs, req.optimization_goal, prefer_oem=prefer_oem))

        # 3. ADCS (Reaction Wheels + Star Tracker)
        # Space biology missions prioritize low-microvibration micro wheels (RWP100) to protect micro-g quality!
        rws = sub_pool("adcs")
        if bus_class == "microsat" and req.mission_type == "bio_science":
            low_vib = [c for c in rws if float(c.specs.get("momentum_nms", 0.5)) <= 0.25]
            selected.append(self._pick_best(low_vib or rws, req.optimization_goal, prefer_oem=prefer_oem))
        elif bus_class == "microsat":
            high_agility = payload.mass_kg >= 18.0 or req.target_resolution_m <= 1.5
            if high_agility:
                strong_rws = [c for c in rws if float(c.specs.get("momentum_nms", 0.5)) >= 0.4]
                selected.append(self._pick_best(strong_rws or rws, req.optimization_goal, prefer_oem=prefer_oem))
            else:
                selected.append(self._pick_best(rws, req.optimization_goal, prefer_oem=prefer_oem))
        else:
            selected.append(self._pick_best(rws, req.optimization_goal, prefer_oem=prefer_oem))
        sensors = sub_pool("adcs_sensor")
        if sensors:
            selected.append(self._pick_best(sensors, req.optimization_goal, prefer_oem=prefer_oem))

        # 4. EPS PCDU & Battery sizing
        pcdus = sub_pool("eps")
        if pcdus:
            selected.append(self._pick_best(pcdus, req.optimization_goal, prefer_oem=prefer_oem))
        bats = sub_pool("battery")
        est_load = payload.power_nom_w + 45.0
        if bats:
            if bus_class == "microsat" and (est_load >= 75.0 or req.mission_type in ("sar", "comms") or req.lifetime_years >= 5.0):
                big_bats = [b for b in bats if float(b.specs.get("capacity_wh", 0)) >= 900.0]
                selected.append(self._pick_best(big_bats or bats, req.optimization_goal, prefer_oem=prefer_oem))
            else:
                selected.append(self._pick_best(bats, req.optimization_goal, prefer_oem=prefer_oem))

        # 5. Communications: EO/SAR missions need high-speed X-band downlink;
        # Ka-band broadband comms missions already carry their own primary comms payload.
        comms = sub_pool("comms")
        if comms and req.mission_type != "comms":
            pl_rate = float(payload.specs.get("data_rate_mbps", 200.0))
            if bus_class == "microsat" and pl_rate >= 250.0:
                hi_rate = [c for c in comms if float(c.specs.get("max_rate_mbps", 0)) >= 300.0]
                selected.append(self._pick_best(hi_rate or comms, req.optimization_goal, prefer_oem=prefer_oem))
            else:
                selected.append(self._pick_best(comms, req.optimization_goal, prefer_oem=prefer_oem))
        ttcs = sub_pool("ttc")
        if ttcs:
            selected.append(self._pick_best(ttcs, req.optimization_goal, prefer_oem=prefer_oem))

        # 6. Propulsion
        # Returnable capsules require high-thrust chemical retro-burn for targeted atmospheric re-entry!
        props = sub_pool("propulsion")
        if props:
            if req.sample_return:
                chem = [p for p in props if float(p.specs.get("thrust_mn", 0)) >= 500.0]
                selected.append(self._pick_best(chem or props, req.optimization_goal, prefer_oem=prefer_oem))
            elif bus_class == "microsat" and req.lifetime_years >= 4.0 and req.optimization_goal != "min_cost":
                elec = [p for p in props if float(p.specs.get("isp_s", 0)) >= 800.0]
                selected.append(self._pick_best(elec or props, req.optimization_goal, prefer_oem=prefer_oem))
            else:
                selected.append(self._pick_best(props, req.optimization_goal, prefer_oem=prefer_oem))

        # 7. Apply explicit user/Copilot COTS component overrides (subsystem -> component_id)
        if req.component_overrides:
            overridden: List[ComponentSpec] = []
            used_subs = set()
            for c in selected:
                ov_id = req.component_overrides.get(c.subsystem)
                if ov_id and ov_id in self._by_id:
                    overridden.append(self._by_id[ov_id])
                else:
                    overridden.append(c)
                used_subs.add(c.subsystem)
            for sub, ov_id in req.component_overrides.items():
                if sub not in used_subs and ov_id in self._by_id:
                    overridden.append(self._by_id[ov_id])
            selected = overridden

        return selected
