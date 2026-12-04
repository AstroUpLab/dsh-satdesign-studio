"""End-to-End Satellite Rapid Design & AI4S MDO Pipeline."""

from __future__ import annotations

import datetime as dt
import uuid
from typing import List, Optional

from .catalog import COTSCatalog
from .copilot import generate_engineering_review_notes, parse_natural_language_prompt
from .layout import optimize_pareto_layouts
from .mdo import run_coupled_mdo
from .orbit import analyze_orbit
from .schema import MissionRequirements, SatelliteDesignResult


def run_design_pipeline(
    requirements: Optional[MissionRequirements] = None,
    prompt: Optional[str] = None,
    catalog: Optional[COTSCatalog] = None,
    seed: int = 42,
) -> SatelliteDesignResult:
    """Execute full Phase A-B design flow: Requirements -> BOM -> Orbit -> MDO -> AI4S Layout -> Gate."""
    cat = catalog or COTSCatalog()
    parse_notes: List[str] = []

    if prompt:
        req, parse_notes = parse_natural_language_prompt(prompt, base=requirements)
    else:
        req = requirements or MissionRequirements()

    # 1. Orbit Discipline
    orbit = analyze_orbit(req)

    # 2. COTS BOM Selection
    components = cat.select_bom(req)

    # 3. Coupled Multidisciplinary Sizing (Orbit-Power-Link-Propulsion-Structure-Cost)
    budgets = run_coupled_mdo(req, orbit, components)

    # 4. AI4S Thermal Surrogate + Human-in-the-Loop Multi-Objective 3D Layout Optimization
    candidates, rec_idx = optimize_pareto_layouts(
        req=req,
        orbit=orbit,
        components=components,
        budgets=budgets,
        seed=seed,
    )

    rec = candidates[rec_idx]
    warnings: List[str] = []
    if not budgets.mass_pass:
        warnings.append(f"湿重 {budgets.wet_mass_kg} kg 超出目标上限 {req.max_wet_mass_kg} kg")
    if not budgets.power_pass:
        warnings.append(f"蓄电池放电深度 {budgets.battery_dod_pct}% 超出安全上限")
    if not budgets.link_pass:
        warnings.append(f"数传链路余量 ({budgets.link_margin_db} dB) 或日下行容量不足")
    if not budgets.structure_pass:
        warnings.append(f"估算一阶基频 {budgets.est_first_mode_hz} Hz 低于 40 Hz 发射要求")
    if not budgets.budget_pass:
        warnings.append(f"预估总成本 ${budgets.total_satellite_cost_usd:,.0f} 超出预算上限")
    if not rec.collision_free:
        warnings.append(f"布局存在几何干涉 ({rec.overlap_volume_cm3:.2f} cm³)")
    if not rec.thermal_report.verification_gate_passed:
        warnings.append(f"热控高保真门控未通过（最小裕度 {rec.thermal_report.min_margin_c:.1f}°C）")

    overall_passed = (
        budgets.mass_pass
        and budgets.power_pass
        and budgets.link_pass
        and budgets.structure_pass
        and budgets.budget_pass
        and rec.collision_free
        and rec.thermal_report.verification_gate_passed
    )

    result = SatelliteDesignResult(
        design_id=f"SAT-{uuid.uuid4().hex[:8].upper()}",
        timestamp_utc=dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        requirements=req,
        orbit=orbit,
        selected_components=components,
        budgets=budgets,
        pareto_candidates=candidates,
        recommended_index=rec_idx,
        overall_passed=overall_passed,
        warnings=warnings,
        copilot_notes=parse_notes,
    )
    result.copilot_notes.extend(generate_engineering_review_notes(result))
    return result
