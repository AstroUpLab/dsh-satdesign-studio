/**
 * DeepSeek Harness (DSH) Cordis Server Plugin for SatDesign Studio.
 *
 * Architecture: Zero-dependency Python Sidecar + Native DSH Agent Tools.
 * - Spawns `python3 -m satdesign.server` on plugin activation and cleans up on `dispose`.
 * - Registers 5 structured spacecraft engineering tools for the DSH Agent loop:
 *     1. satdesign_generate     (Full spacecraft generation from mission prompt or structured specs)
 *     2. satdesign_modify       (Incremental tweaks: altitude, lifetime, COTS swap, 3D move/pin)
 *     3. satdesign_trade_study  (Autonomous 3-path mass/cost/thermal quantitative trade study)
 *     4. satdesign_inspect      (Query RTM, 24h EOL SOC, ADCS slew, ICD conflicts & flight benchmarks)
 *     5. satdesign_export       (Return direct download URLs for STEP, STL, CalculiX .inp, OEM, BOM, Report)
 */

import { spawn } from "node:child_process";
import net from "node:net";
import path from "node:path";
import { fileURLToPath } from "node:url";

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const PKG_ROOT = path.resolve(__dirname, "..");

export const name = "satdesign-studio";
export const inject = { optional: ["tools", "logger"] };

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
      // Server still booting
    }
    await new Promise((r) => setTimeout(r, 250));
  }
  return false;
}

async function apiJson(baseUrl, endpoint, body = null) {
  const opts = body
    ? { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) }
    : { method: "GET" };
  const res = await fetch(`${baseUrl}${endpoint}`, opts);
  const data = await res.json();
  if (!res.ok) throw new Error(data.error || `HTTP ${res.status}`);
  return data;
}

function registerToolCompat(ctx, spec) {
  // Defensive compatibility across DSH/Cordis tool registry API variants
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
      // Reuse already-running SatDesign instance if present on preferredPort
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
        env: { ...process.env, PYTHONUNBUFFERED: "1" },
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
        throw new Error(`SatDesign Studio Python sidecar failed to start on ${baseUrl}. Ensure Python 3.10+ is installed.`);
      }
      log.info?.(`[SatDesign] Sidecar ready at ${baseUrl} (embed UI: ${baseUrl}/?embed=dsh)`);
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

  // Expose workbench URL for client-side UI slot mounting
  if (ctx.provide) {
    ctx.satdesign = {
      getUrl: () => `${baseUrl}/?embed=dsh`,
      ensureServer,
    };
  }

  // 1. Generate complete spacecraft from mission prompt or structured requirements
  registerToolCompat(ctx, {
    name: "satdesign_generate",
    description:
      "Design a complete commercial small satellite (Phase 0/A MDO, 3D tiered honeycomb layout, ECSS/Gilmore 16x16 thermal contours, 24h EOL SOC timeline, ICD audit & MBSE RTM) from a natural-language mission description or structured specs.",
    parameters: {
      type: "object",
      properties: {
        prompt: { type: "string", description: "Natural-language satellite mission requirements (Chinese or English)." },
        requirements: { type: "object", description: "Optional structured MissionRequirements override dict." },
      },
    },
    async execute(args = {}) {
      const url = await ensureServer();
      const data = await apiJson(url, "/api/design", {
        prompt: args.prompt || null,
        requirements: args.requirements || null,
      });
      const rec = data.pareto_candidates[data.recommended_index];
      return {
        workbench_url: `${url}/?embed=dsh`,
        design_id: data.design_id,
        mission_name: data.requirements.mission_name,
        wet_mass_kg: data.budgets.wet_mass_kg,
        total_cost_usd: Math.round(data.budgets.total_satellite_cost_usd),
        bus_dims_mm: data.budgets.bus_dims_m.map((x) => Math.round(x * 1000)),
        solar_array_m2: data.budgets.solar_array_area_m2,
        min_thermal_margin_c: rec.thermal_report.min_margin_c,
        min_soc_pct: data.mission_timeline?.min_soc_pct,
        icd_passed: data.icd_audit?.passed,
        rtm_summary: `${data.rtm.passed_count}/${data.rtm.total_count}`,
        overall_passed: data.overall_passed,
      };
    },
  });

  // 2. Incremental co-design modification via conversational intent
  registerToolCompat(ctx, {
    name: "satdesign_modify",
    description:
      "Apply incremental modifications to the active spacecraft (change orbit/lifetime/solar activity, swap COTS components, move & pin 3D parts) and return exact Before->After metric diff.",
    parameters: {
      type: "object",
      properties: {
        instruction: { type: "string", description: "Incremental modification instruction (e.g. '把轨道降到420km并换成FEEP电推')." },
      },
      required: ["instruction"],
    },
    async execute(args = {}) {
      const url = await ensureServer();
      const res = await apiJson(url, "/api/copilot/chat", { message: args.instruction });
      return {
        workbench_url: `${url}/?embed=dsh`,
        action: res.action,
        reply_zh: res.reply_zh,
        diff: res.diff || null,
        trade_study: res.trade_study || null,
      };
    },
  });

  // 3. Autonomous 3-path quantitative trade study
  registerToolCompat(ctx, {
    name: "satdesign_trade_study",
    description:
      "Autonomously run 3 real engineering trade paths (mass reduction, cost reduction, or thermal margin improvement) and return quantitative deltas.",
    parameters: {
      type: "object",
      properties: {
        focus: { type: "string", enum: ["mass", "cost", "thermal"], description: "Trade optimization focus." },
      },
    },
    async execute(args = {}) {
      const url = await ensureServer();
      const focusMap = { mass: "降重权衡对比", cost: "降成本权衡对比", thermal: "热控优化权衡对比" };
      const msg = focusMap[args.focus || "mass"] || "帮我做一下降重权衡对比 3 种路径";
      const res = await apiJson(url, "/api/copilot/chat", { message: msg });
      return { workbench_url: `${url}/?embed=dsh`, trade_study: res.trade_study || null, reply_zh: res.reply_zh };
    },
  });

  // 4. Inspect full engineering state & real-flight benchmarks
  registerToolCompat(ctx, {
    name: "satdesign_inspect",
    description: "Inspect current spacecraft MBSE RTM, 24h EOL timeline, ADCS inertia slew, ICD compatibility, thermal physics basis, and optional real-flight benchmarks.",
    parameters: {
      type: "object",
      properties: {
        include_benchmarks: { type: "boolean", description: "Include SkySat/Capella/ICEYE/Varda blind calibration benchmarks." },
      },
    },
    async execute(args = {}) {
      const url = await ensureServer();
      const data = await apiJson(url, "/api/latest");
      const rec = data.pareto_candidates[data.recommended_index];
      const out = {
        workbench_url: `${url}/?embed=dsh`,
        requirements: data.requirements,
        budgets: data.budgets,
        rtm: data.rtm,
        icd_audit: {
          passed: data.icd_audit?.passed,
          issues: data.icd_audit?.issues,
          warnings: data.icd_audit?.warnings,
        },
        mission_timeline: {
          passed: data.mission_timeline?.passed,
          min_soc_pct: data.mission_timeline?.min_soc_pct,
          adcs: data.mission_timeline?.adcs,
        },
        thermal_summary: {
          min_margin_c: rec.thermal_report.min_margin_c,
          solar_array_hot_c: rec.thermal_report.solar_array_hot_c,
          solar_array_cold_c: rec.thermal_report.solar_array_cold_c,
          cold_heater_power_w: rec.thermal_report.cold_heater_power_w,
        },
      };
      if (args.include_benchmarks) {
        out.benchmarks = await apiJson(url, "/api/benchmarks");
      }
      return out;
    },
  });

  // 5. Export engineering deliverables (STEP, STL, CalculiX .inp, CCSDS OEM, BOM CSV, Markdown Report)
  registerToolCompat(ctx, {
    name: "satdesign_export",
    description: "Get direct download links for STEP AP214 assembly, STL mesh, CalculiX .inp, CCSDS .oem, BOM .csv, or Phase A-B Markdown report.",
    parameters: {
      type: "object",
      properties: {
        format: { type: "string", enum: ["step", "stl", "calculix", "oem", "bom", "report", "json"] },
      },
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
