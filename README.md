<div align="center">

<img src="docs/images/social_preview.jpg" alt="SatDesign Studio Banner" width="100%" />

# SatDesign Studio

**Zero-Dependency AI4S Commercial Small-Satellite Rapid Design Workbench & DeepSeek Harness (DSH) Plugin**

*Go from a single natural-language mission prompt to a coupled Phase 0/A spacecraft architecture — complete with 47-part COTS BOM, tiered honeycomb-deck 3D layout, ECSS/Gilmore 16×16 WebGL CAE thermal contours, 24h EOL timeline, ICD audit, STEP/STL/OEM export, and 8K NASA Blue Marble orbital visualization.*

<p>
  <a href="#-quick-start-zero-pip-dependencies"><img src="https://img.shields.io/badge/Python-3.10%2B_Stdlib_Only-3776AB?style=flat-square&logo=python&logoColor=white" alt="Python 3.10+" /></a>
  <a href="#-install-as-a-deepseek-harness-dsh-plugin"><img src="https://img.shields.io/badge/DSH_Plugin-Ready-6366f1?style=flat-square" alt="DSH Plugin" /></a>
  <a href="#-real-flight-benchmark-calibration"><img src="https://img.shields.io/badge/Unit_Tests-17%2F17_PASS-10b981?style=flat-square" alt="Tests 17/17 PASS" /></a>
  <a href="LICENSE"><img src="https://img.shields.io/badge/License-Apache_2.0-a1a1aa?style=flat-square" alt="Apache-2.0" /></a>
</p>

<p>
  <b>English</b> · <a href="README_ZH.md">简体中文</a> · <a href="#-install-as-a-deepseek-harness-dsh-plugin">DSH One-Click Plugin</a> · <a href="#-real-flight-benchmark-calibration">Flight Benchmarks</a> · <a href="#%EF%B8%8F-honest-engineering-scope-phase-0a">Honest Scope</a>
</p>

</div>

---

## Why SatDesign Studio?

Early-stage small-satellite conceptual design (**Phase 0 / Phase A**) is usually trapped between slow, fragmented spreadsheet chains and heavyweight commercial CAE suites that take days to set up. **SatDesign Studio** brings rapid multidisciplinary co-design into a single, **zero-pip-dependency** pure-Python + native WebGL workbench that runs offline in seconds — standalone or embedded inside **DeepSeek Harness (`dsh`)**.

<div align="center">
  <img src="docs/images/hero_pbr_8k.png" alt="SatDesign Studio 3D PBR View over 8K NASA Blue Marble Earth" width="96%" />
  <br />
  <sub><b>WebGL PBR Spacecraft Workbench</b> — Tiered aluminum-honeycomb bus, 12,000-triangle open-source flight STL hardware, 3D A* wiring harnesses, and 8K ray-traced NASA Blue Marble Earth + clouds + night lights.</sub>
</div>

<br />

<table>
  <tr>
    <td width="50%" align="center">
      <img src="docs/images/thermal_cae_16x16.png" alt="WebGL 16x16 CAE Thermal Contour View" width="100%" /><br />
      <sub><b>16×16 WebGL GPU CAE Thermal Contours</b> — ECSS-E-HB-31-01 / Gilmore physics, sunlit solar arrays (+68.4°C), mid-deck heat plumes, anti-aliased isotherms & vertical multi-tick colorbar.</sub>
    </td>
    <td width="50%" align="center">
      <img src="docs/images/constellation_8k.png" alt="8K GPU Walker Constellation 3D View" width="100%" /><br />
      <sub><b>8K GPU Walker Constellation & Daylight Revisit</b> — Real 24h numerical ECEF pass sampling (phasing-factor sensitive + daylight-only optical filter) over an 8K rotating Earth globe.</sub>
    </td>
  </tr>
</table>

---

## ⚡ Quick Start (Zero `pip` Dependencies)

No `numpy`, no `scipy`, no `webpack`, no GPU drivers required — only **Python 3.10+**.

```bash
git clone https://github.com/AstroUpLab/dsh-satdesign-studio.git
cd dsh-satdesign-studio
python3 -m satdesign.server --host 127.0.0.1 --port 8786
```

Open **`http://127.0.0.1:8786`** in your browser. Works **100% offline** out of the box (optionally configure DeepSeek / OpenAI-compatible API key via the top-right **`API`** button or `.env.local` for live multi-turn conversational co-design).

### Docker One-Click Deployment
```bash
docker compose up -d
# -> http://127.0.0.1:8786
```

---

## 🧩 Install as a DeepSeek Harness (`dsh`) Plugin

This repository ships as a native **DeepSeek Harness (`@deepseek-ai/dsh`) Cordis Sidecar Bundle** (`package.json` + `cordis.patch.yml` + `dsh/index.js` + `dsh/client.js`).

```bash
# Install directly from GitHub
dsh plugin --profile web add github:AstroUpLab/dsh-satdesign-studio

# Or after npm publish
dsh plugin --profile web add dsh-satdesign-studio
```

Once installed, the plugin automatically manages the zero-dependency Python sidecar, mounts the **3D WebGL Workbench (`/?embed=dsh`)** cleanly beside DSH's native chat panel, and exposes **5 native DSH Agent tools**:
- `satdesign_generate` — Generate a full spacecraft architecture from natural language or specs
- `satdesign_modify` — Incrementally tweak orbit/lifetime/F10.7, swap COTS hardware, or shift/pin 3D coordinates with live Before→After diff
- `satdesign_trade_study` — Autonomously run 3 real quantitative engineering trade paths (mass / cost / thermal)
- `satdesign_inspect` — Query MBSE RTM, 24h EOL SOC, ADCS slew, ICD conflicts, and real-flight benchmarks
- `satdesign_export` — Export STEP AP214, STL, CalculiX `.inp`, CCSDS `.oem`, BOM `.csv`, and Phase A-B Markdown report

---

## 🔬 Core Engineering Capabilities

| Discipline | Implementation & Authoritative Basis |
| :--- | :--- |
| **Coupled MDO Sizing** | Iterative Mass–Power–Link–Drag–Propellant–Cost closure; **ITU-R P.618** frequency-dependent rain fade (`6.8 dB` Ka-band, `2.2 dB` X-band); **NASA MSIS-00** solar cycle `F10.7` (`low / moderate / high`) drag scaling; GaAs high-temp derating (`0.905 @ +68.4°C`); commercial `$/W` solar array pricing. |
| **ECSS / Gilmore Thermal & 16×16 WebGL CAE** | Stage-1 physical network (**SMAD Table 22-3** WCH 1414 / WCC 1322 W/m², $\beta$-angle projection, **ECSS-E-HB-31-01** bolted flange $h_c = 1200\text{ W/(m}^2\cdot\text{K)}$, Al-6061 honeycomb $k\cdot t = 0.267\text{ W/K}$, **Gilmore Ch.4-5** GaAs solar wings & MLI $\varepsilon^* = 0.035$) + Stage-2 16×16 2D-FDM across all 9 surfaces (`+X/-X/+Y/-Y/+Z/-Z/MID_DECK/SA_PX/SA_MX`) rendered per-pixel in WebGL with isotherms. |
| **24h EOL Timeline & ADCS Closure** | 1,440-step (60s) operational timeline deducting **real cold-case survival heater power** & GaAs high-temp derating; battery SOC trough & solid-state storage fill/dump closure; rigid-body 3×3 inertia tensor ($I_{xx}, I_{yy}, I_{zz}$) 30° slew time & 1-orbit disturbance momentum check. |
| **Logical ICD Compatibility Gate** | Audits 28V/12V/5V power rails, SpaceWire/LVDS/CAN/RS422 data buses, and OBC port utilization across 47 commercial & open-source COTS parts — immediately flagging incompatible BOM pairings (e.g., CubeSat MCU + 400 Mbps optical/X-band payload). |
| **3D Tiered Layout & WYSIWYG Export** | Solid 12 mm Al-honeycomb Mid-Avionics Deck + 4 longerons + PAF separation ring + external `+Z` re-entry capsule support; 3D A* obstacle-avoiding harnesses; FOV cone checks; fairing packing; **WYSIWYG STEP AP214**, STL, CalculiX `.inp`, CCSDS `.oem`, BOM CSV. |
| **Orbital, Walker & Re-entry Physics** | 24h RK4 ($J_2+J_3+J_4$ + rotating drag + 4-station access); 24h numerical Walker constellation revisit (phasing-factor `F` sensitive + daylight-only optical filter); **2D spherical-Earth RK4 ballistic re-entry** (US76 atmosphere + Sutton-Graves heat flux); mass-dependent reaction wheel micro-vibration. |
| **Conversational Copilot & Persistence** | Multi-turn DeepSeek/OpenAI-compatible co-design (`clarify / qa / modify / trade_study / new_design`), autonomous 3-path Trade Study cards with 1-click adoption, Undo, local JSON persistence, and Baseline A→B snapshot diff. |

---

## 📊 Real-Flight Benchmark Calibration

We run blind Phase 0/A MDO calibration (`GET /api/benchmarks`) against 4 publicly documented orbiting spacecraft — reporting honest, unedited errors:

| Flight-Proven Spacecraft | Mission Class | Public Wet Mass | Blind MDO Prediction | Error | Status (≤ ±20%) |
| :--- | :--- | :---: | :---: | :---: | :---: |
| **Capella Whitney** | Commercial X-band Micro-SAR | 107.0 kg | **107.5 kg** | `+0.5%` | `PASS` |
| **ICEYE-X Class** | Lightweight X-band SAR | 92.0 kg | **107.4 kg** | `+16.8%` | `PASS` |
| **SkySat-C (Planet)** | 0.65 m High-Res Optical EO | 110.0 kg | **81.2 kg** | `-26.1%` | `WARN` *(lighter catalog optics)* |
| **Varda W-1** | Returnable Space Pharma Capsule | 140.0 kg | **95.3 kg** | `-31.9%` | `WARN` *(smaller catalog capsule)* |

*Mean absolute mass error across all 4 blind flight cases: **18.8%** (within the Phase 0/A ±20% conceptual target).*

---

## ⚠️ Honest Engineering Scope (Phase 0/A)

SatDesign Studio is built for **Phase 0 / early Phase A rapid conceptual sizing, trade studies, and architecture iteration** — **NOT** to replace Phase B/C qualification tools (Ansys / Nastran / Thermal Desktop / ESATAN-TMS / STK / Geant4):
- **Structural modal solver**: 1D 6-station Timoshenko cantilever beam-mass estimate (`±15–20%`); excludes local honeycomb drumhead modes, torsion, and detailed PSD random vibration.
- **Thermal solver**: ECSS/Gilmore lumped network + weakly coupled 16×16 surface 2D-FDM (`±10°C` conceptual uncertainty); excludes Monte Carlo 3D self-shadowing view factors, two-phase heat pipes, and STOP optical-thermal distortion.
- **Radiation screening**: 256-ray empirical sector-shielding dose curve (screening only; non-AE9/AP9, no SEU/SPE).

---

## 🧪 Running Tests

```bash
SATDESIGN_DISABLE_LLM=1 python3 -m unittest discover -s tests -v
# Ran 17 tests in ~5.9s -> OK
```

## 📜 License & Attributions

Licensed under the **Apache License 2.0** (see [LICENSE](LICENSE)). Third-party NASA/Solar System Scope 8K Earth imagery and open-source flight STL hardware credits are listed in [NOTICE](NOTICE).
