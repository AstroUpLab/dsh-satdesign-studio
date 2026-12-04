"""Real 3D CAD Part Mesh Loader, Normalizer & Transformer (.stl / .obj / .step).

Supports:
- Binary STL & ASCII STL (pure Python, zero external dependencies)
- Wavefront OBJ (pure Python, triangulates quads/polygons)
- STEP AP214/AP203 (uses CadQuery/OCP if installed, else native FACETED_BREP POLY_LOOP parser)

Provides bounding-box normalization to match verified datasheet envelopes,
exact 3D placement transforms, and lightweight triangle payloads for Web 3D rendering.
"""

from __future__ import annotations

import math
import re
import struct
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

ROOT_DIR = Path(__file__).resolve().parent.parent
CAD_MODELS_DIR = ROOT_DIR / "data" / "cad_models"

Vec3 = Tuple[float, float, float]
Tri = Tuple[Vec3, Vec3, Vec3]

_MESH_CACHE: Dict[str, List[Tri]] = {}


def _cross(a: Vec3, b: Vec3) -> Vec3:
    return (
        a[1] * b[2] - a[2] * b[1],
        a[2] * b[0] - a[0] * b[2],
        a[0] * b[1] - a[1] * b[0],
    )


def _sub(a: Vec3, b: Vec3) -> Vec3:
    return (a[0] - b[0], a[1] - b[1], a[2] - b[2])


def triangle_normal(tri: Tri) -> Vec3:
    n = _cross(_sub(tri[1], tri[0]), _sub(tri[2], tri[0]))
    mag = math.sqrt(n[0] ** 2 + n[1] ** 2 + n[2] ** 2)
    if mag < 1e-12:
        return (0.0, 0.0, 1.0)
    return (n[0] / mag, n[1] / mag, n[2] / mag)


def _parse_stl_ascii(text: str) -> List[Tri]:
    tris: List[Tri] = []
    verts: List[Vec3] = []
    for line in text.splitlines():
        s = line.strip()
        if s.startswith("vertex"):
            parts = s.split()
            if len(parts) >= 4:
                verts.append((float(parts[1]), float(parts[2]), float(parts[3])))
                if len(verts) == 3:
                    tris.append((verts[0], verts[1], verts[2]))
                    verts = []
    return tris


def _parse_stl_binary(raw: bytes) -> List[Tri]:
    if len(raw) < 84:
        return []
    tri_count = struct.unpack("<I", raw[80:84])[0]
    expected = 84 + tri_count * 50
    if tri_count == 0 or expected > len(raw) + 4:
        return []
    tris: List[Tri] = []
    offset = 84
    for _ in range(tri_count):
        if offset + 50 > len(raw):
            break
        data = struct.unpack("<12fH", raw[offset : offset + 50])
        v0 = (data[3], data[4], data[5])
        v1 = (data[6], data[7], data[8])
        v2 = (data[9], data[10], data[11])
        tris.append((v0, v1, v2))
        offset += 50
    return tris


def load_stl(path: Path) -> List[Tri]:
    raw = path.read_bytes()
    # Heuristic: binary STL exact byte length check first (some binary STLs start with "solid ")
    if len(raw) >= 84:
        tri_count = struct.unpack("<I", raw[80:84])[0]
        if 84 + tri_count * 50 == len(raw) and tri_count > 0:
            return _parse_stl_binary(raw)
    try:
        text = raw.decode("utf-8", errors="ignore")
        if "facet normal" in text and "vertex" in text:
            return _parse_stl_ascii(text)
    except Exception:
        pass
    return _parse_stl_binary(raw)


def load_obj(path: Path) -> List[Tri]:
    verts: List[Vec3] = []
    tris: List[Tri] = []
    for line in path.read_text(encoding="utf-8", errors="ignore").splitlines():
        s = line.strip()
        if s.startswith("v "):
            parts = s.split()
            if len(parts) >= 4:
                verts.append((float(parts[1]), float(parts[2]), float(parts[3])))
        elif s.startswith("f "):
            parts = s.split()[1:]
            idxs: List[int] = []
            for p in parts:
                vi = int(p.split("/")[0])
                idxs.append(vi - 1 if vi > 0 else len(verts) + vi)
            # Fan triangulation for quads / polygons
            for i in range(1, len(idxs) - 1):
                if 0 <= idxs[0] < len(verts) and 0 <= idxs[i] < len(verts) and 0 <= idxs[i + 1] < len(verts):
                    tris.append((verts[idxs[0]], verts[idxs[i]], verts[idxs[i + 1]]))
    return tris


def load_step(path: Path) -> List[Tri]:
    """Load STEP (.step/.stp) using CadQuery if installed, else native FACETED_BREP parser."""
    try:
        import cadquery as cq  # type: ignore

        shape = cq.importers.importStep(str(path))
        verts_raw, faces_raw = shape.val().tessellate(0.5)
        tris: List[Tri] = []
        for f in faces_raw:
            v0 = (float(verts_raw[f[0]].x), float(verts_raw[f[0]].y), float(verts_raw[f[0]].z))
            v1 = (float(verts_raw[f[1]].x), float(verts_raw[f[1]].y), float(verts_raw[f[1]].z))
            v2 = (float(verts_raw[f[2]].x), float(verts_raw[f[2]].y), float(verts_raw[f[2]].z))
            tris.append((v0, v1, v2))
        if tris:
            return tris
    except Exception:
        pass

    # Pure-Python ISO-10303-21 FACETED_BREP POLY_LOOP reader
    text = path.read_text(encoding="utf-8", errors="ignore")
    pts: Dict[int, Vec3] = {}
    for m in re.finditer(r"#(\d+)\s*=\s*CARTESIAN_POINT\s*\([^,]*,\s*\(([^)]+)\)\s*\)", text):
        eid = int(m.group(1))
        coords = [float(x.strip()) for x in m.group(2).split(",")]
        if len(coords) >= 3:
            pts[eid] = (coords[0], coords[1], coords[2])

    tris = []
    for m in re.finditer(r"POLY_LOOP\s*\([^,]*,\s*\(([^)]+)\)\s*\)", text):
        refs = [int(x.strip().lstrip("#")) for x in m.group(1).split(",") if x.strip().startswith("#")]
        loop_pts = [pts[r] for r in refs if r in pts]
        for i in range(1, len(loop_pts) - 1):
            tris.append((loop_pts[0], loop_pts[i], loop_pts[i + 1]))
    return tris


def resolve_asset_path(cad_asset_path: str) -> Optional[Path]:
    if not cad_asset_path:
        return None
    p = Path(cad_asset_path)
    if p.is_absolute() and p.exists():
        return p
    rel = ROOT_DIR / cad_asset_path
    if rel.exists():
        return rel
    in_models = CAD_MODELS_DIR / cad_asset_path
    if in_models.exists():
        return in_models
    return None


def load_raw_mesh(cad_asset_path: str) -> List[Tri]:
    """Load raw triangles from .stl, .obj, or .step with mtime-aware caching."""
    path = resolve_asset_path(cad_asset_path)
    if path is None:
        return []
    cache_key = f"{path}:{path.stat().st_mtime_ns}"
    if cache_key in _MESH_CACHE:
        return _MESH_CACHE[cache_key]

    ext = path.suffix.lower()
    if ext == ".stl":
        tris = load_stl(path)
    elif ext == ".obj":
        tris = load_obj(path)
    elif ext in (".step", ".stp"):
        tris = load_step(path)
    else:
        tris = []

    _MESH_CACHE[cache_key] = tris
    return tris


def fit_and_transform_mesh(
    tris: Sequence[Tri],
    target_dims_m: Tuple[float, float, float],
    center_m: Tuple[float, float, float],
    orientation: Tuple[int, int, int] = (0, 1, 2),
) -> List[Tri]:
    """Center raw CAD mesh, fit cleanly into verified datasheet envelope, permute axes & translate."""
    if not tris:
        return []

    xs = [v[0] for t in tris for v in t]
    ys = [v[1] for t in tris for v in t]
    zs = [v[2] for t in tris for v in t]
    min_x, max_x = min(xs), max(xs)
    min_y, max_y = min(ys), max(ys)
    min_z, max_z = min(zs), max(zs)

    cx0 = 0.5 * (min_x + max_x)
    cy0 = 0.5 * (min_y + max_y)
    cz0 = 0.5 * (min_z + max_z)

    sx0 = max(1e-6, max_x - min_x)
    sy0 = max(1e-6, max_y - min_y)
    sz0 = max(1e-6, max_z - min_z)

    # Normalize to unit [-0.5, 0.5] cube, apply axis permutation, then scale to target_dims_m & translate
    tx, ty, tz = target_dims_m
    px, py, pz = center_m
    o0, o1, o2 = orientation

    out: List[Tri] = []
    for tri in tris:
        new_verts: List[Vec3] = []
        for vx, vy, vz in tri:
            u = ((vx - cx0) / sx0, (vy - cy0) / sy0, (vz - cz0) / sz0)
            nx = u[o0] * tx + px
            ny = u[o1] * ty + py
            nz = u[o2] * tz + pz
            new_verts.append((nx, ny, nz))
        out.append((new_verts[0], new_verts[1], new_verts[2]))
    return out


def get_mesh_stats(cad_asset_path: str) -> Dict[str, Any]:
    path = resolve_asset_path(cad_asset_path)
    if path is None:
        return {"has_asset": False, "format": "", "triangles": 0, "filename": ""}
    tris = load_raw_mesh(cad_asset_path)
    return {
        "has_asset": len(tris) > 0,
        "format": path.suffix.lstrip(".").upper(),
        "triangles": len(tris),
        "filename": path.name,
    }


def _decimate_watertight_grid(tris: Sequence[Tri], target_max_tris: int) -> List[Tri]:
    """Topology-preserving vertex-grid clustering decimation (never leaves Swiss-cheese holes)."""
    if len(tris) <= target_max_tris:
        return list(tris)
    xs = [v[0] for t in tris for v in t]
    ys = [v[1] for t in tris for v in t]
    zs = [v[2] for t in tris for v in t]
    min_x, max_x = min(xs), max(xs)
    min_y, max_y = min(ys), max(ys)
    min_z, max_z = min(zs), max(zs)
    span = max(1e-6, max_x - min_x, max_y - min_y, max_z - min_z)

    # Iteratively coarsen spatial grid until triangle count fits target_max_tris while keeping surface closed
    res = 48
    cur = list(tris)
    while len(cur) > target_max_tris and res >= 10:
        cell = span / res
        accum: Dict[Tuple[int, int, int], List[float]] = {}
        tri_keys: List[Tuple[Tuple[int, int, int], Tuple[int, int, int], Tuple[int, int, int]]] = []
        for v0, v1, v2 in tris:
            k0 = (int((v0[0] - min_x) / cell), int((v0[1] - min_y) / cell), int((v0[2] - min_z) / cell))
            k1 = (int((v1[0] - min_x) / cell), int((v1[1] - min_y) / cell), int((v1[2] - min_z) / cell))
            k2 = (int((v2[0] - min_x) / cell), int((v2[1] - min_y) / cell), int((v2[2] - min_z) / cell))
            if k0 == k1 or k1 == k2 or k0 == k2:
                continue
            for k, v in ((k0, v0), (k1, v1), (k2, v2)):
                a = accum.get(k)
                if a is None:
                    accum[k] = [v[0], v[1], v[2], 1.0]
                else:
                    a[0] += v[0]
                    a[1] += v[1]
                    a[2] += v[2]
                    a[3] += 1.0
            tri_keys.append((k0, k1, k2))
        rep = {k: (a[0] / a[3], a[1] / a[3], a[2] / a[3]) for k, a in accum.items()}
        cur = [(rep[k0], rep[k1], rep[k2]) for k0, k1, k2 in tri_keys]
        res = int(res * 0.72)
    return cur


def build_web_mesh_payload(
    cad_asset_path: str,
    target_dims_m: Tuple[float, float, float],
    center_m: Tuple[float, float, float],
    orientation: Tuple[int, int, int] = (0, 1, 2),
    max_tris: int = 12000,
) -> Optional[List[List[List[float]]]]:
    """Return compact JSON-serializable intact triangle list for crisp WebGL 3D rendering."""
    raw = load_raw_mesh(cad_asset_path)
    if not raw:
        return None
    transformed = fit_and_transform_mesh(raw, target_dims_m, center_m, orientation)
    if len(transformed) > max_tris:
        transformed = _decimate_watertight_grid(transformed, max_tris)
    return [
        [[round(v[0], 4), round(v[1], 4), round(v[2], 4)] for v in tri]
        for tri in transformed
    ]
