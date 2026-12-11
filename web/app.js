// SatDesign Studio V0.6 - Commercial AI4S Satellite Design, Constellation & Thermal Lab

const SUBSYSTEM_COLORS = {
  payload: "#38bdf8",
  obdh: "#a78bfa",
  adcs: "#f59e0b",
  adcs_sensor: "#fbbf24",
  eps: "#34d399",
  battery: "#10b981",
  comms: "#f472b6",
  ttc: "#fb7185",
  propulsion: "#f97316",
};

const PLANE_COLORS = ["#00e5ff", "#a78bfa", "#10f59b", "#fbbf24", "#f472b6", "#fb7185"];

// Deterministic Deep-Space Starfield (150 stars with parallax & spectral tint)
const STARFIELD = Array.from({ length: 150 }, (_, i) => {
  const s1 = Math.sin(i * 127.1 + 311.7) * 43758.5453;
  const s2 = Math.sin(i * 269.5 + 183.3) * 43758.5453;
  const s3 = Math.sin(i * 419.2 + 74.7) * 43758.5453;
  const r1 = s1 - Math.floor(s1);
  const r2 = s2 - Math.floor(s2);
  const r3 = s3 - Math.floor(s3);
  return {
    u: r1,
    v: r2,
    size: 0.6 + r3 * 1.5,
    alpha: 0.25 + r3 * 0.65,
    tint: r3 > 0.78 ? "#7dd3fc" : (r3 < 0.2 ? "#c4b5fd" : "#e2f1ff"),
  };
});

let currentDesign = null;
let activeCandidateIdx = 0;
let viewMode = "pbr"; // pbr | subsystem | thermal | orbit
let geomMode = "mesh"; // mesh (real STL/OBJ/STEP) | box (AABB)
let pbrCutaway = true; // true = translucent cutaway showing internal PBR meshes; false = full gold MLI cladding
let showFov = true;
let showHarness = true;
let showFairing = false;
let activeLauncherId = "CERES-1";
let selectedCompId = null;
let pinnedMap = {};
let standbyMode = false;
let standbyRafId = null;
let assemblyProgress = 1.0;
let assemblyRafId = null;
let assemblyHideTimer = null;
let lastStandbyUserText = "";

const CLARIFY_PRESETS = {
  bio: [
    {
      group: "payload",
      label: "① 实验载荷与回收",
      opts: [
        { label: "返回式生物/晶体舱 (PICA防热)", val: "返回式微重力生物制药与蛋白晶体实验舱（含PICA防热大底与伞舱）" },
        { label: "在轨显微培养舱 (不返回)", val: "在轨密封生物培养与荧光显微实验舱（不返回）" },
        { label: "紧凑 4U 蛋白晶体舱", val: "紧凑 4U 微重力蛋白晶体实验舱" },
      ],
    },
    {
      group: "orbit",
      label: "② 轨道与实验周期",
      opts: [
        { label: "450km LEO · 在轨 90 天", val: "450km LEO 低轨、在轨实验周期 90 天" },
        { label: "500km LEO · 在轨 180 天", val: "500km LEO 低轨、在轨实验周期 180 天" },
        { label: "400km LEO · 在轨 30 天", val: "400km LEO 低轨、在轨实验周期 30 天" },
      ],
    },
    {
      group: "constraint",
      label: "③ 微重力与温控红线",
      opts: [
        { label: "湿重 ≤180kg · 微重力 · 星上AI", val: "湿重上限 180kg、预算 300 万美元、搭载星上 AI 原位显微监测与 15–35℃ 恒温控制" },
        { label: "湿重 ≤120kg · 成本优先", val: "湿重上限 120kg、预算 220 万美元、成本优先" },
      ],
    },
  ],
  eo: [
    {
      group: "payload",
      label: "① 载荷与模式",
      opts: [
        { label: "0.8m 光学 + 红外火情", val: "0.8m 亚米光学+热红外火情监测" },
        { label: "X波段 SAR 雷达", val: "X波段 SAR 全天候监测" },
        { label: "宽幅红外普查", val: "宽幅热红外高频火情普查" },
      ],
    },
    {
      group: "orbit",
      label: "② 轨道与寿命",
      opts: [
        { label: "500km SSO · 5 年", val: "500km SSO 太阳同步轨道、寿命 5 年" },
        { label: "420km LEO · 3 年", val: "420km LEO 低轨、寿命 3 年" },
        { label: "550km SSO · 3 年", val: "550km SSO、寿命 3 年" },
      ],
    },
    {
      group: "constraint",
      label: "③ 约束与智能",
      opts: [
        { label: "湿重 ≤120kg · 星上 AI", val: "湿重上限 120kg、预算 250 万美元、搭载星上 AI 实时火点识别" },
        { label: "≤200kg · 成本优先", val: "湿重上限 200kg、成本优先" },
      ],
    },
  ],
};

function populateClarifyPicker(userText) {
  const picker = document.getElementById("clarifyPicker");
  if (!picker) return;
  const isBio = /生物|制药|晶体|材料|微重力|返回|蛋白|实验/.test(userText || "");
  const rows = isBio ? CLARIFY_PRESETS.bio : CLARIFY_PRESETS.eo;
  const rowsHtml = rows.map((r) => `
    <div class="cp-row" data-group="${r.group}">
      <span class="cp-label">${r.label}</span>
      <div class="cp-opts">
        ${r.opts.map((o) => `<button type="button" class="cp-opt" data-val="${o.val}">${o.label}</button>`).join("")}
      </div>
    </div>
  `).join("");
  picker.innerHTML = rowsHtml + `<button type="button" class="cp-confirm-btn" id="btnConfirmClarify">确认需求边界 · 启动 152 ms 求解并 3D 装星 →</button>`;
  picker.dataset.bound = "0";
  initClarifyPicker();
}

function setStandbyState(state) {
  const ov = document.getElementById("standbyOverlay");
  const tag = document.getElementById("standbyTag");
  const title = document.getElementById("standbyTitle");
  const sub = document.getElementById("standbySub");
  const s1 = document.getElementById("stStep1");
  const s2 = document.getElementById("stStep2");
  const s3 = document.getElementById("stStep3");
  const picker = document.getElementById("clarifyPicker");
  const hud = document.getElementById("hudInfo");

  if (state === "off") {
    standbyMode = false;
    if (standbyRafId) { cancelAnimationFrame(standbyRafId); standbyRafId = null; }
    if (ov) ov.style.display = "none";
    if (picker) picker.style.display = "none";
    return;
  }

  standbyMode = true;
  if (ov) ov.style.display = "flex";
  [s1, s2, s3].forEach((el) => { if (el) el.className = "st-step"; });
  if (picker) picker.style.display = state === "clarifying" ? "flex" : "none";

  if (state === "idle") {
    if (tag) tag.textContent = "STANDBY // ORBITAL DESIGN ENGINE READY";
    if (title) title.textContent = "等待左侧输入自然语言任务指令";
    if (sub) sub.textContent = "AI 总师将先追问澄清轨道、载荷与约束边界，再触发 152 ms 物理引擎闭环求解并现场 3D 装星";
    if (s1) s1.classList.add("active");
    if (hud) hud.textContent = "轨道物理引擎待命 · 请在左侧输入自然语言任务需求";
  } else if (state === "clarifying") {
    populateClarifyPicker(lastStandbyUserText);
    if (tag) tag.textContent = "PHASE 0 · CLARIFYING // 请点选确认三项关键总体指标";
    if (title) title.textContent = "交互式需求澄清：锁定载荷、轨道与约束红线";
    if (sub) sub.textContent = "拒绝拍脑袋猜数——请依次点选下方三项核心任务边界，确认后立即启动确定性求解与三维装星";
    if (s1) s1.classList.add("done");
    if (s2) s2.classList.add("active");
    if (hud) hud.textContent = "需求澄清阶段 · 请在中央面板点选确认载荷、轨道与约束红线";
  } else if (state === "solving") {
    if (tag) tag.textContent = "PHASE A · SOLVING // 152 ms 多学科耦合求解中";
    if (title) title.textContent = "正在执行轨道 / 链路 / 能源 / 装星 / 热控闭环求解...";
    if (sub) sub.textContent = "匹配 160 款真实 COTS 飞行单机，计算 0.0 cm³ 无干涉三维装配与太阳翼包络";
    if (s1) s1.classList.add("done");
    if (s2) s2.classList.add("done");
    if (s3) s3.classList.add("active");
    if (hud) hud.textContent = "物理内核求解中 · 即将启动三维自动装星动画...";
  }

  if (!standbyRafId) {
    let lastTs = performance.now();
    const tick = (now) => {
      if (!standbyMode) { standbyRafId = null; return; }
      const dt = Math.min(0.05, (now - lastTs) / 1000);
      lastTs = now;
      camYaw += dt * 0.09;
      const renderer = ensurePbrRenderer();
      if (renderer && renderer.supported) {
        renderer.renderStandbyEarth(camYaw, camPitch);
      }
      standbyRafId = requestAnimationFrame(tick);
    };
    standbyRafId = requestAnimationFrame(tick);
  }
}

function initClarifyPicker() {
  const picker = document.getElementById("clarifyPicker");
  if (!picker || picker.dataset.bound === "1") return;
  picker.dataset.bound = "1";
  picker.querySelectorAll(".cp-row").forEach((row) => {
    row.querySelectorAll(".cp-opt").forEach((btn) => {
      btn.addEventListener("click", () => {
        row.querySelectorAll(".cp-opt").forEach((b) => b.classList.remove("selected"));
        btn.classList.add("selected");
      });
    });
  });
  const confirmBtn = document.getElementById("btnConfirmClarify");
  if (confirmBtn) {
    confirmBtn.addEventListener("click", () => {
      const picks = [];
      picker.querySelectorAll(".cp-row").forEach((row) => {
        const sel = row.querySelector(".cp-opt.selected") || row.querySelector(".cp-opt");
        if (sel && sel.dataset.val) picks.push(sel.dataset.val);
      });
      const promptMsg = "请按全新卫星重新设计：" + picks.join("，");
      sendChatMessage(promptMsg);
    });
  }
}

function playAssemblyAnimation(durationMs = 6800) {
  if (assemblyRafId) { cancelAnimationFrame(assemblyRafId); assemblyRafId = null; }
  if (assemblyHideTimer) { clearTimeout(assemblyHideTimer); assemblyHideTimer = null; }
  setStandbyState("off");
  if (viewMode !== "pbr") setViewMode("pbr");

  const params = new URLSearchParams(window.location.search);
  const customDur = parseInt(params.get("anim") || "", 10);
  const finalDur = (!isNaN(customDur) && customDur >= 1500) ? customDur : durationMs;

  const hud = document.getElementById("assemblyHud");
  const startYaw = camYaw - 0.42;
  const targetYaw = camYaw;
  const t0 = performance.now();
  assemblyProgress = 0.0;

  const step = (now) => {
    const p = Math.min(1.0, (now - t0) / finalDur);
    assemblyProgress = p;
    const easeCam = 1 - Math.pow(1 - p, 3);
    camYaw = startYaw + (targetYaw - startYaw) * easeCam;

    if (hud) {
      hud.style.display = "block";
      hud.classList.remove("done");
      const nUnits = currentDesign && currentDesign.pareto_candidates && currentDesign.pareto_candidates[activeCandidateIdx]
        ? currentDesign.pareto_candidates[activeCandidateIdx].placements.length : 9;
      if (p < 0.28) {
        hud.textContent = "[1/3] 构建 12 mm 铝蜂窝承力构型与钛合金分离环...";
      } else if (p < 0.64) {
        hud.textContent = `[2/3] ${nUnits} 款 COTS 飞行单机依次无干涉落位与 3D 避障布线 (0.0 cm³)...`;
      } else if (p < 0.96) {
        hud.textContent = "[3/3] 展开 GaAs 双太阳翼铰链与 OSR 散热包覆...";
      } else {
        const wet = currentDesign && currentDesign.budgets ? currentDesign.budgets.wet_mass_kg.toFixed(1) : "--";
        hud.textContent = `✓ 三维装星与多学科物理闭环完成 · 湿重 ${wet} kg · 0.0 cm³ 碰撞`;
        hud.classList.add("done");
      }
    }

    render3D();
    if (p < 1.0) {
      assemblyRafId = requestAnimationFrame(step);
    } else {
      assemblyRafId = null;
      assemblyProgress = 1.0;
      render3D();
      assemblyHideTimer = setTimeout(() => {
        if (hud) hud.style.display = "none";
      }, 2600);
    }
  };
  assemblyRafId = requestAnimationFrame(step);
}

// 3D Camera State
let camYaw = 0.65;
let camPitch = 0.42;
let camZoom = 1.0;
let isDragging = false;
let lastMouse = { x: 0, y: 0 };

const canvas = document.getElementById("viewport3d");
const ctx = canvas.getContext("2d");
const pbrCanvas = document.getElementById("viewportPbr");
let pbrRenderer = null;

function ensurePbrRenderer() {
  if (!pbrRenderer && window.SatellitePBRRenderer) {
    pbrRenderer = new window.SatellitePBRRenderer(pbrCanvas);
  }
  return pbrRenderer;
}

function resizeCanvas() {
  const rect = canvas.parentElement.getBoundingClientRect();
  const dpr = window.devicePixelRatio || 1;
  const cw = Math.max(300, Math.floor(rect.width * dpr));
  const ch = Math.max(300, Math.floor(rect.height * dpr));
  canvas.width = cw;
  canvas.height = ch;
  pbrCanvas.width = cw;
  pbrCanvas.height = ch;
  ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
  render3D();
  if (currentDesign && currentDesign.transient_thermal) {
    renderTransientChart(currentDesign.transient_thermal);
  }
}
window.addEventListener("resize", resizeCanvas);

[canvas, pbrCanvas].forEach((cv) => {
  cv.addEventListener("mousedown", (e) => {
    isDragging = true;
    lastMouse = { x: e.clientX, y: e.clientY };
  });
  cv.addEventListener("wheel", (e) => {
    e.preventDefault();
    camZoom = Math.max(0.45, Math.min(2.6, camZoom * (e.deltaY > 0 ? 0.92 : 1.08)));
    render3D();
  }, { passive: false });
  cv.addEventListener("dblclick", () => {
    camYaw = 0.65; camPitch = 0.42; camZoom = 1.0;
    render3D();
  });
});
window.addEventListener("mouseup", () => { isDragging = false; });
window.addEventListener("mousemove", (e) => {
  if (!isDragging) return;
  const dx = e.clientX - lastMouse.x;
  const dy = e.clientY - lastMouse.y;
  lastMouse = { x: e.clientX, y: e.clientY };
  camYaw += dx * 0.008;
  camPitch = Math.max(-1.45, Math.min(1.45, camPitch + dy * 0.008));
  render3D();
});

// 3D View mode switcher
function setViewMode(mode) {
  viewMode = mode;
  document.querySelectorAll(".mode-btn").forEach((b) => {
    b.classList.toggle("active", b.dataset.mode === mode);
  });
  const isPbr = mode === "pbr";
  const isOrbit = mode === "orbit";
  const isThermal = mode === "thermal";
  const isSub = mode === "subsystem";
  canvas.style.display = isPbr ? "none" : "block";
  pbrCanvas.style.display = (isPbr || isOrbit || isThermal || isSub) ? "block" : "none";
  document.getElementById("thermalLegend").style.display = isThermal ? "flex" : "none";
  document.getElementById("pbrControls").style.display = (isPbr || isThermal || isSub) ? "inline-flex" : "none";
  render3D();
}
document.getElementById("btnToggleCutaway").addEventListener("click", (ev) => {
  pbrCutaway = !pbrCutaway;
  ev.currentTarget.textContent = pbrCutaway ? "半剖视" : "全包覆";
  ev.currentTarget.classList.toggle("active", pbrCutaway);
  render3D();
});
document.getElementById("btnSavePng").addEventListener("click", () => {
  if (!currentDesign) return;
  render3D();
  const srcCanvas = viewMode === "pbr" ? pbrCanvas : canvas;
  const a = document.createElement("a");
  a.download = `${currentDesign.requirements.mission_name.toLowerCase()}_pbr_render.png`;
  a.href = srcCanvas.toDataURL("image/png");
  a.click();
});
document.querySelectorAll(".mode-btn").forEach((btn) => {
  btn.addEventListener("click", () => setViewMode(btn.dataset.mode));
});
document.querySelectorAll(".geom-btn").forEach((btn) => {
  btn.addEventListener("click", () => {
    geomMode = btn.dataset.geom;
    document.querySelectorAll(".geom-btn").forEach((b) => b.classList.toggle("active", b.dataset.geom === geomMode));
    render3D();
  });
});
document.getElementById("btnToggleFov").addEventListener("click", (ev) => {
  showFov = !showFov;
  ev.currentTarget.classList.toggle("active", showFov);
  render3D();
});
document.getElementById("btnToggleHarness").addEventListener("click", (ev) => {
  showHarness = !showHarness;
  ev.currentTarget.classList.toggle("active", showHarness);
  render3D();
});
document.getElementById("btnToggleFairing").addEventListener("click", (ev) => {
  showFairing = !showFairing;
  ev.currentTarget.classList.toggle("active", showFairing);
  render3D();
});
function switchWbTab(tab) {
  document.querySelectorAll(".wb-tab-btn").forEach((b) => b.classList.toggle("active", b.dataset.wbtab === tab));
  const isVp = tab === "viewport";
  document.getElementById("wb-viewport").classList.toggle("active", isVp);
  document.getElementById("wb-analysis").classList.toggle("active", !isVp);
  if (tab === "rtm") {
    document.querySelectorAll(".rtab-btn").forEach((b) => b.classList.toggle("active", b.dataset.rtab === "rtm"));
    document.querySelectorAll(".rtab-pane").forEach((p) => p.classList.toggle("active", p.id === "rtab-rtm"));
  } else if (tab === "analysis") {
    const activeR = document.querySelector(".rtab-btn.active");
    if (!activeR || activeR.dataset.rtab === "rtm") {
      document.querySelectorAll(".rtab-btn").forEach((b) => b.classList.toggle("active", b.dataset.rtab === "mdo"));
      document.querySelectorAll(".rtab-pane").forEach((p) => p.classList.toggle("active", p.id === "rtab-mdo"));
    }
  } else {
    requestAnimationFrame(resizeCanvas);
  }
}

document.querySelectorAll(".wb-tab-btn").forEach((btn) => {
  btn.addEventListener("click", () => switchWbTab(btn.dataset.wbtab));
});

document.querySelectorAll(".left-tab-btn").forEach((btn) => {
  btn.addEventListener("click", () => {
    const t = btn.dataset.ltab;
    document.querySelectorAll(".left-tab-btn").forEach((b) => b.classList.toggle("active", b.dataset.ltab === t));
    document.querySelectorAll(".left-pane").forEach((p) => p.classList.toggle("active", p.id === `ltab-${t}`));
  });
});

document.getElementById("btnToggleSidebar").addEventListener("click", () => {
  document.getElementById("leftSlot").classList.toggle("collapsed");
  setTimeout(resizeCanvas, 220);
});

const exportMenuBtn = document.getElementById("btnExportMenu");
const exportDropdown = document.getElementById("exportDropdown");
if (exportMenuBtn && exportDropdown) {
  exportMenuBtn.addEventListener("click", (ev) => {
    ev.stopPropagation();
    exportDropdown.classList.toggle("open");
  });
  document.addEventListener("click", () => exportDropdown.classList.remove("open"));
}

function switchToOrbit3D() {
  switchWbTab("viewport");
  setViewMode("orbit");
}

// Right panel analysis tabs
document.querySelectorAll(".rtab-btn").forEach((btn) => {
  btn.addEventListener("click", () => {
    document.querySelectorAll(".rtab-btn").forEach((b) => b.classList.remove("active"));
    document.querySelectorAll(".rtab-pane").forEach((p) => p.classList.remove("active"));
    btn.classList.add("active");
    document.getElementById(`rtab-${btn.dataset.rtab}`).classList.add("active");
    if (btn.dataset.rtab === "ai4s" && currentDesign && currentDesign.transient_thermal) {
      renderTransientChart(currentDesign.transient_thermal);
    }
  });
});

function loadExample(type) {
  const el = document.getElementById("promptInput");
  if (type === "bio") {
    el.value = "设计一颗 450km 倾斜低轨（倾角42度）返回式太空生物实验卫星，搭载微重力细胞培养与蛋白结晶再入返回舱，带星上AI实时显微调控，寿命2年，湿重上限150kg";
    document.getElementById("maxBudgetM").value = "2.2";
    document.getElementById("sampleReturn").checked = true;
  } else if (type === "oss") {
    el.value = "使用 OreSat 和 PyCubed 开源原厂模型设计一颗 500km 太阳同步轨道光学与在轨技术验证微纳卫星，带星上AI，寿命2年，成本优先，湿重上限100kg";
    document.getElementById("maxBudgetM").value = "1.5";
    document.getElementById("sampleReturn").checked = false;
  } else if (type === "sar") {
    el.value = "设计一颗 520km 太阳同步轨道、X波段 SAR 雷达卫星、寿命 5 年、带星上AI、湿重上限 200kg";
    document.getElementById("maxBudgetM").value = "2.5";
    document.getElementById("sampleReturn").checked = false;
  } else {
    el.value = "设计一颗 600km 倾斜低轨 Ka宽带通信小卫星、倾角53度、寿命5年、成本优先、湿重上限200kg";
    document.getElementById("maxBudgetM").value = "2.2";
    document.getElementById("sampleReturn").checked = false;
  }
  runDesign(true);
}

function downloadExport(fmt) {
  window.location.href = `/api/export?format=${fmt}&candidate=${activeCandidateIdx}`;
}

async function runDesign(usePrompt = false) {
  const btn = usePrompt ? document.getElementById("btnRunPrompt") : document.getElementById("btnRunForm");
  const oldText = btn.textContent;
  btn.textContent = "MDO & AI4S 寻优中...";
  btn.disabled = true;

  try {
    const body = {
      seed: 42,
      requirements: {
        mission_type: document.getElementById("missionType").value,
        orbit_type: document.getElementById("orbitType").value,
        altitude_km: parseFloat(document.getElementById("altitudeKm").value) || 500,
        lifetime_years: parseFloat(document.getElementById("lifetimeYears").value) || 5,
        target_resolution_m: parseFloat(document.getElementById("resolutionM").value) || 1.0,
        max_wet_mass_kg: parseFloat(document.getElementById("maxWetMass").value) || 180,
        max_budget_usd: (parseFloat(document.getElementById("maxBudgetM").value) || 2.0) * 1e6,
        optimization_goal: document.getElementById("optGoal").value,
        solar_activity: (document.getElementById("solarActivity") || {}).value || "moderate",
        onboard_ai: document.getElementById("onboardAi").checked,
        sample_return: document.getElementById("sampleReturn").checked,
        pinned_components: usePrompt ? {} : pinnedMap,
      },
    };
    if (usePrompt) {
      body.prompt = document.getElementById("promptInput").value;
      pinnedMap = {};
    }

    const resp = await fetch("/api/design", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
    });
    const data = await resp.json();
    applyDesignData(data, { animateAssembly: true });
  } finally {
    btn.textContent = oldText;
    btn.disabled = false;
  }
}

document.getElementById("btnRunPrompt").addEventListener("click", () => runDesign(true));
document.getElementById("btnRunForm").addEventListener("click", () => runDesign(false));

function applyDesignData(data, opts = {}) {
  setStandbyState("off");
  currentDesign = data;
  activeCandidateIdx = data.recommended_index || 0;

  const r = data.requirements;
  pinnedMap = Object.assign({}, r.pinned_components || {});
  document.getElementById("missionType").value = r.mission_type;
  document.getElementById("orbitType").value = r.orbit_type;
  document.getElementById("altitudeKm").value = r.altitude_km;
  document.getElementById("lifetimeYears").value = r.lifetime_years;
  document.getElementById("resolutionM").value = r.target_resolution_m;
  document.getElementById("maxWetMass").value = r.max_wet_mass_kg;
  document.getElementById("maxBudgetM").value = (r.max_budget_usd / 1e6).toFixed(1);
  document.getElementById("optGoal").value = r.optimization_goal;
  const saEl = document.getElementById("solarActivity");
  if (saEl) saEl.value = r.solar_activity || "moderate";
  document.getElementById("onboardAi").checked = !!r.onboard_ai;
  document.getElementById("sampleReturn").checked = !!r.sample_return;

  const pill = document.getElementById("overallStatus");
  pill.textContent = data.overall_passed ? `PASS · ${data.design_id}` : `WARN · ${data.design_id}`;
  pill.className = "status-pill" + (data.overall_passed ? "" : " warn");

  const undoBtn = document.getElementById("btnChatUndo");
  if (undoBtn) undoBtn.disabled = !data.can_undo;

  renderParetoTabs();
  renderCurrentCandidate();
  if (data.rtm) renderRtmTable(data.rtm);
  if (data.constellation) renderConstellationPanel(data.constellation);
  if (data.transient_thermal) renderTransientChart(data.transient_thermal);
  if (opts && opts.animateAssembly) {
    playAssemblyAnimation(opts.durationMs || 3600);
  }
}

function renderParetoTabs() {
  const wrap = document.getElementById("paretoTabs");
  wrap.innerHTML = "";
  currentDesign.pareto_candidates.forEach((cand, idx) => {
    const btn = document.createElement("button");
    btn.className = "tab-btn" + (idx === activeCandidateIdx ? " active" : "");
    btn.textContent = `${cand.label_zh} (${cand.overall_score.toFixed(0)}分)`;
    btn.onclick = () => {
      activeCandidateIdx = idx;
      renderParetoTabs();
      renderCurrentCandidate();
    };
    wrap.appendChild(btn);
  });
}

function renderCurrentCandidate() {
  if (!currentDesign) return;
  const b = currentDesign.budgets;
  const o = currentDesign.orbit;
  const cand = currentDesign.pareto_candidates[activeCandidateIdx];
  const tr = cand.thermal_report;
  const isRec = activeCandidateIdx === currentDesign.recommended_index;

  document.getElementById("activeCandidateBadge").textContent =
    `${cand.label_zh}${isRec ? " · 推荐" : " · 对比视图"}`;

  // Update DSH Top Bar & Bottom Monochrome Telemetry Strip
  const req = currentDesign.requirements;
  const mn = document.getElementById("wbMissionName");
  const om = document.getElementById("wbOrbitMeta");
  if (mn) mn.textContent = req.mission_name;
  if (om) om.textContent = `${req.altitude_km}km ${req.orbit_type} · ${req.lifetime_years}yr`;
  const tmMass = document.getElementById("tmMass");
  const tmCost = document.getElementById("tmCost");
  const tmTherm = document.getElementById("tmTherm");
  const tmFreq = document.getElementById("tmFreq");
  const tmBus = document.getElementById("tmBus");
  const tmRtm = document.getElementById("tmRtm");
  if (tmMass) { tmMass.textContent = `${b.wet_mass_kg} kg`; tmMass.className = "v " + (b.mass_pass ? "" : "warn"); }
  if (tmCost) { tmCost.textContent = `$${(b.total_satellite_cost_usd / 1e6).toFixed(2)}M`; tmCost.className = "v " + (b.budget_pass ? "" : "warn"); }
  if (tmTherm) { tmTherm.textContent = `${tr.min_margin_c >= 0 ? "+" : ""}${tr.min_margin_c}°C`; tmTherm.className = "v " + (tr.verification_gate_passed ? "pass" : "warn"); }
  const femHz = (cand.high_fidelity && cand.high_fidelity.struct_fem) ? cand.high_fidelity.struct_fem.f1_governing_hz : b.est_first_mode_hz;
  if (tmFreq) { tmFreq.textContent = `${femHz} Hz`; }
  if (tmBus) { tmBus.textContent = b.bus_dims_m.map((x) => Math.round(x * 1000)).join("×") + " mm"; }
  if (tmRtm && currentDesign.rtm) {
    const rtm = currentDesign.rtm;
    tmRtm.textContent = `${rtm.passed_count}/${rtm.total_count} ${rtm.all_passed ? "PASS" : "WARN"}`;
    tmRtm.className = "v " + (rtm.all_passed ? "pass" : "warn");
  }

  // KPI Grid
  const kpis = [
    {
      label: "整星湿重 (含20%干重余量)",
      val: `${b.wet_mass_kg} kg`,
      sub: `上限 ${currentDesign.requirements.max_wet_mass_kg} kg (${b.mass_margin_pct >= 0 ? "+" : ""}${b.mass_margin_pct}%)`,
      pass: b.mass_pass,
    },
    {
      label: "预估单星总成本",
      val: `$${(b.total_satellite_cost_usd / 1000).toFixed(0)}k`,
      sub: `上限 $${(currentDesign.requirements.max_budget_usd / 1e6).toFixed(1)}M · 交期 ${b.critical_lead_time_weeks}w`,
      pass: b.budget_pass,
    },
    {
      label: "轨道平均功耗 / 太阳翼",
      val: `${b.orbit_avg_power_w} W`,
      sub: `翼面积 ${b.solar_array_area_m2} m² · DOD ${b.battery_dod_pct}%`,
      pass: b.power_pass,
    },
    {
      label: "数传链路余量",
      val: `${b.link_margin_db >= 0 ? "+" : ""}${b.link_margin_db} dB`,
      sub: `${b.downlink_rate_mbps} Mbps · ${b.downlink_capacity_gb_day}/${b.daily_data_volume_gb} GB/d`,
      pass: b.link_pass,
    },
    {
      label: "整星包络 & 结构基频",
      val: `${b.est_first_mode_hz} Hz`,
      sub: `${b.bus_dims_m.map((x) => (x * 1000).toFixed(0)).join("×")} mm`,
      pass: b.structure_pass,
    },
    {
      label: "轨道特性",
      val: `${o.altitude_km} km`,
      sub: `i=${o.inclination_deg}° · 地影 ${o.eclipse_duration_min} min`,
      pass: true,
    },
  ];
  document.getElementById("kpiGrid").innerHTML = kpis
    .map((k) => `<div class="kpi ${k.pass ? "pass" : "fail"}"><div class="label">${k.label}</div><div class="val">${k.val}</div><div class="sub">${k.sub}</div></div>`)
    .join("");

  // Layout Metrics
  document.getElementById("layoutMetrics").innerHTML = `
    <div class="metric-item"><span>质心偏移 (CoM)</span><strong>${cand.com_offset_mm.toFixed(1)} mm</strong></div>
    <div class="metric-item"><span>几何干涉检查</span><strong style="color:${cand.collision_free ? "var(--pass)" : "var(--fail)"}">${cand.collision_free ? "0 干涉 (PASS)" : cand.overlap_volume_cm3 + " cm³"}</strong></div>
    <div class="metric-item"><span>主惯量 (Ixx/Iyy/Izz)</span><strong>${cand.moi_kg_m2.map((v) => v.toFixed(1)).join(" / ")}</strong></div>
    <div class="metric-item"><span>线束估算长度</span><strong>${cand.est_harness_length_m.toFixed(1)} m</strong></div>
  `;

  // Thermal Summary + Authoritative ECSS/Gilmore Physics Basis + Table
  const basisHtml = Array.isArray(tr.physics_basis) && tr.physics_basis.length
    ? `<div style="margin-top:6px;font-size:10.5px;color:#a1a1aa;line-height:1.5;">` + tr.physics_basis.map((x) => `· ${x}`).join("<br>") + `</div>`
    : "";
  document.getElementById("thermalSummary").innerHTML =
    `太阳翼 WCH <strong>+${tr.solar_array_hot_c ?? 68.4}°C</strong> / WCC <strong>${tr.solar_array_cold_c ?? -69.4}°C</strong> · ` +
    `生存加热片 <strong>${tr.cold_heater_power_w ?? 0} W</strong> · ` +
    `最小热裕度 <strong style="color:${tr.verification_gate_passed ? "var(--pass)" : "var(--fail)"}">${tr.min_margin_c >= 0 ? "+" : ""}${tr.min_margin_c}°C</strong>` +
    basisHtml;

  document.getElementById("thermalTableBody").innerHTML = tr.components
    .map((c) => {
      const m = Math.min(c.hot_margin_c, c.cold_margin_c);
      return `<tr>
        <td title="${c.component_id}">${c.name_zh.slice(0, 12)}</td>
        <td>${c.temp_hot_c.toFixed(1)}°</td>
        <td>${c.temp_cold_c.toFixed(1)}°</td>
        <td>${c.surrogate_hot_c.toFixed(1)}°</td>
        <td>${m >= 0 ? "+" : ""}${m.toFixed(1)}°</td>
        <td class="${c.passed ? "tag-pass" : "tag-fail"}">${c.passed ? "PASS" : "FAIL"}</td>
      </tr>`;
    })
    .join("");

  // Selected component HUD + Interactive X/Y/Z Fine-Tuner
  const selHud = document.getElementById("selectedHud");
  const tuner = document.getElementById("compTuner");
  const selP = cand.placements.find((x) => x.id === selectedCompId);
  if (selP) {
    tuner.style.display = "block";
    document.getElementById("tunerTitle").textContent = `微调: ${selP.name_zh.slice(0, 14)}`;
    const hx = Math.round((b.bus_dims_m[0] / 2 - b.wall_thickness_m) * 1000);
    const hy = Math.round((b.bus_dims_m[1] / 2 - b.wall_thickness_m) * 1000);
    const hz = Math.round((b.bus_dims_m[2] / 2 - b.wall_thickness_m) * 1000);
    const tx = document.getElementById("tuneX"), ty = document.getElementById("tuneY"), tz = document.getElementById("tuneZ");
    tx.min = -hx; tx.max = hx; tx.value = Math.round(selP.center_m[0] * 1000);
    ty.min = -hy; ty.max = hy; ty.value = Math.round(selP.center_m[1] * 1000);
    tz.min = -hz; tz.max = hz; tz.value = Math.round(selP.center_m[2] * 1000);
    document.getElementById("tuneXVal").textContent = tx.value;
    document.getElementById("tuneYVal").textContent = ty.value;
    document.getElementById("tuneZVal").textContent = tz.value;
  } else {
    tuner.style.display = "none";
  }

  if (selP && viewMode !== "orbit") {
    const selT = tr.components.find((c) => c.component_id === selP.id);
    const ms = selP.mesh_stats;
    selHud.style.display = "block";
    selHud.innerHTML =
      `<strong>${selP.name_zh}</strong><br>` +
      `<span style="color:#93c5fd">${selP.vendor || ""} · ${selP.id}</span><br>` +
      `质量 ${selP.mass_kg}kg · 热耗 ${selP.heat_dissipation_w}W · 尺寸 ${selP.dimensions_m.map((v) => (v * 1000).toFixed(0)).join("×")}mm<br>` +
      `坐标 (${selP.center_m.map((v) => (v * 1000).toFixed(0)).join(", ")})mm` +
      (selT ? `<br>热控: 高温 ${selT.temp_hot_c}°C / 低温 ${selT.temp_cold_c}°C` : "") +
      (ms && ms.has_asset ? `<br><span style="color:#4ade80">3D 资产: ${ms.filename} (${ms.triangles} 面)</span>` : "") +
      (selP.datasheet_source ? `<br><span style="color:#8fa3bf;font-size:10px">来源: ${selP.datasheet_source}</span>` : "");
  } else {
    selHud.style.display = "none";
  }

  if (cand.spatial) {
    renderSpatialPanel(cand.spatial);
  }
  if (cand.science_env) {
    renderScienceEnvPanel(cand.science_env, cand.high_fidelity ? cand.high_fidelity.rad_3d : null);
  }
  if (cand.high_fidelity) {
    renderHighFidelityPanel(cand.high_fidelity, currentDesign.orbit_rk4);
  }
  renderTimelineAndIcd(currentDesign);
  renderSnapshotsAndFidelity(currentDesign);

  // Component Pinning List
  const listEl = document.getElementById("componentList");
  listEl.innerHTML = "";
  cand.placements.forEach((p) => {
    const item = document.createElement("div");
    item.className = "comp-item" + (selectedCompId === p.id ? " selected" : "");
    const color = SUBSYSTEM_COLORS[p.subsystem] || "#94a3b8";
    const isPinned = Boolean(pinnedMap[p.id] || p.pinned);
    item.innerHTML = `
      <div class="comp-meta">
        <div class="swatch" style="background:${color}"></div>
        <div>
          <div class="comp-title">${p.name_zh}</div>
          <div class="comp-sub">${p.mass_kg}kg · ${p.heat_dissipation_w}W · (${p.center_m.map((v) => (v * 1000).toFixed(0)).join(",")})mm</div>
        </div>
      </div>
      <label class="pin-toggle">
        <input type="checkbox" ${isPinned ? "checked" : ""} /> 锁定
      </label>
    `;
    item.addEventListener("click", (ev) => {
      if (ev.target.tagName === "INPUT") return;
      selectedCompId = selectedCompId === p.id ? null : p.id;
      renderCurrentCandidate();
    });
    item.querySelector("input").addEventListener("change", (ev) => {
      if (ev.target.checked) pinnedMap[p.id] = p.center_m.slice();
      else delete pinnedMap[p.id];
    });
    listEl.appendChild(item);
  });

  // Dynamic candidate-aware review notes!
  const llmSt = currentDesign.llm_status;
  const llmBadge = document.getElementById("llmBadge");
  if (llmBadge && llmSt) {
    if (llmSt.last_used_llm) {
      llmBadge.textContent = `⚙ ${llmSt.provider} · ${llmSt.model}`;
      llmBadge.className = "badge badge-pass";
    } else if (llmSt.configured) {
      llmBadge.textContent = `⚙ ${llmSt.provider} (就绪)`;
      llmBadge.className = "badge";
    } else {
      llmBadge.textContent = "⚙ 离线解析模式";
      llmBadge.className = "badge";
    }
  }

  const escHtml = (s) => String(s).replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;");
  const llmNotes = (currentDesign.copilot_notes || []).filter(
    (n) => n.startsWith("🤖") || n.startsWith("🧠") || n.includes("DeepSeek")
  );
  const dynamicNotes = [
    ...llmNotes,
    `整星 MDO 经 ${b.mdo_iterations} 次迭代收敛：湿重 ${b.wet_mass_kg} kg（余量 ${b.mass_margin_pct >= 0 ? "+" : ""}${b.mass_margin_pct}%），太阳翼 ${b.solar_array_area_m2} m²，总成本预估 $${b.total_satellite_cost_usd.toLocaleString()}。`,
    `当前视图 [${cand.label_zh}]：质心偏移 ${cand.com_offset_mm.toFixed(1)} mm，${cand.collision_free ? "0 几何干涉" : "存在干涉 (" + cand.overlap_volume_cm3 + " cm³)"}，3D A* 避障线束 ${cand.est_harness_length_m.toFixed(1)} m，综合评分 ${cand.overall_score.toFixed(0)} 分。`,
    `热搜索代理提速 ${tr.surrogate_speedup_x}x（拟合集总网络 MAE = ${tr.surrogate_mae_c}°C，非在轨实测误差），Phase 0/A 集总热控最小裕度 ${tr.min_margin_c >= 0 ? "+" : ""}${tr.min_margin_c}°C（${tr.verification_gate_passed ? "概念门控通过" : "热控未通过"}，建议保留 ±10°C 概念不确定度）。`,
  ];
  if (cand.spatial && cand.spatial.fov) {
    const blocked = cand.spatial.fov.cones.filter((c) => !c.clear);
    dynamicNotes.push(
      blocked.length === 0
        ? `视场锥遮挡校核 PASS：全部 ${cand.spatial.fov.cones.length} 个敏感器/载荷视场无遮挡。`
        : `⚠️ 视场遮挡告警：${blocked.map((c) => `${c.name_zh} 被 ${c.blockers.join(",")} 遮挡`).join("；")}。`
    );
  }
  if (cand.science_env) {
    const mg = cand.science_env.microgravity;
    const rad = cand.science_env.radiation;
    const re = cand.science_env.reentry;
    dynamicNotes.push(
      `微重力与辐射校核：准稳态 ${mg.quasi_steady_ug} µg / 峰值 ${mg.peak_total_ug} µg（${mg.passed ? "PASS" : "FAIL"}）；生物剂量 ${rad.bio_dose_mgy_day} mGy/day（${rad.orbit_radiation_grade}）。`
    );
    if (re) {
      dynamicNotes.push(
        `再入返回舱校核 [${re.capsule_id}]：离轨 ΔV ${re.deorbit_dv_m_s} m/s，峰值过载 ${re.peak_decel_g} g，驻点热流 ${re.peak_heat_flux_w_cm2} W/cm²（PICA 厚度 ${re.req_tps_thickness_mm} mm，主伞 Ø${re.chute_dia_m} m，${re.passed ? "PASS" : "FAIL"}）。`
      );
    }
  }
  (currentDesign.warnings || []).forEach((w) => dynamicNotes.push(`⚠️ 告警：${w}`));
  document.getElementById("copilotNotes").innerHTML = dynamicNotes.map((n) => `<li>${escHtml(n)}</li>`).join("");

  const allFormulas = Object.assign({}, o.formulas, b.formulas);
  document.getElementById("formulaTrail").textContent = Object.entries(allFormulas)
    .map(([k, v]) => `[${k}] ${v}`)
    .join("\n");

  render3D();
}

// ---------- Interactive Component Fine-Tuning & V0.8 Spatial Panel ----------
["tuneX", "tuneY", "tuneZ"].forEach((id) => {
  document.getElementById(id).addEventListener("input", (ev) => {
    document.getElementById(`${id}Val`).textContent = ev.target.value;
  });
});

async function submitComponentTune(rotateXY = false) {
  if (!currentDesign || !selectedCompId) return;
  const xM = parseFloat(document.getElementById("tuneX").value) / 1000.0;
  const yM = parseFloat(document.getElementById("tuneY").value) / 1000.0;
  const zM = parseFloat(document.getElementById("tuneZ").value) / 1000.0;
  const btn = document.getElementById("btnApplyTune");
  const oldTxt = btn.textContent;
  btn.textContent = "实时校核中...";
  btn.disabled = true;
  try {
    const resp = await fetch("/api/layout/update-component", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        candidate_index: activeCandidateIdx,
        component_id: selectedCompId,
        center_m: [xM, yM, zM],
        rotate_xy: rotateXY,
        pinned: true,
      }),
    });
    const data = await resp.json();
    if (!data.error) {
      const keepIdx = data.active_candidate_index ?? activeCandidateIdx;
      currentDesign = data;
      activeCandidateIdx = keepIdx;
      const updatedP = currentDesign.pareto_candidates[activeCandidateIdx].placements.find((x) => x.id === selectedCompId);
      if (updatedP) pinnedMap[selectedCompId] = updatedP.center_m.slice();
      renderParetoTabs();
      renderCurrentCandidate();
    }
  } finally {
    btn.textContent = oldTxt;
    btn.disabled = false;
  }
}
document.getElementById("btnApplyTune").addEventListener("click", () => submitComponentTune(false));
document.getElementById("btnRotateXY").addEventListener("click", () => submitComponentTune(true));

function renderHighFidelityPanel(hf, rk4) {
  // 1. 3D Timoshenko FEM
  const fem = hf.struct_fem;
  document.getElementById("femSummary").innerHTML =
    `主控基频 <strong style="color:${fem.passed ? "var(--pass)" : "var(--fail)"}">${fem.f1_governing_hz} Hz</strong> · 安全裕度 MoS <strong>${fem.margin_of_safety >= 0 ? "+" : ""}${fem.margin_of_safety}</strong> · ${fem.passed ? "PASS" : "FAIL"}`;
  document.getElementById("femGrid").innerHTML = `
    <div class="metric-item"><span>横向一阶 X / Y</span><strong>${fem.f1_lat_x_hz} / ${fem.f1_lat_y_hz} Hz</strong></div>
    <div class="metric-item"><span>轴向一阶 Z</span><strong>${fem.f1_axial_z_hz} Hz</strong></div>
    <div class="metric-item"><span>10g/4g 发射峰值应力</span><strong>${fem.peak_launch_stress_mpa} MPa</strong></div>
    <div class="metric-item"><span>Miles 3σ 随机振动</span><strong>${fem.random_vib_3sigma_g} g (${fem.random_vib_1sigma_grms} grms)</strong></div>
  `;

  // 2. 2D-FDM 8x8 Radiator Panel Thermal Fields
  const fdm = hf.thermal_2d_fdm;
  document.getElementById("fdmSummary").innerHTML =
    `${fdm.total_nodes} 节点 2D-FDM · 最热面 <strong>${fdm.hottest_panel}</strong> 热点 <strong>${fdm.peak_hotspot_c}°C</strong> · 最大温差 ΔT <strong>${fdm.max_panel_gradient_c}°C</strong>`;
  const panelsEl = document.getElementById("fdmPanels");
  panelsEl.innerHTML = fdm.panels.map((p) => {
    const cells = p.grid_c.flat().map((tc) => `<div class="fdm-cell" style="background:${heatColor(tc)}" title="${tc}°C"></div>`).join("");
    return `<div class="fdm-card">
      <div class="fdm-title">${p.panel} (${p.mounted_heat_w}W)</div>
      <div class="fdm-grid">${cells}</div>
      <div class="fdm-meta">${p.t_min_c}~${p.t_max_c}°C (Δ${p.delta_t_c}°)</div>
    </div>`;
  }).join("");

  // 3. RK4 24h Ground Station Access Schedule
  if (rk4) {
    document.getElementById("rk4Summary").innerHTML =
      `24h 过境 <strong>${rk4.num_passes_24h} 圈</strong> · 累计可见 <strong>${rk4.total_contact_min_24h} min</strong> · 轨道日衰减 <strong>${rk4.orbital_decay_m_day} m/d</strong>`;
    document.getElementById("rk4PassBody").innerHTML = rk4.passes.map((ps) => `
      <tr>
        <td>${ps.station_name}</td>
        <td>+${ps.start_min}m</td>
        <td>${ps.duration_min}m</td>
        <td>${ps.max_elev_deg}°</td>
        <td>${ps.min_range_km}km</td>
      </tr>
    `).join("") || `<tr><td colspan="5">24h 无满足仰角过境</td></tr>`;
  }
}

function renderScienceEnvPanel(env, rad3d) {
  const mg = env.microgravity;
  const rad = env.radiation;
  const re = env.reentry;

  document.getElementById("microgSummary").innerHTML =
    `微重力峰值 <strong style="color:${mg.passed ? "var(--pass)" : "var(--fail)"}">${mg.peak_total_ug} µg</strong>（门限 ≤ ${mg.requirement_ug} µg · ${mg.passed ? "PASS" : "FAIL"}）<br><span style="color:var(--muted)">${mg.rw_note}</span>`;
  document.getElementById("microgGrid").innerHTML = `
    <div class="metric-item"><span>准稳态微重力</span><strong>${mg.quasi_steady_ug} µg</strong></div>
    <div class="metric-item"><span>载荷距质心偏置</span><strong>${mg.payload_com_offset_mm} mm</strong></div>
    <div class="metric-item"><span>重力梯度残余</span><strong>${mg.gravity_gradient_ug} µg</strong></div>
    <div class="metric-item"><span>气动阻力 / 飞轮微振</span><strong>${mg.atmospheric_drag_ug} / ${mg.rw_jitter_ug} µg</strong></div>
  `;

  const pl3d = rad3d ? rad3d.payload : null;
  const bioRate = pl3d ? pl3d.bio_dose_mgy_day : rad.bio_dose_mgy_day;
  const tidVal = pl3d ? pl3d.mission_tid_krad : rad.mission_tid_krad;
  const shieldTxt = pl3d ? `64射线3D屏蔽 (均值 ${pl3d.mean_shield_mm_al}mm / 最小 ${pl3d.min_shield_mm_al}mm Al)` : `${rad.shielding_mm_al}mm Al`;

  document.getElementById("radSummary").innerHTML =
    `生物吸收剂量率 <strong style="color:${bioRate <= 1.2 ? "var(--pass)" : "var(--warn)"}">${bioRate} mGy/day</strong> · ${rad.orbit_radiation_grade}<br><span style="color:var(--muted)">${shieldTxt}</span>`;
  document.getElementById("radGrid").innerHTML = `
    <div class="metric-item"><span>载荷 3D 屏蔽总 TID</span><strong style="color:${tidVal <= rad.electronics_limit_krad ? "var(--pass)" : "var(--fail)"}">${tidVal} krad</strong></div>
    <div class="metric-item"><span>星务 OBC 3D 屏蔽 TID</span><strong>${rad3d ? rad3d.obc.mission_tid_krad : rad.mission_tid_krad} krad</strong></div>
    <div class="metric-item"><span>载荷等效屏蔽厚度</span><strong>${pl3d ? pl3d.mean_shield_mm_al : rad.shielding_mm_al} mm Al</strong></div>
    <div class="metric-item"><span>COTS 电子抗辐照上限</span><strong>≤ ${rad.electronics_limit_krad} krad</strong></div>
  `;

  const reBody = document.getElementById("reentryBody");
  if (!re) {
    reBody.innerHTML = `<p class="hint">当前方案未搭载再入返回舱。勾选左侧「搭载再入返回舱 (样品回收)」或点击「生物实验星」即可启用 PICA 防热大底 + 伞舱再入校核。</p>`;
  } else {
    reBody.innerHTML = `
      <div class="thermal-summary">
        <strong>${re.tps_material}</strong> · 门控 <strong style="color:${re.passed ? "var(--pass)" : "var(--fail)"}">${re.passed ? "PASS" : "FAIL"}</strong>
      </div>
      <div class="metrics-list">
        <div class="metric-item"><span>离轨制动 ΔV</span><strong>${re.deorbit_dv_m_s} m/s</strong></div>
        <div class="metric-item"><span>再入峰值过载</span><strong>${re.peak_decel_g} g</strong></div>
        <div class="metric-item"><span>驻点峰值热流 (Sutton-Graves)</span><strong>${re.peak_heat_flux_w_cm2} W/cm²</strong></div>
        <div class="metric-item"><span>防热大底直径 / 建议厚度</span><strong>Ø${(re.heatshield_dia_m * 1000).toFixed(0)}mm / ${re.req_tps_thickness_mm}mm</strong></div>
        <div class="metric-item"><span>弹道系数 / 总热载</span><strong>${re.ballistic_coeff_kg_m2} kg/m² · ${re.total_heat_load_mj_m2} MJ/m²</strong></div>
        <div class="metric-item"><span>主回收伞径 / 着陆速度</span><strong>Ø${re.chute_dia_m} m · ${re.touchdown_speed_m_s} m/s</strong></div>
      </div>
    `;
  }
}

function renderSpatialPanel(sp) {
  // 1. FOV Occlusion list
  const fovEl = document.getElementById("fovCheckList");
  fovEl.innerHTML = sp.fov.cones.map((c) => `
    <div class="spatial-row">
      <div>
        <strong>${c.name_zh}</strong>
        <div class="comp-sub">安装面 ${c.mount_face} · FOV ${c.fov_deg}° ${c.clear ? "" : "· 遮挡物: " + c.blockers.join(",")}</div>
      </div>
      <span class="${c.clear ? "tag-pass" : "tag-fail"}">${c.clear ? "CLEAR" : "BLOCKED"}</span>
    </div>
  `).join("") || `<div class="hint">当前方案无光学/视场约束单机。</div>`;

  // 2. 3D A* Harness summary
  const hr = sp.harness;
  document.getElementById("harnessSummary").innerHTML = `
    <div class="metric-item"><span>避障线束总长</span><strong>${hr.total_length_m} m</strong></div>
    <div class="metric-item"><span>估算电缆质量</span><strong>${hr.est_harness_mass_kg} kg</strong></div>
    <div class="metric-item"><span>布线回路数</span><strong>${hr.route_count} 条</strong></div>
    <div class="metric-item"><span>正交拐点总数</span><strong>${hr.total_bends} 处</strong></div>
  `;

  // 2.5 Launch Stowed Clearance & FCC 5-Year / IADC 25-Year EOL De-Orbit Compliance
  const lc = sp.launch_compliance;
  if (lc && lc.stowed && lc.deorbit) {
    const st = lc.stowed;
    const de = lc.deorbit;
    const lcBadge = document.getElementById("launchCompBadge");
    if (lcBadge) {
      lcBadge.textContent = lc.passed ? "发射与离轨合规 PASS" : "存在合规风险";
      lcBadge.className = "badge " + (lc.passed ? "badge-pass" : "badge-warn");
    }
    const lcGrid = document.getElementById("launchCompGrid");
    if (lcGrid) {
      const lcItems = [
        {
          label: "收拢态径向净空",
          val: `${st.radial_clearance_mm} mm`,
          sub: `要求 ≥ ${st.required_radial_clearance_mm} mm (25mm + 2.5g动挠度 ${st.dynamic_tip_deflection_mm}mm)`,
          pass: st.clearance_pass,
        },
        {
          label: "折叠翼堆叠 / 质心高",
          val: `${st.n_panels_per_wing}折 · CG ${st.cg_height_mm}mm`,
          sub: `单侧折叠厚 ${st.wing_stack_per_side_mm} mm · 基频 ${st.first_mode_hz} Hz`,
          pass: st.clearance_pass,
        },
        {
          label: "自然离轨衰减年限",
          val: `${de.passive_decay_years} yr`,
          sub: `弹道系数 B=${de.ballistic_coeff_kg_m2} kg/m² · FCC≤5yr:${de.fcc_5yr_passive_compliant ? "自然达标" : "需主动离轨"}`,
          pass: de.fcc_5yr_passive_compliant || de.deorbit_compliant,
        },
        {
          label: "EOL 主动离轨 ΔV / 燃料",
          val: `${de.eol_deorbit_dv_ms} m/s`,
          sub: `需 ${de.eol_deorbit_prop_kg} kg / 携 ${de.carried_prop_kg} kg (Isp=${de.propulsion_isp_s}s)`,
          pass: de.deorbit_compliant,
        },
      ];
      lcGrid.innerHTML = lcItems.map((k) =>
        `<div class="kpi ${k.pass ? "pass" : "fail"}"><div class="label">${k.label}</div><div class="val">${k.val}</div><div class="sub">${k.sub}</div></div>`
      ).join("");
    }
    const lcDet = document.getElementById("launchCompDetail");
    if (lcDet) {
      lcDet.innerHTML =
        `<div><b>参考接口包络：</b>${st.ref_envelope_name} · 收拢尺寸 <code>${st.stowed_dims_mm.join("×")} mm</code> · 轴向余量 <b>${st.axial_clearance_mm} mm</b></div>` +
        `<div style="margin-top:4px;"><b>离轨处置策略：</b>${de.disposal_mode} · IADC 25年规则: <b>${de.iadc_25yr_passive_compliant ? "自然达标" : "需主动降轨"}</b></div>` +
        `<div style="margin-top:4px;font-size:10.5px;color:#a1a1aa;font-family:ui-monospace,monospace;">` +
        `${de.formulas.ballistic}<br>${de.formulas.decay}<br>${de.formulas.hohmann_eol}</div>`;
    }
  }

  // 3. Fairings table
  const fr = sp.fairings;
  document.getElementById("stowedSummary").innerHTML =
    `收拢包络 (含太阳翼/分离环)：<strong>${fr.stowed_dims_m.map((v) => Math.round(v * 1000)).join(" × ")} mm</strong> · 外接圆直径 <strong>${(fr.stowed_diag_m * 1000).toFixed(0)} mm</strong>`;
  const tbody = document.getElementById("fairingTableBody");
  tbody.innerHTML = "";
  fr.vehicles.forEach((v) => {
    const tr = document.createElement("tr");
    tr.className = "fairing-row" + (activeLauncherId === v.id && showFairing ? " active-lv" : "");
    tr.innerHTML = `
      <td title="${v.notes}"><strong>${v.name}</strong></td>
      <td>Ø${v.fairing_dia_m}×${v.fairing_cyl_h_m}</td>
      <td class="${v.fits_single ? "tag-pass" : "tag-fail"}">${v.fits_single ? "PASS" : "FAIL"}</td>
      <td><strong>${v.max_sats_per_launch} 星</strong></td>
      <td>${v.limiting_factor}</td>
    `;
    tr.onclick = () => {
      activeLauncherId = v.id;
      showFairing = true;
      document.getElementById("btnToggleFairing").classList.add("active");
      renderSpatialPanel(sp);
      render3D();
    };
    tbody.appendChild(tr);
  });
}

// ---------- Constellation Trade Panel ----------
function renderConstellationPanel(c) {
  const kpis = [
    { label: "星座构型", val: c.walker_notation, sub: `幅宽 ${c.swath_width_km} km (±${c.access_half_angle_deg}°)` },
    { label: "目标区平均 / 最大重访", val: `${c.mean_revisit_min} min`, sub: `最差重访约 ${c.max_revisit_min} min (${c.config.target_lat_deg}°N)` },
    { label: "批产均摊单星成本", val: `$${(c.avg_unit_cost_usd / 1000).toFixed(0)}k`, sub: `学习曲线降本 ${c.learning_discount_pct}%` },
    { label: "星座总 CAPEX", val: `$${(c.total_capex_usd / 1e6).toFixed(2)}M`, sub: `制造 $${(c.total_mfg_usd / 1e6).toFixed(1)}M · 发射 $${(c.total_launch_usd / 1e6).toFixed(1)}M (${c.est_launches}发)` },
  ];
  document.getElementById("constKpiGrid").innerHTML = kpis
    .map((k) => `<div class="kpi pass"><div class="label">${k.label}</div><div class="val">${k.val}</div><div class="sub">${k.sub}</div></div>`)
    .join("");

  document.getElementById("constTradeBody").innerHTML = c.trade_matrix
    .map((r) => `<tr>
      <td><strong>${r.walker}</strong></td>
      <td>${r.mean_revisit_min} min</td>
      <td>$${r.avg_unit_cost_kusd}k</td>
      <td>$${r.total_capex_musd}M</td>
      <td>$${r.capex_per_pass_kusd}k</td>
    </tr>`)
    .join("");
}

document.getElementById("btnEvalConstellation").addEventListener("click", async () => {
  const btn = document.getElementById("btnEvalConstellation");
  btn.textContent = "计算中...";
  btn.disabled = true;
  try {
    const resp = await fetch("/api/constellation", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        total_sats: parseInt(document.getElementById("constTotalSats").value, 10) || 12,
        num_planes: parseInt(document.getElementById("constPlanes").value, 10) || 3,
        phasing_f: parseInt(document.getElementById("constPhasing").value, 10) || 1,
        target_lat_deg: parseFloat(document.getElementById("constLat").value) || 35,
        learning_curve_rate: parseFloat(document.getElementById("constLearnRate").value) || 0.85,
        launch_cost_per_kg_usd: parseFloat(document.getElementById("constLaunchPrice").value) || 5500,
      }),
    });
    const cData = await resp.json();
    currentDesign.constellation = cData;
    renderConstellationPanel(cData);
    if (viewMode === "orbit") render3D();
  } finally {
    btn.textContent = "更新星座覆盖与成本";
    btn.disabled = false;
  }
});

// ---------- AI4S Transient Thermal Chart & Surrogate Trainer ----------
function renderTransientChart(tr) {
  const cv = document.getElementById("transientChart");
  if (!cv || !tr || !tr.times_min) return;
  const w = cv.parentElement.clientWidth - 14;
  const h = 195;
  const dpr = window.devicePixelRatio || 1;
  cv.width = Math.max(240, Math.floor(w * dpr));
  cv.height = Math.floor(h * dpr);
  const g = cv.getContext("2d");
  g.setTransform(dpr, 0, 0, dpr, 0, 0);
  g.clearRect(0, 0, w, h);

  const pad = { l: 34, r: 12, t: 14, b: 24 };
  const pw = Math.max(100, w - pad.l - pad.r);
  const ph = h - pad.t - pad.b;

  // Pick up to 4 representative components (payload, battery, obc, comms)
  const keys = Object.keys(tr.component_series_c).slice(0, 4);
  const colors = ["#38bdf8", "#10b981", "#a78bfa", "#f472b6"];

  let tMin = 1e9, tMax = -1e9;
  keys.forEach((k) => {
    tr.component_series_c[k].forEach((v) => {
      if (v < tMin) tMin = v;
      if (v > tMax) tMax = v;
    });
  });
  tMin = Math.floor((tMin - 3) / 5) * 5;
  tMax = Math.ceil((tMax + 3) / 5) * 5;
  if (tMax <= tMin) tMax = tMin + 10;

  const xOf = (t) => pad.l + (t / Math.max(1, tr.period_min)) * pw;
  const yOf = (val) => pad.t + (1 - (val - tMin) / (tMax - tMin)) * ph;

  // Eclipse shading
  const xEcl = xOf(tr.eclipse_start_min);
  g.fillStyle = "rgba(15, 23, 42, 0.72)";
  g.fillRect(xEcl, pad.t, pad.l + pw - xEcl, ph);
  g.fillStyle = "#94a3b8";
  g.font = "10px sans-serif";
  g.fillText("地影期", xEcl + 4, pad.t + 11);
  g.fillText("光照期", pad.l + 4, pad.t + 11);

  // Horizontal grid lines
  g.strokeStyle = "rgba(148,163,184,0.16)";
  g.lineWidth = 1;
  for (let i = 0; i <= 4; i++) {
    const val = tMin + ((tMax - tMin) * i) / 4;
    const yy = yOf(val);
    g.beginPath(); g.moveTo(pad.l, yy); g.lineTo(pad.l + pw, yy); g.stroke();
    g.fillStyle = "#8fa3bf";
    g.fillText(`${val.toFixed(0)}°`, 4, yy + 3);
  }

  // X ticks
  g.fillStyle = "#8fa3bf";
  g.fillText("0m", pad.l, h - 6);
  g.fillText(`${(tr.period_min / 2).toFixed(0)}m`, pad.l + pw / 2 - 10, h - 6);
  g.fillText(`${tr.period_min.toFixed(0)}m`, pad.l + pw - 22, h - 6);

  // Curves
  const legendItems = [];
  keys.forEach((k, idx) => {
    const arr = tr.component_series_c[k];
    g.beginPath();
    arr.forEach((val, sIdx) => {
      const xx = xOf(tr.times_min[sIdx]);
      const yy = yOf(val);
      if (sIdx === 0) g.moveTo(xx, yy);
      else g.lineTo(xx, yy);
    });
    g.strokeStyle = colors[idx % colors.length];
    g.lineWidth = 1.8;
    g.stroke();
    const pk = tr.summary_peaks[k];
    legendItems.push(`<span><i class="swatch" style="background:${colors[idx % colors.length]}"></i>${pk.name_zh.slice(0, 8)} (${pk.t_min_c}~${pk.t_peak_c}°C)</span>`);
  });
  document.getElementById("transientLegend").innerHTML = legendItems.join("");
}

document.getElementById("btnTrainAI4S").addEventListener("click", async () => {
  const btn = document.getElementById("btnTrainAI4S");
  const reportEl = document.getElementById("ai4sTrainReport");
  btn.textContent = "生成图数据并训练中...";
  btn.disabled = true;
  try {
    const samples = parseInt(document.getElementById("ai4sSamples").value, 10) || 32;
    const resp = await fetch("/api/ai4s/train", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ num_samples: samples }),
    });
    const r = await resp.json();
    if (r.recommended_transient) {
      currentDesign.transient_thermal = r.recommended_transient;
      renderTransientChart(r.recommended_transient);
    }
    reportEl.innerHTML = `
      <strong>训练完成</strong> · ${r.backend}<br>
      样本规模：<strong>${r.num_samples}</strong> 套 3D 布局图（训练 ${r.train_graphs} / 验证 ${r.val_graphs}），耗时 ${r.dataset_gen_ms} ms<br>
      验证集峰值温度：MAE = <strong>${r.val_peak_mae_c}°C</strong> · RMSE = ${r.val_peak_rmse_c}°C · R² = <strong>${r.val_peak_r2}</strong><br>
      验证集低温谷值：MAE = <strong>${r.val_min_mae_c}°C</strong> · RMSE = ${r.val_min_rmse_c}°C · R² = <strong>${r.val_min_r2}</strong><br>
      已导出权重：<code>${r.saved_files.checkpoint_json || ""}</code>
    `;
  } finally {
    btn.textContent = "生成数据集并训练代理";
    btn.disabled = false;
  }
});

// ---------- Enterprise COTS Catalog Modal (CRUD + CSV Import) ----------
const catalogModal = document.getElementById("catalogModal");
document.getElementById("btnOpenCatalog").addEventListener("click", async () => {
  catalogModal.style.display = "flex";
  await refreshCatalogTable();
});
document.getElementById("btnCloseCatalog").addEventListener("click", () => {
  catalogModal.style.display = "none";
});
catalogModal.addEventListener("click", (ev) => {
  if (ev.target.id === "catalogModal") catalogModal.style.display = "none";
});
document.getElementById("catalogSubFilter").addEventListener("change", renderCatalogRows);
document.getElementById("catalogSearch").addEventListener("input", renderCatalogRows);

let catalogCache = [];

async function refreshCatalogTable() {
  const resp = await fetch("/api/catalog");
  const data = await resp.json();
  catalogCache = data.components || [];
  renderCatalogRows();
}

function renderCatalogRows() {
  const subFilter = (document.getElementById("catalogSubFilter")?.value || "all").toLowerCase();
  const q = (document.getElementById("catalogSearch")?.value || "").trim().toLowerCase();
  const filtered = catalogCache.filter((c) => {
    if (subFilter !== "all" && (c.subsystem || "").toLowerCase() !== subFilter) return false;
    if (q) {
      const hay = `${c.id} ${c.vendor || ""} ${c.name || ""} ${c.name_zh || ""} ${c.subsystem || ""} ${c.datasheet_source || ""}`.toLowerCase();
      if (!hay.includes(q)) return false;
    }
    return true;
  });
  const countBadge = document.getElementById("catalogCountBadge");
  if (countBadge) {
    countBadge.textContent = filtered.length === catalogCache.length
      ? `共 ${catalogCache.length} 款商业 COTS 单机`
      : `已筛选 ${filtered.length} / ${catalogCache.length} 款单机`;
  }
  const tbody = document.getElementById("catalogTableBody");
  tbody.innerHTML = "";
  filtered.forEach((c) => {
    const ms = c.mesh_stats || {};
    const isOem = !!(c.specs && c.specs.oem_cad_verified);
    const meshBadge = ms.has_asset
      ? (isOem
        ? `<span style="color:#facc15;font-weight:700" title="GitHub 真实开源原厂模型: ${c.datasheet_source || c.cad_asset_path}">★ 原厂 ${ms.format} (${ms.triangles}面)</span>`
        : `<span style="color:var(--pass);font-weight:600" title="${c.cad_asset_path}">✓ ${ms.format} (${ms.triangles}面)</span>`)
      : `<span style="color:var(--muted)">包络盒</span>`;
    const tr = document.createElement("tr");
    tr.innerHTML = `
      <td><code>${c.id}</code></td>
      <td style="text-align:left;color:#93c5fd">${c.vendor || "-"}</td>
      <td style="text-align:left" title="${c.datasheet_source || ""}">${c.name_zh}</td>
      <td>${c.subsystem}</td>
      <td>${c.dimensions_m.map((v) => Math.round(v * 1000)).join("×")}</td>
      <td>${c.mass_kg}kg</td>
      <td>${meshBadge}</td>
      <td>$${(c.cost_usd / 1000).toFixed(0)}k</td>
      <td style="white-space:nowrap">
        <label class="btn-edit-sm" style="cursor:pointer;margin-right:2px" title="上传厂商 .stl / .obj / .step 模型">上传3D<input type="file" accept=".stl,.obj,.step,.stp" style="display:none" /></label>
        <button class="btn-edit-sm">编辑</button>
        <button class="btn-danger-sm">删除</button>
      </td>
    `;
    tr.querySelector("input[type=file]").addEventListener("change", async (ev) => {
      const file = ev.target.files[0];
      if (!file) return;
      const buf = await file.arrayBuffer();
      const bytes = new Uint8Array(buf);
      let bin = "";
      for (let i = 0; i < bytes.length; i++) bin += String.fromCharCode(bytes[i]);
      const resp = await fetch("/api/catalog/upload-mesh", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ id: c.id, filename: file.name, content_base64: btoa(bin) }),
      });
      const res = await resp.json();
      document.getElementById("catalogMsg").textContent = res.ok
        ? `已为 ${c.id} 挂载真实 3D 模型 ${res.mesh_stats.filename}（${res.mesh_stats.triangles} 个三角面片），点击“重算 MDO”即可在 3D 视口与导出 STEP/STL 中生效。`
        : `3D 模型挂载失败：${res.error}`;
      ev.target.value = "";
      await refreshCatalogTable();
    });
    tr.querySelector("button.btn-edit-sm").onclick = () => {
      document.getElementById("cId").value = c.id;
      document.getElementById("cNameZh").value = c.name_zh;
      document.getElementById("cSub").value = c.subsystem;
      document.getElementById("cMount").value = c.mount_face;
      document.getElementById("cDx").value = c.dimensions_m[0];
      document.getElementById("cDy").value = c.dimensions_m[1];
      document.getElementById("cDz").value = c.dimensions_m[2];
      document.getElementById("cMass").value = c.mass_kg;
      document.getElementById("cPnom").value = c.power_nom_w;
      document.getElementById("cPpeak").value = c.power_peak_w;
      document.getElementById("cHeat").value = c.heat_dissipation_w;
      document.getElementById("cCost").value = c.cost_usd;
      document.getElementById("cTmin").value = c.temp_min_c;
      document.getElementById("cTmax").value = c.temp_max_c;
      document.getElementById("cLead").value = c.lead_time_weeks;
    };
    tr.querySelector(".btn-danger-sm").onclick = async () => {
      await fetch(`/api/catalog/component?id=${encodeURIComponent(c.id)}`, { method: "DELETE" });
      document.getElementById("catalogMsg").textContent = `已删除单机 ${c.id}（已持久化到私有覆盖库）。`;
      await refreshCatalogTable();
    };
    tbody.appendChild(tr);
  });
}

document.getElementById("btnSaveComponent").addEventListener("click", async () => {
  const payload = {
    id: document.getElementById("cId").value.trim(),
    name: document.getElementById("cNameZh").value.trim(),
    name_zh: document.getElementById("cNameZh").value.trim(),
    subsystem: document.getElementById("cSub").value,
    mount_face: document.getElementById("cMount").value,
    dimensions_m: [
      parseFloat(document.getElementById("cDx").value) || 0.2,
      parseFloat(document.getElementById("cDy").value) || 0.2,
      parseFloat(document.getElementById("cDz").value) || 0.15,
    ],
    mass_kg: parseFloat(document.getElementById("cMass").value) || 5.0,
    power_nom_w: parseFloat(document.getElementById("cPnom").value) || 10.0,
    power_peak_w: parseFloat(document.getElementById("cPpeak").value) || 20.0,
    heat_dissipation_w: parseFloat(document.getElementById("cHeat").value) || 12.0,
    cost_usd: parseFloat(document.getElementById("cCost").value) || 80000,
    temp_min_c: parseFloat(document.getElementById("cTmin").value),
    temp_max_c: parseFloat(document.getElementById("cTmax").value),
    lead_time_weeks: parseInt(document.getElementById("cLead").value, 10) || 12,
  };
  if (!payload.id) {
    document.getElementById("catalogMsg").textContent = "请填写单机编号 ID。";
    return;
  }
  const resp = await fetch("/api/catalog/component", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
  const res = await resp.json();
  document.getElementById("catalogMsg").textContent = res.ok
    ? `已保存 ${payload.id}，当前库共 ${res.total} 款单机（点击“重算 MDO”即可参与选型）。`
    : `保存失败：${res.error}`;
  await refreshCatalogTable();
});

document.getElementById("csvFileInput").addEventListener("change", async (ev) => {
  const file = ev.target.files[0];
  if (!file) return;
  const csvText = await file.text();
  const resp = await fetch("/api/catalog/import-csv", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ csv_text: csvText }),
  });
  const res = await resp.json();
  document.getElementById("catalogMsg").textContent =
    `CSV 导入完成：成功 ${res.imported} 条，当前单机库总数 ${res.total}。${res.errors.length ? " 错误: " + res.errors.join("; ") : ""}`;
  ev.target.value = "";
  await refreshCatalogTable();
});

// ---------- Lightweight Offline 3D Projection Engine ----------
function project3D(x, y, z, cx, cy, scale) {
  const cyaw = Math.cos(camYaw), syaw = Math.sin(camYaw);
  const cp = Math.cos(camPitch), sp = Math.sin(camPitch);
  const x1 = x * cyaw - y * syaw;
  const y1 = x * syaw + y * cyaw;
  const z1 = z;
  const y2 = y1 * cp - z1 * sp;
  const z2 = y1 * sp + z1 * cp;

  const fov = 3.6;
  const persp = fov / (fov + y2 * 0.65);
  return { sx: cx + x1 * scale * persp, sy: cy - z2 * scale * persp, depth: y2 };
}

function drawPillLabel(text, x, y, textColor, borderColor = "rgba(37,52,79,0.9)") {
  ctx.font = "11px -apple-system, BlinkMacSystemFont, sans-serif";
  const w = ctx.measureText(text).width + 10;
  const h = 17;
  ctx.fillStyle = "rgba(9, 14, 24, 0.84)";
  ctx.strokeStyle = borderColor;
  ctx.lineWidth = 1;
  ctx.beginPath();
  ctx.roundRect(x, y - 12, w, h, 4);
  ctx.fill();
  ctx.stroke();
  ctx.fillStyle = textColor;
  ctx.fillText(text, x + 5, y);
}

let thermalFieldMode = "hot"; // "hot" | "cold" | "margin"
let thermalRangeMode = "full"; // "full" | "bus"
let thermalShowIso = true;

function caeThermalColor(val, minV, maxV, invert = false) {
  const span = Math.max(1e-3, maxV - minV);
  let t = Math.max(0, Math.min(1, (val - minV) / span));
  if (invert) t = 1 - t;
  const stops = [
    [0.00, [29, 78, 216]],
    [0.22, [6, 182, 212]],
    [0.44, [16, 185, 129]],
    [0.66, [234, 179, 8]],
    [0.84, [249, 115, 22]],
    [1.00, [220, 38, 38]],
  ];
  for (let i = 0; i < stops.length - 1; i++) {
    const [t0, c0] = stops[i];
    const [t1, c1] = stops[i + 1];
    if (t <= t1) {
      const k = (t - t0) / Math.max(1e-5, t1 - t0);
      return `rgb(${Math.round(c0[0] + (c1[0] - c0[0]) * k)}, ${Math.round(c0[1] + (c1[1] - c0[1]) * k)}, ${Math.round(c0[2] + (c1[2] - c0[2]) * k)})`;
    }
  }
  return "rgb(220, 38, 38)";
}

function heatColor(tempC) {
  return caeThermalColor(tempC, 12.0, 48.0, false);
}

document.querySelectorAll(".th-sub-btn").forEach((btn) => {
  btn.addEventListener("click", () => {
    thermalFieldMode = btn.dataset.thmode || "hot";
    document.querySelectorAll(".th-sub-btn").forEach((b) => b.classList.toggle("active", b === btn));
    render3D();
  });
});
document.querySelectorAll(".th-range-btn").forEach((btn) => {
  btn.addEventListener("click", () => {
    thermalRangeMode = btn.dataset.thrange || "full";
    document.querySelectorAll(".th-range-btn").forEach((b) => b.classList.toggle("active", b === btn));
    render3D();
  });
});
const btnIsoEl = document.getElementById("btnToggleIso");
if (btnIsoEl) {
  btnIsoEl.addEventListener("click", () => {
    thermalShowIso = !thermalShowIso;
    btnIsoEl.classList.toggle("active", thermalShowIso);
    render3D();
  });
}

function hexToRgb(col) {
  if (col.startsWith("rgb")) {
    const m = col.match(/\d+/g);
    return m ? [parseInt(m[0], 10), parseInt(m[1], 10), parseInt(m[2], 10)] : [148, 163, 184];
  }
  const h = col.replace("#", "");
  return [parseInt(h.slice(0, 2), 16), parseInt(h.slice(2, 4), 16), parseInt(h.slice(4, 6), 16)];
}

function shadeColor(baseColor, factor) {
  const [r, g, b] = hexToRgb(baseColor);
  const clamp = (v) => Math.max(0, Math.min(255, Math.round(v)));
  return `rgb(${clamp(r * factor)}, ${clamp(g * factor)}, ${clamp(b * factor)})`;
}

function faceShadeFactor(pts) {
  const a = pts[0], b = pts[1], c = pts[2];
  const ux = b[0] - a[0], uy = b[1] - a[1], uz = b[2] - a[2];
  const vx = c[0] - a[0], vy = c[1] - a[1], vz = c[2] - a[2];
  let nx = uy * vz - uz * vy;
  let ny = uz * vx - ux * vz;
  let nz = ux * vy - uy * vx;
  const mag = Math.sqrt(nx * nx + ny * ny + nz * nz) || 1.0;
  nx /= mag; ny /= mag; nz /= mag;
  // Directional key light from top-front-right (0.45, -0.55, 0.70)
  const dot = nx * 0.45 - ny * 0.55 + nz * 0.70;
  return 0.52 + 0.56 * Math.abs(dot * 0.5 + 0.5);
}

function pushBoxFaces(faces, center, dims, fill, stroke, alpha = 0.88, shaded = true) {
  const [cx, cy, cz] = center;
  const [hx, hy, hz] = [dims[0] / 2, dims[1] / 2, dims[2] / 2];
  const v = [
    [cx - hx, cy - hy, cz - hz], [cx + hx, cy - hy, cz - hz],
    [cx + hx, cy + hy, cz - hz], [cx - hx, cy + hy, cz - hz],
    [cx - hx, cy - hy, cz + hz], [cx + hx, cy - hy, cz + hz],
    [cx + hx, cy + hy, cz + hz], [cx - hx, cy + hy, cz + hz],
  ];
  const quads = [
    [0, 3, 2, 1], [4, 5, 6, 7], [0, 1, 5, 4],
    [2, 3, 7, 6], [0, 4, 7, 3], [1, 2, 6, 5],
  ];
  quads.forEach((idx) => {
    const pts = idx.map((i) => v[i]);
    const finalFill = shaded ? shadeColor(fill, faceShadeFactor(pts)) : fill;
    faces.push({ pts, fill: finalFill, stroke, alpha, lineWidth: stroke === "#ffffff" ? 2.0 : 0.85 });
  });
}

function pushMeshFaces(faces, tris, baseColor, isSelected) {
  const stroke = isSelected ? "rgba(255,255,255,0.9)" : "rgba(15,23,42,0.42)";
  const alpha = isSelected ? 0.98 : 0.92;
  const lw = isSelected ? 1.15 : 0.45;
  for (let i = 0; i < tris.length; i++) {
    const pts = tris[i];
    const finalFill = shadeColor(baseColor, faceShadeFactor(pts));
    faces.push({ pts, fill: finalFill, stroke, alpha, lineWidth: lw });
  }
}

function drawDeepSpaceBackdrop(w, h, includeEarthLimb = true) {
  // Subtle parallax starfield reacting to camera rotation
  STARFIELD.forEach((st) => {
    let sx = ((st.u + camYaw * 0.08) % 1 + 1) % 1;
    let sy = ((st.v + camPitch * 0.06) % 1 + 1) % 1;
    ctx.globalAlpha = st.alpha;
    ctx.fillStyle = st.tint;
    ctx.beginPath();
    ctx.arc(sx * w, sy * h, st.size, 0, Math.PI * 2);
    ctx.fill();
  });
  ctx.globalAlpha = 1.0;

  // Subtle curved Earth atmospheric horizon glow at bottom of spacecraft viewport
  if (includeEarthLimb) {
    const rLimb = Math.max(w, h) * 1.55;
    const cyLimb = h + rLimb - 34;
    const gLimb = ctx.createRadialGradient(w * 0.5, cyLimb, rLimb - 26, w * 0.5, cyLimb, rLimb + 38);
    gLimb.addColorStop(0, "rgba(14, 165, 233, 0.24)");
    gLimb.addColorStop(0.45, "rgba(0, 229, 255, 0.13)");
    gLimb.addColorStop(1, "rgba(0, 229, 255, 0)");
    ctx.fillStyle = gLimb;
    ctx.fillRect(0, h - 95, w, 95);
    ctx.beginPath();
    ctx.arc(w * 0.5, cyLimb, rLimb, Math.PI * 1.38, Math.PI * 1.62);
    ctx.strokeStyle = "rgba(0, 229, 255, 0.28)";
    ctx.lineWidth = 1.2;
    ctx.stroke();
  }

  // Aerospace HUD viewfinder corner reticles
  const m = 8, len = 14;
  ctx.strokeStyle = "rgba(0, 229, 255, 0.35)";
  ctx.lineWidth = 1.2;
  ctx.beginPath();
  // TL
  ctx.moveTo(m, m + len); ctx.lineTo(m, m); ctx.lineTo(m + len, m);
  // TR
  ctx.moveTo(w - m - len, m); ctx.lineTo(w - m, m); ctx.lineTo(w - m, m + len);
  // BL
  ctx.moveTo(m, h - m - len); ctx.lineTo(m, h - m); ctx.lineTo(m + len, h - m);
  // BR
  ctx.moveTo(w - m - len, h - m); ctx.lineTo(w - m, h - m); ctx.lineTo(w - m, h - m - len);
  ctx.stroke();
}

function drawOrbitalReferenceGrid(cx, cy, scale, radius, zPlane) {
  ctx.save();
  // Concentric holographic telemetry rings under satellite
  [radius * 0.65, radius].forEach((r, idx) => {
    ctx.beginPath();
    for (let i = 0; i <= 48; i++) {
      const a = (i / 48) * Math.PI * 2;
      const p = project3D(r * Math.cos(a), r * Math.sin(a), zPlane, cx, cy, scale);
      if (i === 0) ctx.moveTo(p.sx, p.sy);
      else ctx.lineTo(p.sx, p.sy);
    }
    ctx.strokeStyle = idx === 1 ? "rgba(0, 229, 255, 0.16)" : "rgba(56, 189, 248, 0.09)";
    ctx.lineWidth = 1;
    ctx.stroke();
  });
  // Crosshair radial spokes
  for (let i = 0; i < 8; i++) {
    const a = (i / 8) * Math.PI * 2;
    const p0 = project3D(radius * 0.28 * Math.cos(a), radius * 0.28 * Math.sin(a), zPlane, cx, cy, scale);
    const p1 = project3D(radius * Math.cos(a), radius * Math.sin(a), zPlane, cx, cy, scale);
    ctx.beginPath(); ctx.moveTo(p0.sx, p0.sy); ctx.lineTo(p1.sx, p1.sy);
    ctx.strokeStyle = "rgba(0, 229, 255, 0.09)";
    ctx.stroke();
  }
  ctx.restore();
}

function render3D() {
  if (standbyMode) {
    const renderer = ensurePbrRenderer();
    if (renderer && renderer.supported) {
      renderer.renderStandbyEarth(camYaw, camPitch);
    }
    return;
  }
  if (!currentDesign) return;

  if (viewMode === "pbr") {
    const renderer = ensurePbrRenderer();
    const b = currentDesign.budgets;
    const cand = currentDesign.pareto_candidates[activeCandidateIdx];
    const [lx, ly, lz] = b.bus_dims_m;
    if (renderer && renderer.supported) {
      renderer.render(currentDesign, activeCandidateIdx, camYaw, camPitch, camZoom, showFairing, pbrCutaway, selectedCompId, showHarness, assemblyProgress);
      document.getElementById("hudInfo").innerHTML =
        `<strong>${currentDesign.requirements.mission_name}</strong> · PBR 写实纹理渲染 (${pbrCutaway ? "半剖视 · 分层板式承力构型" : "完整在轨包覆"})<br>` +
        `材质: 金色 Kapton MLI · 铝蜂窝隔板 · 钛合金分离环 · OSR 散热片 · ${(lx * 1000).toFixed(0)}×${(ly * 1000).toFixed(0)}×${(lz * 1000).toFixed(0)} mm`;
    } else {
      document.getElementById("hudInfo").innerHTML = "当前浏览器不支持 WebGL，请使用分系统着色模式。";
    }
    return;
  }

  const w = canvas.clientWidth;
  const h = canvas.clientHeight;
  ctx.clearRect(0, 0, w, h);

  if (viewMode === "orbit") {
    const renderer = ensurePbrRenderer();
    const o = currentDesign.orbit;
    const scale = Math.min(w, h) * 0.30 * camZoom / (o.semi_major_axis_km / 6378.137);
    const dpr = window.devicePixelRatio || 1;
    const drewGpuGlobe = renderer && renderer.supported && renderer.renderOrbitGlobe(camYaw, camPitch, scale * dpr * 1.016);
    if (!drewGpuGlobe) {
      drawDeepSpaceBackdrop(w, h, false);
    }
    renderOrbit3D(w, h, !!drewGpuGlobe);
    return;
  }

  // Professional WebGL GPU Continuous 16x16 CAE Thermal Contour View (Thermal Desktop / ESATAN style)
  if (viewMode === "thermal") {
    const renderer = ensurePbrRenderer();
    const cand = currentDesign.pareto_candidates[activeCandidateIdx];
    const tr = cand.thermal_report;
    if (renderer && renderer.supported && renderer.renderThermalCAE) {
      const resT = renderer.renderThermalCAE(
        currentDesign, activeCandidateIdx, camYaw, camPitch, camZoom, pbrCutaway, selectedCompId,
        { mode: thermalFieldMode, range: thermalRangeMode, showIso: thermalShowIso }
      );
      if (resT) {
        // Update Vertical 5-Tick Scientific Colorbar
        const { scaleMin, scaleMax, invertScale, isoStep, projectPt, wingTipPx } = resT;
        const gradEl = document.getElementById("thLegGrad");
        const titleEl = document.querySelector(".cae-cbar-title");
        if (titleEl) {
          titleEl.textContent = thermalFieldMode === "margin" ? "MARGIN (°C)" : "TEMP (°C)";
        }
        if (gradEl) {
          gradEl.style.background = invertScale
            ? "linear-gradient(180deg, #1d4ed8 0%, #06b6d4 22%, #10b981 44%, #eab308 66%, #f97316 84%, #dc2626 100%)"
            : "linear-gradient(180deg, #dc2626 0%, #f97316 16%, #eab308 34%, #10b981 56%, #06b6d4 78%, #1d4ed8 100%)";
        }
        for (let k = 0; k <= 4; k++) {
          const el = document.getElementById(`thTick${k}`);
          if (el) {
            const v = scaleMin + (scaleMax - scaleMin) * (k / 4);
            el.textContent = thermalFieldMode === "margin" ? `+${v.toFixed(0)}°` : `${v.toFixed(1)}°`;
          }
        }

        // Draw crisp 2D Temperature Probe Callouts over transparent overlay canvas
        const infoMap = {};
        tr.components.forEach((c) => { infoMap[c.component_id] = c; });
        let hotP = cand.placements[0], hotT = -999;
        let tightP = cand.placements[0], tightM = 999;
        cand.placements.forEach((p) => {
          const inf = infoMap[p.id];
          if (!inf) return;
          const tc = thermalFieldMode === "cold" ? inf.temp_cold_c : inf.temp_hot_c;
          const mc = Math.min(inf.hot_margin_c, inf.cold_margin_c);
          if (tc > hotT) { hotT = tc; hotP = p; }
          if (mc < tightM) { tightM = mc; tightP = p; }
        });

        const drawProbe = (worldPt, label, color, border, dx, dy) => {
          const pr = projectPt(worldPt);
          if (!pr) return;
          const sx = pr.nx * w, sy = pr.ny * h;
          ctx.beginPath();
          ctx.arc(sx, sy, 3.8, 0, Math.PI * 2);
          ctx.fillStyle = color;
          ctx.fill();
          ctx.strokeStyle = "#09090b";
          ctx.lineWidth = 1.2;
          ctx.stroke();
          ctx.beginPath();
          ctx.moveTo(sx, sy);
          ctx.lineTo(sx + dx, sy + dy - 4);
          ctx.strokeStyle = border;
          ctx.lineWidth = 1.1;
          ctx.stroke();
          drawPillLabel(label, sx + dx, sy + dy, color, border);
        };

        if (thermalFieldMode !== "margin" && wingTipPx) {
          const saT = thermalFieldMode === "cold" ? (tr.solar_array_cold_c ?? -70) : (tr.solar_array_hot_c ?? 68);
          drawProbe(
            wingTipPx,
            `☀ 太阳翼: ${saT >= 0 ? "+" : ""}${saT.toFixed(1)}°C`,
            thermalFieldMode === "cold" ? "#60a5fa" : "#fb923c",
            thermalFieldMode === "cold" ? "rgba(96,165,250,0.75)" : "rgba(251,146,60,0.75)",
            12, -16
          );
        }
        if (hotP && infoMap[hotP.id]) {
          const inf = infoMap[hotP.id];
          const tv = thermalFieldMode === "cold" ? inf.temp_cold_c : inf.temp_hot_c;
          const mv = Math.min(inf.hot_margin_c, inf.cold_margin_c);
          drawProbe(
            [hotP.center_m[0], hotP.center_m[1], hotP.center_m[2] + hotP.dimensions_m[2] * 0.3],
            thermalFieldMode === "margin" ? `${hotP.id}: 裕度 +${mv.toFixed(1)}°C` : `🔥 ${hotP.id}: ${tv.toFixed(1)}°C`,
            "#f87171", "rgba(239,68,68,0.8)", -148, -22
          );
        }
        if (tightP && tightP.id !== hotP.id && infoMap[tightP.id]) {
          const inf = infoMap[tightP.id];
          const tv = thermalFieldMode === "cold" ? inf.temp_cold_c : inf.temp_hot_c;
          const mv = Math.min(inf.hot_margin_c, inf.cold_margin_c);
          drawProbe(
            [tightP.center_m[0], tightP.center_m[1], tightP.center_m[2] + tightP.dimensions_m[2] * 0.3],
            `⚠ ${tightP.id}: ${tv.toFixed(1)}°C (裕度 ${mv >= 0 ? "+" : ""}${mv.toFixed(1)}°C)`,
            "#fbbf24", "rgba(251,191,36,0.8)", -185, 22
          );
        }

        const modeTxt = thermalFieldMode === "cold"
          ? `极端低温 WCC · 太阳翼 ${tr.solar_array_cold_c}°C · 加热片 ${tr.cold_heater_power_w || 0}W`
          : (thermalFieldMode === "margin"
            ? `单机热裕度风险图 · 最小裕度 ${tr.min_margin_c >= 0 ? "+" : ""}${tr.min_margin_c}°C`
            : `极端高温 WCH · 太阳翼 +${tr.solar_array_hot_c}°C (效率折减 ${tr.solar_temp_derating}) · 中隔板/外板 16×16 2D-FDM`);
        document.getElementById("hudInfo").innerHTML =
          `<strong>${currentDesign.requirements.mission_name}</strong> · WebGL CAE 连续热云图 (${pbrCutaway ? "半剖视 · 含中隔板热斑" : "全包覆 · 外表面热场"})<br>` +
          `${modeTxt} · 等温线步长 ${isoStep}°C (ECSS/Gilmore Phase 0/A ±10°C)`;
        return;
      }
    }
  }

  // 60 FPS WebGL GPU Subsystem CAD View (replaces 2D Canvas painter decimation!)
  if (viewMode === "subsystem") {
    const renderer = ensurePbrRenderer();
    const cand = currentDesign.pareto_candidates[activeCandidateIdx];
    const b = currentDesign.budgets;
    const [lx, ly, lz] = b.bus_dims_m;
    if (renderer && renderer.supported && renderer.renderSubsystemCAD) {
      const resS = renderer.renderSubsystemCAD(
        currentDesign, activeCandidateIdx, camYaw, camPitch, camZoom, showFairing, pbrCutaway, selectedCompId, showHarness, geomMode
      );
      if (resS && resS.projectPt) {
        const proj2 = (pt) => {
          const p = resS.projectPt(pt);
          return p ? { sx: p.nx * w, sy: p.ny * h } : null;
        };
        // Translucent FOV cones wireframe overlay
        if (showFov && !showFairing && cand.spatial && cand.spatial.fov) {
          cand.spatial.fov.cones.forEach((cone) => {
            const col = !cone.clear ? "rgba(239,68,68,0.22)" : (cone.subsystem === "payload" ? "rgba(56,189,248,0.12)" : "rgba(251,191,36,0.14)");
            const str = !cone.clear ? "rgba(248,113,113,0.70)" : (cone.subsystem === "payload" ? "rgba(56,189,248,0.45)" : "rgba(251,191,36,0.48)");
            const apex = proj2(cone.apex_m);
            const ringPts = (cone.ring_m || []).map(proj2).filter(Boolean);
            if (apex && ringPts.length >= 3) {
              ctx.fillStyle = col;
              ctx.strokeStyle = str;
              ctx.lineWidth = 0.8;
              for (let i = 0; i < ringPts.length; i++) {
                const nxt = ringPts[(i + 1) % ringPts.length];
                ctx.beginPath();
                ctx.moveTo(apex.sx, apex.sy);
                ctx.lineTo(ringPts[i].sx, ringPts[i].sy);
                ctx.lineTo(nxt.sx, nxt.sy);
                ctx.closePath();
                ctx.fill();
                ctx.stroke();
              }
            }
          });
        }
        // Fairing Envelope overlay
        if (showFairing && cand.spatial && cand.spatial.fairings) {
          const lv = cand.spatial.fairings.vehicles.find((v) => v.id === activeLauncherId) || cand.spatial.fairings.vehicles[0];
          if (lv) {
            const rF = lv.fairing_dia_m * 0.5;
            const zBot = -lz * 0.5 - 0.12;
            const zTop = Math.min(zBot + lv.fairing_cyl_h_m, lz * 0.5 + 0.85);
            ctx.strokeStyle = lv.fits_single ? "rgba(52, 211, 153, 0.60)" : "rgba(248, 113, 113, 0.78)";
            ctx.setLineDash([4, 3]);
            ctx.lineWidth = 1.2;
            [zBot, (zBot + zTop) * 0.5, zTop].forEach((zr) => {
              ctx.beginPath();
              for (let i = 0; i <= 32; i++) {
                const a = (i / 32) * Math.PI * 2;
                const p = proj2([rF * Math.cos(a), rF * Math.sin(a), zr]);
                if (!p) continue;
                if (i === 0) ctx.moveTo(p.sx, p.sy);
                else ctx.lineTo(p.sx, p.sy);
              }
              ctx.stroke();
            });
            for (let i = 0; i < 8; i++) {
              const a = (i / 8) * Math.PI * 2;
              const p0 = proj2([rF * Math.cos(a), rF * Math.sin(a), zBot]);
              const p1 = proj2([rF * Math.cos(a), rF * Math.sin(a), zTop]);
              if (p0 && p1) { ctx.beginPath(); ctx.moveTo(p0.sx, p0.sy); ctx.lineTo(p1.sx, p1.sy); ctx.stroke(); }
            }
            ctx.setLineDash([]);
            const lp = proj2([rF, 0, zTop]);
            if (lp) drawPillLabel(`${lv.id} 整流罩 Ø${lv.fairing_dia_m}m (一箭${lv.max_sats_per_launch}星)`, lp.sx + 4, lp.sy, "#6ee7b7", "#34d399");
          }
        }
        // Axes & CoM Marker
        const orig = proj2([0, 0, 0]);
        if (orig) {
          [
            { vec: [lx * 0.78, 0, 0], color: "#f87171", label: "+X 散热" },
            { vec: [0, ly * 0.78, 0], color: "#4ade80", label: "+Y 散热" },
            { vec: [0, 0, lz * 0.86], color: "#38bdf8", label: "+Z 对地" },
          ].forEach((ax) => {
            const tip = proj2(ax.vec);
            if (!tip) return;
            ctx.beginPath(); ctx.moveTo(orig.sx, orig.sy); ctx.lineTo(tip.sx, tip.sy);
            ctx.strokeStyle = ax.color; ctx.lineWidth = 1.6; ctx.stroke();
            drawPillLabel(ax.label, tip.sx + 5, tip.sy + 3, ax.color, ax.color);
          });
        }
        const comPt = proj2(cand.com_m);
        if (comPt) {
          ctx.beginPath(); ctx.arc(comPt.sx, comPt.sy, 5, 0, Math.PI * 2);
          ctx.fillStyle = "#facc15"; ctx.fill(); ctx.strokeStyle = "#000"; ctx.lineWidth = 1.2; ctx.stroke();
          drawPillLabel(`CoM ${cand.com_offset_mm.toFixed(1)}mm`, comPt.sx + 9, comPt.sy - 8, "#fde047", "rgba(250,204,21,0.6)");
        }
        document.getElementById("hudInfo").innerHTML =
          `<strong>${currentDesign.requirements.mission_name}</strong> · WebGL 分系统 CAD 视图 (${cand.label_zh})<br>` +
          `整星尺寸: ${(lx * 1000).toFixed(0)} × ${(ly * 1000).toFixed(0)} × ${(lz * 1000).toFixed(0)} mm · ` +
          `${geomMode === "mesh" ? `WebGL 全精度 3D 实模 ${resS.meshCount}/${cand.placements.length}` : "包络盒模式"}` +
          `${showFairing ? " · <strong>发射收拢态 (Stowed)</strong>" : ""}`;
        return;
      }
    }
  }

  drawDeepSpaceBackdrop(w, h, true);

  const b = currentDesign.budgets;
  const cand = currentDesign.pareto_candidates[activeCandidateIdx];
  const thermalInfoMap = {};
  const thermalValMap = {};
  let thMin = 999, thMax = -999;
  cand.thermal_report.components.forEach((c) => {
    thermalInfoMap[c.component_id] = c;
    const minMargin = Math.min(c.hot_margin_c, c.cold_margin_c);
    const val = thermalFieldMode === "cold"
      ? c.temp_cold_c
      : (thermalFieldMode === "margin" ? minMargin : c.temp_hot_c);
    thermalValMap[c.component_id] = val;
    if (val < thMin) thMin = val;
    if (val > thMax) thMax = val;
  });
  // Include 2D-FDM radiator panel field range in Hot mode so surface contours & internal components share ONE unified CAE color scale!
  const fdmPanels = (viewMode === "thermal" && thermalFieldMode === "hot" && cand.high_fidelity && cand.high_fidelity.thermal_2d_fdm)
    ? (cand.high_fidelity.thermal_2d_fdm.panels || [])
    : [];
  fdmPanels.forEach((pnl) => {
    if (pnl.t_min_c < thMin) thMin = pnl.t_min_c;
    if (pnl.t_max_c > thMax) thMax = pnl.t_max_c;
  });
  if (thermalFieldMode === "margin") {
    thMin = 0.0;
    thMax = Math.max(25.0, thMax);
  } else if (thMax - thMin < 4.0) {
    thMin -= 2.0;
    thMax += 2.0;
  }
  if (viewMode === "thermal") {
    const legMin = document.getElementById("thLegMin");
    const legMax = document.getElementById("thLegMax");
    const legGrad = document.getElementById("thLegGrad");
    if (thermalFieldMode === "margin") {
      if (legMin) legMin.textContent = `安全 +${thMax.toFixed(0)}°C`;
      if (legMax) legMax.textContent = `危险 0°C`;
      if (legGrad) legGrad.style.background = "linear-gradient(90deg, #1d4ed8 0%, #06b6d4 25%, #10b981 50%, #eab308 75%, #dc2626 100%)";
    } else {
      if (legMin) legMin.textContent = `${thMin.toFixed(1)}°C`;
      if (legMax) legMax.textContent = `${thMax.toFixed(1)}°C`;
      if (legGrad) legGrad.style.background = "linear-gradient(90deg, #1d4ed8 0%, #06b6d4 22%, #10b981 44%, #eab308 66%, #f97316 84%, #dc2626 100%)";
    }
  }

  const [lx, ly, lz] = b.bus_dims_m;
  const scale = Math.min(w, h) * 0.42 * camZoom / Math.max(lx, ly, lz, 0.8);
  const cx = w / 2, cy = h / 2;

  // Holographic telemetry floor reticle beneath bus
  drawOrbitalReferenceGrid(cx, cy, scale, Math.max(lx, ly) * 0.92, -lz * 0.5 - 0.13);

  const faces = [];

  // Solar wings: neutral muted wireframe in Thermal mode so the CAE heatmap stands out!
  const wingArea = b.solar_array_area_m2 / 2.0;
  const wingW = Math.min(1.0, Math.max(0.45, lz * 0.92));
  const wingL = Math.max(0.55, wingArea / wingW);
  const wingFill = viewMode === "thermal" ? "#1e293b" : "#1e3a8a";
  const wingFill2 = viewMode === "thermal" ? "#1e293b" : "#172554";
  const wingStroke = viewMode === "thermal" ? "rgba(148,163,184,0.35)" : "#38bdf8";
  const wingAlpha = viewMode === "thermal" ? 0.30 : 0.72;
  if (showFairing) {
    // Stowed flat against +X and -X structural walls (zero fairing clipping!)
    const stowedH = Math.min(lz * 0.94, wingW);
    const stowedW = Math.min(ly * 0.92, 0.62);
    pushBoxFaces(faces, [lx / 2 + 0.032, 0, 0], [0.045, stowedW, stowedH], wingFill, wingStroke, wingAlpha, true);
    pushBoxFaces(faces, [-(lx / 2 + 0.032), 0, 0], [0.045, stowedW, stowedH], wingFill, wingStroke, wingAlpha, true);
  } else {
    // Deployed GaAs solar wings + structural root yokes
    pushBoxFaces(faces, [lx / 2 + 0.04, 0, 0], [0.08, 0.03, 0.03], "#64748b", "#94a3b8", 0.65, true);
    pushBoxFaces(faces, [-(lx / 2 + 0.04), 0, 0], [0.08, 0.03, 0.03], "#64748b", "#94a3b8", 0.65, true);
    // Split each wing into 2 realistic photovoltaic sub-panels
    const segL = wingL * 0.485;
    [1, -1].forEach((s) => {
      pushBoxFaces(faces, [s * (lx / 2 + 0.08 + segL * 0.5), 0, 0], [segL, 0.014, wingW], wingFill2, wingStroke, wingAlpha, false);
      pushBoxFaces(faces, [s * (lx / 2 + 0.095 + segL * 1.5), 0, 0], [segL, 0.014, wingW], wingFill, wingStroke, wingAlpha, false);
    });
  }

  // Detect colliding component IDs for red highlight
  const collidingIds = new Set();
  if (cand.spatial && cand.spatial.collision_pairs) {
    cand.spatial.collision_pairs.forEach((cp) => {
      collidingIds.add(cp.a_id);
      collidingIds.add(cp.b_id);
    });
  }

  // Internal components: real 3D CAD mesh when geomMode === "mesh" & asset mounted, else AABB box
  let meshCount = 0;
  cand.placements.forEach((p) => {
    const isSel = selectedCompId === p.id;
    const isCol = collidingIds.has(p.id);
    const baseFill = isCol
      ? "#ef4444"
      : (viewMode === "thermal"
        ? caeThermalColor(thermalValMap[p.id] ?? 25, thMin, thMax, thermalFieldMode === "margin")
        : (SUBSYSTEM_COLORS[p.subsystem] || "#94a3b8"));

    if (geomMode === "mesh" && Array.isArray(p.mesh_tris) && p.mesh_tris.length > 0) {
      meshCount += 1;
      const tris2d = p.mesh_tris.length > 800
        ? p.mesh_tris.filter((_, i) => i % Math.ceil(p.mesh_tris.length / 450) === 0)
        : p.mesh_tris;
      pushMeshFaces(faces, tris2d, baseFill, isSel || isCol);
    } else {
      const stroke = isCol ? "#fca5a5" : (isSel ? "#ffffff" : "rgba(15,23,42,0.85)");
      pushBoxFaces(faces, p.center_m, p.dimensions_m, baseFill, stroke, isSel ? 0.98 : 0.90, true);
    }
  });

  // In Thermal Hot mode: overlay actual 192-node 2D-FDM radiator surface contour mesh on +X, -X, +Y walls!
  if (viewMode === "thermal" && fdmPanels.length > 0) {
    fdmPanels.forEach((pnl) => {
      const grid = pnl.grid_c;
      if (!Array.isArray(grid) || !grid.length) return;
      const ny = grid.length, nx = grid[0].length;
      const face = pnl.panel;
      for (let j = 0; j < ny; j++) {
        const v0 = -0.5 + j / ny, v1 = -0.5 + (j + 1) / ny;
        for (let i = 0; i < nx; i++) {
          const u0 = -0.5 + i / nx, u1 = -0.5 + (i + 1) / nx;
          const tVal = grid[j][i];
          const col = caeThermalColor(tVal, thMin, thMax, false);
          let pts;
          if (face === "+X") {
            const x = lx * 0.5 + 0.002;
            pts = [[x, u0 * ly, v0 * lz], [x, u1 * ly, v0 * lz], [x, u1 * ly, v1 * lz], [x, u0 * ly, v1 * lz]];
          } else if (face === "-X") {
            const x = -lx * 0.5 - 0.002;
            pts = [[x, u0 * ly, v0 * lz], [x, u1 * ly, v0 * lz], [x, u1 * ly, v1 * lz], [x, u0 * ly, v1 * lz]];
          } else {
            const y = ly * 0.5 + 0.002;
            pts = [[u0 * lx, y, v0 * lz], [u1 * lx, y, v0 * lz], [u1 * lx, y, v1 * lz], [u0 * lx, y, v1 * lz]];
          }
          faces.push({ pts, fill: col, stroke: "rgba(255,255,255,0.16)", alpha: 0.34, lineWidth: 0.45 });
        }
      }
    });
  }

  // Translucent 3D FOV Cones (hidden during Launch Stowed Fairing view)
  if (showFov && !showFairing && cand.spatial && cand.spatial.fov) {
    cand.spatial.fov.cones.forEach((cone) => {
      const col = !cone.clear
        ? "rgba(239, 68, 68, 0.24)"
        : (cone.subsystem === "payload" ? "rgba(56, 189, 248, 0.14)" : "rgba(251, 191, 36, 0.16)");
      const str = !cone.clear
        ? "rgba(248, 113, 113, 0.65)"
        : (cone.subsystem === "payload" ? "rgba(56, 189, 248, 0.35)" : "rgba(251, 191, 36, 0.42)");
      const ring = cone.ring_m;
      for (let i = 0; i < ring.length; i++) {
        const nxt = ring[(i + 1) % ring.length];
        faces.push({ pts: [cone.apex_m, ring[i], nxt], fill: col, stroke: str, alpha: 0.9, lineWidth: 0.7 });
      }
    });
  }

  // Solid aluminum honeycomb Mid-Avionics Deck at exact Single-Source-of-Truth cand.mid_deck_z_m
  if (typeof cand.mid_deck_z_m === "number") {
    pushBoxFaces(faces, [0, 0, cand.mid_deck_z_m], [lx - 0.036, ly - 0.036, 0.012], "#475569", "rgba(148,163,184,0.55)", 0.34, false);
  }

  // Outer bus glass frame
  pushBoxFaces(faces, [0, 0, 0], [lx, ly, lz], "#64748b", "rgba(148,163,184,0.42)", 0.06, false);

  const projected = faces.map((f) => {
    const ppts = f.pts.map((pt) => project3D(pt[0], pt[1], pt[2], cx, cy, scale));
    const avgDepth = ppts.reduce((s, p) => s + p.depth, 0) / ppts.length;
    return { ...f, ppts, avgDepth };
  });
  projected.sort((a, b2) => b2.avgDepth - a.avgDepth);

  projected.forEach((f) => {
    ctx.beginPath();
    ctx.moveTo(f.ppts[0].sx, f.ppts[0].sy);
    for (let i = 1; i < f.ppts.length; i++) ctx.lineTo(f.ppts[i].sx, f.ppts[i].sy);
    ctx.closePath();
    ctx.globalAlpha = f.alpha;
    ctx.fillStyle = f.fill;
    ctx.fill();
    ctx.globalAlpha = Math.min(1, f.alpha + 0.12);
    ctx.strokeStyle = f.stroke;
    ctx.lineWidth = f.lineWidth || 0.7;
    ctx.stroke();
  });
  ctx.globalAlpha = 1.0;

  // 3D A* Obstacle-Avoiding Harness Polylines (Power = amber, Data = cyan)
  if (showHarness && cand.spatial && cand.spatial.harness) {
    cand.spatial.harness.routes.forEach((rt) => {
      if (!rt.points || rt.points.length < 2) return;
      ctx.beginPath();
      rt.points.forEach((pt, idx) => {
        const pp = project3D(pt[0], pt[1], pt[2], cx, cy, scale);
        if (idx === 0) ctx.moveTo(pp.sx, pp.sy);
        else ctx.lineTo(pp.sx, pp.sy);
      });
      ctx.strokeStyle = rt.type === "power" ? "rgba(251, 191, 36, 0.88)" : "rgba(34, 211, 238, 0.82)";
      ctx.lineWidth = rt.type === "power" ? 1.8 : 1.3;
      ctx.stroke();
    });
  }

  // Launch Vehicle Fairing Envelope Wireframe
  if (showFairing && cand.spatial && cand.spatial.fairings) {
    const lv = cand.spatial.fairings.vehicles.find((v) => v.id === activeLauncherId) || cand.spatial.fairings.vehicles[0];
    if (lv) {
      const rF = lv.fairing_dia_m * 0.5;
      const zBot = -lz * 0.5 - 0.12;
      const zTop = Math.min(zBot + lv.fairing_cyl_h_m, lz * 0.5 + 0.85);
      const rings = [zBot, (zBot + zTop) * 0.5, zTop];
      ctx.strokeStyle = lv.fits_single ? "rgba(52, 211, 153, 0.55)" : "rgba(248, 113, 113, 0.75)";
      ctx.setLineDash([4, 3]);
      ctx.lineWidth = 1.2;
      rings.forEach((zr) => {
        ctx.beginPath();
        for (let i = 0; i <= 32; i++) {
          const a = (i / 32) * Math.PI * 2;
          const p = project3D(rF * Math.cos(a), rF * Math.sin(a), zr, cx, cy, scale);
          if (i === 0) ctx.moveTo(p.sx, p.sy);
          else ctx.lineTo(p.sx, p.sy);
        }
        ctx.stroke();
      });
      // Vertical struts
      for (let i = 0; i < 8; i++) {
        const a = (i / 8) * Math.PI * 2;
        const p0 = project3D(rF * Math.cos(a), rF * Math.sin(a), zBot, cx, cy, scale);
        const p1 = project3D(rF * Math.cos(a), rF * Math.sin(a), zTop, cx, cy, scale);
        ctx.beginPath(); ctx.moveTo(p0.sx, p0.sy); ctx.lineTo(p1.sx, p1.sy); ctx.stroke();
      }
      ctx.setLineDash([]);
      const lblPt = project3D(rF, 0, zTop, cx, cy, scale);
      drawPillLabel(`${lv.id} 整流罩 Ø${lv.fairing_dia_m}m (一箭${lv.max_sats_per_launch}星)`, lblPt.sx + 4, lblPt.sy, "#6ee7b7", "#34d399");
    }
  }

  // Axes with pill backdrops
  const origin = project3D(0, 0, 0, cx, cy, scale);
  const axes = [
    { vec: [lx * 0.78, 0, 0], color: "#f87171", label: "+X 散热" },
    { vec: [0, ly * 0.78, 0], color: "#4ade80", label: "+Y 散热" },
    { vec: [0, 0, lz * 0.86], color: "#38bdf8", label: "+Z 对地" },
  ];
  axes.forEach((ax) => {
    const tip = project3D(ax.vec[0], ax.vec[1], ax.vec[2], cx, cy, scale);
    ctx.beginPath();
    ctx.moveTo(origin.sx, origin.sy);
    ctx.lineTo(tip.sx, tip.sy);
    ctx.strokeStyle = ax.color;
    ctx.lineWidth = 1.6;
    ctx.stroke();
    drawPillLabel(ax.label, tip.sx + 5, tip.sy + 3, ax.color, ax.color);
  });

  // Live 3D CAE Temperature Probe Callouts in Thermal Mode (Hottest + Tightest-Margin + Selected)
  if (viewMode === "thermal" && cand.placements.length > 0) {
    let hottestP = cand.placements[0], hottestT = -999;
    let tightestP = cand.placements[0], tightestM = 999;
    cand.placements.forEach((p) => {
      const info = thermalInfoMap[p.id];
      if (!info) return;
      const tCur = thermalFieldMode === "cold" ? info.temp_cold_c : info.temp_hot_c;
      const mCur = Math.min(info.hot_margin_c, info.cold_margin_c);
      if (tCur > hottestT) { hottestT = tCur; hottestP = p; }
      if (mCur < tightestM) { tightestM = mCur; tightestP = p; }
    });
    const probeSet = [];
    probeSet.push({ p: hottestP, tag: "HOT", color: "#f87171", border: "rgba(239,68,68,0.75)" });
    if (tightestP.id !== hottestP.id) {
      probeSet.push({ p: tightestP, tag: "MARGIN", color: "#fbbf24", border: "rgba(251,191,36,0.75)" });
    }
    if (selectedCompId && selectedCompId !== hottestP.id && selectedCompId !== tightestP.id) {
      const selP = cand.placements.find((x) => x.id === selectedCompId);
      if (selP) probeSet.push({ p: selP, tag: "SEL", color: "#38bdf8", border: "rgba(56,189,248,0.75)" });
    }
    probeSet.forEach(({ p, tag, color, border }, idx) => {
      const info = thermalInfoMap[p.id];
      if (!info) return;
      const pt = project3D(p.center_m[0], p.center_m[1], p.center_m[2] + p.dimensions_m[2] * 0.35, cx, cy, scale);
      const tVal = thermalFieldMode === "cold" ? info.temp_cold_c : info.temp_hot_c;
      const mVal = Math.min(info.hot_margin_c, info.cold_margin_c);
      const label = thermalFieldMode === "margin"
        ? `${p.id}: 裕度 ${mVal >= 0 ? "+" : ""}${mVal.toFixed(1)}°C`
        : `${tag === "HOT" ? "🔥" : (tag === "MARGIN" ? "⚠" : "●")} ${p.id}: ${tVal.toFixed(1)}°C (裕度 ${mVal >= 0 ? "+" : ""}${mVal.toFixed(1)}°C)`;
      ctx.beginPath();
      ctx.arc(pt.sx, pt.sy, 3.6, 0, Math.PI * 2);
      ctx.fillStyle = color;
      ctx.fill();
      ctx.strokeStyle = "#09090b";
      ctx.lineWidth = 1;
      ctx.stroke();
      const ox = idx % 2 === 0 ? 12 : -155;
      const oy = idx === 0 ? -14 : (idx === 1 ? 18 : -32);
      ctx.beginPath();
      ctx.moveTo(pt.sx, pt.sy);
      ctx.lineTo(pt.sx + (ox > 0 ? ox : ox + 140), pt.sy + oy - 4);
      ctx.strokeStyle = border;
      ctx.lineWidth = 1;
      ctx.stroke();
      drawPillLabel(label, pt.sx + ox, pt.sy + oy, color, border);
    });
  }

  // CoM Marker with crisp callout pill
  const comPt = project3D(cand.com_m[0], cand.com_m[1], cand.com_m[2], cx, cy, scale);
  ctx.beginPath();
  ctx.arc(comPt.sx, comPt.sy, 5, 0, Math.PI * 2);
  ctx.fillStyle = "#facc15";
  ctx.fill();
  ctx.strokeStyle = "#000";
  ctx.lineWidth = 1.2;
  ctx.stroke();
  drawPillLabel(`CoM ${cand.com_offset_mm.toFixed(1)}mm`, comPt.sx + 9, comPt.sy - 8, "#fde047", "rgba(250,204,21,0.6)");

  if (viewMode === "thermal") {
    const modeLabel = thermalFieldMode === "cold"
      ? "极端低温生存工况 (Cold Case)"
      : (thermalFieldMode === "margin" ? "热裕度安全风险分布 (Margin Risk)" : "极端高温工况 + 192节点 2D-FDM 散热板温度场");
    document.getElementById("hudInfo").innerHTML =
      `<strong>${currentDesign.requirements.mission_name}</strong> · CAE 热云图 · ${modeLabel}<br>` +
      `动态色标量程: ${thMin.toFixed(1)}°C ~ ${thMax.toFixed(1)}°C · 最小热裕度 ${cand.thermal_report.min_margin_c >= 0 ? "+" : ""}${cand.thermal_report.min_margin_c}°C (Phase 0/A 集总网络 ±10°C)`;
  } else {
    document.getElementById("hudInfo").innerHTML =
      `<strong>${currentDesign.requirements.mission_name}</strong> · ${cand.label_zh}<br>` +
      `整星尺寸: ${(lx * 1000).toFixed(0)} × ${(ly * 1000).toFixed(0)} × ${(lz * 1000).toFixed(0)} mm · ` +
      `${geomMode === "mesh" ? `3D 实模 ${meshCount}/${cand.placements.length}` : "包络盒模式"}` +
      `${showFairing ? " · <strong>发射收拢态 (Stowed)</strong>" : ""}`;
  }
}

function renderOrbit3D(w, h, gpuGlobeActive = false) {
  const o = currentDesign.orbit;
  const c = currentDesign.constellation;
  const cx = w / 2, cy = h / 2;
  const scale = Math.min(w, h) * 0.30 * camZoom / (o.semi_major_axis_km / 6378.137);

  if (!gpuGlobeActive) {
    const atmo = ctx.createRadialGradient(cx, cy, scale * 0.90, cx, cy, scale * 1.22);
    atmo.addColorStop(0, "rgba(56, 152, 255, 0.38)");
    atmo.addColorStop(0.45, "rgba(38, 120, 235, 0.14)");
    atmo.addColorStop(1, "rgba(0, 120, 255, 0)");
    ctx.fillStyle = atmo;
    ctx.beginPath();
    ctx.arc(cx, cy, scale * 1.22, 0, Math.PI * 2);
    ctx.fill();

    ctx.beginPath();
    ctx.arc(cx, cy, scale, 0, Math.PI * 2);
    const grad = ctx.createRadialGradient(cx - scale * 0.35, cy - scale * 0.32, scale * 0.08, cx, cy, scale);
    grad.addColorStop(0, "#38bdf8");
    grad.addColorStop(0.38, "#1d4ed8");
    grad.addColorStop(0.78, "#0f172a");
    grad.addColorStop(1, "#020617");
    ctx.fillStyle = grad;
    ctx.fill();
  }

  // Render Multi-Plane Walker Constellation with true behind-Earth occlusion!
  const globeR = scale * 1.015;
  if (c && c.planes_3d && c.planes_3d.length > 0) {
    c.planes_3d.forEach((pl, pIdx) => {
      const col = PLANE_COLORS[pIdx % PLANE_COLORS.length];
      const pts = pl.points.map((pt) => project3D(pt[0], pt[1], pt[2], cx, cy, scale));
      for (let i = 0; i < pts.length - 1; i++) {
        const a = pts[i], b = pts[i + 1];
        const midX = (a.sx + b.sx) * 0.5 - cx;
        const midY = (a.sy + b.sy) * 0.5 - cy;
        const midDepth = (a.depth + b.depth) * 0.5;
        const behindEarth = midDepth > 0 && Math.hypot(midX, midY) < globeR;
        if (behindEarth) continue; // Properly occluded behind the opaque 3D Earth!
        ctx.beginPath();
        ctx.moveTo(a.sx, a.sy);
        ctx.lineTo(b.sx, b.sy);
        ctx.strokeStyle = col;
        ctx.globalAlpha = midDepth > 0 ? 0.55 : 0.88;
        ctx.lineWidth = midDepth > 0 ? 1.4 : 1.9;
        ctx.stroke();
      }
    });
    ctx.globalAlpha = 1.0;

    c.sats_3d.forEach((sat) => {
      const p = project3D(sat.pos_re[0], sat.pos_re[1], sat.pos_re[2], cx, cy, scale);
      const behindEarth = p.depth > 0 && Math.hypot(p.sx - cx, p.sy - cy) < globeR;
      if (behindEarth) return; // Satellites on the far side of Earth are occluded naturally!
      ctx.beginPath();
      ctx.arc(p.sx, p.sy, 4.4, 0, Math.PI * 2);
      ctx.fillStyle = "#facc15";
      ctx.fill();
      ctx.strokeStyle = "#090e18";
      ctx.lineWidth = 1.2;
      ctx.stroke();
    });

    document.getElementById("hudInfo").innerHTML =
      `<strong>${c.walker_notation}</strong> · ${currentDesign.requirements.orbit_type} @ ${o.altitude_km} km<br>` +
      `倾角 ${o.inclination_deg}° · 平均重访 ${c.mean_revisit_min} min · 总 CAPEX $${(c.total_capex_usd / 1e6).toFixed(2)}M · 8K NASA Blue Marble`;
  }
}

// ---------- LLM API Configuration Modal ----------
const LLM_PRESETS = {
  deepseek: { base_url: "https://api.deepseek.com", model: "deepseek-chat" },
  "deepseek-r1": { base_url: "https://api.deepseek.com", model: "deepseek-reasoner" },
  openai: { base_url: "https://api.openai.com", model: "gpt-4o-mini" },
  qwen: { base_url: "https://dashscope.aliyuncs.com/compatible-mode/v1", model: "qwen-plus" },
  ollama: { base_url: "http://127.0.0.1:11434/v1", model: "qwen2.5:14b" },
};

function updateLlmBadgeFromConfig(cfg) {
  const badge = document.getElementById("llmBadge");
  if (!badge || !cfg) return;
  if (cfg.enabled) {
    badge.textContent = `⚙ ${cfg.provider} · ${cfg.model}`;
    badge.className = "badge badge-pass";
  } else {
    badge.textContent = "⚙ 离线解析模式";
    badge.className = "badge";
  }
}

window.applyLlmPreset = function applyLlmPreset(name) {
  const p = LLM_PRESETS[name];
  if (!p) return;
  document.getElementById("llmEnabled").checked = true;
  document.getElementById("llmBaseUrl").value = p.base_url;
  document.getElementById("llmModel").value = p.model;
  document.getElementById("llmConfigMsg").textContent = `已填充预设：${p.base_url} (${p.model})，请填入 API Key 后测试或保存。`;
};

async function openLlmModal() {
  const modal = document.getElementById("llmModal");
  const msgEl = document.getElementById("llmConfigMsg");
  modal.style.display = "flex";
  msgEl.textContent = "正在读取当前接口配置...";
  try {
    const resp = await fetch("/api/llm/config");
    const cfg = await resp.json();
    document.getElementById("llmEnabled").checked = !!cfg.enabled;
    document.getElementById("llmBaseUrl").value = cfg.base_url || "https://api.deepseek.com";
    document.getElementById("llmModel").value = cfg.model || "deepseek-chat";
    document.getElementById("llmApiKey").value = "";
    document.getElementById("llmKeyMasked").value = cfg.has_api_key
      ? `已安全保存 (${cfg.api_key_masked})`
      : "未配置（本地模型无需密钥）";
    msgEl.textContent = cfg.last_error
      ? `⚠️ 上次调用异常：${cfg.last_error}`
      : (cfg.enabled ? `✅ 当前已启用：${cfg.provider} · ${cfg.model}` : "当前为离线规则解析模式。");
  } catch (err) {
    msgEl.textContent = `读取配置失败：${err.message}`;
  }
}

document.getElementById("btnOpenLlmConfig").addEventListener("click", openLlmModal);
document.getElementById("llmBadge").addEventListener("click", openLlmModal);
document.getElementById("btnCloseLlm").addEventListener("click", () => {
  document.getElementById("llmModal").style.display = "none";
});
document.getElementById("llmModal").addEventListener("click", (ev) => {
  if (ev.target.id === "llmModal") document.getElementById("llmModal").style.display = "none";
});
document.getElementById("btnToggleApiKey").addEventListener("click", () => {
  const inp = document.getElementById("llmApiKey");
  const btn = document.getElementById("btnToggleApiKey");
  if (inp.type === "password") {
    inp.type = "text";
    btn.textContent = "隐藏";
  } else {
    inp.type = "password";
    btn.textContent = "显示";
  }
});

document.getElementById("btnTestLlm").addEventListener("click", async () => {
  const btn = document.getElementById("btnTestLlm");
  const msgEl = document.getElementById("llmConfigMsg");
  btn.disabled = true;
  btn.textContent = "测试中...";
  msgEl.textContent = "正在向大模型接口发送连通性测试...";
  try {
    const resp = await fetch("/api/llm/test", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        base_url: document.getElementById("llmBaseUrl").value.trim(),
        model: document.getElementById("llmModel").value.trim(),
        api_key: document.getElementById("llmApiKey").value.trim() || null,
      }),
    });
    const res = await resp.json();
    if (res.ok) {
      msgEl.textContent = `✅ 连接成功 · ${res.provider} (${res.model}) · 延迟 ${res.latency_ms} ms · 返回: ${res.reply}`;
    } else {
      msgEl.textContent = `❌ 连接失败（${res.latency_ms} ms）：${res.error}`;
    }
  } catch (err) {
    msgEl.textContent = `❌ 请求异常：${err.message}`;
  } finally {
    btn.disabled = false;
    btn.textContent = "测试连通性";
  }
});

document.getElementById("btnSaveLlm").addEventListener("click", async () => {
  const btn = document.getElementById("btnSaveLlm");
  const msgEl = document.getElementById("llmConfigMsg");
  btn.disabled = true;
  try {
    const resp = await fetch("/api/llm/config", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        enabled: document.getElementById("llmEnabled").checked,
        base_url: document.getElementById("llmBaseUrl").value.trim(),
        model: document.getElementById("llmModel").value.trim(),
        api_key: document.getElementById("llmApiKey").value.trim() || null,
      }),
    });
    const data = await resp.json();
    if (!data.ok) {
      msgEl.textContent = `❌ 保存失败：${data.error}`;
      return;
    }
    const cfg = data.config;
    document.getElementById("llmApiKey").value = "";
    document.getElementById("llmKeyMasked").value = cfg.has_api_key
      ? `已安全保存 (${cfg.api_key_masked})`
      : "未配置（本地模型无需密钥）";
    updateLlmBadgeFromConfig(cfg);
    msgEl.textContent = cfg.enabled
      ? `✅ 配置已保存至 .env.local 并立即生效（${cfg.provider} · ${cfg.model}）`
      : "✅ 已切换为离线规则解析模式并保存。";
  } catch (err) {
    msgEl.textContent = `❌ 保存异常：${err.message}`;
  } finally {
    btn.disabled = false;
  }
});

document.getElementById("btnClearLlmKey").addEventListener("click", async () => {
  const msgEl = document.getElementById("llmConfigMsg");
  try {
    const resp = await fetch("/api/llm/config", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        enabled: false,
        base_url: document.getElementById("llmBaseUrl").value.trim(),
        model: document.getElementById("llmModel").value.trim(),
        clear_api_key: true,
      }),
    });
    const data = await resp.json();
    if (data.ok) {
      document.getElementById("llmEnabled").checked = false;
      document.getElementById("llmApiKey").value = "";
      document.getElementById("llmKeyMasked").value = "未配置";
      updateLlmBadgeFromConfig(data.config);
      msgEl.textContent = "已清空本地保存的 API Key，并切换为离线规则解析模式。";
    }
  } catch (err) {
    msgEl.textContent = `清空失败：${err.message}`;
  }
});

// ---------- MBSE Requirements Traceability Matrix (RTM) ----------
function renderRtmTable(rtm) {
  const tbody = document.getElementById("rtmTableBody");
  const badge = document.getElementById("rtmSummaryBadge");
  if (!tbody || !rtm) return;
  if (badge) {
    badge.textContent = `${rtm.passed_count}/${rtm.total_count} ${rtm.all_passed ? "ALL PASS" : "CHECK"}`;
    badge.className = "badge " + (rtm.all_passed ? "badge-pass" : "badge-warn");
  }
  const esc = (s) => String(s ?? "").replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;");
  tbody.innerHTML = (rtm.rows || []).map((r) => {
    const col = r.status === "PASS" ? "var(--pass)" : (r.status === "WARN" ? "var(--warn)" : "var(--fail)");
    return `
      <tr>
        <td><code>${esc(r.id)}</code></td>
        <td style="text-align:left;font-weight:600;color:#bae6fd">${esc(r.category)}</td>
        <td style="text-align:left">${esc(r.target)}</td>
        <td style="text-align:left">${esc(r.actual)}</td>
        <td style="font-size:10px;color:#94a3b8">${esc(r.verifier)}</td>
        <td style="color:${col};font-weight:700">${esc(r.status)}</td>
      </tr>
    `;
  }).join("");
}

// ---------- Multi-Turn Conversational Aerospace Copilot Drawer ----------
const chatDrawer = document.getElementById("chatDrawer");
const chatMessagesEl = document.getElementById("chatMessages");
const chatInputEl = document.getElementById("chatInput");
let chatInitialized = false;

function escChatHtml(s) {
  return String(s ?? "").replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;");
}

function appendChatBubble(role, text, opts = {}) {
  const div = document.createElement("div");
  div.className = `chat-msg ${role}`;
  let html = "";
  if (role === "assistant" && opts.action) {
    const toolMap = {
      clarify: ["⚙ satdesign.clarify_requirements", "WAIT", "clarify"],
      qa: ["⚙ satdesign.query_solver_state", "OK", "qa"],
      modify: ["⚙ satdesign.modify_and_solve", "PASS", "ok"],
      trade_study: ["⚙ satdesign.run_trade_study", "3 PATHS", "ok"],
      new_design: ["⚙ satdesign.generate_spacecraft", "PASS", "ok"],
      undo: ["⚙ satdesign.restore_snapshot", "OK", "qa"],
    };
    const [toolName, badgeTxt, cls] = toolMap[opts.action] || [`⚙ satdesign.${opts.action}`, "OK", "ok"];
    html += `<div class="dsh-tool-pill"><span>${toolName}</span><span class="${cls}">${badgeTxt}</span></div>`;
  }
  html += `<div>${escChatHtml(text)}</div>`;

  if (opts.tradeStudy && Array.isArray(opts.tradeStudy.options)) {
    const ts = opts.tradeStudy;
    html += `<div class="trade-cards">` + ts.options.map((opt, idx) => {
      const dm = opt.delta_mass_kg >= 0 ? `+${opt.delta_mass_kg}` : `${opt.delta_mass_kg}`;
      const dc = opt.delta_cost_musd >= 0 ? `+$${opt.delta_cost_musd.toFixed(2)}M` : `-$${Math.abs(opt.delta_cost_musd).toFixed(2)}M`;
      const stCol = opt.overall_passed ? "var(--pass)" : "var(--warn)";
      return `
        <div class="trade-card">
          <div class="trade-card-head">
            <span class="trade-card-title">${escChatHtml(opt.title_zh)}</span>
            <button type="button" class="trade-apply-btn" data-trade-idx="${idx}">采用</button>
          </div>
          <div style="color:#a1a1aa;font-size:11px;">${escChatHtml(opt.rationale_zh)}</div>
          <div class="trade-card-metrics">
            <span>湿重: <b style="color:#fafafa">${opt.wet_mass_kg}kg</b> (${dm})</span>
            <span>成本: <b style="color:#fafafa">$${opt.cost_musd.toFixed(2)}M</b> (${dc})</span>
            <span>热裕度: ${opt.min_thermal_margin_c >= 0 ? "+" : ""}${opt.min_thermal_margin_c}°C</span>
            <span>SOC/机动: ${opt.min_soc_pct}% · ${opt.slew_30deg_sec}s</span>
            <span>ICD: ${opt.icd_passed ? "PASS" : "FAIL"}</span>
            <span style="color:${stCol};font-weight:600">${opt.overall_passed ? "全项通过" : "需核查"}</span>
          </div>
        </div>
      `;
    }).join("") + `</div>`;
  }

  if (opts.diff) {
    const d = opts.diff;
    const mSign = d.wet_mass_delta_kg >= 0 ? "+" : "";
    const cSign = d.cost_delta_usd >= 0 ? "+" : "";
    const tSign = d.thermal_delta_c >= 0 ? "+" : "";
    const bomHtml = (d.bom_changes && d.bom_changes.length > 0)
      ? `<div class="full">单机变更：${d.bom_changes.map((c) => `${escChatHtml(c.subsystem)}: ${escChatHtml(c.before)} → <b>${escChatHtml(c.after)}</b>`).join("；")}</div>`
      : "";
    html += `
      <div class="chat-diff-card">
        <div>湿重：${d.wet_mass_before_kg} → <b>${d.wet_mass_after_kg} kg</b> (${mSign}${d.wet_mass_delta_kg})</div>
        <div>成本：$${(d.cost_before_usd / 1e6).toFixed(2)}M → <b>$${(d.cost_after_usd / 1e6).toFixed(2)}M</b> (${cSign}${(d.cost_delta_usd / 1000).toFixed(0)}k)</div>
        <div>热裕度：${d.thermal_before_c >= 0 ? "+" : ""}${d.thermal_before_c} → <b>${d.thermal_after_c >= 0 ? "+" : ""}${d.thermal_after_c}°C</b> (${tSign}${d.thermal_delta_c})</div>
        <div>质心偏：${d.com_before_mm} → <b>${d.com_after_mm} mm</b></div>
        ${bomHtml}
      </div>
    `;
  }

  if (opts.quickReplies && opts.quickReplies.length > 0) {
    html += `<div class="chat-chips">` + opts.quickReplies.map((q) =>
      `<button type="button" class="chat-chip" data-chip="${escChatHtml(q)}">${escChatHtml(q)}</button>`
    ).join("") + `</div>`;
  }

  div.innerHTML = html;
  div.querySelectorAll(".chat-chip").forEach((btn) => {
    btn.addEventListener("click", () => {
      const q = btn.getAttribute("data-chip");
      if (q) sendChatMessage(q);
    });
  });
  if (opts.tradeStudy && Array.isArray(opts.tradeStudy.options)) {
    div.querySelectorAll(".trade-apply-btn").forEach((btn) => {
      btn.addEventListener("click", async () => {
        const idx = Number(btn.getAttribute("data-trade-idx"));
        const opt = opts.tradeStudy.options[idx];
        if (!opt) return;
        btn.disabled = true;
        btn.textContent = "应用中...";
        try {
          const r = await fetch("/api/copilot/apply_patch", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({
              title_zh: opt.title_zh,
              requirements_patch: opt.apply_patch.requirements_patch,
              swap_components: opt.apply_patch.swap_components,
            }),
          });
          const res = await r.json();
          if (res.ok && res.design) {
            applyDesignData(res.design);
            const undoBtn = document.getElementById("btnChatUndo");
            if (undoBtn) undoBtn.disabled = !res.can_undo;
            appendChatBubble("assistant", res.reply_zh, { action: "modify", diff: res.diff });
          }
        } catch (err) {
          appendChatBubble("assistant", `应用失败：${err.message}`);
        } finally {
          btn.disabled = false;
          btn.textContent = "已采用";
        }
      });
    });
  }
  chatMessagesEl.appendChild(div);
  chatMessagesEl.scrollTop = chatMessagesEl.scrollHeight;
  return div;
}

function initChatWelcome() {
  if (chatInitialized) return;
  chatInitialized = true;
  chatMessagesEl.innerHTML = "";
  appendChatBubble(
    "assistant",
    "你好！我是 SatDesign 航天总师 Copilot（DeepSeek + 实时求解器闭环）。\n" +
    "你可以用自然语言向我提问、提出模糊想法让我帮你澄清需求，或者在当前卫星基础上直接增量微调参数、替换 COTS 单机、挪动并锁定零件位置：",
    {
      action: "qa",
      quickReplies: [
        "帮我做一下降重权衡对比 3 种路径",
        "把轨道降到 420km 并把推进器换成 FEEP 电推",
        "我想做一颗监测森林火灾的卫星",
        "解释当前热控瓶颈以及可搭乘哪些商业火箭？",
      ],
    }
  );
}

function toggleChatDrawer(forceOpen) {
  const show = typeof forceOpen === "boolean" ? forceOpen : (chatDrawer.style.display === "none");
  chatDrawer.style.display = show ? "flex" : "none";
  if (show) {
    initChatWelcome();
    chatInputEl.focus();
  }
}

document.getElementById("btnToggleChat").addEventListener("click", () => toggleChatDrawer());
document.getElementById("btnCloseChat").addEventListener("click", () => toggleChatDrawer(false));

async function sendChatMessage(overrideText) {
  const text = (typeof overrideText === "string" ? overrideText : chatInputEl.value).trim();
  if (!text) return;
  if (typeof overrideText !== "string") chatInputEl.value = "";
  appendChatBubble("user", text);

  const sendBtn = document.getElementById("btnSendChat");
  sendBtn.disabled = true;
  const wasStandby = standbyMode;
  if (wasStandby) {
    lastStandbyUserText = text;
    setStandbyState("solving");
  }
  const thinkingBubble = appendChatBubble("assistant", "⏳ 正在由 DeepSeek 解析意图并联合求解器核验...");
  try {
    const resp = await fetch("/api/copilot/chat", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ message: text }),
    });
    const res = await resp.json();
    thinkingBubble.remove();
    if (!res.ok) {
      if (wasStandby) setStandbyState("idle");
      appendChatBubble("assistant", `❌ 处理失败：${res.error || "未知错误"}`);
      return;
    }
    if (res.action === "clarify") {
      if (wasStandby) setStandbyState("clarifying");
    } else if (res.design) {
      applyDesignData(res.design, { animateAssembly: true, durationMs: 6800 });
    } else if (wasStandby) {
      setStandbyState("idle");
    }
    const undoBtn = document.getElementById("btnChatUndo");
    if (undoBtn) undoBtn.disabled = !res.can_undo;
    appendChatBubble("assistant", res.reply_zh, {
      action: res.action,
      diff: res.diff,
      tradeStudy: res.trade_study || null,
      quickReplies: res.quick_replies || [],
    });
  } catch (err) {
    thinkingBubble.remove();
    appendChatBubble("assistant", `❌ 请求异常：${err.message}`);
  } finally {
    sendBtn.disabled = false;
    chatInputEl.focus();
  }
}

document.getElementById("btnSendChat").addEventListener("click", () => sendChatMessage());
chatInputEl.addEventListener("keydown", (ev) => {
  if (ev.key === "Enter" && !ev.shiftKey) {
    ev.preventDefault();
    sendChatMessage();
  }
});

document.getElementById("btnChatUndo").addEventListener("click", async () => {
  const undoBtn = document.getElementById("btnChatUndo");
  undoBtn.disabled = true;
  try {
    const resp = await fetch("/api/copilot/undo", { method: "POST", headers: { "Content-Type": "application/json" }, body: "{}" });
    const res = await resp.json();
    if (res.ok && res.design) {
      applyDesignData(res.design);
      appendChatBubble("assistant", res.reply_zh, { action: "undo" });
    } else {
      appendChatBubble("assistant", res.error || "没有可撤销的历史状态");
    }
    undoBtn.disabled = !res.can_undo;
  } catch (err) {
    appendChatBubble("assistant", `撤销失败：${err.message}`);
  }
});

document.getElementById("btnChatClear").addEventListener("click", async () => {
  await fetch("/api/copilot/clear", { method: "POST", headers: { "Content-Type": "application/json" }, body: "{}" });
  chatInitialized = false;
  initChatWelcome();
});

// ---------- 24h EOL Mission Timeline + ADCS Closure + Logical ICD Renderer ----------
function renderTimelineAndIcd(data) {
  const tl = data.mission_timeline;
  const icd = data.icd_audit;
  const esc = (s) => String(s ?? "").replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;");

  if (tl) {
    const tlBadge = document.getElementById("timelineBadge");
    if (tlBadge) {
      const ok = tl.soc_pass && tl.storage_pass;
      tlBadge.textContent = ok ? "24h 闭环 PASS" : "存在缺口";
      tlBadge.className = "badge " + (ok ? "badge-pass" : "badge-warn");
    }
    const tlGrid = document.getElementById("timelineKpiGrid");
    if (tlGrid) {
      const items = [
        { label: "24h 最低 SOC / 最大 DOD", val: `${tl.min_soc_pct}% / ${tl.max_dod_pct ?? (100 - tl.min_soc_pct).toFixed(1)}%`, sub: `末期要求 SOC ≥ ${tl.min_soc_req_pct}% · 终值 ${tl.end_soc_pct}%`, pass: tl.soc_pass },
        { label: "EOL 发电/负载比", val: `${tl.energy_balance_ratio}x`, sub: `EOL 系数 ${tl.eol_solar_factor} · 日照发电 ${tl.solar_gen_sunlit_eol_w}W`, pass: tl.energy_balance_ratio >= 1.0 },
        { label: "24h 地面过境 (ECI→ECEF)", val: `${tl.daily_contacts_count ?? "--"} 圈 / ${tl.daily_contact_min ?? "--"} min`, sub: `日下传能力 ${tl.daily_downlink_cap_gb ?? "--"} GB vs 产出 ${tl.daily_data_gen_gb ?? "--"} GB`, pass: tl.storage_pass },
        { label: "峰值固存占用", val: `${tl.peak_storage_gb} GB`, sub: `容量 ${tl.storage_cap_gb} GB · 24h 残余 ${tl.end_storage_gb} GB`, pass: tl.storage_pass },
      ];
      tlGrid.innerHTML = items.map((k) =>
        `<div class="kpi ${k.pass ? "pass" : "fail"}"><div class="label">${k.label}</div><div class="val">${k.val}</div><div class="sub">${k.sub}</div></div>`
      ).join("");
    }
    const assumpEl = document.getElementById("timelineAssumptions");
    if (assumpEl && Array.isArray(tl.assumptions)) {
      let html = tl.assumptions.map((a) => `· ${esc(a)}`).join("<br>");
      if (tl.formulas) {
        html += `<div style="margin-top:6px;font-size:10.5px;color:#94a3b8;font-family:ui-monospace,monospace;">` +
          `${esc(tl.formulas.ground_access)}<br>${esc(tl.formulas.power_path)}<br>${esc(tl.formulas.data_closure)}</div>`;
      }
      assumpEl.innerHTML = html;
    }

    // Draw crisp 24h SOC (%) + Storage (GB) + Eclipse chart
    const cv = document.getElementById("timelineChart");
    if (cv && tl.series && tl.series.time_hr && tl.series.time_hr.length > 1) {
      const g = cv.getContext("2d");
      const W = cv.width, H = cv.height;
      const padL = 40, padR = 44, padT = 18, padB = 24;
      const pw = W - padL - padR, ph = H - padT - padB;
      g.clearRect(0, 0, W, H);

      const n = tl.series.time_hr.length;
      const xs = (i) => padL + (i / (n - 1)) * pw;
      const ySoc = (v) => padT + ph - ((Math.max(40, Math.min(100, v)) - 40) / 60) * ph;
      const maxGb = Math.max(10, tl.peak_storage_gb * 1.25);
      const yGb = (v) => padT + ph - (Math.min(maxGb, Math.max(0, v)) / maxGb) * ph;

      // Eclipse shading strips + ground-station contact bars
      g.fillStyle = "rgba(99, 102, 241, 0.11)";
      for (let i = 0; i < n; i++) {
        if (tl.series.in_eclipse[i]) {
          g.fillRect(xs(i), padT, Math.max(2, pw / n + 1), ph);
        }
      }
      if (Array.isArray(tl.series.in_contact)) {
        g.fillStyle = "rgba(16, 185, 129, 0.22)";
        for (let i = 0; i < n; i++) {
          if (tl.series.in_contact[i]) {
            g.fillRect(xs(i), padT + ph - 10, Math.max(3, pw / n + 1), 10);
          }
        }
      }
      // Horizontal grid lines
      g.strokeStyle = "rgba(255,255,255,0.07)";
      g.lineWidth = 1;
      [40, 60, 80, 100].forEach((v) => {
        const y = ySoc(v);
        g.beginPath(); g.moveTo(padL, y); g.lineTo(W - padR, y); g.stroke();
        g.fillStyle = "#71717a"; g.font = "10px ui-monospace, monospace";
        g.fillText(`${v}%`, 6, y + 3);
      });
      // Safe SOC floor dashed line
      const yReq = ySoc(tl.min_soc_req_pct);
      g.save();
      g.setLineDash([4, 4]);
      g.strokeStyle = "rgba(244, 63, 94, 0.65)";
      g.beginPath(); g.moveTo(padL, yReq); g.lineTo(W - padR, yReq); g.stroke();
      g.restore();

      // Storage GB curve (amber)
      g.strokeStyle = "#f59e0b";
      g.lineWidth = 1.6;
      g.beginPath();
      tl.series.storage_gb.forEach((v, i) => {
        if (i === 0) g.moveTo(xs(i), yGb(v));
        else g.lineTo(xs(i), yGb(v));
      });
      g.stroke();

      // Battery SOC curve (cyan)
      g.strokeStyle = "#38bdf8";
      g.lineWidth = 2.0;
      g.beginPath();
      tl.series.soc_pct.forEach((v, i) => {
        if (i === 0) g.moveTo(xs(i), ySoc(v));
        else g.lineTo(xs(i), ySoc(v));
      });
      g.stroke();

      // Axis labels & legend
      g.fillStyle = "#a1a1aa";
      g.font = "10px sans-serif";
      g.fillText("0h", padL, H - 7);
      g.fillText("12h", padL + pw * 0.48, H - 7);
      g.fillText("24h", W - padR - 18, H - 7);
      g.fillStyle = "#38bdf8"; g.fillText("— 电池 SOC (%)", padL + 4, 12);
      g.fillStyle = "#f59e0b"; g.fillText(`— 固存占用 (峰值 ${tl.peak_storage_gb}GB)`, padL + 105, 12);
      g.fillStyle = "#818cf8"; g.fillText("■ 地影", W - padR - 42, 12);
    }

    // ADCS Inertia, Bang-Coast-Bang Slew & ECSS-E-ST-60-10C Pointing Budget
    const adcs = tl.adcs;
    if (adcs) {
      const adcsBadge = document.getElementById("adcsBadge");
      if (adcsBadge) {
        adcsBadge.textContent = adcs.passed ? "ADCS & 指向 PASS" : "存在裕度瓶颈";
        adcsBadge.className = "badge " + (adcs.passed ? "badge-pass" : "badge-warn");
      }
      const pb = adcs.pointing_budget || {};
      const adcsGrid = document.getElementById("adcsKpiGrid");
      if (adcsGrid) {
        const aItems = [
          {
            label: "30° / 45° 敏捷侧摆 (含稳定)",
            val: `${adcs.slew_30deg_sec}s / ${adcs.slew_45deg_sec ?? "--"}s`,
            sub: `目标 ≤ ${adcs.slew_target_sec} s · ${adcs.slew_30_detail ? adcs.slew_30_detail.profile : "bang-bang"} · τ=${adcs.wheel_torque_nm} Nm`,
            pass: adcs.slew_pass,
          },
          {
            label: "单轨角动量 & 磁卸载裕度",
            val: `${adcs.wheel_usage_per_orbit_pct}% · ${adcs.mtq_authority_ratio ?? "--"}×`,
            sub: `扰动力矩 ${adcs.disturbance_torque_unm} µNm · 卸载周期 ${adcs.desat_interval_orbits ?? "--"} 轨 (MTQ≥3×)`,
            pass: adcs.momentum_pass,
          },
          {
            label: "ECSS 指向精度 (AKE / APE)",
            val: `${pb.ake_3sigma_arcsec ?? "--"}" / ${pb.ape_3sigma_arcsec ?? "--"}"`,
            sub: `3σ 地面定位误差 ${pb.geolocation_err_m ?? "--"} m · 星敏 ${adcs.star_tracker_id || "--"}`,
            pass: pb.passed !== false,
          },
          {
            label: "指向稳定度 RPE / 像元抖动",
            val: `${pb.rpe_3sigma_arcsec ?? "--"}" · ${pb.pixel_jitter_px ?? "--"} px`,
            sub: `${pb.requirement || "ECSS-E-ST-60-10C"} · I=${adcs.moi_kg_m2.join("/")}`,
            pass: pb.passed !== false,
          },
        ];
        adcsGrid.innerHTML = aItems.map((k) =>
          `<div class="kpi ${k.pass ? "pass" : "fail"}"><div class="label">${k.label}</div><div class="val">${k.val}</div><div class="sub">${k.sub}</div></div>`
        ).join("");
      }
      const ptDet = document.getElementById("adcsPointingDetail");
      if (ptDet && adcs.disturbance_breakdown_unm && adcs.formulas) {
        const db = adcs.disturbance_breakdown_unm;
        ptDet.innerHTML =
          `<div><b>环境干扰力矩分解 (SMAD Ch.11)：</b>重力梯度 <code>${db.gravity_gradient} µNm</code> · 气动 <code>${db.aerodynamic} µNm</code> · 太阳光压 <code>${db.solar_pressure} µNm</code> · 残余磁矩 <code>${db.magnetic_dipole} µNm</code></div>` +
          `<div style="margin-top:4px;"><b>热弹性耦合误差：</b>结构面板温差 ΔT=${pb.struct_dt_c ?? "--"}°C → 瞄准线漂移 <code>${pb.thermo_elastic_arcsec ?? "--"}"</code> · 星敏噪声 <code>${pb.star_tracker_nea_arcsec ?? "--"}"</code></div>` +
          `<div style="margin-top:4px;font-size:10.5px;color:#94a3b8;font-family:ui-monospace,monospace;">${esc(adcs.formulas.slew)}<br>${esc(adcs.formulas.pointing)}</div>`;
      }
    }
  }

  if (icd) {
    const icdBadge = document.getElementById("icdBadge");
    if (icdBadge) {
      icdBadge.textContent = icd.passed ? "ICD 0 冲突 PASS" : `${(icd.issues || []).length} 项冲突 FAIL`;
      icdBadge.className = "badge " + (icd.passed ? "badge-pass" : "badge-warn");
    }
    const icdSum = document.getElementById("icdSummary");
    if (icdSum) {
      let msg = `配电母线: <b>${esc((icd.power_rails_supplied || []).join(" / "))}</b> (${esc(icd.eps_id)}) · ` +
        `星务总线: <b>${esc((icd.obc_buses_supported || []).join(" / "))}</b> (${esc(icd.obc_id)}) · 端口占用: <b>${esc(icd.port_utilization)}</b>`;
      if (icd.issues && icd.issues.length) {
        msg += `<div style="color:#fb7185;margin-top:6px;">` + icd.issues.map((x) => `❌ ${esc(x)}`).join("<br>") + `</div>`;
      }
      if (icd.warnings && icd.warnings.length) {
        msg += `<div style="color:#fbbf24;margin-top:4px;">` + icd.warnings.map((x) => `⚠️ ${esc(x)}`).join("<br>") + `</div>`;
      }
      icdSum.innerHTML = msg;
    }
    const icdBody = document.getElementById("icdTableBody");
    if (icdBody) {
      icdBody.innerHTML = (icd.interface_matrix || []).map((row) => {
        const col = row.status === "PASS" ? "var(--pass)" : "var(--fail)";
        return `
          <tr>
            <td style="text-align:left;font-weight:600">${esc(row.name_zh)}</td>
            <td style="font-size:10.5px;color:#a1a1aa">${esc(row.power_source)}</td>
            <td><code>${esc(row.voltage_rail)}</code></td>
            <td style="font-size:10.5px;color:#a1a1aa">${esc(row.data_host)}</td>
            <td><code>${esc(row.data_bus)}</code></td>
            <td style="font-size:10.5px">${esc(row.mount_face)}</td>
            <td style="color:${col};font-weight:700">${esc(row.status)}</td>
          </tr>
        `;
      }).join("");
    }
  }
}

// ---------- Baseline Snapshots (A/B Diff) + Real Flight Benchmarks + Fidelity Disclosures ----------
let cachedBenchmarks = null;
let savedSnapshots = [];

function renderBaselineDiff() {
  const sel = document.getElementById("baselineSelect");
  const box = document.getElementById("baselineDiffBox");
  if (!sel || !box || !currentDesign) return;
  if (!savedSnapshots.length) {
    box.innerHTML = "点击右上角“+ 存为基线快照”保存当前方案 A，微调参数后即可在此自动对比 A → B 全部指标与 BOM 变化（重启服务不丢失）。";
    return;
  }
  const snap = savedSnapshots.find((s) => s.id === sel.value) || savedSnapshots[savedSnapshots.length - 1];
  const mA = snap.metrics;
  const b = currentDesign.budgets;
  const rec = currentDesign.pareto_candidates[activeCandidateIdx];
  const tl = currentDesign.mission_timeline;
  const icd = currentDesign.icd_audit;

  const dm = (b.wet_mass_kg - mA.wet_mass_kg).toFixed(2);
  const dc = ((b.total_satellite_cost_usd - mA.cost_usd) / 1e6).toFixed(2);
  const dth = (rec.thermal_report.min_margin_c - mA.min_thermal_c).toFixed(1);
  const curBom = {};
  (currentDesign.selected_components || []).forEach((c) => { curBom[c.subsystem] = c.id; });
  const bomDiffs = Object.keys({ ...mA, ...snap.bom_ids, ...curBom })
    .filter((sub) => (snap.bom_ids || {})[sub] !== curBom[sub] && (snap.bom_ids || {})[sub] !== undefined && curBom[sub] !== undefined)
    .map((sub) => `${sub}: ${(snap.bom_ids || {})[sub]} → <b>${curBom[sub]}</b>`);

  const fmtD = (v, unit) => `${Number(v) >= 0 ? "+" : ""}${v}${unit}`;
  box.innerHTML = `
    <div style="font-weight:600;color:#fafafa;margin-bottom:6px;">基线 A [${snap.id} · ${snap.label} @ ${snap.timestamp}] → 当前方案 B [${currentDesign.requirements.mission_name}]</div>
    <div style="display:grid;grid-template-columns:repeat(2,1fr);gap:6px 12px;font-family:ui-monospace,monospace;font-size:11px;">
      <div>湿重：${mA.wet_mass_kg} → <b>${b.wet_mass_kg} kg</b> (${fmtD(dm, " kg")})</div>
      <div>总价：$${(mA.cost_usd / 1e6).toFixed(2)}M → <b>$${(b.total_satellite_cost_usd / 1e6).toFixed(2)}M</b> (${fmtD(dc, "M")})</div>
      <div>热裕度：${mA.min_thermal_c >= 0 ? "+" : ""}${mA.min_thermal_c} → <b>${rec.thermal_report.min_margin_c >= 0 ? "+" : ""}${rec.thermal_report.min_margin_c}°C</b> (${fmtD(dth, "°C")})</div>
      <div>最低 SOC：${mA.min_soc_pct}% → <b>${tl ? tl.min_soc_pct : "--"}%</b></div>
      <div>30°机动：${mA.slew_30deg_sec}s → <b>${tl && tl.adcs ? tl.adcs.slew_30deg_sec : "--"}s</b></div>
      <div>ICD：${mA.icd_passed ? "PASS" : "FAIL"} → <b>${icd ? (icd.passed ? "PASS" : "FAIL") : "--"}</b></div>
    </div>
    ${bomDiffs.length ? `<div style="margin-top:6px;font-size:11px;color:#c7d2fe;">单机变化：${bomDiffs.join("；")}</div>` : `<div style="margin-top:6px;font-size:11px;color:#71717a;">单机清单与基线一致（无替换）。</div>`}
  `;
}

function renderSnapshotsAndFidelity(data) {
  if (Array.isArray(data.snapshots)) {
    savedSnapshots = data.snapshots;
    const sel = document.getElementById("baselineSelect");
    if (sel) {
      const prev = sel.value;
      sel.innerHTML = savedSnapshots.length
        ? savedSnapshots.map((s) => `<option value="${s.id}">${s.id}: ${s.label}</option>`).join("")
        : `<option value="">暂无快照</option>`;
      if (prev && savedSnapshots.some((s) => s.id === prev)) sel.value = prev;
      else if (savedSnapshots.length) sel.value = savedSnapshots[savedSnapshots.length - 1].id;
    }
    renderBaselineDiff();
  }

  const fidBody = document.getElementById("fidelityTableBody");
  if (fidBody && Array.isArray(data.fidelity_disclosures)) {
    const esc = (s) => String(s ?? "").replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;");
    fidBody.innerHTML = data.fidelity_disclosures.map((f) => `
      <tr>
        <td style="text-align:left;font-weight:600;color:#fafafa">${esc(f.discipline)}</td>
        <td style="text-align:left">${esc(f.tier)}</td>
        <td><code>${esc(f.uncertainty)}</code></td>
        <td style="text-align:left;color:#a1a1aa;font-size:11px">${esc(f.note)}</td>
      </tr>
    `).join("");
  }
}

async function loadFlightBenchmarks() {
  if (cachedBenchmarks) return;
  try {
    const r = await fetch("/api/benchmarks");
    cachedBenchmarks = await r.json();
    const badge = document.getElementById("benchmarkBadge");
    const note = document.getElementById("benchmarkNote");
    const tbody = document.getElementById("benchmarkTableBody");
    if (badge) {
      badge.textContent = `均绝对误差 ${cachedBenchmarks.mean_abs_mass_error_pct}% · ${cachedBenchmarks.pass_count}/${cachedBenchmarks.total_count} ≤±20%`;
      badge.className = "badge " + (cachedBenchmarks.mean_abs_mass_error_pct <= 20 ? "badge-pass" : "badge-warn");
    }
    if (note) note.textContent = cachedBenchmarks.note || "";
    if (tbody) {
      const esc = (s) => String(s ?? "").replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;");
      tbody.innerHTML = (cachedBenchmarks.benchmarks || []).map((bm) => {
        const col = bm.status === "PASS" ? "var(--pass)" : "var(--warn)";
        const sign = bm.mass_error_pct >= 0 ? "+" : "";
        return `
          <tr>
            <td style="text-align:left;font-weight:600;color:#fafafa">${esc(bm.name)}</td>
            <td style="text-align:left;font-size:11px;color:#a1a1aa">${esc(bm.mission_class)}</td>
            <td>${bm.real_wet_mass_kg} kg</td>
            <td><b>${bm.pred_wet_mass_kg} kg</b></td>
            <td style="color:${col};font-weight:600">${sign}${bm.mass_error_pct}%</td>
            <td style="color:${col};font-weight:700">${esc(bm.status)}</td>
          </tr>
        `;
      }).join("");
    }
  } catch (err) {
    const badge = document.getElementById("benchmarkBadge");
    if (badge) badge.textContent = "加载失败";
  }
}

const btnSaveSnap = document.getElementById("btnSaveSnapshot");
if (btnSaveSnap) {
  btnSaveSnap.addEventListener("click", async () => {
    btnSaveSnap.disabled = true;
    try {
      const r = await fetch("/api/project/snapshot", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ label: "" }),
      });
      const res = await r.json();
      if (res.ok) {
        currentDesign.snapshots = res.snapshots;
        renderSnapshotsAndFidelity(currentDesign);
      }
    } finally {
      btnSaveSnap.disabled = false;
    }
  });
}
const baseSel = document.getElementById("baselineSelect");
if (baseSel) baseSel.addEventListener("change", renderBaselineDiff);

// Initial bootstrap (supports standalone mode, ?preset=... deep links, & ?embed=dsh live sync)
const URL_MISSION_PRESETS = {
  "sar-520": {
    mission_name: "Commercial-SAR-520",
    mission_type: "sar",
    orbit_type: "SSO",
    altitude_km: 520,
    ltan_hours: 10.5,
    lifetime_years: 5,
    target_resolution_m: 0.8,
    onboard_ai: true,
    solar_activity: "high",
    max_wet_mass_kg: 220,
    max_budget_usd: 3500000,
  },
  "eo-500": {
    mission_name: "SubMeter-EO-500",
    mission_type: "eo_optical",
    orbit_type: "SSO",
    altitude_km: 500,
    ltan_hours: 10.5,
    lifetime_years: 5,
    target_resolution_m: 0.8,
    onboard_ai: true,
    solar_activity: "moderate",
    max_wet_mass_kg: 160,
    max_budget_usd: 2400000,
  },
  "comms-550": {
    mission_name: "LEO-Ka-Broadband-550",
    mission_type: "comms",
    orbit_type: "LEO",
    altitude_km: 550,
    inclination_deg: 53.0,
    lifetime_years: 5,
    onboard_ai: false,
    solar_activity: "moderate",
    max_wet_mass_kg: 180,
    max_budget_usd: 2800000,
  },
  "cubesat-6u": {
    mission_name: "Commercial-6U-EO",
    mission_type: "eo_optical",
    orbit_type: "SSO",
    altitude_km: 510,
    ltan_hours: 10.5,
    lifetime_years: 3,
    target_resolution_m: 4.5,
    onboard_ai: false,
    solar_activity: "moderate",
    max_wet_mass_kg: 15,
    max_budget_usd: 600000,
  },
  "smallsat-350": {
    mission_name: "Smallsat-350-EO",
    mission_type: "eo_optical",
    orbit_type: "SSO",
    altitude_km: 580,
    ltan_hours: 10.5,
    lifetime_years: 5,
    target_resolution_m: 0.75,
    onboard_ai: false,
    solar_activity: "moderate",
    max_wet_mass_kg: 450,
    max_budget_usd: 9500000,
  },
  "bioreturn-500": {
    mission_name: "SpacePharma-Return-500",
    mission_type: "bio_science",
    orbit_type: "SSO",
    altitude_km: 500,
    ltan_hours: 10.5,
    lifetime_years: 1,
    sample_return: true,
    max_wet_mass_kg: 220,
    max_budget_usd: 3200000,
  },
};

(async function init() {
  const params = new URLSearchParams(window.location.search);
  const isEmbedDsh = params.get("embed") === "dsh";
  const isDemoCinema = params.get("demo") === "1";
  const isFreshStandby = params.get("fresh") === "1";
  const presetKey = (params.get("preset") || "").trim().toLowerCase();
  if (isEmbedDsh) {
    document.body.classList.add("embed-dsh");
  }
  if (isDemoCinema) {
    document.body.classList.add("demo-cinema");
  }
  initChatWelcome();
  initClarifyPicker();
  setViewMode("pbr");
  resizeCanvas();
  if (isFreshStandby) {
    const pill = document.getElementById("overallStatus");
    if (pill) { pill.textContent = "STANDBY"; pill.className = "status-pill"; }
    const mLbl = document.getElementById("wbMissionName");
    if (mLbl) mLbl.textContent = "待命 · 新建卫星任务";
    const oMeta = document.getElementById("wbOrbitMeta");
    if (oMeta) oMeta.textContent = "等待自然语言指令";
    setStandbyState("idle");
    return;
  }
  let data = null;
  if (presetKey && URL_MISSION_PRESETS[presetKey]) {
    try {
      const pr = await fetch("/api/design", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ requirements: URL_MISSION_PRESETS[presetKey] }),
      });
      data = await pr.json();
    } catch (_) {}
  }
  if (!data) {
    const resp = await fetch("/api/latest");
    data = await resp.json();
  }
  applyDesignData(data);

  // Live 60 FPS auto-orbiting showcase driver (?demo=1) controlled by /home cinema player
  if (isDemoCinema) {
    let demoPlaying = true;
    let demoUserInteracting = false;
    let demoT = 0;

    const applyDemoScene = (sceneIdx) => {
      if (sceneIdx === 0) {
        pbrCutaway = true;
        showFov = true;
        showHarness = true;
        camZoom = 1.04;
        setViewMode("pbr");
      } else if (sceneIdx === 1) {
        pbrCutaway = true;
        camZoom = 1.06;
        setViewMode("thermal");
      } else if (sceneIdx === 2) {
        camZoom = 1.0;
        setViewMode("orbit");
      } else if (sceneIdx === 3) {
        pbrCutaway = false;
        showFov = true;
        camZoom = 1.02;
        setViewMode("pbr");
      }
    };

    window.addEventListener("message", (ev) => {
      const msg = ev.data;
      if (!msg || msg.type !== "satdesign-demo") return;
      if (msg.action === "scene") {
        applyDemoScene(Number(msg.scene || 0));
      } else if (msg.action === "pause") {
        demoPlaying = false;
      } else if (msg.action === "play") {
        demoPlaying = true;
        demoUserInteracting = false;
      }
    });

    [canvas, pbrCanvas].forEach((cv) => {
      cv.addEventListener("mousedown", () => { demoUserInteracting = true; });
    });

    const initScene = Number(params.get("scene") || "0");
    const initFreeze = params.get("freeze") === "1";
    if (params.has("yaw")) camYaw = Number(params.get("yaw"));
    if (params.has("pitch")) camPitch = Number(params.get("pitch"));
    if (initFreeze) demoPlaying = false;

    applyDemoScene(initScene);
    render3D();
    let lastTs = performance.now();
    const tickDemo = (now) => {
      const dt = Math.min(0.05, (now - lastTs) / 1000);
      lastTs = now;
      if (demoPlaying && !demoUserInteracting && !isDragging && currentDesign) {
        demoT += dt;
        camYaw += dt * 0.42;
        camPitch = 0.34 + 0.11 * Math.sin(demoT * 0.48);
        render3D();
      }
      requestAnimationFrame(tickDemo);
    };
    requestAnimationFrame(tickDemo);
  }
  if (!isEmbedDsh && Array.isArray(data.chat_history) && data.chat_history.length > 0) {
    data.chat_history.forEach((h) => {
      if (h && h.role && h.content) appendChatBubble(h.role, h.content);
    });
  }
  loadFlightBenchmarks();

  // When embedded inside DeepSeek Harness (DSH), auto-sync whenever the DSH Agent calls satdesign_* tools
  if (isEmbedDsh) {
    let lastVer = 0;
    try {
      const vr = await (await fetch("/api/state-version")).json();
      lastVer = vr.version || 0;
    } catch (_) {}
    setInterval(async () => {
      try {
        const vr = await (await fetch("/api/state-version")).json();
        if (vr.version && vr.version !== lastVer) {
          lastVer = vr.version;
          const latest = await (await fetch("/api/latest")).json();
          applyDesignData(latest);
        }
      } catch (_) {}
    }, 2000);
  }
})();
