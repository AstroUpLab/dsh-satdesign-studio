# SatDesign Studio — Open-Source Launch Posts Kit

Replace `AstroUpLab` with your real GitHub handle before posting.

---

## 1. Hacker News (`Show HN`)

**Title**:
`Show HN: SatDesign Studio – Zero-dependency Python + WebGL small-satellite design workbench (Phase 0/A MDO & 16×16 thermal)`

**Body**:
Hi HN,

I built **SatDesign Studio**, an open-source, zero-dependency (Python 3.10 stdlib + native WebGL) Phase 0/A conceptual design workbench for commercial small satellites — also packaged as a one-click DeepSeek Harness (`dsh`) plugin.

GitHub: https://github.com/AstroUpLab/dsh-satdesign-studio

What it actually computes (no heavy CAE install needed, runs offline in <150 ms):
- **Coupled MDO sizing**: mass, power (with GaAs high-temp derating), ITU-R P.618 frequency-dependent rain fade (X/Ku/Ka), MSIS-00 solar cycle F10.7 drag scaling, and $/W solar array pricing.
- **ECSS-E-HB-31-01 / Gilmore two-stage thermal**: 6 outer panels + 12 mm Al-honeycomb mid-deck + 2 deployable solar wings + N equipment nodes, feeding a 16×16 2D-FDM continuous surface contour shader with anti-aliased isotherms in WebGL. Cold-case survival heater power is deducted in the 24h EOL battery SOC timeline.
- **Logical ICD audit**: checks 28V/12V/5V rails and SpaceWire/LVDS/CAN buses across 47 commercial & open-source COTS parts (including real OreSat/PyCubed STL meshes).
- **2D spherical-Earth RK4 re-entry trajectory** (US76 + Sutton-Graves) for returnable space-pharma capsules, plus 24h numerical Walker constellation revisit with daylight-only optical filtering.
- **WYSIWYG STEP AP214 / STL / CalculiX .inp / CCSDS OEM / BOM CSV export**.

Honest scope & calibration: we built a blind benchmark suite against SkySat-C, Capella Whitney, ICEYE-X, and Varda W-1 (+0.5% on Capella, +16.8% on ICEYE, 18.8% mean absolute error across all 4 cases; ~26–32% lighter on SkySat/Varda due to catalog payload class differences) and explicitly disclose Phase 0/A uncertainty bounds everywhere in the UI. It is meant for rapid Phase 0/A trade studies, not to replace Nastran or Thermal Desktop.

Feedback from aerospace engineers and graphics devs very welcome!

---

## 2. Reddit (`r/aerospace`, `r/space`, `r/Python`)

**Title**:
`I built a zero-dependency pure-Python + WebGL small-satellite design studio (Phase 0/A MDO, ECSS/Gilmore 16×16 thermal contours, 8K Earth & STEP export)`

**Key points to attach**:
- Upload `docs/images/hero_pbr_8k.png` + `docs/images/thermal_cae_16x16.png` + `docs/images/constellation_8k.png` as an image gallery!
- Highlight: **Zero `pip` packages**, **17/17 unit tests**, **honest Phase 0/A scope** (doesn't pretend to replace Thermal Desktop/Nastran), **blind benchmarked against Capella/ICEYE/SkySat/Varda**, and **1-click `python3 -m satdesign.server`**.

---

## 3. X / Twitter Thread (3 Tweets)

**Tweet 1** *(attach `docs/images/hero_pbr_8k.png` & `docs/images/thermal_cae_16x16.png`)*:
I open-sourced **SatDesign Studio** — a zero-dependency Python + native WebGL small-satellite rapid design workbench & DeepSeek Harness (`dsh`) plugin 🛰️

Type one sentence -> get a coupled Phase 0/A spacecraft, 16×16 WebGL CAE thermal contours, 24h EOL SOC timeline, ICD check & STEP export in seconds.

Repo: https://github.com/AstroUpLab/dsh-satdesign-studio

**Tweet 2** *(attach `docs/images/constellation_8k.png`)*:
No fake "AI guesses" — every calculation is grounded in aerospace handbooks:
• ECSS-E-HB-31-01 bolted contact conductance & Gilmore GaAs solar wing heat balance (+68°C sunlit / -69°C eclipse)
• ITU-R P.618 Ka-band rain fade & F10.7 solar cycle drag
• Real 24h numerical Walker revisit (daylight-filtered for optical EO)
• Blind benchmarked against Capella (+0.5%) & ICEYE (+16.8%) — 18.8% MAE across 4 orbiting spacecraft

**Tweet 3**:
Runs 100% offline with zero `pip` packages:
```bash
git clone https://github.com/AstroUpLab/dsh-satdesign-studio
python3 -m satdesign.server
```
Or install as a 1-click DeepSeek Harness (`dsh`) plugin:
```bash
dsh plugin --profile web add github:AstroUpLab/dsh-satdesign-studio
```

---

## 4. 知乎 / 掘金 / V2EX / 开源社区中文首发帖

**标题**：
`开源了一个零依赖纯 Python + WebGL 的商业小卫星 AI4S 设计工作台（含 8K 地球、16×16 CAE 热云图、支持 DSH 一键插件）`

**正文骨架**：
1. **痛点引入**：商业小卫星在 Phase 0/A 概念论证阶段，往往要在十几个 Excel、轨道脚本和重型 CAD/CAE 之间来回倒腾。有没有可能做一个**纯 Python 零第三方依赖、浏览器秒开、能用对话实时权衡**的开源工作台？
2. **放 3 张实景图**：`hero_pbr_8k.png`（8K NASA 地球 + PBR 分层蜂窝构型）、`thermal_cae_16x16.png`（16×16 连续 CAE 热云图与等温线）、`constellation_8k.png`（8K 地球仪与 Walker 星座）。
3. **不吹牛的工程硬核点**（最能赢得专业工程师点赞/Star）：
   - **全部按航天手册公式重写，零手调魔数**：热控严格依据 Gilmore 手册与 ECSS-E-HB-31-01，显式建模 12 mm 铝蜂窝中隔板和双侧 GaAs 太阳翼（+68.4°C / -69.4°C），冷工况生存加热片功率真实扣进 24h 电池 SOC；
   - **不造假、主动晒盲测误差**：内置 4 颗真实已入轨商业卫星盲测（Capella +0.5%、ICEYE +16.8%、SkySat -26.1%、Varda -31.9%，平均绝对误差 18.8%），并在界面写明所有 Phase 0/A 边界与不确定度，绝不假装替代 Thermal Desktop/Nastran；
   - **真接口与真交付**：内置逻辑 ICD 审查（母线电压 / SpaceWire / CAN 冲突自动拦截）、Copilot 自动 3 路径降重权衡、所见即所得 STEP AP214 / STL / CalculiX `.inp` / CCSDS `.oem` 导出；
   - **DeepSeek Harness (`dsh`) 一键插件**：单仓库同时支持 `python3 -m satdesign.server` 独立运行和 `dsh plugin --profile web add github:...` 一键装进 DSH 工作区。
4. **GitHub 地址 + 欢迎 Star & PR**（顺便附带推荐的 GitHub Topics：`dsh-plugin`, `deepseek`, `ai4s`, `aerospace`, `satellite`, `orbital-mechanics`, `webgl`, `mdo`）。
