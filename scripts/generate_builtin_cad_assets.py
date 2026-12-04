#!/usr/bin/env python3
"""Generate realistic watertight aerospace mechanical STL parts for the 19 built-in COTS components.

Each STL models authentic subsystem silhouette & mounting features (telescope barrels & optical baffles,
4-wheel reaction wheel pyramids, twin-baffle star trackers, annular Hall thruster nozzles + Xenon tanks,
finned avionics/AI housings, RF chassis, cell-pack battery modules) normalized in millimeters.
"""

from __future__ import annotations

import math
from pathlib import Path
from typing import List, Tuple

ROOT = Path(__file__).resolve().parent.parent
OUT_DIR = ROOT / "data" / "cad_models"

Vec3 = Tuple[float, float, float]
Tri = Tuple[Vec3, Vec3, Vec3]


def _add_box(tris: List[Tri], cx: float, cy: float, cz: float, lx: float, ly: float, lz: float) -> None:
    hx, hy, hz = lx * 0.5, ly * 0.5, lz * 0.5
    v = [
        (cx - hx, cy - hy, cz - hz), (cx + hx, cy - hy, cz - hz),
        (cx + hx, cy + hy, cz - hz), (cx - hx, cy + hy, cz - hz),
        (cx - hx, cy - hy, cz + hz), (cx + hx, cy - hy, cz + hz),
        (cx + hx, cy + hy, cz + hz), (cx - hx, cy + hy, cz + hz),
    ]
    quads = [
        (0, 3, 2, 1), (4, 5, 6, 7), (0, 1, 5, 4),
        (2, 3, 7, 6), (0, 4, 7, 3), (1, 2, 6, 5),
    ]
    for q0, q1, q2, q3 in quads:
        tris.append((v[q0], v[q1], v[q2]))
        tris.append((v[q0], v[q2], v[q3]))


def _rot_pt(p: Vec3, rx: float, ry: float, rz: float) -> Vec3:
    x, y, z = p
    if rx:
        c, s = math.cos(rx), math.sin(rx)
        y, z = y * c - z * s, y * s + z * c
    if ry:
        c, s = math.cos(ry), math.sin(ry)
        x, z = x * c + z * s, -x * s + z * c
    if rz:
        c, s = math.cos(rz), math.sin(rz)
        x, y = x * c - y * s, x * s + y * c
    return (x, y, z)


def _add_frustum(
    tris: List[Tri],
    cx: float, cy: float, cz: float,
    r_bot: float, r_top: float, height: float,
    segs: int = 12,
    rot: Vec3 = (0.0, 0.0, 0.0),
) -> None:
    """Add a closed cylinder/cone frustum along local Z, optionally rotated & translated."""
    hz = height * 0.5
    bot_ring: List[Vec3] = []
    top_ring: List[Vec3] = []
    for k in range(segs):
        a = (2.0 * math.pi * k) / segs
        ca, sa = math.cos(a), math.sin(a)
        pb = _rot_pt((r_bot * ca, r_bot * sa, -hz), *rot)
        pt = _rot_pt((r_top * ca, r_top * sa, hz), *rot)
        bot_ring.append((pb[0] + cx, pb[1] + cy, pb[2] + cz))
        top_ring.append((pt[0] + cx, pt[1] + cy, pt[2] + cz))

    c_bot_r = _rot_pt((0.0, 0.0, -hz), *rot)
    c_top_r = _rot_pt((0.0, 0.0, hz), *rot)
    c_bot = (c_bot_r[0] + cx, c_bot_r[1] + cy, c_bot_r[2] + cz)
    c_top = (c_top_r[0] + cx, c_top_r[1] + cy, c_top_r[2] + cz)

    for k in range(segs):
        kn = (k + 1) % segs
        # Side quad
        tris.append((bot_ring[k], bot_ring[kn], top_ring[kn]))
        tris.append((bot_ring[k], top_ring[kn], top_ring[k]))
        # Bottom cap
        tris.append((c_bot, bot_ring[kn], bot_ring[k]))
        # Top cap
        tris.append((c_top, top_ring[k], top_ring[kn]))


def _write_stl(path: Path, name: str, tris: List[Tri]) -> None:
    lines = [f"solid {name}"]
    for v0, v1, v2 in tris:
        ux, uy, uz = v1[0] - v0[0], v1[1] - v0[1], v1[2] - v0[2]
        vx, vy, vz = v2[0] - v0[0], v2[1] - v0[1], v2[2] - v0[2]
        nx, ny, nz = uy * vz - uz * vy, uz * vx - ux * vz, ux * vy - uy * vx
        mag = math.sqrt(nx * nx + ny * ny + nz * nz) or 1.0
        lines.append(f"  facet normal {nx/mag:.5f} {ny/mag:.5f} {nz/mag:.5f}")
        lines.append("    outer loop")
        lines.append(f"      vertex {v0[0]:.3f} {v0[1]:.3f} {v0[2]:.3f}")
        lines.append(f"      vertex {v1[0]:.3f} {v1[1]:.3f} {v1[2]:.3f}")
        lines.append(f"      vertex {v2[0]:.3f} {v2[1]:.3f} {v2[2]:.3f}")
        lines.append("    endloop")
        lines.append("  endfacet")
    lines.append(f"endsolid {name}")
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def build_optical_telescope(length: float, width: float, dual_step: bool = False) -> List[Tri]:
    """Telescope base electronics + primary mirror barrel + flared +Z sun baffle."""
    tris: List[Tri] = []
    # Focal-plane electronics & mounting baseplate (-Z end)
    _add_box(tris, 0, 0, -length * 0.36, width * 0.94, width * 0.94, length * 0.24)
    # 4 kinematic mounting lugs
    for sx in (-1, 1):
        for sy in (-1, 1):
            _add_box(tris, sx * width * 0.44, sy * width * 0.44, -length * 0.45, width * 0.14, width * 0.14, length * 0.08)
    # Primary optical tube
    r_main = width * 0.41
    _add_frustum(tris, 0, 0, -length * 0.02, r_main, r_main * (0.92 if dual_step else 0.98), length * 0.50, segs=12)
    # Front flared optical sun baffle (+Z nadir aperture)
    _add_frustum(tris, 0, 0, length * 0.35, r_main * 0.94, width * 0.48, length * 0.28, segs=12)
    return tris


def build_sar_payload() -> List[Tri]:
    """X-Band SAR electronics bus + ribbed stowed slot-array antenna deck on +Z."""
    tris: List[Tri] = []
    _add_box(tris, 0, 0, -40, 320, 260, 150)  # RF high-power T/R electronics box
    _add_box(tris, 0, 0, 75, 360, 300, 46)    # Stowed planar slotted waveguide array
    # Waveguide feed manifolds
    _add_box(tris, -110, 0, 35, 35, 220, 40)
    _add_box(tris, 110, 0, 35, 35, 220, 40)
    return tris


def build_ka_aesa_payload() -> List[Tri]:
    """CesiumAstro Vireo Ka-band Tx/Rx phased array AESA + RPU chassis."""
    tris: List[Tri] = []
    _add_box(tris, 0, 0, -55, 254, 226, 110)  # Reconfigurable Processing Unit (RPU)
    _add_box(tris, -75, 0, 55, 155, 220, 72)  # Tx AESA active array
    _add_box(tris, 85, 0, 50, 130, 195, 68)   # Rx AESA active array
    return tris


def build_rw_pyramid(span: float, wheel_r: float, wheel_h: float) -> List[Tri]:
    """4-wheel reaction wheel pyramid assembly on machined baseplate."""
    tris: List[Tri] = []
    _add_box(tris, 0, 0, -wheel_h * 1.15, span, span, wheel_h * 0.45)  # Mounting baseplate
    tilt = math.radians(32.0)
    off = span * 0.26
    angles = [
        (off, 0.0, (0.0, tilt, 0.0)),
        (-off, 0.0, (0.0, -tilt, 0.0)),
        (0.0, off, (-tilt, 0.0, 0.0)),
        (0.0, -off, (tilt, 0.0, 0.0)),
    ]
    for wx, wy, rot in angles:
        _add_frustum(tris, wx, wy, wheel_h * 0.15, wheel_r, wheel_r, wheel_h, segs=10, rot=rot)
    return tris


def build_star_tracker(dual: bool = True) -> List[Tri]:
    """Electronics housing + flared conical optical baffles pointing -Y."""
    tris: List[Tri] = []
    if dual:
        _add_box(tris, 0, 22, 0, 190, 48, 85)
        for sx in (-52.0, 52.0):
            # Point baffle along -Y with slight cant
            _add_frustum(tris, sx, -28, 0, 26, 44, 72, segs=10, rot=(math.radians(90), 0.0, math.radians(12 if sx > 0 else -12)))
    else:
        _add_box(tris, 0, 28, 0, 140, 40, 88)
        _add_frustum(tris, 0, -25, 0, 25, 42, 68, segs=10, rot=(math.radians(90), 0.0, 0.0))
    return tris


def build_hall_propulsion() -> List[Tri]:
    """Xenon cylindrical tank + PPU electronics box + annular Hall thruster pointing -Z."""
    tris: List[Tri] = []
    _add_box(tris, 0, 0, 35, 220, 200, 90)  # PPU + feed system housing
    # Horizontal Xenon propellant tank
    _add_frustum(tris, -35, 0, -25, 48, 48, 175, segs=10, rot=(0.0, math.radians(90), 0.0))
    # Hall thruster discharge channel pointing -Z
    _add_frustum(tris, 55, 0, -60, 42, 34, 60, segs=12)
    return tris


def build_green_propulsion() -> List[Tri]:
    """Spherical-profile LMP-103S tank + mounting frame + conical 1N nozzle pointing -Z."""
    tris: List[Tri] = []
    _add_box(tris, 0, 0, 52, 200, 185, 45)   # Propellant management & valve deck
    # Faceted cylindrical-domed tank
    _add_frustum(tris, -18, 0, 5, 62, 62, 75, segs=10)
    _add_frustum(tris, -18, 0, -45, 36, 62, 28, segs=10)
    # Conical 1N rocket thruster bell pointing -Z
    _add_frustum(tris, 62, 0, -52, 26, 12, 65, segs=10)
    return tris


def build_battery_pack(lx: float, ly: float, lz: float, dual_tier: bool = False) -> List[Tri]:
    """Space-grade Li-ion battery enclosure with exposed cylindrical cell-pack relief & mounting flanges."""
    tris: List[Tri] = []
    _add_box(tris, 0, 0, 0, lx * 0.92, ly * 0.88, lz * 0.86)
    # Mounting flanges
    _add_box(tris, 0, 0, -lz * 0.44, lx, ly, lz * 0.10)
    # Cell-column relief cylinders along top
    cols = 4
    for i in range(cols):
        cx = -lx * 0.34 + (lx * 0.68 * i) / (cols - 1)
        _add_frustum(tris, cx, 0, lz * 0.05, lx * 0.085, lx * 0.085, lz * 0.92, segs=8)
    if dual_tier:
        _add_box(tris, 0, 0, 0, lx * 0.98, ly * 0.94, lz * 0.08)  # Mid stiffening tie-plate
    return tris


def build_finned_avionics(lx: float, ly: float, lz: float, rf_connectors: bool = False) -> List[Tri]:
    """Radiation-shielded aluminum avionics / AI / PCDU / RF chassis with cooling ribs & mounting ears."""
    tris: List[Tri] = []
    _add_box(tris, 0, 0, 0, lx * 0.90, ly * 0.90, lz * 0.85)
    # Base mounting ears
    _add_box(tris, 0, 0, -lz * 0.42, lx, ly * 0.96, lz * 0.14)
    # Heat-sink cooling ribs on top
    for i in range(3):
        rx = -lx * 0.28 + i * lx * 0.28
        _add_box(tris, rx, 0, lz * 0.44, lx * 0.09, ly * 0.84, lz * 0.14)
    if rf_connectors:
        # Coax / waveguide connector bosses on +X side
        _add_frustum(tris, lx * 0.48, -ly * 0.18, 0, lz * 0.16, lz * 0.16, lx * 0.12, segs=8, rot=(0.0, math.radians(90), 0.0))
        _add_frustum(tris, lx * 0.48, ly * 0.18, 0, lz * 0.16, lz * 0.16, lx * 0.12, segs=8, rot=(0.0, math.radians(90), 0.0))
    return tris


def build_bio_lab_chamber(compact: bool = False) -> List[Tri]:
    """Hermetic pressurized microgravity bio-lab with late-access top hatch & twin culture vessels."""
    tris: List[Tri] = []
    if compact:
        # Compact 4U-class protein crystallization / microfluidic unit
        _add_box(tris, 0, 0, -25, 200, 200, 100)  # Microfluidic pump & optics base
        _add_frustum(tris, -45, 0, 42, 38, 38, 65, segs=12)  # Pressurized vessel A
        _add_frustum(tris, 45, 0, 42, 38, 38, 65, segs=12)   # Pressurized vessel B
        _add_box(tris, 0, 0, 74, 150, 95, 14)                # Top late-access tie bar
    else:
        # Full pressurized microgravity bio-incubator + fluorescence microscopy chamber
        _add_box(tris, 0, 0, -85, 240, 220, 95)   # Microscopy & microfluidic electronics base
        # Central cylindrical pressurized bio-incubator vessel
        _add_frustum(tris, 0, 0, 15, 92, 92, 130, segs=14)
        # Top late-access bolted hatch flange (+Z loading port)
        _add_frustum(tris, 0, 0, 95, 104, 96, 26, segs=14)
        _add_frustum(tris, 0, 0, 118, 62, 56, 20, segs=12)
        # Side TEC / thermal control heat-sink manifolds
        _add_box(tris, -106, 0, 15, 22, 120, 105)
        _add_box(tris, 106, 0, 15, 22, 120, 105)
    return tris


def build_reentry_bio_capsule() -> List[Tri]:
    """Blunt-body 45-deg sphere-cone re-entry capsule: PICA heatshield + aeroshell + rear chute bay."""
    tris: List[Tri] = []
    # 1. Blunt spherical-cone PICA ablative heatshield base (facing +Z / separable top)
    _add_frustum(tris, 0, 0, -110, 145, 228, 70, segs=16)  # Lower nose heatshield cone
    _add_frustum(tris, 0, 0, -60, 228, 222, 32, segs=16)   # Heatshield shoulder rim
    # 2. Conical backshell aeroshell housing internal bio-incubator
    _add_frustum(tris, 0, 0, 25, 218, 128, 140, segs=16)
    # 3. Parachute & recovery beacon canister at apex
    _add_frustum(tris, 0, 0, 122, 122, 108, 56, segs=14)
    # 4. Separation clampband ring flange at base
    _add_frustum(tris, 0, 0, -155, 130, 145, 22, segs=14)
    return tris


def build_laser_oisl_terminal() -> List[Tri]:
    """Optical Inter-Satellite Link (OISL) gimbal turret + laser telescope aperture."""
    tris: List[Tri] = []
    _add_box(tris, 0, 0, -60, 220, 200, 75)              # Base electronics & modem box
    _add_frustum(tris, 0, 0, 0, 78, 68, 55, segs=14)     # Azimuth gimbal pedestal
    _add_box(tris, -56, 0, 48, 22, 58, 72)               # Left yoke arm
    _add_box(tris, 56, 0, 48, 22, 58, 72)                # Right yoke arm
    # Tilted optical laser transceiver telescope head
    _add_frustum(tris, 0, 0, 62, 46, 52, 108, segs=14, rot=(math.radians(35), 0.0, 0.0))
    return tris


def build_materials_furnace() -> List[Tri]:
    """Multi-zone 1200C microgravity materials solidification furnace + sample magazine."""
    tris: List[Tri] = []
    _add_box(tris, 0, 0, -92, 248, 228, 86)              # Power control & telemetry base
    _add_frustum(tris, -38, 0, 32, 68, 68, 172, segs=14) # Insulated cylindrical furnace core
    _add_frustum(tris, -38, 0, 122, 76, 72, 20, segs=14) # Top thermal shield flange
    _add_frustum(tris, 68, 0, 20, 42, 42, 135, segs=12)  # Rotary sample cartridge magazine
    return tris


def build_feep_thruster() -> List[Tri]:
    """Ultra-compact Indium FEEP ion emitter crown + integrated micro-PPU housing."""
    tris: List[Tri] = []
    _add_box(tris, 0, 0, 22, 118, 118, 62)               # Integrated PPU & HV converter
    _add_frustum(tris, 0, 0, -24, 46, 42, 34, segs=12)   # Heated indium reservoir
    _add_frustum(tris, 0, 0, -48, 30, 38, 18, segs=12)   # Extractor electrode crown (-Z)
    return tris


def main() -> None:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    models = {
        "SATLANTIS-ISIM170": build_optical_telescope(593, 290, dual_step=False),
        "SIMERA-MS200": build_optical_telescope(339, 216, dual_step=True),
        "SYN-STRIX-SAR": build_sar_payload(),
        "CESIUM-VIREO-KA": build_ka_aesa_payload(),
        "VARDA-REENTRY-CAP": build_reentry_bio_capsule(),
        "SPACEPHARMA-SPAC-LAB": build_bio_lab_chamber(compact=False),
        "BIO-CRYSTAL-4U": build_bio_lab_chamber(compact=True),
        "UNIBAP-IX5-106": build_finned_avionics(100, 100, 50, rf_connectors=False),
        "KPLABS-LEOPARD-R": build_finned_avionics(90, 96, 78, rf_connectors=False),
        "AAC-SIRIUS-OBC": build_finned_avionics(96, 90, 17, rf_connectors=False),
        "BCT-RWP500-4X": build_rw_pyramid(240, 55, 38),
        "BCT-RWP100-4X": build_rw_pyramid(160, 35, 25),
        "RLAB-ST16RT2-2X": build_star_tracker(dual=True),
        "SODERN-AURIGA-SA": build_star_tracker(dual=False),
        "AAC-STARBUCK-MINI": build_finned_avionics(249, 147, 123, rf_connectors=False),
        "SAFT-VES16-1024": build_battery_pack(308, 180, 185, dual_tier=True),
        "SAFT-VES16-8S4P": build_battery_pack(308, 180, 90, dual_tier=False),
        "IQ-XLINK-X-SSPA": build_finned_avionics(160, 120, 65, rf_connectors=True),
        "ENDURO-XTX-150": build_finned_avionics(100, 95, 45, rf_connectors=True),
        "SATLAB-SRS4": build_finned_avionics(93, 87, 18, rf_connectors=True),
        "BUSEK-BHT200-SYS": build_hall_propulsion(),
        "ECAPS-HPGP-1N-SYS": build_green_propulsion(),
        # V1.1 Expanded Commercial Aerospace COTS Catalog (+20 real-heritage parts)
        "DRAGONFLY-GECKO-EO": build_optical_telescope(360, 210, dual_step=True),
        "DRAGONFLY-CHAMELEON-HSI": build_optical_telescope(380, 245, dual_step=True),
        "ICEYE-X-SAR-COMPACT": build_sar_payload(),
        "MYNARIC-CONDOR-MK3": build_laser_oisl_terminal(),
        "CAS-MAT-FURNACE-12U": build_materials_furnace(),
        "SJ19-RETURN-CAP-L": build_reentry_bio_capsule(),
        "ESA-RAD-DOSIMETER-BIO": build_bio_lab_chamber(compact=True),
        "AITECH-ORIN-RAD-AI": build_finned_avionics(140, 110, 45, rf_connectors=True),
        "GOMSPACE-NANOMIND-Z7000": build_finned_avionics(95, 90, 25, rf_connectors=False),
        "RLAB-RW4-1NMS": build_rw_pyramid(260, 62, 42),
        "NEWSPACE-NRW-015-4X": build_rw_pyramid(140, 30, 22),
        "TERMA-T1-STAR": build_star_tracker(dual=True),
        "HYPERION-ST400-2X": build_star_tracker(dual=True),
        "GOMSPACE-P60-PCDU": build_finned_avionics(180, 120, 90, rf_connectors=False),
        "AIRBUS-PCDU-800": build_finned_avionics(260, 180, 130, rf_connectors=True),
        "GOMSPACE-BPX-1536": build_battery_pack(320, 200, 190, dual_tier=True),
        "SYRLINKS-EWC27-KA": build_finned_avionics(180, 130, 75, rf_connectors=True),
        "SYRLINKS-EWC31-S": build_finned_avionics(110, 100, 32, rf_connectors=True),
        "EXOTRAIL-SPACEWARE-M": build_hall_propulsion(),
        "ENPULSION-NANO-FEEP": build_feep_thruster(),
    }

    for cid, tris in models.items():
        fp = OUT_DIR / f"{cid}.stl"
        _write_stl(fp, cid, tris)
        print(f"Generated {fp.relative_to(ROOT)} ({len(tris)} triangles)")


if __name__ == "__main__":
    main()
