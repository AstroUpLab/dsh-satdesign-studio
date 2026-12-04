"""V1.0 Pluggable High-Fidelity Numerical Solver Suite.

Provides genuine numerical solvers in pure Python (zero external dependencies) AND
automatic detection/delegation hooks for external industrial backends (Orekit, OpenMDAO,
CadQuery, CalculiX/Abaqus, PyTorch/PhysicsNeMo) with strict commercial license isolation.
"""

from __future__ import annotations

import shutil
from typing import Dict


def detect_available_backends() -> Dict[str, str]:
    """Inspect active numerical backends (native high-fidelity vs external industrial plugins)."""
    backends: Dict[str, str] = {}

    # 1. Orbit propagator
    try:
        import orekit  # noqa: F401
        backends["orbit"] = "Orekit (External Apache-2.0)"
    except ImportError:
        backends["orbit"] = "Native RK4 Numerical (J2+J3+J4 + Rotating Drag + GS Access)"

    # 2. MDO Engine
    try:
        import openmdao.api  # noqa: F401
        backends["mdo"] = "NASA OpenMDAO (External Apache-2.0)"
    except ImportError:
        backends["mdo"] = "Native Coupled Gauss-Seidel MDO"

    # 3. Structural FEM
    if shutil.which("ccx"):
        backends["structure"] = "CalculiX ccx (Isolated Subprocess Plugin) + Native 3D-FEM"
    else:
        backends["structure"] = "Native 3D Multi-DOF Beam-Mass FEM + Miles Random Vib (CalculiX .inp ready)"

    # 4. Space Thermal
    backends["thermal"] = "Native 2D-FDM Panel Field (384 Nodes) + Nonlinear Radiative Network"

    # 5. Radiation Shielding
    backends["radiation"] = "Native 64-Ray 3D Sector-Shielding Transport"

    # 6. CAD Kernel
    try:
        import cadquery  # noqa: F401
        backends["cad"] = "CadQuery / OpenCASCADE B-Rep (External Apache-2.0)"
    except ImportError:
        backends["cad"] = "Native ISO-10303-21 STEP FACETED_BREP + STL/OBJ Mesh Engine"

    return backends
