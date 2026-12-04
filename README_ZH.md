<div align="center">

<img src="docs/images/social_preview.jpg" alt="SatDesign Studio 横幅" width="100%" />

# SatDesign Studio

**零依赖 AI4S 商业小卫星智能设计工作台 · DeepSeek Harness (DSH) 一键插件**

*从一句自然语言任务需求出发，数秒内完成 Phase 0/A 商业卫星总体方案闭环：47 款商业/开源 COTS 单机选型、分层铝蜂窝承力构型 3D 布局、基于 ECSS/Gilmore 标准的 16×16 WebGL 连续 CAE 热云图、24h EOL 电源固存时序、机电 ICD 接口审查、8K 实拍地球 PBR 渲染及所见即所得 STEP/STL/OEM 工程交付物导出。*

<p>
  <a href="README.md">English</a> · <b>简体中文</b> · <a href="#-一键安装为-dsh-插件">DSH 一键插件</a> · <a href="#-真实在轨型号盲测对标">真实型号对标</a> · <a href="#%EF%B8%8F-诚实边界声明phase-0a">边界声明</a>
</p>

</div>

---

## 实景界面预览

<div align="center">
  <img src="docs/images/hero_pbr_8k.png" alt="8K 实拍地球与 PBR 写实卫星主视图" width="96%" />
  <br />
  <sub><b>WebGL PBR 写实主视图</b> — 金色 Kapton MLI、12 mm 铝蜂窝中隔板、钛合金分离环、开源原厂高精 STL 实模、3D A* 避障线束与 8K NASA Blue Marble 真实地球及云层。</sub>
</div>

<br />

<table>
  <tr>
    <td width="50%" align="center">
      <img src="docs/images/thermal_cae_16x16.png" alt="WebGL 16x16 连续 CAE 热云图" width="100%" /><br />
      <sub><b>16×16 WebGL GPU 连续 CAE 热云图</b> — 严格基于 ECSS-E-HB-31-01 / Gilmore 手册公式，呈现太阳翼高温（+68.4°C）、中隔板传导热斑、抗锯齿等温线与竖向多刻度 Colorbar。</sub>
    </td>
    <td width="50%" align="center">
      <img src="docs/images/constellation_8k.png" alt="8K 地球仪与 Walker 星座 3D 视图" width="100%" /><br />
      <sub><b>8K 地球仪与 Walker 3D 星座</b> — 真实 24h 数值过境采样（相位因子 F 真生效 + 可见光昼间过滤），叠加密钥级夜景城市灯光与大气散射边缘。</sub>
    </td>
  </tr>
</table>

---

## ⚡ 极速启动（纯 Python 零第三方依赖）

无需安装 `numpy`、`scipy`、`webpack` 或任何重型 CAE 依赖，只要有 **Python 3.10+** 即可秒级启动：

```bash
git clone https://github.com/AstroUpLab/dsh-satdesign-studio.git
cd dsh-satdesign-studio
python3 -m satdesign.server --host 127.0.0.1 --port 8786
```

浏览器打开 **`http://127.0.0.1:8786`** 即可使用（全离线可运行；如需开启 DeepSeek 多轮对话微调，点击右上角 **`API`** 按钮或复制 `.env.example` 为 `.env.local` 填入密钥即可）。

### Docker 一键部署
```bash
docker compose up -d
# 访问 http://127.0.0.1:8786
```

---

## 🧩 一键安装为 DeepSeek Harness (`dsh`) 插件

本仓库内置完整的 **DeepSeek Harness (`@deepseek-ai/dsh`) Cordis Sidecar Bundle**（`package.json` + `cordis.patch.yml` + `dsh/index.js` + `dsh/client.js`）：

```bash
# 直接从 GitHub 一键安装
dsh plugin --profile web add github:AstroUpLab/dsh-satdesign-studio

# 或发布 npm 后一键安装
dsh plugin --profile web add dsh-satdesign-studio
```

安装后插件会自动托管拉起零依赖 Python 求解后端，在 DSH Web 界面中以 **`/?embed=dsh` 纯工作台模式** 无缝嵌入 3D WebGL 视口与深度仿真面板（自动隐藏独立聊天框，直接复用 DSH 主对话框），并向 DSH Agent 注册 5 个原生工程工具：
- `satdesign_generate`：自然语言 / 结构化参数生成完整小卫星方案
- `satdesign_modify`：增量微调轨道/寿命/太阳活动、替换 COTS 单机、3D 挪动并锁定零件
- `satdesign_trade_study`：自动并行跑 3 条降重 / 降本 / 热控优化权衡路径并输出定量对比表
- `satdesign_inspect`：查询 MBSE RTM、24h EOL SOC、姿控机动、ICD 冲突与真实型号对标
- `satdesign_export`：导出所见即所得 `STEP AP214`、`STL`、`CalculiX .inp`、`CCSDS .oem`、`BOM .csv` 与总体方案书 `.md`

---

## 🔬 核心功能与权威物理依据

- **多学科耦合 MDO 求解（[mdo.py](satdesign/mdo.py)）**：质量-能源-链路-阻力-推进剂-成本迭代收敛；**ITU-R P.618** 分频段雨衰（Ka 频段 `6.8 dB` / X 频段 `2.2 dB`）；**NASA MSIS-00** 太阳活动 `F10.7`（低/中/高）大气密度缩放；GaAs 太阳翼高温折减与按瓦（`$/W`）商业报价。
- **ECSS / Gilmore 两级热物理与 WebGL 连续云图（[thermal.py](satdesign/thermal.py) & [thermal_2d_fdm.py](satdesign/solvers/thermal_2d_fdm.py)）**：SMAD 近日/远日点外热流与 $\beta$ 角动态投影、ECSS-E-HB-31-01 螺栓法兰接触热导、铝蜂窝板 $k\cdot t = 0.267\text{ W/K}$、分舱辐射、太阳翼双面辐射平衡、冷工况生存加热片真实扣减电池电量；9 表面 `16×16` 2D-FDM 连续热场直接在 WebGL 片元着色器逐像素插值并绘制等温线。
- **24h EOL 运营时序 + 3×3 惯量姿控 + 逻辑 ICD 审查（[timeline.py](satdesign/timeline.py) & [icd.py](satdesign/icd.py)）**：60s 步长 24h 末期电池 SOC 与星上固存闭环；基于真实惯量张量校核 30° 敏捷侧摆与单轨干扰角动量；自动拦截 28V/12V 母线不匹配与 SpaceWire/CAN 数据总线冲突。
- **高精度轨道、Walker 真实过境与 2D 球面 RK4 再入弹道（[orbit_rk4.py](satdesign/solvers/orbit_rk4.py)、[constellation.py](satdesign/constellation.py)、[science_env.py](satdesign/science_env.py)）**：RK4（$J_2+J_3+J_4$+旋转大气阻力）；24h 数值 Walker 重访（相位因子 `F` 真生效 + 光学昼间过滤）；2D 球面地球 RK4 再入数值弹道（US76 大气 + Sutton-Graves 热流积分）与质量联动飞轮微振动。
- **所见即所得工程交付与本地持久化**：导出 STEP 完整包含 12 mm 铝蜂窝中隔板、4 根角框立柱、底部分离环与外挂返回舱；本地自动持久化对话与基线快照（A→B 对比），重启不丢状态。

---

## 📊 真实在轨型号盲测对标（不粉饰误差）

仅输入公开任务指标进行盲测（`GET /api/benchmarks`），诚实展示 Phase 0/A 估算误差：

| 真实在轨型号 | 任务类别 | 公开湿重 | MDO 盲测 | 误差 | 结论 (≤ ±20%) |
| :--- | :--- | :---: | :---: | :---: | :---: |
| **Capella Whitney** | 商业 X 波段微纳 SAR | 107.0 kg | **107.5 kg** | `+0.5%` | `PASS` |
| **ICEYE-X 系列** | 轻量化 X 波段 SAR | 92.0 kg | **107.4 kg** | `+16.8%` | `PASS` |
| **SkySat-C (Planet)** | 0.65m 高分光学遥感 | 110.0 kg | **81.2 kg** | `-26.1%` | `WARN` *(内置目录光学载荷偏轻)* |
| **Varda W-1** | 太空制药返回式卫星 | 140.0 kg | **95.3 kg** | `-31.9%` | `WARN` *(内置目录返回舱偏小)* |

*4 颗盲测星平均绝对湿重误差：**18.8%**（处于 Phase 0/A 概念阶段 ±20% 目标区间内）。*

---

## ⚠️ 诚实边界声明（Phase 0/A）

本工具定位于 **Phase 0 / 早期 Phase A 总体概念论证、快速构型权衡与商业竞标摸底**，**不可替代** Phase B/C 详设审定软件（Thermal Desktop / ESATAN-TMS / Nastran / Ansys / STK / Geant4）：
- **结构模态**：1D 6 站 Timoshenko 悬臂梁估算（±15–20%），未含蜂窝板局部鼓膜模态、扭转与细化随机振动；
- **热控网络**：ECSS/Gilmore 集总网络 + 弱耦合 16×16 表面 2D-FDM（±10°C 概念不确定度），未含三维蒙特卡洛自遮挡角系数、两相热管与光机热变形（STOP）；
- **空间辐射**：256 射线经验剂量曲线摸底（非 NASA AE9/AP9，未含 SEU/SPE）。

---

## 🧪 运行单元测试

```bash
SATDESIGN_DISABLE_LLM=1 python3 -m unittest discover -s tests -v
# Ran 17 tests -> OK
```
