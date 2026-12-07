/**
 * DeepSeek Harness (DSH) Cordis Server Plugin for SatDesign Studio.
 *
 * Architecture: "Thin Plugin Shell, Thick Deterministic Physics" (Zero LLM Duplication).
 * - DSH itself acts as the sole Agent brain (planning, clarification, multi-turn trades, reporting).
 * - This plugin spawns the zero-dependency Python physics & WebGL sidecar with
 *   `SATDESIGN_DISABLE_LLM=1` and exposes 8 orthogonal, discipline-level atomic tools:
 *     1. satdesign_catalog        (Query 47 COTS hardware specs by subsystem)
 *     2. satdesign_mdo            (Coupled MDO sizing; supports stateless `apply_to_workspace: false` for trades)
 *     3. satdesign_thermal        (ECSS/Gilmore two-stage thermal + 9-surface 16x16 2D-FDM hotspots)
 *     4. satdesign_structure      (Modal FEM, CoM, 3x3 MoI/PoI, 3D overlap, A* harness, FOV, fairing, radiation)
 *     5. satdesign_orbit_mission  (24h RK4 access, 24h EOL SOC & ADCS slew, Walker constellation, RK4 re-entry)
 *     6. satdesign_icd            (Logical 28V/12V/5V rail & SpaceWire/LVDS/CAN bus compatibility audit)
 *     7. satdesign_layout         (Move, rotate, or pin a specific 3D component with instant physics re-check)
 *     8. satdesign_export         (WYSIWYG STEP AP214, STL, CalculiX .inp, CCSDS .oem, BOM CSV, MD Report)
 */

import { spawn } from "node:child_process";
import net from "node:net";
import path from "node:path";
import { fileURLToPath } from "node:url";

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const PKG_ROOT = path.resolve(__dirname, "..");

export const name = "satdesign-studio";
export const inject = { optional: ["tools", "logger"] };

export const ATOMIC_TOOL_NAMES = [
  "satdesign_catalog",
  "satdesign_mdo",
  "satdesign_thermal",
  "satdesign_structure",
  "satdesign_orbit_mission",
  "satdesign_icd",
  "satdesign_layout",
  "satdesign_export",
];

function findFreePort(preferredPort = 8786, host = "127.0.0.1") {
  return new Promise((resolve) => {
    const srv = net.createServer();
    srv.unref();
    srv.on("error", () => {
      const fallback = net.createServer();
      fallback.listen(0, host, () => {
        const { port } = fallback.address();
        fallback.close(() => resolve(port));
      });
    });
    srv.listen(preferredPort, host, () => {
      const { port } = srv.address();
      srv.close(() => resolve(port));
    });
  });
}

async function waitForHealth(baseUrl, timeoutMs = 15000) {
  const deadline = Date.now() + timeoutMs;
  while (Date.now() < deadline) {
    try {
      const res = await fetch(`${baseUrl}/api/state-version`);
      if (res.ok) return true;
    } catch {
      // Sidecar still booting
    }
    await new Promise((r) => setTimeout(r, 250));
  }
  return false;
}

async function apiJson(baseUrl, endpoint, body = null) {
  const opts = body !== null
    ? { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) }
    : { method: "GET" };
  const res = await fetch(`${baseUrl}${endpoint}`, opts);
  const data = await res.json();
  if (!res.ok) throw new Error(data.error || `HTTP ${res.status}`);
  return data;
}

function registerToolCompat(ctx, spec) {
  if (ctx.tools && typeof ctx.tools.register === "function") {
    return ctx.tools.register(spec);
  }
  if (typeof ctx.tool === "function") {
    return ctx.tool(spec.name, spec);
  }
  return null;
}

export function apply(ctx, config = {}) {
  const host = config.host || "127.0.0.1";
  const preferredPort = Number(config.port || 8786);
  const pythonBin = config.pythonBin || (process.platform === "win32" ? "python" : "python3");
  const autoStart = config.autoStart !== false;
  const log = ctx.logger ? ctx.logger(name) : console;

  let child = null;
  let activePort = preferredPort;
  let baseUrl = `http://${host}:${activePort}`;
  let readyPromise = null;

  async function ensureServer() {
    if (!autoStart) return baseUrl;
    if (readyPromise) return readyPromise;
    readyPromise = (async () => {
      if (await waitForHealth(`http://${host}:${preferredPort}`, 600)) {
        activePort = preferredPort;
        baseUrl = `http://${host}:${activePort}`;
        return baseUrl;
      }
      activePort = await findFreePort(preferredPort, host);
      baseUrl = `http://${host}:${activePort}`;
      child = spawn(pythonBin, ["-m", "satdesign.server", "--host", host, "--port", String(activePort)], {
        cwd: PKG_ROOT,
        stdio: ["ignore", "pipe", "pipe"],
        // Disable internal Copilot LLM inside DSH mode so DSH remains the single AI orchestrator
        env: { ...process.env, PYTHONUNBUFFERED: "1", SATDESIGN_DISABLE_LLM: "1" },
      });
      child.stderr.on("data", (chunk) => {
        const msg = chunk.toString().trim();
        if (msg) log.warn?.(`[SatDesign] ${msg}`);
      });
      child.on("exit", () => {
        child = null;
        readyPromise = null;
      });
      const ok = await waitForHealth(baseUrl, 15000);
      if (!ok) {
        throw new Error(`SatDesign Studio sidecar failed to start on ${baseUrl}. Ensure Python 3.10+ is installed.`);
      }
      log.info?.(`[SatDesign] Pure-physics sidecar ready at ${baseUrl} (embed UI: ${baseUrl}/?embed=dsh)`);
      return baseUrl;
    })();
    return readyPromise;
  }

  ctx.on?.("ready", () => {
    ensureServer().catch((err) => log.error?.(err.message));
  });

  ctx.on?.("dispose", () => {
    if (child && !child.killed) {
      child.kill("SIGTERM");
      child = null;
    }
  });

  if (ctx.provide) {
    ctx.satdesign = {
      getUrl: () => `${baseUrl}/?embed=dsh`,
      ensureServer,
      tools: ATOMIC_TOOL_NAMES,
    };
  }

  // 1. COTS Hardware Catalog Query
  registerToolCompat(ctx, {
    name: "satdesign_catalog",
    description:
      "Query the 47 verified commercial & open-source COTS spacecraft components (mass, power, thermal limits, voltage rail, data bus, cost, TRL). Filter optionally by subsystem before overriding BOM parts in satdesign_mdo.",
    parameters: {
      type: "object",
      properties: {
        subsystem: {
          type: "string",
          description: "Optional subsystem filter (e.g. payload, obc, eps, battery, adcs_rw, adcs_st, comms, propulsion, ai_compute, return_capsule).",
        },
      },
    },
    async execute(args = {}) {
      const url = await ensureServer();
      const data = await apiJson(url, "/api/catalog");
      let items = data.components || [];
      if (args.subsystem) {
        const sub = String(args.subsystem).toLowerCase();
        items = items.filter((c) => String(c.subsystem).toLowerCase() === sub);
      }
      return {
        count: items.length,
        components: items.map((c) => ({
          id: c.id,
          subsystem: c.subsystem,
          name: c.name,
          vendor: c.vendor,
          mass_kg: c.mass_kg,
          power_nom_w: c.power_nom_w,
          temp_range_c: [c.temp_min_c, c.temp_max_c],
          cost_usd: c.cost_usd,
          trl: c.trl,
          specs: c.specs,
        })),
      };
    },
  });

  // 2. Coupled System MDO & Sizing (supports stateless what-if trade sweeps!)
  registerToolCompat(ctx, {
    name: "satdesign_mdo",
    description:
      "Run deterministic coupled spacecraft MDO (mass, power, solar array, MSIS-00 F10.7 drag, ITU-R P.618 link, cost, COTS BOM & 3D packaging). Set apply_to_workspace=false for stateless what-if trade studies, or true (default) to commit and refresh the live 3D WebGL view.",
    parameters: {
      type: "object",
      properties: {
        mission_name: { type: "string" },
        mission_type: { type: "string", enum: ["eo_optical", "sar", "comms"] },
        orbit_type: { type: "string", enum: ["SSO", "LEO"] },
        altitude_km: { type: "number" },
        inclination_deg: { type: "number" },
        ltan_hours: { type: "number" },
        lifetime_years: { type: "number" },
        target_resolution_m: { type: "number" },
        onboard_ai: { type: "boolean" },
        sample_return: { type: "boolean" },
        solar_activity: { type: "string", enum: ["low", "moderate", "high"] },
        optimization_goal: { type: "string", enum: ["balanced", "min_mass", "min_cost", "max_thermal_margin"] },
        max_wet_mass_kg: { type: "number" },
        max_budget_usd: { type: "number" },
        component_overrides: {
          type: "object",
          description: "Optional map of subsystem -> COTS component ID (e.g. {\"propulsion\": \"ENPULSION-NANO-FEEP\"}).",
        },
        incremental: {
          type: "boolean",
          description: "If true (default), merge provided fields onto current active requirements; if false, start fresh from defaults.",
        },
        apply_to_workspace: {
          type: "boolean",
          description: "If true (default), commit result to active workspace & update 3D WebGL UI; set false for stateless trade-study evaluations.",
        },
      },
    },
    async execute(args = {}) {
      const url = await ensureServer();
      const data = await apiJson(url, "/api/tools/mdo", args);
      return { workbench_url: `${url}/?embed=dsh`, ...data };
    },
  });

  // 3. Thermal Discipline Solver (ECSS-E-HB-31-01 / Gilmore + 16x16 2D-FDM)
  registerToolCompat(ctx, {
    name: "satdesign_thermal",
    description:
      "Run the ECSS-E-HB-31-01 / Gilmore two-stage thermal discipline solver + 9-surface 16x16 2D-FDM on the active spacecraft. Returns per-component hot/cold temperatures, thermal margins, GaAs solar wing equilibrium, survival heater power (W), and surface peak hotspots.",
    parameters: {
      type: "object",
      properties: {
        candidate_index: { type: "integer", description: "Optional Pareto layout candidate index (defaults to recommended)." },
        grid_n: { type: "integer", description: "2D-FDM surface mesh resolution (8 to 24, default 16)." },
      },
    },
    async execute(args = {}) {
      const url = await ensureServer();
      const data = await apiJson(url, "/api/tools/thermal", args);
      return { workbench_url: `${url}/?embed=dsh`, ...data };
    },
  });

  // 4. Structural & Mechanical Packaging Discipline Solver
  registerToolCompat(ctx, {
    name: "satdesign_structure",
    description:
      "Run structural modal analysis (1D Timoshenko beam; Phase B CalculiX-ready), mass properties (CoM, 3x3 MoI/PoI), 3D AABB collision audit, 3D A* harness routing, FOV cone clearance, fairing fit, and 256-ray radiation shielding screening.",
    parameters: {
      type: "object",
      properties: {
        candidate_index: { type: "integer", description: "Optional Pareto layout candidate index." },
      },
    },
    async execute(args = {}) {
      const url = await ensureServer();
      const data = await apiJson(url, "/api/tools/structure", args);
      return { workbench_url: `${url}/?embed=dsh`, ...data };
    },
  });

  // 5. Orbital Mechanics, 24h EOL Timeline, Walker Constellation & Re-entry
  registerToolCompat(ctx, {
    name: "satdesign_orbit_mission",
    description:
      "Run 24h RK4 orbit propagation (J2-J4 + drag + 4-station access), 24h EOL battery SOC & ADCS 30-deg slew closure, numerical Walker-Delta constellation revisit/CAPEX trade, and 2D spherical-Earth RK4 ballistic re-entry (when sample_return=true).",
    parameters: {
      type: "object",
      properties: {
        total_sats: { type: "integer", description: "Optional Walker constellation total satellites (e.g. 12)." },
        num_planes: { type: "integer", description: "Optional Walker orbital planes (e.g. 3)." },
        phasing_f: { type: "integer", description: "Optional Walker phasing factor F." },
        target_lat_deg: { type: "number", description: "Optional target latitude in degrees." },
        launch_cost_per_kg_usd: { type: "number", description: "Optional launch cost ($/kg, default 5500)." },
        apply_to_workspace: { type: "boolean", description: "Persist constellation config to 3D view (default true)." },
      },
    },
    async execute(args = {}) {
      const url = await ensureServer();
      const data = await apiJson(url, "/api/tools/orbit", args);
      return { workbench_url: `${url}/?embed=dsh`, ...data };
    },
  });

  // 6. Logical Electrical & Data Bus ICD Audit
  registerToolCompat(ctx, {
    name: "satdesign_icd",
    description:
      "Audit logical Interface Control Document (ICD) compatibility across the active COTS BOM: 28V/12V/5V power rails, SpaceWire/LVDS/CAN/RS422 data buses, and OBC port capacity.",
    parameters: { type: "object", properties: {} },
    async execute() {
      const url = await ensureServer();
      const data = await apiJson(url, "/api/tools/icd");
      return { workbench_url: `${url}/?embed=dsh`, ...data };
    },
  });

  // 7. 3D Component Placement & Pinning
  registerToolCompat(ctx, {
    name: "satdesign_layout",
    description:
      "Move, rotate (90 deg XY), or pin/unpin a specific COTS component inside the 3D bus cavity and immediately recompute CoM, MoI, 3D overlap, and thermal margin.",
    parameters: {
      type: "object",
      properties: {
        component_id: { type: "string", description: "Exact COTS component ID from satdesign_structure or satdesign_mdo." },
        center_m: {
          type: "array",
          items: { type: "number" },
          description: "Target [x, y, z] position in meters relative to bus center.",
        },
        rotate_xy: { type: "boolean", description: "Swap X/Y footprint orientation." },
        pinned: { type: "boolean", description: "Pin component in place (default true)." },
        candidate_index: { type: "integer" },
      },
      required: ["component_id"],
    },
    async execute(args = {}) {
      const url = await ensureServer();
      const data = await apiJson(url, "/api/layout/update-component", args);
      const idx = data.active_candidate_index ?? data.recommended_index ?? 0;
      const rec = data.pareto_candidates[idx];
      return {
        workbench_url: `${url}/?embed=dsh`,
        component_id: args.component_id,
        com_offset_mm: rec.com_offset_mm,
        overlap_volume_cm3: rec.overlap_volume_cm3,
        collision_free: rec.collision_free,
        thermal_min_margin_c: rec.thermal_report.min_margin_c,
        thermal_passed: rec.thermal_report.verification_gate_passed,
      };
    },
  });

  // 8. Engineering Deliverable Export
  registerToolCompat(ctx, {
    name: "satdesign_export",
    description:
      "Get direct download URLs for WYSIWYG STEP AP214 assembly, STL mesh, CalculiX .inp FEA deck, CCSDS .oem ephemeris, BOM CSV, Phase A/B Markdown report, or full JSON.",
    parameters: {
      type: "object",
      properties: {
        format: { type: "string", enum: ["step", "stl", "calculix", "oem", "bom", "report", "json"] },
      },
      required: ["format"],
    },
    async execute(args = {}) {
      const url = await ensureServer();
      const fmt = args.format || "step";
      return {
        format: fmt,
        download_url: `${url}/api/export?format=${encodeURIComponent(fmt)}`,
        workbench_url: `${url}/?embed=dsh`,
      };
    },
  });
}
