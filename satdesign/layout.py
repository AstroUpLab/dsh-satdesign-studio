"""Human-in-the-Loop 3D Internal Layout Optimizer (Multi-Objective + AI4S Thermal Coupling).

Produces Pareto-optimal 3D spacecraft layouts obeying:
- User-pinned component locks (Human-in-the-loop engineering workflow)
- Zero 3D overlap with assembly/harness clearance margin
- Mounting face / FOV hard constraints (+Z nadir payload, -Z propulsion, -Y star tracker, radiator decks)
- Center of Mass (CoM) alignment & Moments of Inertia (MoI) balance
- Thermal dispersion & AI4S surrogate hot-margin optimization
"""

from __future__ import annotations

import math
import random
from typing import Dict, List, Optional, Sequence, Tuple

from .schema import (
    ComponentSpec,
    LayoutCandidate,
    MissionRequirements,
    OrbitSummary,
    PlacedComponent,
    SubsystemBudgets,
)
from .thermal import AI4SThermalSurrogate, verify_thermal_with_gate

CLEARANCE_M = 0.012  # 12 mm assembly & harness clearance gap
MID_DECK_THICKNESS_M = 0.012  # 12 mm solid aluminum honeycomb mid-avionics deck
TIER0_SUBSYSTEMS = ("propulsion", "battery", "adcs")


def _inner_cavity(bus_dims: Tuple[float, float, float], wall_t: float) -> Tuple[float, float, float]:
    return (
        max(0.08, bus_dims[0] - 2.0 * wall_t),
        max(0.08, bus_dims[1] - 2.0 * wall_t),
        max(0.08, bus_dims[2] - 2.0 * wall_t),
    )


def compute_mid_deck_z(
    components: Sequence[ComponentSpec],
    bus_dims: Tuple[float, float, float],
    wall_t: float,
) -> Optional[float]:
    """Compute exact Z center (m) of the solid aluminum honeycomb Mid-Avionics Deck (Single Source of Truth).

    Returns None for single-deck flat-pack service buses (e.g. under +Z_EXTERNAL re-entry capsules
    or buses shorter than 420 mm), where all internal avionics bolt directly onto the -Z main deck.
    """
    has_ext_top = any(c.mount_face == "+Z_EXTERNAL" for c in components)
    if has_ext_top or bus_dims[2] < 0.42:
        return None
    cavity = _inner_cavity(bus_dims, wall_t)
    hz = cavity[2] * 0.5
    edge_gap = 0.004
    tier0 = [c for c in components if c.subsystem in TIER0_SUBSYSTEMS and c.mount_face != "+Z_EXTERNAL"]
    tier1 = [c for c in components if c.subsystem not in TIER0_SUBSYSTEMS and c.mount_face != "+Z_EXTERNAL"]
    if not tier0 or not tier1:
        return None
    bot_max_z = max(c.dimensions_m[2] for c in tier0)
    top_max_z = max(c.dimensions_m[2] for c in tier1)
    # Place mid-deck cleanly above tallest Tier-0 unit (propulsion/battery/RW)
    z_min_deck = -hz + edge_gap + bot_max_z + 0.012 + MID_DECK_THICKNESS_M * 0.5
    # And cleanly below the lowest point of the tallest Tier-1/Payload unit
    z_max_deck = hz - edge_gap - top_max_z - 0.008 - MID_DECK_THICKNESS_M * 0.5
    if z_min_deck > z_max_deck + 0.006:
        # Fallback if a custom payload is unusually tall: place cleanly above Tier-0
        z_mid = z_min_deck
    else:
        z_mid = 0.5 * (z_min_deck + z_max_deck)
    # Snap mid-deck elevation to clean 2 mm structural grid
    return round(round(z_mid / 0.002) * 0.002, 4)


def _snap_grid(val: float, lo: float, hi: float, step: float = 0.010) -> float:
    snapped = round(val / step) * step
    return max(lo, min(hi, snapped))


def _clamp_center(
    center: Tuple[float, float, float],
    dims: Tuple[float, float, float],
    cavity: Tuple[float, float, float],
    mount_face: str,
    subsystem: str = "",
    free_move: bool = False,
    bus_dims: Optional[Tuple[float, float, float]] = None,
    mid_deck_z: Optional[float] = None,
) -> Tuple[float, float, float]:
    """Clamp component onto a real structural honeycomb deck & orthogonal fastener grid (zero floating parts!)."""
    hx, hy, hz = cavity[0] / 2.0, cavity[1] / 2.0, cavity[2] / 2.0
    dx, dy, dz = dims[0] / 2.0, dims[1] / 2.0, dims[2] / 2.0
    edge_gap = 0.004

    # Externally top-mounted separable payload (e.g., Varda/Shijian-19 re-entry capsule):
    # Physically bolted ON TOP of the +Z outer structural deck (Single Source of Truth across ALL views!)
    if mount_face == "+Z_EXTERNAL" and not free_move:
        bus_hz = (bus_dims[2] * 0.5) if bus_dims else (hz + 0.015)
        lim = 0.015  # Centered cleanly over the +Z titanium separation clampband ring
        x = _snap_grid(max(-lim, min(lim, center[0])), -lim, lim, step=0.005)
        y = _snap_grid(max(-lim, min(lim, center[1])), -lim, lim, step=0.005)
        z = bus_hz + dz + 0.006
        return (x, y, z)

    x_lo, x_hi = -hx + dx + edge_gap, hx - dx - edge_gap
    y_lo, y_hi = -hy + dy + edge_gap, hy - dy - edge_gap
    z_lo, z_hi = -hz + dz + edge_gap, hz - dz - edge_gap

    x = max(x_lo, min(x_hi, center[0])) if x_lo <= x_hi else 0.0
    y = max(y_lo, min(y_hi, center[1])) if y_lo <= y_hi else 0.0
    z = max(z_lo, min(z_hi, center[2])) if z_lo <= z_hi else 0.0

    if free_move:
        return (x, y, z)

    # 1. Strict Tiered Honeycomb-Deck Z-Locking (NEVER float at arbitrary mid-air Z elevations!)
    if mount_face == "+Z":
        # Top payload bay: bolted cleanly to the +Z top optical/payload deck
        z = z_hi
    elif mount_face == "-Z" or subsystem in TIER0_SUBSYSTEMS or mid_deck_z is None:
        # Tier 0 (-Z Bottom Propulsion & Power Deck) OR single-deck flat-pack service bus:
        # Flat base strictly bolted onto the -Z honeycomb structural floor!
        z = z_lo
    else:
        # Tier 1 (Mid Avionics Honeycomb Deck):
        # Flat base strictly bolted onto the top surface of the solid 12 mm aluminum honeycomb mid-deck!
        z_mid_mount = mid_deck_z + MID_DECK_THICKNESS_M * 0.5 + 0.002 + dz
        z = max(z_lo, min(z_hi, z_mid_mount))

    # 2. Lateral wall / aperture / radiator thermal-conduction mounting + 10 mm orthogonal grid alignment
    if mount_face == "-Y":
        y = y_lo
        x = _snap_grid(x, x_lo, x_hi) if x_lo <= x_hi else 0.0
    elif mount_face == "+Y":
        y = y_hi
        x = _snap_grid(x, x_lo, x_hi) if x_lo <= x_hi else 0.0
    elif mount_face == "+X":
        x = x_hi
        y = _snap_grid(y, y_lo, y_hi) if y_lo <= y_hi else 0.0
    elif mount_face == "-X":
        x = x_lo
        y = _snap_grid(y, y_lo, y_hi) if y_lo <= y_hi else 0.0
    elif mount_face == "radiator":
        # Snap flush to nearest of the 3 side OSR radiator walls (+X, -X, +Y) while staying bolted flat on its deck!
        candidates = [
            (abs(x_hi - x), (x_hi, _snap_grid(y, y_lo, y_hi) if y_lo <= y_hi else 0.0)),
            (abs(x - x_lo), (x_lo, _snap_grid(y, y_lo, y_hi) if y_lo <= y_hi else 0.0)),
            (abs(y_hi - y), (_snap_grid(x, x_lo, x_hi) if x_lo <= x_hi else 0.0, y_hi)),
        ]
        x, y = min(candidates, key=lambda item: item[0])[1]
    else:
        # Snap flat deck-mounted components cleanly onto a 10 mm orthogonal structural fastener grid
        x = _snap_grid(x, x_lo, x_hi) if x_lo <= x_hi else 0.0
        y = _snap_grid(y, y_lo, y_hi) if y_lo <= y_hi else 0.0

    # 3. Propulsion thrust-vector-through-CoM alignment (prevent wheel saturation during burns)
    if subsystem == "propulsion":
        lim = 0.035  # <= 35 mm from spacecraft Z centerline
        x = max(max(x_lo, -lim), min(min(x_hi, lim), x))
        y = max(max(y_lo, -lim), min(min(y_hi, lim), y))

    return (x, y, z)


def _pair_overlap_volume(a: PlacedComponent, b: PlacedComponent, gap: float = CLEARANCE_M) -> float:
    """Compute 3D bounding-box overlap volume (m^3) including clearance gap."""
    (ax0, ax1), (ay0, ay1), (az0, az1) = a.bounds
    (bx0, bx1), (by0, by1), (bz0, bz1) = b.bounds
    ox = max(0.0, min(ax1 + gap * 0.5, bx1 + gap * 0.5) - max(ax0 - gap * 0.5, bx0 - gap * 0.5))
    oy = max(0.0, min(ay1 + gap * 0.5, by1 + gap * 0.5) - max(ay0 - gap * 0.5, by0 - gap * 0.5))
    oz = max(0.0, min(az1 + gap * 0.5, bz1 + gap * 0.5) - max(az0 - gap * 0.5, bz0 - gap * 0.5))
    return ox * oy * oz


def total_overlap_volume_m3(placements: Sequence[PlacedComponent], gap: float = CLEARANCE_M) -> float:
    vol = 0.0
    n = len(placements)
    for i in range(n):
        for j in range(i + 1, n):
            vol += _pair_overlap_volume(placements[i], placements[j], gap=gap)
    return vol


def compute_mass_properties(
    placements: Sequence[PlacedComponent],
    bus_dims: Tuple[float, float, float],
    structure_mass_kg: float,
) -> Tuple[Tuple[float, float, float], Tuple[float, float, float], Tuple[float, float, float]]:
    """Compute exact Center of Mass (m) and 3x3 Inertia Tensor (diagonal + off-diagonal products)."""
    # Structural hollow box approximated as centered at (0,0,0)
    total_m = structure_mass_kg + sum(p.spec.mass_kg for p in placements)
    cx = sum(p.spec.mass_kg * p.center_m[0] for p in placements) / max(1e-6, total_m)
    cy = sum(p.spec.mass_kg * p.center_m[1] for p in placements) / max(1e-6, total_m)
    cz = sum(p.spec.mass_kg * p.center_m[2] for p in placements) / max(1e-6, total_m)

    # Hollow rectangular bus inertia around (0,0,0) shifted to CoM
    lx, ly, lz = bus_dims
    ixx_s = structure_mass_kg * (ly ** 2 + lz ** 2) / 6.0
    iyy_s = structure_mass_kg * (lx ** 2 + lz ** 2) / 6.0
    izz_s = structure_mass_kg * (lx ** 2 + ly ** 2) / 6.0

    ixx = ixx_s + structure_mass_kg * (cy ** 2 + cz ** 2)
    iyy = iyy_s + structure_mass_kg * (cx ** 2 + cz ** 2)
    izz = izz_s + structure_mass_kg * (cx ** 2 + cy ** 2)
    ixy = -structure_mass_kg * (cx * cy)
    ixz = -structure_mass_kg * (cx * cz)
    iyz = -structure_mass_kg * (cy * cz)

    for p in placements:
        m = p.spec.mass_kg
        dx, dy, dz = p.effective_dims
        rx = p.center_m[0] - cx
        ry = p.center_m[1] - cy
        rz = p.center_m[2] - cz

        # Solid box principal inertia + parallel axis theorem
        ixx += m * ((dy ** 2 + dz ** 2) / 12.0 + ry ** 2 + rz ** 2)
        iyy += m * ((dx ** 2 + dz ** 2) / 12.0 + rx ** 2 + rz ** 2)
        izz += m * ((dx ** 2 + dy ** 2) / 12.0 + rx ** 2 + ry ** 2)
        ixy -= m * rx * ry
        ixz -= m * rx * rz
        iyz -= m * ry * rz

    return (cx, cy, cz), (ixx, iyy, izz), (ixy, ixz, iyz)


def estimate_harness_length_m(placements: Sequence[PlacedComponent]) -> float:
    """Estimate internal power + data harness routing length using Manhattan distance from PCDU & OBC."""
    pcdu = next((p for p in placements if p.spec.subsystem == "eps"), placements[0])
    obc = next((p for p in placements if p.spec.subsystem == "obdh"), placements[0])
    length = 0.0
    for p in placements:
        if p.spec.id != pcdu.spec.id:
            length += (
                abs(p.center_m[0] - pcdu.center_m[0])
                + abs(p.center_m[1] - pcdu.center_m[1])
                + abs(p.center_m[2] - pcdu.center_m[2])
            )
        if p.spec.id != obc.spec.id:
            length += 0.6 * (
                abs(p.center_m[0] - obc.center_m[0])
                + abs(p.center_m[1] - obc.center_m[1])
                + abs(p.center_m[2] - obc.center_m[2])
            )
    return length * 1.15  # 15% bend/routing slack


def _thermal_dispersion_metric(placements: Sequence[PlacedComponent], cavity: Tuple[float, float, float]) -> float:
    """Higher score = better heat spreading + high-heat units close to radiator panels (+X/-X/+Y)."""
    hx, hy, _ = cavity[0] / 2.0, cavity[1] / 2.0, cavity[2] / 2.0
    penalty = 0.0
    for i, a in enumerate(placements):
        if a.spec.heat_dissipation_w >= 18.0:
            (x0, x1), (y0, y1), _ = a.bounds
            d_rad = min(max(0.0, hx - x1), max(0.0, x0 + hx), max(0.0, hy - y1))
            penalty += (a.spec.heat_dissipation_w / 30.0) * d_rad * 2.5
        for j in range(i + 1, len(placements)):
            b = placements[j]
            q_prod = (a.spec.heat_dissipation_w * b.spec.heat_dissipation_w) / 900.0
            if q_prod > 0.15:
                dist = math.sqrt(
                    (a.center_m[0] - b.center_m[0]) ** 2
                    + (a.center_m[1] - b.center_m[1]) ** 2
                    + (a.center_m[2] - b.center_m[2]) ** 2
                )
                penalty += q_prod / max(0.12, dist)
    return 1.0 / (1.0 + 0.12 * penalty)


def _generate_seed_layout(
    components: Sequence[ComponentSpec],
    bus_dims: Tuple[float, float, float],
    wall_t: float,
    pinned: Dict[str, Tuple[float, float, float]],
    rng: random.Random,
    mid_deck_z: Optional[float] = None,
) -> List[PlacedComponent]:
    """Deterministic-first 2D deck-grid greedy packer honoring pinned locks & tiered honeycomb decks."""
    cavity = _inner_cavity(bus_dims, wall_t)
    hx, hy, hz = cavity[0] / 2.0, cavity[1] / 2.0, cavity[2] / 2.0
    if mid_deck_z is None:
        mid_deck_z = compute_mid_deck_z(components, bus_dims, wall_t)

    # Place pinned, propulsion (-Z), top payload (+Z), and largest boxes first on their respective decks
    ordered = sorted(
        components,
        key=lambda c: (
            0 if c.id in pinned else 1,
            0 if c.mount_face in ("+Z_EXTERNAL", "+Z", "-Z", "-Y") else 1,
            -(c.dimensions_m[0] * c.dimensions_m[1]),
        ),
    )

    placed: List[PlacedComponent] = []
    for spec in ordered:
        if spec.id in pinned:
            c_pos = _clamp_center(pinned[spec.id], spec.dimensions_m, cavity, "internal", free_move=True)
            placed.append(PlacedComponent(spec=spec, center_m=c_pos, pinned=True))
            continue

        best_candidate = None
        best_cost = 1e18
        for attempt in range(110):
            ori = (0, 1, 2)
            if spec.mount_face in ("internal", "radiator") and attempt % 2 == 1:
                ori = (1, 0, 2)
            eff_dims = (spec.dimensions_m[ori[0]], spec.dimensions_m[ori[1]], spec.dimensions_m[ori[2]])

            if attempt == 0 and spec.mount_face in ("+Z", "+Z_EXTERNAL"):
                raw = (0.0, 0.0, hz)
            elif attempt == 0 and spec.mount_face == "-Z":
                raw = (0.0, 0.0, -hz)
            elif spec.mount_face == "radiator" and attempt < 40:
                side = rng.choice(["+X", "-X", "+Y"])
                rx = hx if side == "+X" else (-hx if side == "-X" else rng.uniform(-hx, hx))
                ry = hy if side == "+Y" else rng.uniform(-hy, hy)
                raw = (rx, ry, 0.0)
            else:
                raw = (rng.uniform(-hx, hx), rng.uniform(-hy, hy), 0.0)

            pos = _clamp_center(
                raw, eff_dims, cavity, spec.mount_face,
                subsystem=spec.subsystem, bus_dims=bus_dims, mid_deck_z=mid_deck_z,
            )
            cand = PlacedComponent(spec=spec, center_m=pos, orientation=ori, pinned=False)
            ov = sum(_pair_overlap_volume(cand, ex) for ex in placed)
            # Prefer near-center CoM balance when zero overlap
            cost = ov * 1e7 + math.hypot(pos[0], pos[1]) * 0.25
            if cost < best_cost:
                best_cost = cost
                best_candidate = cand
                if ov == 0.0 and attempt >= 10:
                    break
        placed.append(best_candidate)  # type: ignore[arg-type]

    # Preserve original catalog order for clean UI display
    by_id = {p.spec.id: p for p in placed}
    return [by_id[c.id] for c in components]


def _evaluate_objective(
    placements: Sequence[PlacedComponent],
    bus_dims: Tuple[float, float, float],
    cavity: Tuple[float, float, float],
    structure_mass_kg: float,
    surrogate: AI4SThermalSurrogate,
    weights: Dict[str, float],
) -> float:
    """Fast scalarized multi-objective energy function driven by AI4S thermal surrogate."""
    ov_m3 = total_overlap_volume_m3(placements, gap=CLEARANCE_M)
    com, _, prod = compute_mass_properties(placements, bus_dims, structure_mass_kg)
    com_offset_m = math.sqrt(com[0] ** 2 + com[1] ** 2 + com[2] ** 2)
    prod_norm = math.sqrt(prod[0] ** 2 + prod[1] ** 2 + prod[2] ** 2)
    harness_m = estimate_harness_length_m(placements)

    # AI4S thermal surrogate evaluation (sub-millisecond)
    hot_preds = surrogate.predict_hot(placements, bus_dims)
    thermal_penalty = 0.0
    min_hot_margin = 999.0
    for p in placements:
        margin = p.spec.temp_max_c - hot_preds[p.spec.id]
        min_hot_margin = min(min_hot_margin, margin)
        if margin < 8.0:
            thermal_penalty += (8.0 - margin) ** 2
    thermal_cost = thermal_penalty * 0.08 + max(0.0, 20.0 - min_hot_margin) * 0.15

    # Thrust-vector-to-CoM alignment penalty (keeps thruster axis aligned with CoM)
    prop_ecc_m = 0.0
    for p in placements:
        if p.spec.subsystem == "propulsion":
            prop_ecc_m = math.hypot(p.center_m[0] - com[0], p.center_m[1] - com[1])
            break

    # Compactness / low-inertia pull: keep heavy internal units clustered cleanly near center instead of flung to far corners
    avg_radial_m = sum(
        math.hypot(p.center_m[0], p.center_m[1]) for p in placements if p.spec.mount_face == "internal"
    ) / max(1, sum(1 for p in placements if p.spec.mount_face == "internal"))

    # Hard penalty on overlap (5e6 scale forces collision-free layouts)
    return (
        ov_m3 * 5.0e6
        + weights["com"] * (com_offset_m * 18.0)
        + weights["inertia"] * (prod_norm * 4.0)
        + weights["thermal"] * thermal_cost
        + weights["harness"] * (harness_m * 0.35)
        + prop_ecc_m * 16.0
        + avg_radial_m * 2.4
    )


def _optimize_single_objective(
    components: Sequence[ComponentSpec],
    bus_dims: Tuple[float, float, float],
    wall_t: float,
    structure_mass_kg: float,
    pinned: Dict[str, Tuple[float, float, float]],
    surrogate: AI4SThermalSurrogate,
    weights: Dict[str, float],
    seed: int,
    steps: int = 600,
) -> List[PlacedComponent]:
    """Simulated Annealing on 2D Tiered Honeycomb-Deck orthogonal grids."""
    rng = random.Random(seed)
    cavity = _inner_cavity(bus_dims, wall_t)
    mid_deck_z = compute_mid_deck_z(components, bus_dims, wall_t)
    current = _generate_seed_layout(components, bus_dims, wall_t, pinned, rng, mid_deck_z=mid_deck_z)
    cur_cost = _evaluate_objective(current, bus_dims, cavity, structure_mass_kg, surrogate, weights)

    best = [PlacedComponent(p.spec, p.center_m, p.orientation, p.pinned) for p in current]
    best_cost = cur_cost

    movable_indices = [i for i, p in enumerate(current) if not p.pinned]
    if not movable_indices:
        return best

    t_start, t_end = 2.5, 0.015
    for step in range(steps):
        frac = step / max(1, steps - 1)
        temp = t_start * ((t_end / t_start) ** frac)
        idx = rng.choice(movable_indices)
        old = current[idx]

        # Perturb 2D deck coordinates (X, Y); Z stays strictly bolted onto its structural honeycomb deck!
        scale = 0.25 * (1.0 - 0.72 * frac)
        nx = old.center_m[0] + rng.gauss(0.0, scale * cavity[0])
        ny = old.center_m[1] + rng.gauss(0.0, scale * cavity[1])
        nz = old.center_m[2]

        # Occasionally rotate 90 deg in XY plane for deck-mounted boxes
        new_ori = old.orientation
        if old.spec.mount_face in ("internal", "radiator") and rng.random() < 0.16:
            new_ori = (1, 0, 2) if old.orientation == (0, 1, 2) else (0, 1, 2)

        temp_comp = PlacedComponent(old.spec, (nx, ny, nz), new_ori, False)
        clamped = _clamp_center(
            (nx, ny, nz),
            temp_comp.effective_dims,
            cavity,
            old.spec.mount_face,
            subsystem=old.spec.subsystem,
            bus_dims=bus_dims,
            mid_deck_z=mid_deck_z,
        )
        current[idx] = PlacedComponent(old.spec, clamped, new_ori, False)

        new_cost = _evaluate_objective(current, bus_dims, cavity, structure_mass_kg, surrogate, weights)
        delta = new_cost - cur_cost
        if delta < 0.0 or rng.random() < math.exp(-min(40.0, delta / max(1e-6, temp))):
            cur_cost = new_cost
            if new_cost < best_cost:
                best_cost = new_cost
                best = [PlacedComponent(p.spec, p.center_m, p.orientation, p.pinned) for p in current]
        else:
            current[idx] = old

    return best


def optimize_pareto_layouts(
    req: MissionRequirements,
    orbit: OrbitSummary,
    components: Sequence[ComponentSpec],
    budgets: SubsystemBudgets,
    seed: int = 42,
) -> Tuple[List[LayoutCandidate], int]:
    """Train AI4S thermal surrogate online, optimize 3 Pareto candidates, and run Verification Gate."""
    bus_dims = budgets.bus_dims_m
    wall_t = budgets.wall_thickness_m
    cavity = _inner_cavity(bus_dims, wall_t)
    rng = random.Random(seed)

    # Step 1: Generate diverse layout samples & train Physics-Informed AI4S Thermal Surrogate
    train_layouts = [
        _generate_seed_layout(components, bus_dims, wall_t, req.pinned_components, random.Random(seed + k))
        for k in range(18)
    ]
    surrogate = AI4SThermalSurrogate()
    surrogate.fit(train_layouts, bus_dims, orbit)

    # Step 2: Optimize 3 Pareto-front archetypes (Balanced, Thermal-First, CoM/Agility-First)
    archetypes = [
        (
            "pareto_balanced",
            "Balanced MDO",
            "综合均衡方案 (推荐)",
            {"com": 1.0, "inertia": 0.8, "thermal": 1.2, "harness": 0.5},
        ),
        (
            "pareto_thermal",
            "Max Thermal Margin",
            "热裕度最优方案",
            {"com": 0.5, "inertia": 0.4, "thermal": 2.8, "harness": 0.3},
        ),
        (
            "pareto_com",
            "Best CoM & Agility",
            "质心/姿控最优方案",
            {"com": 2.6, "inertia": 2.2, "thermal": 0.7, "harness": 0.8},
        ),
    ]

    candidates: List[LayoutCandidate] = []
    for idx, (cid, label, label_zh, w) in enumerate(archetypes):
        placements = _optimize_single_objective(
            components=components,
            bus_dims=bus_dims,
            wall_t=wall_t,
            structure_mass_kg=budgets.structure_mass_kg,
            pinned=req.pinned_components,
            surrogate=surrogate,
            weights=w,
            seed=seed + 100 * (idx + 1),
            steps=420,
        )

        # Step 3: Mandatory High-Fidelity Thermal Verification Gate + Exact Mass Properties
        thermal_report = verify_thermal_with_gate(placements, bus_dims, orbit, surrogate)
        com, moi, prod = compute_mass_properties(placements, bus_dims, budgets.structure_mass_kg)
        com_offset_mm = math.sqrt(com[0] ** 2 + com[1] ** 2 + com[2] ** 2) * 1000.0
        ov_cm3 = total_overlap_volume_m3(placements, gap=0.0) * 1e6
        harness_m = estimate_harness_length_m(placements)
        disp_score = _thermal_dispersion_metric(placements, cavity)
        collision_free = ov_cm3 < 1e-3

        # Normalized 0..100 engineering quality score
        score = 100.0
        if not collision_free:
            score -= min(40.0, ov_cm3 * 0.5)
        score -= min(22.0, com_offset_mm * 0.22)
        if thermal_report.min_margin_c < 0.0:
            score -= min(35.0, abs(thermal_report.min_margin_c) * 3.0)
        else:
            score += min(8.0, thermal_report.min_margin_c * 0.35)
        score = max(0.0, min(100.0, score))

        candidates.append(LayoutCandidate(
            candidate_id=cid,
            label=label,
            label_zh=label_zh,
            placements=placements,
            com_m=com,
            com_offset_mm=com_offset_mm,
            moi_kg_m2=moi,
            moi_products_kg_m2=prod,
            overlap_volume_cm3=ov_cm3,
            est_harness_length_m=harness_m,
            thermal_dispersion_score=disp_score,
            thermal_report=thermal_report,
            overall_score=score,
            collision_free=collision_free,
        ))

    # Select recommended candidate based on stakeholder optimization_goal
    if req.optimization_goal == "max_thermal_margin":
        rec_idx = max(range(len(candidates)), key=lambda i: candidates[i].thermal_report.min_margin_c)
    else:
        rec_idx = max(range(len(candidates)), key=lambda i: candidates[i].overall_score)

    # Stash trained surrogate on function attribute for zero-overhead reuse during manual fine-tuning
    optimize_pareto_layouts.last_surrogate = surrogate  # type: ignore[attr-defined]
    return candidates, rec_idx
