<div align="center">

<img src="docs/images/social_preview.jpg" alt="SatDesign Studio — AI4S Commercial Small-Satellite Rapid Design Workbench" width="100%" />

# 🛰️ SatDesign Studio

**Zero-dependency Python + native WebGL Phase 0/A spacecraft conceptual design workbench & DeepSeek Harness (`dsh`) plugin — grounded in aerospace handbooks, verified on [`SatDesign-Bench`](https://github.com/AstroUpLab/satdesign-bench).**

[![CI](https://github.com/AstroUpLab/dsh-satdesign-studio/actions/workflows/ci.yml/badge.svg)](https://github.com/AstroUpLab/dsh-satdesign-studio/actions/workflows/ci.yml)
[![License: Apache 2.0](https://img.shields.io/badge/License-Apache_2.0-blue.svg)](LICENSE)
[![Python 3.10+](https://img.shields.io/badge/Python-3.10%2B-3776AB.svg?logo=python&logoColor=white)](https://www.python.org/)
[![Dependencies](https://img.shields.io/badge/Dependencies-Zero_(stdlib_only)-2ea44f.svg)](#60-second-quick-start)
[![DSH Plugin](https://img.shields.io/badge/DSH_Plugin-1--Click_Install-7c3aed.svg)](#one-click-deepseek-harness-dsh-plugin)
[![SatDesign-Bench](https://img.shields.io/badge/SatDesign--Bench-L1_100%25_%7C_L4_100%25-f59e0b.svg)](https://github.com/AstroUpLab/satdesign-bench)

[English](README.md) · [简体中文](README_ZH.md) · [Benchmark Suite (`satdesign-bench`)](https://github.com/AstroUpLab/satdesign-bench) · [Contributing](CONTRIBUTING.md)

[Why Not Pure LLM?](#-controlled-ab-experiment-pure-llm-vs-llm--satdesign-studio) · [Visual Showcase](#-real-webgl-pbr--cae-showcase) · [60s Quick Start](#-60-second-quick-start) · [DSH Plugin](#-one-click-deepseek-harness-dsh-plugin) · [Engineering Rigor](#-aerospace-engineering-rigor) · [Scope & FAQ](#-honest-engineering-scope-phase-0a)

</div>

---

## 💡 Why SatDesign Studio?

Early-stage (Phase 0/A) small-satellite design usually requires juggling 10+ disconnected spreadsheets, orbital scripts, and heavy commercial CAD/CAE suites just to answer one question: *"Can a 100 kg bus close power, thermal, link, ICD, and 3D packaging at 500 km SSO?"*

On the other hand, asking an LLM directly to "design a satellite" produces fluent prose filled with **hallucinated physics, broken mass budgets, and zero verifiable geometry**.

**SatDesign Studio** bridges both worlds in **zero third-party Python dependencies**:
- **Deterministic Aerospace Physics Engine** (`<150 ms` offline solve): Coupled MDO, ECSS/Gilmore thermal network + 16×16 2D-FDM contours, 24h EOL timeline, 1D Timoshenko beam FEM, logical ICD audit, 3D A* harnesses, and WYSIWYG STEP/STL/CalculiX/OEM export.
- **Native 60 FPS WebGL Studio**: Local 8K NASA Blue Marble Earth PBR, 16×16 continuous WebGL CAE thermal contours with anti-aliased isotherms, and 3D Walker constellations.
- **Native DeepSeek Harness (`dsh`) Plugin**: Turns any LLM into a physics-grounded spacecraft co-designer with real tool execution and live 3D sync.

---

## 🧪 Controlled A/B Experiment: Pure LLM vs `LLM + SatDesign Studio`

We evaluated the **exact same model (`deepseek-chat`, `temperature=0.1`)** with and without SatDesign Studio on the independent, open-source **[`AstroUpLab/satdesign-bench`](https://github.com/AstroUpLab/satdesign-bench)** suite (zero cherry-picking, 100% reproducible):

| System / Setup | L1 Physics V&V (`6` checks) | L2 Held-Out Microsat Calib (`26` unseen `2022–2026` sats, `v0.2`) | L4 Agent Co-Design (`16` tasks) | L4 Constraint Repair | L4 Trade Study | L4 Anti-Hallucination | Real 3D / CAD / Thermal / ICD |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| **`deepseek-chat` + SatDesign Studio** | **`100.0%`** (`6/6`) | **`45.05%` MAPE** *(bias `-0.3%`, beats SMAD)* | **`100.0%`** (`16/16`) | **`100.0%`** (`4/4`) | **`100.0%`** (`4/4`) | **`100.0%`** (`4/4`) | **Yes** (`0.0 cm³` overlap, STEP/STL/OEM) |
| **Pure `deepseek-chat` (No Studio)** | `83.3%` (`5/6`) | — *(no solver)* | `43.8%` (`7/16`) | **`0.0%`** (`0/4`) | **`0.0%`** (`0/4`) | `75.0%` (`3/4`) | **No** (`0` 3D boxes, text only) |
| **SMAD Parametric Baseline** | `100.0%` (`6/6`) | `48.80%` MAPE *(bias `-11.2%`)* | — | — | — | — | **No** (parametric formulas only) |

### 3 Empirical Failure Modes of Pure LLMs Exposed by `SatDesign-Bench`

1. **Solar-Cycle & Eclipse Blindness (`L1`)**: Across Low (`F10.7~70`), Moderate (`140`), and High (`210`) solar activity at 450 km, pure `deepseek-chat` hallucinated the **identical static `285.0 m/s`** delta-V (`1.00×` ratio) and guessed **`0.36` eclipse** even on a 06:00 Dawn-Dusk SSO. **SatDesign Studio** solved exact MSIS-00 exponential drag (`142.5 → 306.2 → 721.2 m/s`, `5.06×`) and true geometric shadow.
2. **"Cap-Hugging" Mass Hallucination (`L3`)**: Given caps of `180 / 220 / 200 / 130 kg`, pure `deepseek-chat` systematically fabricated `178.5 / 218.5 / 198.5 / 128.5 kg` (`cap − 1.5 kg`!) and self-stamped `"thermal_passed": true, "icd_passed": true` with `0` placed components. **SatDesign Studio** enforces real COTS BOM sums (`0.000%` mass conservation error) and independent 3D AABB collision checks (`0.0 cm³` overlap).
3. **Autonomous Multi-Turn Physics Repair (`L4`, `+56.2 pts`)**: On `AGT-REP-02` (520 km SAR under high solar activity), `deepseek-chat + SatDesign Studio` executed **3 real solver iterations** to close mass, thermal, structure, 24h SOC, and ICD gates (`108.76 kg`, all 6 gates PASS), lifting verified Co-Design Pass@1 from **`43.8%` → `100.0%`**.

> **Reproduce these exact numbers yourself** in [`AstroUpLab/satdesign-bench`](https://github.com/AstroUpLab/satdesign-bench):
> ```bash
> python3 scripts/run_ab_experiment.py --studio-path /path/to/dsh-satdesign-studio
> ```

---

## 🎬 Real WebGL PBR & CAE Showcase

*Unedited 1440×900 screenshots captured live from `http://127.0.0.1:8786`:*

| 8K NASA Blue Marble Earth + Tiered Spacecraft PBR | ECSS/Gilmore 16×16 Continuous WebGL Thermal CAE |
| :---: | :---: |
| ![8K Earth PBR View](docs/images/hero_pbr_8k.png) | ![16x16 Thermal CAE View](docs/images/thermal_cae_16x16.png) |
| *Real 8192×4096 offline Earth day/night/cloud maps, 12 mm Al-honeycomb Mid-Deck, PAF ring, real OreSat/PyCubed STL hardware* | *9-surface 16×16 2D-FDM WebGL contour shader, anti-aliased isotherms, sunlit GaAs wings (+68.4 °C), internal plumes & colorbar* |

<p align="center">
  <img src="docs/images/constellation_8k.png" alt="8K Earth 3D Walker Constellation" width="88%" />
  <br />
  <em>60 FPS WebGL 8K Earth globe (day/night city lights + Rayleigh atmosphere) with numerical 24h Walker-Delta phasing & daylight-filtered EO revisit</em>
</p>

---

## 🚀 60-Second Quick Start

### 1. Local Pure-Python Launch (Zero `pip` Dependencies)

Requires **Python 3.10+** only — works 100% offline with zero third-party packages:

```bash
git clone https://github.com/AstroUpLab/dsh-satdesign-studio.git
cd dsh-satdesign-studio
python3 -m satdesign.server --host 127.0.0.1 --port 8785
# Open http://127.0.0.1:8785
```

*(Optional)* Enable multi-turn AI Copilot with DeepSeek or any OpenAI-compatible API:
```bash
cp .env.example .env.local
# Edit .env.local with your SATDESIGN_LLM_API_KEY (or configure directly in the Web UI modal)
```

### 2. One-Click DeepSeek Harness (`dsh`) Plugin

This repository is a native **DeepSeek Harness (`@deepseek-ai/dsh`, Cordis microkernel)** bundle plugin (`package.json` + `cordis.patch.yml` + `dsh/`):

```bash
dsh plugin --profile web add github:AstroUpLab/dsh-satdesign-studio
```

What happens automatically on install:
1. Spawns & manages the zero-dependency Python sidecar with `SATDESIGN_DISABLE_LLM=1` — **zero duplicate LLM/Copilot wheel-reinvention**; DSH acts as the sole Agent brain.
2. Registers **8 discipline-level atomic physics tools** so the DSH Agent can freely compose trade studies, constraint repairs, and Phase B extensions:
   - `satdesign_catalog` · `satdesign_mdo` *(supports stateless `apply_to_workspace: false` what-if sweeps)* · `satdesign_thermal` · `satdesign_structure` · `satdesign_orbit_mission` · `satdesign_icd` · `satdesign_layout` · `satdesign_export`
3. Mounts the interactive 3D studio directly inside DSH Web UI via `/?embed=dsh` with 2-second `/api/state-version` auto-sync whenever the Agent commits a change.

### 3. Docker One-Liner

```bash
docker compose up --build
# Open http://127.0.0.1:8785
```

---

## 🏛️ System Architecture

```mermaid
flowchart LR
    U["User Prompt / DSH Agent"] --> C["Copilot Planner<br/>(clarify / modify / trade_study)"]
    C --> MDO["Coupled MDO Engine<br/>MSIS-00 F10.7 · ITU-R P.618 · GaAs Derating"]
    MDO --> LAY["3D Tiered Layout & A* Harness<br/>Mid-Deck · PAF · FOV · Fairing"]
    LAY --> TH["ECSS/Gilmore Thermal + 16×16 2D-FDM<br/>9 Surfaces · Hot/Cold · Survival Heater"]
    LAY --> ST["1D 6-Station Timoshenko FEM<br/>+ 256-Ray Sector Shielding"]
    TH --> TL["24h EOL Timeline & ADCS<br/>60s SOC · 3×3 Inertia 30° Slew"]
    MDO --> ICD["Logical ICD Audit<br/>28V/12V/5V Rails · SpW/LVDS/CAN"]
    TH & ST & TL & ICD --> WEB["60 FPS WebGL Studio<br/>8K Earth PBR · Thermal CAE · Walker 3D"]
    LAY & ST & TL --> EXP["WYSIWYG Deliverables<br/>STEP AP214 · STL · CalculiX .inp · CCSDS .oem · BOM"]
```

---

## 🔬 Aerospace Engineering Rigor

Every core solver is grounded in primary aerospace handbooks — zero arbitrary fudge factors:

| Subsystem / Discipline | Implemented Physics & Primary References |
| :--- | :--- |
| **Coupled MDO & Comms** | Closed-loop mass/power/propellant sizing; **ITU-R P.618** frequency-dependent rain fade (`X: 2.2 dB`, `Ku: 4.1 dB`, `Ka: 6.8 dB`) + independent Ka traffic demand; **MSIS-00** F10.7 solar-cycle drag (`low / moderate / high`); commercial `$/W` solar array pricing. |
| **Two-Stage Thermal CAE** | **ECSS-E-HB-31-01** & **Gilmore 2nd Ed.**: SMAD WCH `1414` / WCC `1322 W/m²`, $\beta$-angle projection, Al-6061 honeycomb $k\cdot t = 0.2672\text{ W/K}$, bolted flange $h_c = 1200\text{ W/(m}^2\cdot\text{K)}$, bay-separated internal IR (zero wall-piercing), two-sided GaAs wing equilibrium (`+68.4 °C` sunlit / `-69.4 °C` eclipse, `0.905` high-temp derating), and real survival heater load fed into the 24h battery SOC closure. |
| **16×16 Continuous WebGL Thermal** | All 9 spacecraft surfaces (`±X/±Y/±Z`, Mid-Deck, `±Y` Solar Wings) solved by 16×16 2D-FDM anchored to Stage-1 panel edges; rendered per-pixel via custom `THERM_FS` WebGL shader with anti-aliased isotherms, Hot/Cold/Margin modes, and Half-Cutaway inspection. |
| **24h EOL Timeline & ADCS** | 1,440-step (`60 s`) EOL timeline deducting real cold-case survival heater power; battery SOC trough & storage fill/dump closure; full 3×3 inertia tensor ($I_{xx}, I_{yy}, I_{zz}$) 30° slew & 1-orbit disturbance momentum check. |
| **Logical ICD & 3D Packaging** | Audits 28V/12V/5V rails and SpaceWire/LVDS/CAN/RS422 buses across **47 COTS parts** (including real OreSat/PyCubed flight STL meshes); solid 12 mm Al-honeycomb Mid-Deck + 4 longerons + PAF ring; 3D A* harnesses; FOV cones; fairing packing. |
| **Orbit, Walker & Re-entry** | 24h RK4 ($J_2+J_3+J_4$ + rotating drag + 4-station access); numerical 24h Walker revisit (`phasing F` sensitive + daylight-only EO filter); **2D spherical-Earth RK4 ballistic re-entry** (US76 + Sutton-Graves heat flux); mass-dependent reaction wheel micro-vibration. |
| **WYSIWYG Exports & Persistence** | Exact-geometry **STEP AP214**, **STL**, **CalculiX `.inp`**, **CCSDS `.oem`**, **BOM CSV**, **Phase A/B Markdown Report**; Undo stack, local JSON persistence, and Baseline A→B snapshot diff. |

---

## 📊 Real-Flight Blind Calibration (`SatDesign-Bench v0.2.0` L2)

Blind zero-tuning calibration across **77 publicly documented orbiting spacecraft** (GCAT + UCS + WMO OSCAR + eoPortal/FCC, strictly split by launch year: `33 dev ≤2021` + `44 held_out 2022–2026`) on [`AstroUpLab/satdesign-bench`](https://github.com/AstroUpLab/satdesign-bench):

| Flight-Proven Spacecraft | Year / Split | Mission Class | Public Wet Mass | SatDesign Studio | Error | Status (`±20%`) |
| :--- | :---: | :--- | :---: | :---: | :---: | :---: |
| **Capella Whitney** | `2020 / dev` | Commercial X-band Micro-SAR | 107.0 kg | **107.5 kg** | `+0.5%` | `PASS` |
| **GHOSt-5** | `2024 / held_out` | Hyperspectral Optical EO | 85.0 kg | **81.1 kg** | `-4.6%` | `PASS` |
| **Mimir-1** | `2026 / held_out` | Commercial LEO Comms | 93.0 kg | **99.7 kg** | `+7.2%` | `PASS` |
| **iQPS QPS-SAR-6** | `2023 / held_out` | Commercial X-band SAR | 100.0 kg | **107.9 kg** | `+7.9%` | `PASS` |
| **SIGI 1** | `2025 / held_out` | Commercial LEO Comms | 109.0 kg | **100.1 kg** | `-8.2%` | `PASS` |
| **ICEYE-X Gen-2/3** | `2022 / held_out` | Lightweight X-band SAR | 92.0 kg | **107.4 kg** | `+16.8%` | `PASS` |
| **SkySat-C (Planet)** | `2016 / dev` | 0.65 m High-Res Optical EO | 110.0 kg | **81.5 kg** | `-25.9%` | `WARN` *(lighter catalog optics)* |
| **Varda W-1** | `2023 / held_out` | Returnable Space Pharma Capsule | 140.0 kg | **79.8 kg** | `-43.0%` | `WARN` *(smaller catalog capsule)* |

> **Full Held-Out Transparency (`v0.2.0` + Studio `v1.5` Multi-Scale COTS)**: Across all **44 unseen `2022–2026` orbiting spacecraft spanning CubeSat to 500 kg smallsat**, SatDesign Studio v1.5 achieves **`37.96%` MAPE and `R² = 0.803`** (vs SMAD baseline `65.29%` MAPE / `R² = -0.243`), including **`11.98%` MAPE (`80.0%` within `±20%`) on `250–500 kg` smallsats**, **`45.05%` MAPE (`-0.3%` bias) on `30–250 kg` commercial microsats**, and **`47.37%` MAPE on `<20 kg` CubeSats** (vs SMAD `107.31%`). Combined with multi-face WCH OSR radiator sizing, **L3 MDO & Traps reaches `100.0%` (`8/8`)**.

---

## ⚠️ Honest Engineering Scope (Phase 0/A) & FAQ

SatDesign Studio is engineered for **Phase 0 / early Phase A rapid conceptual sizing, trade studies, and proposal iteration** — it does **NOT** replace Phase B/C flight-qualification tools (**Nastran / Ansys / Thermal Desktop / ESATAN-TMS / STK / Geant4**):

- **Structural modal solver**: 1D 6-station Timoshenko cantilever beam estimate (`±15–20%`); excludes local honeycomb drumhead modes, torsion, and PSD random vibration. Use the exported **CalculiX `.inp`** for 3D FEA follow-up.
- **Thermal solver**: ECSS/Gilmore lumped network + weakly coupled 16×16 surface 2D-FDM (`±10 °C` conceptual uncertainty); excludes 3D Monte Carlo self-shadowing view factors, two-phase heat pipes, and STOP optical-thermal distortion.
- **Radiation screening**: 256-ray empirical sector-shielding dose curve (screening only; non-AE9/AP9, no SEU/SPE).

<details>
<summary><b>FAQ: Can I use SatDesign Studio offline without an LLM API key?</b></summary>

Yes. 100% of the physics solvers, 8K Earth WebGL renderer, 16×16 thermal CAE visualizer, STEP/STL/OEM exporters, and heuristic Copilot work completely offline with zero API keys and zero `pip` installs.
</details>

<details>
<summary><b>FAQ: How do I run the test suite?</b></summary>

```bash
SATDESIGN_DISABLE_LLM=1 python3 -m unittest discover -s tests -v
# Ran 17 tests in ~6.0s -> OK
npm run check
```
</details>

---

## 🗺️ Roadmap & Astroup Lab Ecosystem

- [x] **v1.0**: Zero-dep Phase 0/A MDO, ECSS/Gilmore 16×16 WebGL thermal, 8K NASA Earth PBR, 24h EOL timeline, ICD audit, WYSIWYG STEP/STL/CalculiX/OEM, DSH 1-click plugin
- [x] **Companion Benchmark**: [`AstroUpLab/satdesign-bench`](https://github.com/AstroUpLab/satdesign-bench) (4-tier V&V + 77-sat calibration + L4 Agent Eval)
- [ ] **v1.1**: Verified 3U/6U/12U CubeSat & 300 kg COTS bus families to cut cross-scale L2 MAPE
- [ ] **v1.2**: Automated CalculiX 3D shell FEA & Monte Carlo 3D radiation view-factor bridge

### 🌐 Astroup Lab Open-Source Projects ([astroup.com](https://astroup.com))

| Project | Domain | Highlights & Paper | Stars |
| :--- | :--- | :--- | :---: |
| **[SatDesign Studio](https://github.com/AstroUpLab/dsh-satdesign-studio)** *(this repo)* | Spacecraft Conceptual Design | Zero-dependency Python + 60 FPS WebGL Phase 0/A smallsat workbench & `dsh` plugin (MDO, 16×16 thermal CAE, 8K Earth, STEP/STL) | [![Stars](https://img.shields.io/github/stars/AstroUpLab/dsh-satdesign-studio?style=flat-square)](https://github.com/AstroUpLab/dsh-satdesign-studio) |
| **[SatDesign-Bench](https://github.com/AstroUpLab/satdesign-bench)** | AI4S Spacecraft Benchmark | Open 4-tier (`L1–L4`) benchmark for spacecraft MDO & AI4S co-design agents across 77 real orbiting satellites | [![Stars](https://img.shields.io/github/stars/AstroUpLab/satdesign-bench?style=flat-square)](https://github.com/AstroUpLab/satdesign-bench) |
| **[CoMo-WM](https://github.com/AstroUpLab/CoMo-WM)** | Orbital Manipulation & World Models | Conservation-structured $SE(3)\times\mathfrak{se}(3)^*$ hybrid world model, label-free IC-CLS & $>1\,\text{kHz}$ `CoMo-GJM` ([arXiv:2612.14830](https://arxiv.org/abs/2612.14830)) | [![Stars](https://img.shields.io/github/stars/AstroUpLab/CoMo-WM?style=flat-square)](https://github.com/AstroUpLab/CoMo-WM) |
| **[AstroBench](https://github.com/AstroUpLab/AstroBench)** | Space Manipulation Benchmark | Free-floating capture & ISS cabin manipulation benchmark (8,414 objects, 5 cabins, MELFI & RRM workcells; [arXiv:2610.31064](https://arxiv.org/abs/2610.31064)) | [![Stars](https://img.shields.io/github/stars/AstroUpLab/AstroBench?style=flat-square)](https://github.com/AstroUpLab/AstroBench) |

---

## 📖 Citation

If you use SatDesign Studio or SatDesign-Bench in your research or engineering workflow:

```bibtex
@software{wang2026satdesign,
  title   = {SatDesign Studio: Zero-Dependency Phase 0/A Spacecraft Conceptual Design Workbench and DSH Plugin},
  author  = {Zizhe Wang},
  year    = {2026},
  url     = {https://github.com/AstroUpLab/dsh-satdesign-studio},
  license = {Apache-2.0}
}
```

## ⭐ Star History

<a href="https://star-history.com/#AstroUpLab/dsh-satdesign-studio&Date">
  <img src="https://api.star-history.com/svg?repos=AstroUpLab/dsh-satdesign-studio&type=Date" alt="Star History Chart" width="680" />
</a>

## 📜 License & Attributions

Licensed under the **Apache License 2.0** ([LICENSE](LICENSE)). Third-party NASA/Solar System Scope 8K Earth imagery and open-source flight STL hardware credits (OreSat, PyCubed) are documented in [NOTICE](NOTICE).
