"""V0.8 Spatial Engineering Engine:
1. 3D FOV Cone Generation & Ray-AABB Occlusion Verification (Nadir Payload & Star Tracker)
2. 3D Obstacle-Avoiding A* Internal Harness Routing (Power Bus + Data Bus)
3. Commercial Launch Vehicle Fairing Fit & Multi-Satellite Stacking Analysis
"""

from __future__ import annotations

import heapq
import math
from typing import Any, Dict, List, Optional, Sequence, Tuple

from .launch_compliance import analyze_launch_compliance
from .schema import LayoutCandidate, PlacedComponent, SatelliteDesignResult

Vec3 = Tuple[float, float, float]
AABB = Tuple[Tuple[float, float], Tuple[float, float], Tuple[float, float]]

# Real public payload-user-guide commercial launcher fairing envelopes (500 km SSO class)
LAUNCH_VEHICLES: List[Dict[str, Any]] = [
    {
        "id": "CZ-2D",
        "name": "长征二号丁 (CZ-2D)",
        "fairing_dia_m": 2.90,
        "fairing_cyl_h_m": 5.20,
        "sso_500km_cap_kg": 1300.0,
        "dedicated_cost_musd": 28.0,
        "notes": "3.35m 整流罩净包络，国内商业遥感主力运载",
    },
    {
        "id": "CZ-6",
        "name": "长征六号 (CZ-6)",
        "fairing_dia_m": 2.60,
        "fairing_cyl_h_m": 4.50,
        "sso_500km_cap_kg": 1080.0,
        "dedicated_cost_musd": 22.0,
        "notes": "2.9m 整流罩净包络，适合中小卫星一箭多星",
    },
    {
        "id": "ZQ-2E",
        "name": "朱雀二号改进型 (ZQ-2E)",
        "fairing_dia_m": 3.00,
        "fairing_cyl_h_m": 5.50,
        "sso_500km_cap_kg": 4000.0,
        "dedicated_cost_musd": 32.0,
        "notes": "液氧甲烷商业中型火箭，3.35m 整流罩",
    },
    {
        "id": "ZQ-3",
        "name": "朱雀三号 (ZQ-3)",
        "fairing_dia_m": 4.50,
        "fairing_cyl_h_m": 7.50,
        "sso_500km_cap_kg": 11000.0,
        "dedicated_cost_musd": 48.0,
        "notes": "5.2m 大整流罩可回收商业重型星座运载",
    },
    {
        "id": "F9-TRANSPORTER",
        "name": "SpaceX Falcon 9 (Transporter)",
        "fairing_dia_m": 4.60,
        "fairing_cyl_h_m": 6.70,
        "sso_500km_cap_kg": 15000.0,
        "dedicated_cost_musd": 67.0,
        "notes": "5.2m 整流罩，支持拼车 ($6k/kg) 或整箭星座组网",
    },
    {
        "id": "CERES-1",
        "name": "谷神星一号 (CERES-1)",
        "fairing_dia_m": 1.38,
        "fairing_cyl_h_m": 2.30,
        "sso_500km_cap_kg": 300.0,
        "dedicated_cost_musd": 7.5,
        "notes": "1.6m 整流罩，适合单星/双星快速补网发射",
    },
]


# ---------------------------------------------------------------------------
# 1. Collision Pair Diagnostics
# ---------------------------------------------------------------------------
def find_collision_pairs(placements: Sequence[PlacedComponent], gap_m: float = 0.0) -> List[Dict[str, Any]]:
    """Return every overlapping component pair with exact overlap volume (cm^3)."""
    pairs: List[Dict[str, Any]] = []
    n = len(placements)
    for i in range(n):
        (ax0, ax1), (ay0, ay1), (az0, az1) = placements[i].bounds
        for j in range(i + 1, n):
            (bx0, bx1), (by0, by1), (bz0, bz1) = placements[j].bounds
            ox = max(0.0, min(ax1 + gap_m * 0.5, bx1 + gap_m * 0.5) - max(ax0 - gap_m * 0.5, bx0 - gap_m * 0.5))
            oy = max(0.0, min(ay1 + gap_m * 0.5, by1 + gap_m * 0.5) - max(ay0 - gap_m * 0.5, by0 - gap_m * 0.5))
            oz = max(0.0, min(az1 + gap_m * 0.5, bz1 + gap_m * 0.5) - max(az0 - gap_m * 0.5, bz0 - gap_m * 0.5))
            vol_cm3 = ox * oy * oz * 1e6
            if vol_cm3 > 1e-3:
                pairs.append({
                    "a_id": placements[i].spec.id,
                    "b_id": placements[j].spec.id,
                    "a_name": placements[i].spec.name_zh,
                    "b_name": placements[j].spec.name_zh,
                    "overlap_cm3": round(vol_cm3, 2),
                })
    return pairs


# ---------------------------------------------------------------------------
# 2. FOV Cone Generation & 3D Ray-AABB Occlusion Check
# ---------------------------------------------------------------------------
def _ray_intersects_aabb(origin: Vec3, direction: Vec3, box: AABB, t_min: float = 0.015, t_max: float = 3.0) -> bool:
    """Slab method 3D ray vs axis-aligned bounding box intersection test."""
    tmin, tmax = t_min, t_max
    for axis in range(3):
        o = origin[axis]
        d = direction[axis]
        b0, b1 = box[axis]
        if abs(d) < 1e-9:
            if o < b0 or o > b1:
                return False
        else:
            inv_d = 1.0 / d
            t0 = (b0 - o) * inv_d
            t1 = (b1 - o) * inv_d
            if t0 > t1:
                t0, t1 = t1, t0
            tmin = max(tmin, t0)
            tmax = min(tmax, t1)
            if tmax < tmin:
                return False
    return True


def _solar_wing_aabbs(bus_dims: Vec3, solar_area_m2: float) -> List[Tuple[str, AABB]]:
    lx, _, lz = bus_dims
    wing_area = solar_area_m2 / 2.0
    wing_w = min(1.0, max(0.45, lz * 0.92))
    wing_l = max(0.55, wing_area / wing_w)
    px_cx = lx / 2.0 + 0.08 + wing_l / 2.0
    return [
        ("SOLAR_WING_+X", ((px_cx - wing_l / 2.0, px_cx + wing_l / 2.0), (-0.008, 0.008), (-wing_w / 2.0, wing_w / 2.0))),
        ("SOLAR_WING_-X", ((-px_cx - wing_l / 2.0, -px_cx + wing_l / 2.0), (-0.008, 0.008), (-wing_w / 2.0, wing_w / 2.0))),
    ]


def _face_axis_and_basis(mount_face: str) -> Tuple[Vec3, Vec3, Vec3]:
    """Return unit boresight axis and two orthogonal basis vectors (u, v)."""
    mapping: Dict[str, Tuple[Vec3, Vec3, Vec3]] = {
        "+Z": ((0.0, 0.0, 1.0), (1.0, 0.0, 0.0), (0.0, 1.0, 0.0)),
        "-Z": ((0.0, 0.0, -1.0), (1.0, 0.0, 0.0), (0.0, -1.0, 0.0)),
        "-Y": ((0.0, -1.0, 0.0), (1.0, 0.0, 0.0), (0.0, 0.0, 1.0)),
        "+Y": ((0.0, 1.0, 0.0), (1.0, 0.0, 0.0), (0.0, 0.0, -1.0)),
        "+X": ((1.0, 0.0, 0.0), (0.0, 1.0, 0.0), (0.0, 0.0, 1.0)),
        "-X": ((-1.0, 0.0, 0.0), (0.0, -1.0, 0.0), (0.0, 0.0, 1.0)),
    }
    return mapping.get(mount_face, ((0.0, 0.0, 1.0), (1.0, 0.0, 0.0), (0.0, 1.0, 0.0)))


def analyze_fov_cones(
    placements: Sequence[PlacedComponent],
    bus_dims: Vec3,
    solar_area_m2: float,
) -> Dict[str, Any]:
    """Compute 3D FOV/keep-out cones for payloads & star trackers and check geometric occlusion."""
    wing_boxes = _solar_wing_aabbs(bus_dims, solar_area_m2)
    cones: List[Dict[str, Any]] = []
    all_clear = True

    for p in placements:
        if p.spec.fov_deg <= 0.0:
            continue
        axis, u_vec, v_vec = _face_axis_and_basis(p.spec.mount_face)
        dims = p.effective_dims
        # Place cone apex at the component's outer aperture face
        half_along = (
            abs(axis[0]) * dims[0] * 0.5
            + abs(axis[1]) * dims[1] * 0.5
            + abs(axis[2]) * dims[2] * 0.5
        )
        apex: Vec3 = (
            p.center_m[0] + axis[0] * half_along,
            p.center_m[1] + axis[1] * half_along,
            p.center_m[2] + axis[2] * half_along,
        )
        half_angle_deg = max(4.0, p.spec.fov_deg * 0.5)
        half_angle_rad = math.radians(half_angle_deg)
        cone_len = 0.68 if p.spec.subsystem == "payload" else 0.52
        base_r = cone_len * math.tan(half_angle_rad)

        # Sample center ray + 12 perimeter rays for occlusion testing
        ring_pts: List[List[float]] = []
        test_dirs: List[Vec3] = [axis]
        n_ring = 12
        for k in range(n_ring):
            ang = (2.0 * math.pi * k) / n_ring
            ca, sa = math.cos(ang), math.sin(ang)
            bx = apex[0] + axis[0] * cone_len + (u_vec[0] * ca + v_vec[0] * sa) * base_r
            by = apex[1] + axis[1] * cone_len + (u_vec[1] * ca + v_vec[1] * sa) * base_r
            bz = apex[2] + axis[2] * cone_len + (u_vec[2] * ca + v_vec[2] * sa) * base_r
            ring_pts.append([round(bx, 4), round(by, 4), round(bz, 4)])

            dx, dy, dz = bx - apex[0], by - apex[1], bz - apex[2]
            mag = math.sqrt(dx * dx + dy * dy + dz * dz) or 1.0
            test_dirs.append((dx / mag, dy / mag, dz / mag))

        # Check occlusion against other components & solar wings
        blockers: List[str] = []
        obstacles: List[Tuple[str, AABB]] = list(wing_boxes)
        for other in placements:
            if other.spec.id != p.spec.id:
                obstacles.append((other.spec.id, other.bounds))

        for obs_name, obs_box in obstacles:
            for d_vec in test_dirs:
                if _ray_intersects_aabb(apex, d_vec, obs_box, t_min=0.012, t_max=cone_len * 2.2):
                    if obs_name not in blockers:
                        blockers.append(obs_name)
                    break

        is_clear = len(blockers) == 0
        if not is_clear:
            all_clear = False

        cones.append({
            "component_id": p.spec.id,
            "name_zh": p.spec.name_zh,
            "subsystem": p.spec.subsystem,
            "mount_face": p.spec.mount_face,
            "fov_deg": p.spec.fov_deg,
            "apex_m": [round(v, 4) for v in apex],
            "ring_m": ring_pts,
            "clear": is_clear,
            "blockers": blockers,
        })

    return {
        "all_clear": all_clear,
        "cones": cones,
    }


# ---------------------------------------------------------------------------
# 3. 3D Obstacle-Avoiding A* Internal Harness Routing
# ---------------------------------------------------------------------------
def route_3d_harness(
    placements: Sequence[PlacedComponent],
    bus_dims: Vec3,
    wall_t: float,
    grid_res: int = 18,
) -> Dict[str, Any]:
    """Compute obstacle-avoiding orthogonal 3D A* routes for Power (PCDU) and Data (OBC) harnesses."""
    if len(placements) < 2:
        return {"routes": [], "total_length_m": 0.0, "est_harness_mass_kg": 0.0, "total_bends": 0}

    cav_x = max(0.2, bus_dims[0] - 2.0 * wall_t)
    cav_y = max(0.2, bus_dims[1] - 2.0 * wall_t)
    cav_z = max(0.2, bus_dims[2] - 2.0 * wall_t)
    nx = ny = nz = grid_res
    dx, dy, dz = cav_x / nx, cav_y / ny, cav_z / nz

    def to_cell(pt: Vec3) -> Tuple[int, int, int]:
        ix = max(0, min(nx - 1, int((pt[0] + cav_x * 0.5) / dx)))
        iy = max(0, min(ny - 1, int((pt[1] + cav_y * 0.5) / dy)))
        iz = max(0, min(nz - 1, int((pt[2] + cav_z * 0.5) / dz)))
        return (ix, iy, iz)

    def to_world(cell: Tuple[int, int, int]) -> Vec3:
        return (
            -cav_x * 0.5 + (cell[0] + 0.5) * dx,
            -cav_y * 0.5 + (cell[1] + 0.5) * dy,
            -cav_z * 0.5 + (cell[2] + 0.5) * dz,
        )

    # Mark component interiors as blocked (shrunk slightly by 4mm so surface ports remain reachable)
    blocked = set()
    for p in placements:
        (x0, x1), (y0, y1), (z0, z1) = p.bounds
        shrink = 0.005
        c0 = to_cell((x0 + shrink, y0 + shrink, z0 + shrink))
        c1 = to_cell((x1 - shrink, y1 - shrink, z1 - shrink))
        for ix in range(c0[0], c1[0] + 1):
            for iy in range(c0[1], c1[1] + 1):
                for iz in range(c0[2], c1[2] + 1):
                    blocked.add((ix, iy, iz))

    def terminal_cell(p: PlacedComponent) -> Tuple[int, int, int]:
        """Find nearest free voxel adjacent to component surface (connector port)."""
        center_c = to_cell(p.center_m)
        if center_c not in blocked:
            return center_c
        # BFS outward to find closest unblocked surface voxel
        best_c = center_c
        best_d = 1e9
        (x0, x1), (y0, y1), (z0, z1) = p.bounds
        cand_pts = [
            (x0 - dx, p.center_m[1], p.center_m[2]),
            (x1 + dx, p.center_m[1], p.center_m[2]),
            (p.center_m[0], y0 - dy, p.center_m[2]),
            (p.center_m[0], y1 + dy, p.center_m[2]),
            (p.center_m[0], p.center_m[1], z0 - dz),
            (p.center_m[0], p.center_m[1], z1 + dz),
        ]
        for pt in cand_pts:
            c = to_cell(pt)
            if c not in blocked:
                d = (c[0] - center_c[0]) ** 2 + (c[1] - center_c[1]) ** 2 + (c[2] - center_c[2]) ** 2
                if d < best_d:
                    best_d = d
                    best_c = c
        return best_c

    neighbors = ((1, 0, 0), (-1, 0, 0), (0, 1, 0), (0, -1, 0), (0, 0, 1), (0, 0, -1))
    step_lens = (dx, dx, dy, dy, dz, dz)

    def astar(start: Tuple[int, int, int], goal: Tuple[int, int, int]) -> List[Tuple[int, int, int]]:
        if start == goal:
            return [start]
        pq: List[Tuple[float, float, Tuple[int, int, int], int]] = []
        heapq.heappush(pq, (0.0, 0.0, start, -1))
        came: Dict[Tuple[int, int, int], Tuple[int, int, int]] = {}
        g_score: Dict[Tuple[int, int, int], float] = {start: 0.0}
        visited = set()

        while pq:
            _, g_cur, cur, prev_dir = heapq.heappop(pq)
            if cur == goal:
                path = [cur]
                while cur in came:
                    cur = came[cur]
                    path.append(cur)
                path.reverse()
                return path
            if cur in visited:
                continue
            visited.add(cur)

            for d_idx, ((ox, oy, oz), slen) in enumerate(zip(neighbors, step_lens)):
                nxt = (cur[0] + ox, cur[1] + oy, cur[2] + oz)
                if not (0 <= nxt[0] < nx and 0 <= nxt[1] < ny and 0 <= nxt[2] < nz):
                    continue
                if nxt != goal and nxt in blocked:
                    continue
                bend_pen = 0.012 if (prev_dir != -1 and prev_dir != d_idx) else 0.0
                ng = g_cur + slen + bend_pen
                if ng < g_score.get(nxt, 1e18):
                    g_score[nxt] = ng
                    came[nxt] = cur
                    h = abs(nxt[0] - goal[0]) * dx + abs(nxt[1] - goal[1]) * dy + abs(nxt[2] - goal[2]) * dz
                    heapq.heappush(pq, (ng + h, ng, nxt, d_idx))
        # Fallback direct orthogonal dogleg if completely enclosed
        mid = (goal[0], start[1], start[2])
        mid2 = (goal[0], goal[1], start[2])
        return [start, mid, mid2, goal]

    def simplify_polyline(pts: List[Vec3]) -> Tuple[List[List[float]], float, int]:
        if len(pts) <= 2:
            length = sum(
                math.sqrt((b[0] - a[0]) ** 2 + (b[1] - a[1]) ** 2 + (b[2] - a[2]) ** 2)
                for a, b in zip(pts[:-1], pts[1:])
            )
            return [[round(v, 4) for v in p] for p in pts], length, 0
        kept: List[Vec3] = [pts[0]]
        for i in range(1, len(pts) - 1):
            a, b, c = kept[-1], pts[i], pts[i + 1]
            v1 = (b[0] - a[0], b[1] - a[1], b[2] - a[2])
            v2 = (c[0] - b[0], c[1] - b[1], c[2] - b[2])
            # Cross product non-zero => direction changed (corner/bend)
            cx = v1[1] * v2[2] - v1[2] * v2[1]
            cy = v1[2] * v2[0] - v1[0] * v2[2]
            cz = v1[0] * v2[1] - v1[1] * v2[0]
            if cx * cx + cy * cy + cz * cz > 1e-10:
                kept.append(b)
        kept.append(pts[-1])
        length = sum(
            math.sqrt((b[0] - a[0]) ** 2 + (b[1] - a[1]) ** 2 + (b[2] - a[2]) ** 2)
            for a, b in zip(kept[:-1], kept[1:])
        )
        bends = max(0, len(kept) - 2)
        return [[round(v, 4) for v in p] for p in kept], length, bends

    pcdu = next((p for p in placements if p.spec.subsystem == "eps"), placements[0])
    obc = next((p for p in placements if p.spec.subsystem == "obdh"), placements[0])

    routes: List[Dict[str, Any]] = []
    total_len = 0.0
    total_bends = 0

    # Power Bus: PCDU -> all other units
    pcdu_port = terminal_cell(pcdu)
    for p in placements:
        if p.spec.id == pcdu.spec.id:
            continue
        dst_port = terminal_cell(p)
        cells = astar(pcdu_port, dst_port)
        wpts = [pcdu.center_m] + [to_world(c) for c in cells] + [p.center_m]
        poly, length, bends = simplify_polyline(wpts)
        total_len += length
        total_bends += bends
        routes.append({
            "type": "power",
            "from_id": pcdu.spec.id,
            "to_id": p.spec.id,
            "length_m": round(length, 3),
            "bends": bends,
            "points": poly,
        })

    # Data Bus: OBC -> payload, adcs, adcs_sensor, comms, ttc
    obc_port = terminal_cell(obc)
    for p in placements:
        if p.spec.id == obc.spec.id or p.spec.subsystem not in ("payload", "adcs", "adcs_sensor", "comms", "ttc"):
            continue
        dst_port = terminal_cell(p)
        cells = astar(obc_port, dst_port)
        wpts = [obc.center_m] + [to_world(c) for c in cells] + [p.center_m]
        poly, length, bends = simplify_polyline(wpts)
        total_len += length
        total_bends += bends
        routes.append({
            "type": "data",
            "from_id": obc.spec.id,
            "to_id": p.spec.id,
            "length_m": round(length, 3),
            "bends": bends,
            "points": poly,
        })

    # Space-grade PTFE shielded harness bundle ~ 0.14 kg/m average + connector allowance
    est_mass_kg = total_len * 0.14 + len(routes) * 0.045
    return {
        "routes": routes,
        "route_count": len(routes),
        "total_length_m": round(total_len, 2),
        "est_harness_mass_kg": round(est_mass_kg, 2),
        "total_bends": total_bends,
    }


# ---------------------------------------------------------------------------
# 4. Commercial Launch Vehicle Fairing Fit & Multi-Sat Stacking
# ---------------------------------------------------------------------------
def evaluate_launcher_fairings(
    bus_dims: Vec3,
    wet_mass_kg: float,
    constellation_sats: int = 12,
    extra_top_height_m: float = 0.0,
) -> Dict[str, Any]:
    """Check stowed satellite fit & multi-sat stacking capacity across commercial launch vehicles."""
    # Stowed envelope: bus + folded solar wings (+0.07m each X side) + external top capsule + separation ring (+0.12m Z)
    stowed_x = bus_dims[0] + 0.14
    stowed_y = bus_dims[1] + 0.06
    stowed_z = bus_dims[2] + extra_top_height_m + 0.12
    stowed_diag = math.sqrt(stowed_x ** 2 + stowed_y ** 2)

    results: List[Dict[str, Any]] = []
    for lv in LAUNCH_VEHICLES:
        dia = lv["fairing_dia_m"]
        cyl_h = lv["fairing_cyl_h_m"]
        cap_kg = lv["sso_500km_cap_kg"]

        # Single-sat clearance check (50 mm dynamic launch clearance)
        fits_single = (stowed_diag <= dia - 0.10) and (stowed_z <= cyl_h - 0.20) and (wet_mass_kg <= cap_kg * 0.85)

        if not fits_single:
            max_sats_geo = 0
            max_sats_mass = 0
            max_sats = 0
        else:
            # Dispenser / radial ring packing per tier + vertical stack tiers
            # Conservative circle-packing: central dispenser (~0.55m) for large fairings or axial stack for small
            if dia >= 2.5 and stowed_diag < dia * 0.48:
                sats_per_tier = max(1, int(math.floor((math.pi * (dia * 0.58)) / (max(stowed_x, stowed_y) + 0.12))))
                sats_per_tier = min(sats_per_tier, 8)
            else:
                sats_per_tier = 1
            tiers = max(1, int(math.floor((cyl_h - 0.30) / (stowed_z + 0.10))))
            max_sats_geo = sats_per_tier * tiers
            # Account for 15% dispenser/adapter structural mass
            max_sats_mass = max(1, int(math.floor((cap_kg * 0.85) / max(1.0, wet_mass_kg))))
            max_sats = min(max_sats_geo, max_sats_mass)

        est_launches = math.ceil(constellation_sats / max_sats) if max_sats > 0 else 0
        cost_per_sat_kusd = (
            round((lv["dedicated_cost_musd"] * 1000.0) / max(1, min(constellation_sats, max_sats)), 1)
            if max_sats > 0 else 0.0
        )
        limiting = "几何包络受限" if max_sats_geo < max_sats_mass else "运载能力受限"
        results.append({
            "id": lv["id"],
            "name": lv["name"],
            "fairing_dia_m": dia,
            "fairing_cyl_h_m": cyl_h,
            "sso_500km_cap_kg": cap_kg,
            "fits_single": fits_single,
            "max_sats_per_launch": max_sats,
            "max_sats_geo": max_sats_geo,
            "max_sats_mass": max_sats_mass,
            "limiting_factor": limiting if fits_single else "包络/质量不适配",
            "launches_for_constellation": est_launches,
            "est_dedicated_launch_per_sat_kusd": cost_per_sat_kusd,
            "notes": lv["notes"],
        })

    # Recommend best-fit vehicle (smallest fairing that comfortably fits, or best cost/sat)
    compatible = [r for r in results if r["fits_single"]]
    recommended_id = compatible[0]["id"] if compatible else results[0]["id"]

    return {
        "stowed_dims_m": [round(stowed_x, 3), round(stowed_y, 3), round(stowed_z, 3)],
        "stowed_diag_m": round(stowed_diag, 3),
        "recommended_id": recommended_id,
        "vehicles": results,
    }


def analyze_layout_spatial(
    result: SatelliteDesignResult,
    layout: LayoutCandidate,
    constellation_sats: int = 12,
) -> Dict[str, Any]:
    """Run all spatial & Phase A launch compliance checks (collisions, FOV, 3D harness, stowed fairings, EOL deorbit)."""
    bus_dims = result.budgets.bus_dims_m
    ext_top_h = sum(
        p.effective_dims[2] + 0.01 for p in layout.placements if p.spec.mount_face == "+Z_EXTERNAL"
    )
    collisions = find_collision_pairs(layout.placements, gap_m=0.0)
    fov = analyze_fov_cones(layout.placements, bus_dims, result.budgets.solar_array_area_m2)
    harness = route_3d_harness(layout.placements, bus_dims, result.budgets.wall_thickness_m)
    launch_comp = analyze_launch_compliance(result, layout)
    fairings = evaluate_launcher_fairings(bus_dims, result.budgets.wet_mass_kg, constellation_sats, extra_top_height_m=ext_top_h)
    # Sync physical folded-panel stowed dimensions from launch_compliance into fairings summary
    st_mm = launch_comp["stowed"]["stowed_dims_mm"]
    fairings["stowed_dims_m"] = [round(v / 1000.0, 3) for v in st_mm]
    fairings["stowed_diag_m"] = round(launch_comp["stowed"]["stowed_diag_mm"] / 1000.0, 3)

    return {
        "collision_pairs": collisions,
        "fov": fov,
        "harness": harness,
        "fairings": fairings,
        "launch_compliance": launch_comp,
    }
