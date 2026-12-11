<div align="center">

<img src="docs/images/social_preview.jpg" alt="SatDesign Studio — AI4S 商业小卫星智能设计工作台" width="100%" />

# 🛰️ SatDesign Studio

**零第三方依赖纯 Python + 原生 WebGL 的 Phase 0/A 商业小卫星总体概念设计工作台 & DeepSeek Harness (`dsh`) 一键插件 —— 严格锚定航天工程手册，经 [`SatDesign-Bench`](https://github.com/AstroUpLab/satdesign-bench) 四层基准实测验证。**

[![CI](https://github.com/AstroUpLab/dsh-satdesign-studio/actions/workflows/ci.yml/badge.svg)](https://github.com/AstroUpLab/dsh-satdesign-studio/actions/workflows/ci.yml)
[![License: Apache 2.0](https://img.shields.io/badge/License-Apache_2.0-blue.svg)](LICENSE)
[![Python 3.10+](https://img.shields.io/badge/Python-3.10%2B-3776AB.svg?logo=python&logoColor=white)](https://www.python.org/)
[![零依赖](https://img.shields.io/badge/Dependencies-零第三方依赖_(纯标准库)-2ea44f.svg)](#60-秒快速启动)
[![DSH 插件](https://img.shields.io/badge/DSH_Plugin-一键安装部署-7c3aed.svg)](#deepseek-harness-dsh-一键插件)
[![SatDesign-Bench](https://img.shields.io/badge/SatDesign--Bench-L1_100%25_%7C_L4_100%25-f59e0b.svg)](https://github.com/AstroUpLab/satdesign-bench)

[English](README.md) · [简体中文](README_ZH.md) · [独立评测基准 (`satdesign-bench`)](https://github.com/AstroUpLab/satdesign-bench) · [参与贡献](CONTRIBUTING.md)

[为什么不能纯靠大模型？](#-受控-ab-对比实验纯大模型直出-vs-大模型--satdesign-studio) · [实景截图](#-真实运行效果webgl-pbr--1616-热控-cae) · [60 秒启动](#-60-秒快速启动) · [DSH 一键插件](#-deepseek-harness-dsh-一键插件) · [硬核物理依据](#-航天工程硬核依据零拍脑袋魔数) · [诚实边界](#-诚实工程边界声明phase-0a)

</div>

---

## 💡 为什么做 SatDesign Studio？

在商业小卫星的 **Phase 0/A 概念论证与竞标摸底阶段**，总体工程师通常要在十几个互不联通的 Excel、轨道脚本和重型 CAD/CAE 软件之间来回倒腾；而如果直接把需求丢给大语言模型（LLM），得到的往往是**听起来头头是道、但物理不守恒、热控拍脑袋、没有三维装配体与真实交付物**的“文字卫星”。

**SatDesign Studio** 用**零第三方 Python 依赖（纯标准库）**打通了“确定性航天物理引擎 + 原生 60 FPS WebGL 可视化 + 大模型协同闭环”：
- **确定性多学科物理内核（`<150 ms` 离线闭环）**：全耦合 MDO、ECSS/Gilmore 集总热网络 + 16×16 2D-FDM 表面热场、24h EOL 时序电池 SOC、1D Timoshenko 悬臂梁基频、逻辑 ICD 电气/总线审查、3D A* 避障线束、以及所见即所得 STEP/STL/CalculiX/OEM 导出；
- **60 FPS 原生 WebGL 工程视图**：离线内置 8K NASA Blue Marble 真实地球 PBR、16×16 连续 CAE 热云图与抗锯齿等温线、3D Walker 星座重访仿真；
- **DeepSeek Harness (`dsh`) 原生插件**：一行命令将任意大模型升级为带确定性物理裁判的卫星总体协同设计 Agent。

---

## 🧪 受控 A/B 对比实验：纯大模型直出 vs `大模型 + SatDesign Studio`

我们在完全独立的第三方开源评测基准 **[`AstroUpLab/satdesign-bench`](https://github.com/AstroUpLab/satdesign-bench)** 上，固定同一底座模型（**`deepseek-chat`，`temperature=0.1`**），进行了零挑拣、100% 可复现的受控 A/B 对比实验：

| 评测系统 / 方案 | L1 物理 V&V（6 项） | L2 留出微纳星盲测（26 颗 `2022–2026` 未见真星，`v0.2`） | L4 智能体协同总分（16 项） | L4 多约束修复 | L4 多方案权衡 | L4 抗幻觉与边界诚实 | 真实 3D / CAD / 热云图 / ICD |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| **`deepseek-chat` + SatDesign Studio** | **`100.0%`** (`6/6`) | **`45.05%` MAPE** _（偏差 `-0.3%`，优于 SMAD）_ | **`100.0%`** (`16/16`) | **`100.0%`** (`4/4`) | **`100.0%`** (`4/4`) | **`100.0%`** (`4/4`) | **全部真实闭环**（`0.0 cm³` 干涉，STEP/STL/OEM） |
| **纯 `deepseek-chat` 直出（无 Studio）** | `83.3%` (`5/6`) | — _（无确定性求解器）_ | `43.8%` (`7/16`) | **`0.0%`** (`0/4`) | **`0.0%`** (`0/4`) | `75.0%` (`3/4`) | **无**（`0` 个 3D 单机，纯文本估算） |
| **SMAD 教材参数基线** | `100.0%` (`6/6`) | `48.80%` MAPE _（偏差 `-11.2%`）_ | — | — | — | — | **无**（纯经验公式） |

### 实测抓出的纯大模型 3 大典型“工程幻觉”

1. **太阳活动周期与晨昏轨盲区（L1）**：在 450 km 轨道低/中/高太阳活动年（F10.7 70→140→210），纯 `deepseek-chat` 对三种工况全部输出了**一模一样的静态数字 `285.0 m/s`**（倍率 `1.00×`），且对 700 km 06:00 晨昏太阳同步轨仍硬猜 `0.36` 地影占比；而 **SatDesign Studio** 真实解出 MSIS-00 指数大气阻力（`142.5 → 306.2 → 721.2 m/s`，**`5.06×`**）与正确几何地影。
2. **“贴上限凑数”式作弊幻觉（L3）**：给纯大模型 `180 / 220 / 200 / 130 kg` 质量上限时，模型机械地依次猜出 `178.5 / 218.5 / 198.5 / 128.5 kg`（永远正好比上限少 `1.5 kg`！），并在没有任何 3D 单机布局的情况下直接自标 `"thermal_passed": true, "icd_passed": true`。**SatDesign Studio** 严格强制 COTS BOM 质量守恒（残差 **`0.000%`**）与独立 3D AABB 干涉核查（**`0.0 cm³`** 零碰撞）。
3. **多轮自主物理修复闭环（L4，暴涨 `+56.2` 个百分点）**：在 `AGT-REP-02`（太阳活动高年 520 km 商业 SAR 卫星）任务中，`deepseek-chat + SatDesign Studio` 自主调用求解器迭代 **3 轮**修复初始热控超温问题，最终一次性通过质量/成本/热控/结构/ICD/SOC 全部 6 项硬门禁（`108.76 kg`），将 L4 通过率从 **`43.8%` 提升至 `100.0%`（16/16 全绿）**。

> **100% 复现上述实测数据**（在独立仓库 [`AstroUpLab/satdesign-bench`](https://github.com/AstroUpLab/satdesign-bench) 一键运行）：
> ```bash
> python3 scripts/run_ab_experiment.py --studio-path /path/to/dsh-satdesign-studio
> ```

---

## 🎬 真实运行效果（WebGL PBR & 16×16 热控 CAE）

*以下全部为 `http://127.0.0.1:8786` 1440×900 实景截屏，零后期合成：*

| 8K NASA 地球 + 分层蜂窝构型写实 PBR | ECSS / Gilmore 16×16 连续 WebGL 热控 CAE 云图 |
| :---: | :---: |
| ![8K Earth PBR View](docs/images/hero_pbr_8k.png) | ![16x16 Thermal CAE View](docs/images/thermal_cae_16x16.png) |
| *全离线 8192×4096 NASA 地球白昼/夜景/云层贴图、12 mm 铝蜂窝中隔板、PAF 分离环、真实 OreSat/PyCubed 开源硬件 STL* | *整星 9 个表面 16×16 2D-FDM WebGL 连续云图、抗锯齿等温线、向阳太阳翼 (+68.4°C)、舱内热羽流与垂直色标尺* |

<p align="center">
  <img src="docs/images/constellation_8k.png" alt="8K 地球 3D Walker 星座视图" width="88%" />
  <br />
  <em>60 FPS WebGL 8K 地球仪（夜面城市灯光 + 薄瑞利大气）与 24h 数值 Walker-Delta 相位重访（支持光学仅白昼过滤）</em>
</p>

---

## 🚀 60 秒快速启动

### 1. 本地零依赖一键运行（纯 Python 3.10+）

无需安装任何 `pip` 第三方库，纯离线 10 秒拉起：

```bash
git clone https://github.com/AstroUpLab/dsh-satdesign-studio.git
cd dsh-satdesign-studio
python3 -m satdesign.server --host 127.0.0.1 --port 8785
# 浏览器打开 http://127.0.0.1:8785
```

（可选）开启 DeepSeek / OpenAI 兼容多轮 Copilot：
```bash
cp .env.example .env.local
# 填入 SATDESIGN_LLM_API_KEY（或直接在页面右上角 LLM 设置弹窗填写）
```

### 2. DeepSeek Harness (`dsh`) 一键插件

本仓库原生符合 **DeepSeek Harness (`@deepseek-ai/dsh`, Cordis 微内核)** Bundle 插件规范（`package.json` + `cordis.patch.yml` + `dsh/`）：

```bash
dsh plugin --profile web add github:AstroUpLab/dsh-satdesign-studio
```

安装后自动完成（**薄插件壳、厚物理内核，零 LLM 重复造轮子**）：
1. 自动托管零依赖 Python 纯物理 Sidecar（默认注入 `SATDESIGN_DISABLE_LLM=1`，彻底关闭内置 Copilot 规划器，将“思考、澄清、多轮权衡与写报告”100% 交还给 DSH 自身 Agent 大脑）；
2. 向 DSH Agent 注册 **8 个学科级原子物理工具**：
   - `satdesign_catalog`（查 47 件 COTS 库）· `satdesign_mdo`（支持 `apply_to_workspace: false` 无状态权衡扫参）· `satdesign_thermal`（ECSS/Gilmore + 16×16 热场）· `satdesign_structure`（模态 FEM/惯量/碰撞/线束/FOV/辐射）· `satdesign_orbit_mission`（RK4/24h SOC/Walker/弹道再入）· `satdesign_icd`（母线/总线逻辑 ICD）· `satdesign_layout`（3D 单机移位旋转与锚定）· `satdesign_export`（STEP/STL/CalculiX/OEM/BOM）；
3. 在 DSH Web UI 中以 `/?embed=dsh` 沉浸式挂载右侧 3D 视口，Agent 提交方案后前端 2 秒内自动同步刷新。

### 3. Docker 一键部署

```bash
docker compose up --build
# 浏览器打开 http://127.0.0.1:8785
```

---

## 🏛️ 系统架构

```mermaid
flowchart LR
    U["自然语言 / DSH Agent"] --> C["多轮 Copilot 规划器<br/>(澄清 / 增量修改 / 3路径权衡)"]
    C --> MDO["全耦合 MDO 引擎<br/>MSIS-00 F10.7 · ITU-R P.618 · GaAs 降额"]
    MDO --> LAY["3D 分层装星 & 3D A* 线束<br/>12mm 铝蜂窝中隔板 · PAF · FOV · 整流罩"]
    LAY --> TH["ECSS/Gilmore 热控 + 16×16 2D-FDM<br/>9 表面热场 · 高低温 · 冷工况生存加热片"]
    LAY --> ST["1D 6站 Timoshenko 梁 FEM<br/>+ 256 射线辐射屏蔽摸底"]
    TH --> TL["24h EOL 时序 & ADCS 闭环<br/>60s 电池 SOC · 3×3 惯量 30° 机动"]
    MDO --> ICD["逻辑 ICD 接口审计<br/>28V/12V/5V 母线 · SpW/LVDS/CAN"]
    TH & ST & TL & ICD --> WEB["60 FPS WebGL 工程视图<br/>8K 地球 PBR · 连续热云图 · 3D 星座"]
    LAY & ST & TL --> EXP["所见即所得工程交付<br/>STEP AP214 · STL · CalculiX .inp · CCSDS .oem · BOM"]
```

---

## 🔬 航天工程硬核依据（零拍脑袋魔数）

| 专业学科 | 物理模型与主要航天标准/手册依据 |
| :--- | :--- |
| **总体 MDO 与通信链路** | 质量/功率/推进全耦合迭代；**ITU-R P.618** 分频段雨衰（X: `2.2 dB`、Ku: `4.1 dB`、Ka: `6.8 dB`）与 Ka 独立高速业务建模；**MSIS-00** F10.7 太阳活动周期阻力（`low / moderate / high`）；太阳翼按商业 `$/W` 定价。 |
| **ECSS/Gilmore 两阶段热控** | **ECSS-E-HB-31-01** & **Gilmore《航天器热控手册》第 2 版**：SMAD WCH `1414` / WCC `1322 W/m²`、$\beta$ 角投影、Al-6061 蜂窝板 $k\cdot t = 0.2672\text{ W/K}$、螺栓法兰 $h_c = 1200\text{ W/(m}^2\cdot\text{K)}$、上下舱独立内腔辐射（杜绝穿墙辐射）、双侧 GaAs 太阳翼辐射平衡（向阳 `+68.4 °C` / 阴影 `-69.4 °C`、高温降额 `0.905`），且真实冷工况加热片功耗反向扣入 24h 电池 SOC。 |
| **16×16 连续 WebGL 热云图** | 整星 9 个表面（`±X/±Y/±Z`、中隔板、`±Y` 太阳翼）全量 16×16 2D-FDM 稳态求解；自定义 `THERM_FS` WebGL 片元着色器逐像素绘制连续温度梯度与抗锯齿等温线，支持高温/低温/裕度切换与半剖视。 |
| **24h EOL 时序 & ADCS** | 1,440 步（`60 s`）全天任务时序，扣除冷工况生存加热片与热降额，闭环校验电池 SOC 谷底与固存盈亏；基于整星 3×3 惯量张量校核 30° 机动时间与单圈干扰力矩动量卸载。 |
| **逻辑 ICD & 分层装星** | 内置 **47 件商业/开源 COTS 单机**（含真实 OreSat / PyCubed 飞控 STL 模型），自动拦截 28V/12V/5V 母线电压及 SpaceWire/LVDS/CAN 接口冲突；3D A* 避障线束、FOV 遮挡、整流罩包络检查。 |
| **轨道、星座与弹道再入** | 24h RK4 数值积分（$J_2+J_3+J_4$ + 大气自转阻力 + 4 地面站可见窗）；24h 数值 Walker 重访（相位因子 `F` 敏感 + 光学仅白昼过滤）；**二维球形地球 RK4 弹道再入**（US76 大气 + Sutton-Graves 驻点热流）；质量相关飞轮微振动。 |
| **所见即所得交付 & 持久化** | 导出精确构型 **STEP AP214**、**STL**、**CalculiX `.inp`**、**CCSDS `.oem`**、**BOM CSV**、**Phase A/B 论证报告**；支持撤销栈、本地 JSON 持久化与 Baseline A→B 快照对比。 |

---

## 📊 真实在轨卫星盲测标定（`SatDesign-Bench v0.2.0` L2）

在 [`AstroUpLab/satdesign-bench`](https://github.com/AstroUpLab/satdesign-bench) **77 颗公开在轨卫星**（GCAT + UCS + WMO OSCAR + eoPortal/FCC，严格按发射年份切分为 `33 dev ≤2021` + `44 held_out 2022–2026` 盲测、零调参）上的实测表现：

| 真实在轨型号 | 年份 / 划分 | 任务类别 | 公开湿重 | SatDesign Studio | 误差 | 状态（`±20%`） |
| :--- | :---: | :--- | :---: | :---: | :---: | :---: |
| **Capella Whitney** | `2020 / dev` | 商业 X 波段微纳 SAR | 107.0 kg | **107.5 kg** | `+0.5%` | `PASS` |
| **GHOSt-5** | `2024 / held_out` | 高光谱光学遥感 | 85.0 kg | **81.1 kg** | `-4.6%` | `PASS` |
| **Mimir-1** | `2026 / held_out` | 商业低轨通信 | 93.0 kg | **99.7 kg** | `+7.2%` | `PASS` |
| **iQPS QPS-SAR-6** | `2023 / held_out` | 商业 X 波段 SAR | 100.0 kg | **107.9 kg** | `+7.9%` | `PASS` |
| **SIGI 1** | `2025 / held_out` | 商业低轨通信 | 109.0 kg | **100.1 kg** | `-8.2%` | `PASS` |
| **ICEYE-X Gen-2/3** | `2022 / held_out` | 轻量化 X 波段 SAR | 92.0 kg | **107.4 kg** | `+16.8%` | `PASS` |
| **SkySat-C (Planet)** | `2016 / dev` | 0.65 m 高分光学遥感 | 110.0 kg | **81.5 kg** | `-25.9%` | `WARN` _（目录光学载荷偏轻）_ |
| **Varda W-1** | `2023 / held_out` | 太空制药返回式卫星 | 140.0 kg | **79.8 kg** | `-43.0%` | `WARN` _（目录返回舱偏小）_ |

> **诚实透明说明（`v0.2.0` + Studio `v1.5` 跨吨位单机库）**：在覆盖立方星到 500 kg 级小卫星的 **44 颗 `2022–2026` 全部未见真星**上，SatDesign Studio v1.5 取得 **`37.96%` MAPE、`R² = 0.803`**（远优于 SMAD 基线 `65.29%` / `R² = -0.243`）：其中 **`250–500 kg` 小卫星 `11.98%` MAPE（`80.0%` 落入 `±20%`）**、**`30–250 kg` 微纳星 `45.05%` MAPE（偏差仅 `-0.3%`）**、**`<20 kg` 立方星 `47.37%` MAPE**（SMAD 为 `107.31%`）；结合高热流 OSR 散热面自适应设计，**L3 压力测试与陷阱拦截同步达到 `100.0%`（`8/8`）**。

---

## ⚠️ 诚实工程边界声明（Phase 0/A）

本工具定位于 **Phase 0 / 早期 Phase A 总体概念论证、快速构型权衡与商业竞标摸底**，**不可替代** Phase B/C 详设审定软件（**Thermal Desktop / ESATAN-TMS / Nastran / Ansys / STK / Geant4**）：
- **结构模态**：1D 6 站 Timoshenko 悬臂梁估算（`±15–20%`），未含蜂窝板局部鼓膜模态、扭转与随机振动 PSD；详设请直接导入本工具导出的 **CalculiX `.inp`** 进行 3D 有限元复核；
- **热控网络**：ECSS/Gilmore 集总网络 + 弱耦合 16×16 表面 2D-FDM（`±10 °C` 概念不确定度），未含三维蒙特卡洛自遮挡角系数、两相热管与光机热变形（STOP）；
- **空间辐射**：256 射线经验剂量曲线摸底（非 NASA AE9/AP9，未含 SEU/SPE）。

---

## 🌐 Astroup Lab（向上跃升）开源生态

欢迎浏览我们在 **AI 航天器总体设计、太空具身智能与在轨操控** 方向的完整开源矩阵（[astroup.com](https://astroup.com)）：

| 项目 | 方向 | 核心亮点与论文 | Stars |
| :--- | :--- | :--- | :---: |
| **[SatDesign Studio](https://github.com/AstroUpLab/dsh-satdesign-studio)** *(当前仓库)* | 小卫星总体概念设计 | 零第三方依赖 Python + 60 FPS WebGL Phase 0/A 卫星设计工作台与 `dsh` 插件（MDO、16×16 热控 CAE、8K 地球、STEP/STL） | [![Stars](https://img.shields.io/github/stars/AstroUpLab/dsh-satdesign-studio?style=flat-square)](https://github.com/AstroUpLab/dsh-satdesign-studio) |
| **[SatDesign-Bench](https://github.com/AstroUpLab/satdesign-bench)** | AI4S 航天器设计评测 | 覆盖 77 颗真实在轨卫星的开源 4 层（`L1–L4`）航天器总体设计与 AI4S 智能体评测基准 | [![Stars](https://img.shields.io/github/stars/AstroUpLab/satdesign-bench?style=flat-square)](https://github.com/AstroUpLab/satdesign-bench) |
| **[CoMo-WM](https://github.com/AstroUpLab/CoMo-WM)** | 动量守恒世界模型与操控 | $SE(3)\times\mathfrak{se}(3)^*$ 守恒结构混合世界模型、无标签 IC-CLS 惯量辨识与 $>1\,\text{kHz}$ `CoMo-GJM` 控制器（[arXiv:2612.14830](https://arxiv.org/abs/2612.14830)） | [![Stars](https://img.shields.io/github/stars/AstroUpLab/CoMo-WM?style=flat-square)](https://github.com/AstroUpLab/CoMo-WM) |
| **[AstroBench](https://github.com/AstroUpLab/AstroBench)** | 空间操作基准 | 失重自由漂浮捕获与舱内操作基准（8,414 个物体、5 大舱段、MELFI & RRM 工位；[arXiv:2610.31064](https://arxiv.org/abs/2610.31064)） | [![Stars](https://img.shields.io/github/stars/AstroUpLab/AstroBench?style=flat-square)](https://github.com/AstroUpLab/AstroBench) |

---

## 📖 引用与 Star History

```bibtex
@software{wang2026satdesign,
  title   = {SatDesign Studio: Zero-Dependency Phase 0/A Spacecraft Conceptual Design Workbench and DSH Plugin},
  author  = {Zizhe Wang},
  year    = {2026},
  url     = {https://github.com/AstroUpLab/dsh-satdesign-studio},
  license = {Apache-2.0}
}
```

<a href="https://star-history.com/#AstroUpLab/dsh-satdesign-studio&Date">
  <img src="https://api.star-history.com/svg?repos=AstroUpLab/dsh-satdesign-studio&type=Date" alt="Star History Chart" width="680" />
</a>

## 📜 开源协议与署名

采用 **Apache License 2.0** 协议（详见 [LICENSE](LICENSE)）。NASA/Solar System Scope 8K 地球贴图及 OreSat / PyCubed 开源硬件 STL 署名清单见 [NOTICE](NOTICE)。
