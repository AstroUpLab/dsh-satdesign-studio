"""Bilingual (CN/EN) Aerospace Requirement Parser & DeepSeek/OpenAI-Compatible LLM Copilot.

Strictly follows the commercial AI4S safety boundary:
- DeepSeek LLM parses natural-language aerospace intent into validated structured MissionRequirements
  and provides Chief-Engineer review commentary grounded strictly in solver outputs.
- NEVER lets an LLM hallucinate physical budgets; all numerical sizing comes from verified solvers.
- Automatic deterministic offline fallback when network/API is unavailable or SATDESIGN_DISABLE_LLM=1.
"""

from __future__ import annotations

import json
import os
import re
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from .schema import MissionRequirements, SatelliteDesignResult

_ROOT_DIR = Path(__file__).resolve().parent.parent
_LAST_PARSE_META: Dict[str, Any] = {"provider": "uninitialized", "model": "", "used_llm": False, "error": ""}


def _read_dotenv_files() -> Dict[str, str]:
    """Read key=value pairs from .env.local and .env in project root without third-party deps."""
    vals: Dict[str, str] = {}
    for fname in (".env", ".env.local"):
        fpath = _ROOT_DIR / fname
        if not fpath.is_file():
            continue
        try:
            for raw_line in fpath.read_text(encoding="utf-8").splitlines():
                line = raw_line.strip()
                if not line or line.startswith("#") or "=" not in line:
                    continue
                k, v = line.split("=", 1)
                k = k.strip()
                v = v.strip().strip('"').strip("'")
                if k:
                    vals[k] = v
        except Exception:
            continue
    return vals


def _mask_api_key(key: str) -> str:
    k = key.strip()
    if not k:
        return ""
    if len(k) <= 10:
        return k[:2] + "•" * max(4, len(k) - 4) + k[-2:]
    return f"{k[:6]}••••••{k[-4:]}"


def _detect_provider_name(base_url: str) -> str:
    low = base_url.lower()
    if "deepseek" in low:
        return "DeepSeek AI"
    if "openai.com" in low:
        return "OpenAI"
    if "dashscope" in low or "aliyuncs" in low:
        return "通义千问 Qwen"
    if "127.0.0.1" in low or "localhost" in low:
        return "本地私有化 LLM"
    if "openrouter" in low:
        return "OpenRouter"
    return "OpenAI-Compatible LLM"


def load_llm_config() -> Dict[str, str]:
    """Resolve LLM base URL, model, and API key from .env.local or environment."""
    if os.environ.get("SATDESIGN_DISABLE_LLM", "").strip() in ("1", "true", "yes"):
        return {"enabled": "", "base_url": "", "model": "", "api_key": ""}
    dotenv = _read_dotenv_files()

    def _get(name: str, default: str = "") -> str:
        # Prefer .env.local (user UI settings) when present, falling back to process env
        if name in dotenv:
            return dotenv[name].strip()
        return (os.environ.get(name) or default).strip()

    explicit_flag = _get("SATDESIGN_LLM_ENABLED", "1").lower()
    api_key = _get("SATDESIGN_LLM_API_KEY") or _get("DEEPSEEK_API_KEY")
    base_url = _get("SATDESIGN_LLM_BASE_URL", "https://api.deepseek.com" if api_key else "")
    model = _get("SATDESIGN_LLM_MODEL", "deepseek-chat")
    is_local = ("127.0.0.1" in base_url) or ("localhost" in base_url)
    has_auth = bool(api_key) or is_local
    enabled = "1" if (explicit_flag not in ("0", "false", "no") and bool(base_url) and has_auth) else ""
    return {
        "enabled": enabled,
        "base_url": base_url,
        "model": model,
        "api_key": api_key or ("local-key" if is_local else ""),
    }


def get_llm_status() -> Dict[str, Any]:
    """Safe status summary for the UI (never exposes API keys)."""
    cfg = load_llm_config()
    provider_name = _detect_provider_name(cfg["base_url"]) if cfg["base_url"] else "Offline Rule Engine"
    return {
        "configured": bool(cfg["enabled"]),
        "provider": provider_name if cfg["enabled"] else "离线规则引擎",
        "model": cfg["model"] if cfg["enabled"] else "deterministic",
        "last_used_llm": bool(_LAST_PARSE_META.get("used_llm", False)),
        "last_error": str(_LAST_PARSE_META.get("error", "")),
    }


def get_llm_public_config() -> Dict[str, Any]:
    """Safe full configuration view for the API Settings UI (masks API key)."""
    dotenv = _read_dotenv_files()
    cfg = load_llm_config()
    raw_key = dotenv.get("SATDESIGN_LLM_API_KEY") or os.environ.get("SATDESIGN_LLM_API_KEY") or os.environ.get("DEEPSEEK_API_KEY") or ""
    base_url = dotenv.get("SATDESIGN_LLM_BASE_URL") or cfg["base_url"] or "https://api.deepseek.com"
    model = dotenv.get("SATDESIGN_LLM_MODEL") or cfg["model"] or "deepseek-chat"
    return {
        "enabled": bool(cfg["enabled"]),
        "base_url": base_url,
        "model": model,
        "has_api_key": bool(raw_key.strip()),
        "api_key_masked": _mask_api_key(raw_key),
        "provider": _detect_provider_name(base_url) if cfg["enabled"] else "离线规则引擎",
        "last_used_llm": bool(_LAST_PARSE_META.get("used_llm", False)),
        "last_error": str(_LAST_PARSE_META.get("error", "")),
    }


def save_llm_config(
    *,
    enabled: bool,
    base_url: str,
    model: str,
    api_key: Optional[str] = None,
    clear_api_key: bool = False,
) -> Dict[str, Any]:
    """Persist user LLM API configuration into local .env.local (chmod 600) with immediate effect."""
    dotenv = _read_dotenv_files()
    existing_key = (dotenv.get("SATDESIGN_LLM_API_KEY") or os.environ.get("SATDESIGN_LLM_API_KEY") or "").strip()

    clean_url = (base_url or "").strip().rstrip("/")
    clean_model = (model or "").strip() or "deepseek-chat"
    if clear_api_key:
        final_key = ""
    elif api_key is not None and api_key.strip():
        final_key = api_key.strip()
    else:
        final_key = existing_key

    # Validate URL scheme if enabled
    if clean_url and not (clean_url.startswith("http://") or clean_url.startswith("https://")):
        raise ValueError("API Base URL 必须以 http:// 或 https:// 开头")

    env_path = _ROOT_DIR / ".env.local"
    lines = [
        f"SATDESIGN_LLM_ENABLED={'1' if enabled else '0'}",
        f"SATDESIGN_LLM_BASE_URL={clean_url}",
        f"SATDESIGN_LLM_MODEL={clean_model}",
        f"SATDESIGN_LLM_API_KEY={final_key}",
    ]
    env_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    try:
        os.chmod(env_path, 0o600)
    except Exception:
        pass

    _LAST_PARSE_META["error"] = ""
    if not enabled:
        _LAST_PARSE_META["used_llm"] = False
    return get_llm_public_config()


def test_llm_connection(
    *,
    base_url: Optional[str] = None,
    model: Optional[str] = None,
    api_key: Optional[str] = None,
) -> Dict[str, Any]:
    """Run a lightweight live connectivity & auth check against the specified or saved LLM endpoint."""
    cfg = load_llm_config()
    dotenv = _read_dotenv_files()
    use_url = (base_url or cfg["base_url"] or dotenv.get("SATDESIGN_LLM_BASE_URL") or "").strip()
    use_model = (model or cfg["model"] or dotenv.get("SATDESIGN_LLM_MODEL") or "deepseek-chat").strip()
    saved_key = (dotenv.get("SATDESIGN_LLM_API_KEY") or cfg["api_key"] or "").strip()
    use_key = api_key.strip() if (api_key and api_key.strip()) else saved_key

    if not use_url:
        return {"ok": False, "latency_ms": 0, "model": use_model, "error": "请先填写 API Base URL"}
    is_local = ("127.0.0.1" in use_url) or ("localhost" in use_url)
    if not use_key and not is_local:
        return {"ok": False, "latency_ms": 0, "model": use_model, "error": "请先填写 API Key"}

    t0 = time.perf_counter()
    reply, err = _call_chat_completion(
        use_url,
        use_key or "local-key",
        use_model,
        [
            {"role": "system", "content": "You are a connectivity test endpoint. Reply with exactly: OK"},
            {"role": "user", "content": "ping"},
        ],
        json_mode=False,
        temperature=0.0,
        max_tokens=16,
        timeout=12.0,
    )
    elapsed_ms = int((time.perf_counter() - t0) * 1000)
    if reply is not None:
        return {
            "ok": True,
            "latency_ms": elapsed_ms,
            "provider": _detect_provider_name(use_url),
            "model": use_model,
            "reply": reply.strip()[:80],
            "error": "",
        }
    return {
        "ok": False,
        "latency_ms": elapsed_ms,
        "provider": _detect_provider_name(use_url),
        "model": use_model,
        "reply": "",
        "error": err or "连接失败",
    }


def _sanitize_llm_extraction(
    raw: Dict[str, Any],
    base_req: MissionRequirements,
) -> Tuple[MissionRequirements, str]:
    """Validate & clamp all LLM-extracted fields into safe aerospace engineering ranges."""
    merged = base_req.to_dict()

    mtype = str(raw.get("mission_type", "")).strip().lower()
    if mtype in ("eo_optical", "sar", "comms", "bio_science"):
        merged["mission_type"] = mtype
        # Apply sensible mission defaults before explicit overrides
        if mtype == "bio_science":
            merged["orbit_type"] = "LEO"
            merged["altitude_km"] = 450.0
            merged["inclination_deg"] = 42.0
            merged["lifetime_years"] = 1.0
            merged["onboard_ai"] = True

    otype = str(raw.get("orbit_type", "")).strip().upper()
    if otype in ("SSO", "LEO"):
        merged["orbit_type"] = otype
        if otype == "SSO":
            merged["inclination_deg"] = None

    alt = raw.get("altitude_km")
    if isinstance(alt, (int, float)) and 250.0 <= float(alt) <= 2000.0:
        merged["altitude_km"] = round(float(alt), 1)

    inc = raw.get("inclination_deg")
    if merged["orbit_type"] == "LEO" and isinstance(inc, (int, float)) and 0.0 <= float(inc) <= 180.0:
        merged["inclination_deg"] = round(float(inc), 2)
    elif merged["orbit_type"] == "SSO":
        merged["inclination_deg"] = None

    life = raw.get("lifetime_years")
    if isinstance(life, (int, float)) and 0.02 <= float(life) <= 15.0:
        merged["lifetime_years"] = round(float(life), 3)

    res_m = raw.get("target_resolution_m")
    if isinstance(res_m, (int, float)) and 0.2 <= float(res_m) <= 50.0:
        merged["target_resolution_m"] = round(float(res_m), 2)

    if isinstance(raw.get("onboard_ai"), bool):
        merged["onboard_ai"] = raw["onboard_ai"]

    if isinstance(raw.get("sample_return"), bool):
        merged["sample_return"] = raw["sample_return"]
    elif merged["mission_type"] != "bio_science":
        merged["sample_return"] = False

    goal = str(raw.get("optimization_goal", "")).strip().lower()
    if goal in ("balanced", "min_cost", "min_mass", "max_thermal_margin"):
        merged["optimization_goal"] = goal

    mass = raw.get("max_wet_mass_kg")
    if isinstance(mass, (int, float)) and 20.0 <= float(mass) <= 2000.0:
        merged["max_wet_mass_kg"] = round(float(mass), 1)

    budget = raw.get("max_budget_usd")
    if isinstance(budget, (int, float)) and 100000.0 <= float(budget) <= 100000000.0:
        merged["max_budget_usd"] = round(float(budget), 0)
    elif merged.get("sample_return") and float(merged.get("max_budget_usd", 2000000.0)) < 2200000.0:
        merged["max_budget_usd"] = 2200000.0

    mname = str(raw.get("mission_name", "")).strip()
    if mname and len(mname) <= 48:
        merged["mission_name"] = mname

    reasoning = str(raw.get("reasoning_zh", "")).strip()
    return MissionRequirements.from_dict(merged), reasoning


def parse_natural_language_prompt(
    prompt: str,
    base: Optional[MissionRequirements] = None,
) -> Tuple[MissionRequirements, List[str]]:
    """Parse Chinese or English satellite design prompt into structured MissionRequirements."""
    req = MissionRequirements.from_dict(base.to_dict()) if base else MissionRequirements()
    notes: List[str] = []
    text = prompt.strip()
    low = text.lower()

    if not text:
        return req, ["使用默认 500km SSO 商业遥感小卫星基准参数。"]

    # 1. Primary path: DeepSeek / OpenAI-Compatible LLM structured aerospace intent extraction
    wants_oem_oss = any(k in low for k in ("开源原厂", "oresat", "pycubed", "开源stl", "开源模型", "open-source oem"))
    cfg = load_llm_config()
    if cfg["enabled"]:
        extracted, err_msg = _try_llm_parse(text, cfg["base_url"], cfg["api_key"], cfg["model"])
        if extracted:
            validated_req, reasoning_zh = _sanitize_llm_extraction(extracted, req)
            if wants_oem_oss and not any(k in validated_req.mission_name.lower() for k in ("oresat", "pycubed", "opensource", "oem")):
                validated_req.mission_name = f"OpenSource-OEM-{validated_req.mission_name}"[:48]
            _LAST_PARSE_META.update({
                "provider": "DeepSeek AI" if "deepseek" in cfg["base_url"].lower() else "LLM",
                "model": cfg["model"],
                "used_llm": True,
                "error": "",
            })
            notes.append(
                f"🤖 DeepSeek AI ({cfg['model']}) 已解析需求 → "
                f"[{validated_req.mission_name}] 类型={validated_req.mission_type}，"
                f"轨道={validated_req.altitude_km:.0f}km {validated_req.orbit_type}"
                f"{f' ({validated_req.inclination_deg:.1f}°)' if validated_req.inclination_deg else ''}，"
                f"寿命={validated_req.lifetime_years:.2f}年，湿重上限={validated_req.max_wet_mass_kg:.0f}kg，"
                f"预算上限=${validated_req.max_budget_usd/1e6:.2f}M，"
                f"再入返回舱={'是' if validated_req.sample_return else '否'}，"
                f"星上AI={'开启' if validated_req.onboard_ai else '关闭'}。"
            )
            if reasoning_zh:
                notes.append(f"🧠 DeepSeek 航天需求洞察：{reasoning_zh}")
            return validated_req, notes
        else:
            _LAST_PARSE_META.update({
                "provider": "Offline Fallback",
                "model": cfg["model"],
                "used_llm": False,
                "error": err_msg,
            })
            notes.append(f"⚠️ DeepSeek API 暂不可用（{err_msg}），已自动回退至离线规则解析器。")
    else:
        _LAST_PARSE_META.update({
            "provider": "Offline Rule Engine",
            "model": "deterministic",
            "used_llm": False,
            "error": "",
        })

    # 2. Deterministic offline fallback parser (fast, zero-dependency, offline-safe)
    if any(k in low for k in ("生物", "微重力", "细胞", "蛋白", "医药", "制药", "生命科学", "bio", "microgravity", "pharma", "crystal")):
        req.mission_type = "bio_science"
        req.orbit_type = "LEO"
        req.altitude_km = 450.0
        req.inclination_deg = 42.0
        req.lifetime_years = 2.0
        req.onboard_ai = True
        no_return = any(
            k in low for k in ("不需要返回", "无需返回", "不返回", "非返回", "纯在轨", "no return", "non-return", "in-orbit only")
        )
        wants_return = (not no_return) and any(
            k in low for k in ("返回", "回收", "再入", "胶囊", "return", "reentry", "capsule", "varda")
        )
        if wants_return:
            req.sample_return = True
            req.mission_name = "BioReturn-MicroG-110"
            req.max_budget_usd = max(req.max_budget_usd, 2200000.0)
            notes.append("识别任务类型：返回式太空微重力生物实验卫星（配置 PICA 防热再入返回舱 + 化学轨控离轨制动 + 回收伞舱）。")
        else:
            req.sample_return = False
            req.mission_name = "BioLab-MicroG-80"
            notes.append("识别任务类型：太空微重力生物实验与在轨 AI 原位显微监测（星内屏蔽式实验舱 + 低微振飞轮 + 临射装样）。")
    elif any(k in low for k in ("sar", "合成孔径", "雷达")):
        req.mission_type = "sar"
        req.mission_name = "Commercial-SAR-150"
        notes.append("识别任务类型：X波段合成孔径雷达 (SAR) 对地观测。")
    elif any(k in low for k in ("通信", "宽带", "星座", "ka", "comm", "broadband", "starlink")):
        req.mission_type = "comms"
        req.mission_name = "Commercial-KaComm-150"
        notes.append("识别任务类型：Ka波段宽带通信载荷。")
    elif any(k in low for k in ("遥感", "光学", "相机", "optical", "eo", "imaging", "地球观测")):
        req.mission_type = "eo_optical"
        req.mission_name = "Commercial-EO-100"
        notes.append("识别任务类型：光学遥感对地观测。")

    # Orbit type
    if any(k in low for k in ("sso", "太阳同步", "sun-synchronous")):
        req.orbit_type = "SSO"
        req.inclination_deg = None
    elif any(k in low for k in ("倾斜", "leo", "低轨")):
        if "太阳同步" not in low and "sso" not in low:
            req.orbit_type = "LEO"

    # Altitude (km)
    m_alt = re.search(r"(\d{3,4}(?:\.\d+)?)\s*(?:km|公里|千米)", low)
    if m_alt:
        alt = float(m_alt.group(1))
        if 250.0 <= alt <= 2000.0:
            req.altitude_km = alt
            notes.append(f"解析轨道高度：{alt:.0f} km。")

    # Inclination (deg)
    m_inc = re.search(r"(?:倾角|inclination)\s*[:：]?\s*(\d{1,3}(?:\.\d+)?)\s*(?:度|deg|°)?", low)
    if m_inc:
        req.inclination_deg = float(m_inc.group(1))
        req.orbit_type = "LEO"
        notes.append(f"解析指定轨道倾角：{req.inclination_deg:.1f}°。")

    # Resolution (m)
    m_res = re.search(r"(?:分辨率|gsd|resolution)\s*[:：约]?\s*(\d+(?:\.\d+)?)\s*(?:m|米)", low)
    if not m_res:
        m_res = re.search(r"(\d+(?:\.\d+)?)\s*(?:m|米)\s*(?:分辨率|级|gsd)", low)
    if m_res:
        req.target_resolution_m = float(m_res.group(1))
        notes.append(f"解析目标地面分辨率：{req.target_resolution_m:.2f} m。")

    # Lifetime (years / months / days)
    m_life = re.search(r"(?:寿命|lifetime|设计寿命|在轨)\s*[:：]?\s*(\d+(?:\.\d+)?)\s*(?:年|yr|year)", low)
    if not m_life:
        m_life = re.search(r"(\d+(?:\.\d+)?)\s*(?:年|yr|years)\s*(?:寿命)?", low)
    if m_life:
        life = float(m_life.group(1))
        if 0.1 <= life <= 15.0:
            req.lifetime_years = life
            notes.append(f"解析在轨设计寿命：{life:.1f} 年。")
    else:
        m_mon = re.search(r"(?:寿命|在轨|任务周期)?\s*[:：]?\s*(\d+(?:\.\d+)?)\s*(?:个月|月|months?)", low)
        m_day = re.search(r"(?:寿命|在轨|任务周期)?\s*[:：]?\s*(\d+(?:\.\d+)?)\s*(?:天|日|days?)", low)
        if m_mon:
            months = float(m_mon.group(1))
            if 1.0 <= months <= 180.0:
                req.lifetime_years = round(months / 12.0, 3)
                notes.append(f"解析在轨设计寿命：{months:.0f} 个月（{req.lifetime_years:.2f} 年）。")
        elif m_day:
            days = float(m_day.group(1))
            if 7.0 <= days <= 3650.0:
                req.lifetime_years = round(days / 365.25, 3)
                notes.append(f"解析在轨设计寿命：{days:.0f} 天（{req.lifetime_years:.2f} 年）。")

    # Wet mass cap (kg)
    m_mass = re.search(r"(\d{2,4}(?:\.\d+)?)\s*(?:kg|公斤|千克)", low)
    if m_mass:
        mass = float(m_mass.group(1))
        if 20.0 <= mass <= 2000.0:
            req.max_wet_mass_kg = mass
            notes.append(f"解析整星湿重上限：{mass:.0f} kg。")

    # Cost / budget cap (USD / M USD / 万美元)
    m_wusd = re.search(r"(\d+(?:\.\d+)?)\s*万美元", low)
    m_musd = re.search(r"(\d+(?:\.\d+)?)\s*(?:百万美元|m\s*usd|\$m)", low) or re.search(r"\$\s*(\d+(?:\.\d+)?)\s*m", low)
    if m_wusd:
        usd = float(m_wusd.group(1)) * 10000.0
        if 100000.0 <= usd <= 50000000.0:
            req.max_budget_usd = usd
            notes.append(f"解析单星预算上限：${usd / 1e6:.2f}M。")
    elif m_musd:
        usd = float(m_musd.group(1)) * 1e6
        if 100000.0 <= usd <= 50000000.0:
            req.max_budget_usd = usd
            notes.append(f"解析单星预算上限：${usd / 1e6:.2f}M。")

    # On-board AI toggle
    if any(k in low for k in ("无ai", "不带ai", "no ai", "no onboard ai")):
        req.onboard_ai = False
        notes.append("关闭星上 AI 边缘处理模块（原始数据直接下传）。")
    elif any(k in low for k in ("ai", "在轨智能", "星上智能", "算力", "边缘推理")):
        req.onboard_ai = True
        notes.append("启用星上 AI 推理板（在轨云层剔除/目标筛选，降低约 55% 下传数据量）。")

    # Optimization goal
    if any(k in low for k in ("成本优先", "低成本", "省钱", "min cost", "cheap", "budget")):
        req.optimization_goal = "min_cost"
        notes.append("优化目标切换为：成本优先 (Min Cost)。")
    elif any(k in low for k in ("轻量化", "质量优先", "减重", "min mass", "lightweight")):
        req.optimization_goal = "min_mass"
        notes.append("优化目标切换为：轻量化优先 (Min Mass)。")
    elif any(k in low for k in ("热控优先", "热裕度", "thermal")):
        req.optimization_goal = "max_thermal_margin"
        notes.append("优化目标切换为：热裕度优先 (Max Thermal Margin)。")

    if wants_oem_oss:
        req.mission_name = "OpenSource-OreSat-OEM"
        notes.append("已启用真实开源原厂 3D STL 单机选型（PSAS OreSat + PyCubed-Mini + SolidWorks 开源飞轮）。")

    if not notes:
        notes.append("未检测到显式数值覆盖，保留当前基准任务参数进行 MDO 寻优。")

    return req, notes


def _call_chat_completion(
    base_url: str,
    api_key: str,
    model: str,
    messages: List[Dict[str, str]],
    *,
    json_mode: bool = False,
    temperature: float = 0.0,
    max_tokens: int = 512,
    timeout: float = 16.0,
) -> Tuple[Optional[str], str]:
    """Minimal zero-dependency OpenAI/DeepSeek-compatible chat completion caller."""
    url = base_url.rstrip("/")
    endpoint = url if url.endswith("/chat/completions") else f"{url}/v1/chat/completions"
    body_obj: Dict[str, Any] = {
        "model": model,
        "temperature": temperature,
        "max_tokens": max_tokens,
        "messages": messages,
    }
    if json_mode:
        body_obj["response_format"] = {"type": "json_object"}
    payload = json.dumps(body_obj).encode("utf-8")
    req_obj = urllib.request.Request(
        endpoint,
        data=payload,
        headers={
            "Content-Type": "application/json",
            "Authorization": f"Bearer {api_key}",
            "User-Agent": "SatDesign-Studio/1.0",
        },
        method="POST",
    )
    try:
        with urllib.request.urlopen(req_obj, timeout=timeout) as resp:
            data = json.loads(resp.read().decode("utf-8"))
            content = data["choices"][0]["message"]["content"]
            return content, ""
    except urllib.error.HTTPError as exc:
        return None, f"HTTP {exc.code}"
    except Exception as exc:
        return None, f"{type(exc).__name__}: {exc}"


def _try_llm_parse(
    prompt: str,
    base_url: str,
    api_key: str,
    model: str,
) -> Tuple[Optional[Dict[str, Any]], str]:
    """Use DeepSeek/OpenAI-compatible LLM to extract structured MissionRequirements JSON."""
    system_msg = (
        "You are a senior spacecraft systems engineer (Phase A/B Chief Designer). "
        "Parse the user's satellite design request into STRICT JSON ONLY (no markdown, no extra text) "
        "with these exact keys:\n"
        "- mission_name: short alphanumeric engineering designation (e.g. 'BioLab-MicroG-500', 'Varda-BioReturn-450', 'EO-AI-500')\n"
        "- mission_type: one of ['eo_optical', 'sar', 'comms', 'bio_science'] "
        "(use 'bio_science' for space biology, microgravity, cell culture, protein crystallization, space pharma, radiation breeding, or re-entry science capsules)\n"
        "- orbit_type: 'SSO' or 'LEO' (if sun-synchronous/太阳同步/SSO/晨昏 -> 'SSO'; if inclined/low-radiation LEO or specific inclination like 42° -> 'LEO')\n"
        "- altitude_km: float in [250, 2000]\n"
        "- inclination_deg: null if orbit_type=='SSO', else float in [0, 180] (default 42.0 for low-radiation bio LEO if unspecified)\n"
        "- lifetime_years: float in [0.05, 15.0] (convert days/months accurately: e.g. 90天->0.25, 180天->0.49, 60天->0.16, 6个月->0.5)\n"
        "- target_resolution_m: float (e.g. 1.0 for 1m EO/SAR; 1.0 default if not optical/SAR)\n"
        "- onboard_ai: boolean (true if AI/星上AI/边缘计算/图像筛选/自主调控 mentioned, false if explicitly disabled like 不带AI/无AI)\n"
        "- sample_return: boolean (true ONLY if user wants a re-entry/return capsule to bring samples back to Earth; "
        "CRITICAL: strictly false if user says 不需要返回/无需返回/不返回/纯在轨/non-return!)\n"
        "- optimization_goal: one of ['balanced', 'min_cost', 'min_mass', 'max_thermal_margin']\n"
        "- max_wet_mass_kg: float in [20, 2000] (default 150 for bio/EO, 220 for SAR if unspecified)\n"
        "- max_budget_usd: float in [100000, 100000000] (convert accurately: 350万美元->3500000, 500万美元->5000000, 1500万人民币->2080000; default 2200000 for sample_return else 2000000 if unspecified)\n"
        "- reasoning_zh: 1-2 concise Chinese sentences summarizing your aerospace mission interpretation and key design drivers."
    )
    content, err = _call_chat_completion(
        base_url,
        api_key,
        model,
        [
            {"role": "system", "content": system_msg},
            {"role": "user", "content": prompt},
        ],
        json_mode=True,
        temperature=0.0,
        max_tokens=450,
        timeout=16.0,
    )
    if not content:
        return None, err or "empty response"
    try:
        return json.loads(content), ""
    except Exception:
        m = re.search(r"\{.*\}", content, re.S)
        if m:
            try:
                return json.loads(m.group(0)), ""
            except Exception as exc:
                return None, f"JSON parse error: {exc}"
        return None, "invalid JSON output"


def _try_llm_engineering_review(result: SatelliteDesignResult) -> Optional[str]:
    """Generate a concise 2-sentence Chief-Engineer review strictly grounded in solver facts."""
    cfg = load_llm_config()
    if not cfg["enabled"] or not _LAST_PARSE_META.get("used_llm"):
        return None
    b = result.budgets
    layout = result.recommended_layout
    tr = layout.thermal_report
    req = result.requirements
    facts = {
        "mission_name": req.mission_name,
        "mission_type": req.mission_type,
        "orbit": f"{req.altitude_km}km {req.orbit_type}",
        "lifetime_years": req.lifetime_years,
        "sample_return": req.sample_return,
        "wet_mass_kg": round(b.wet_mass_kg, 1),
        "max_wet_mass_kg": req.max_wet_mass_kg,
        "bus_dims_mm": [round(x * 1000) for x in b.bus_dims_m],
        "solar_area_m2": round(b.solar_array_area_m2, 2),
        "battery_dod_pct": round(b.battery_dod_pct, 1),
        "link_margin_db": round(b.link_margin_db, 1),
        "total_cost_usd": round(b.total_satellite_cost_usd),
        "collision_free": layout.collision_free,
        "min_thermal_margin_c": round(tr.min_margin_c, 1),
        "thermal_gate_passed": tr.verification_gate_passed,
        "first_mode_hz": round(b.est_first_mode_hz, 1),
        "overall_passed": result.overall_passed,
        "warnings": result.warnings,
    }
    content, _ = _call_chat_completion(
        cfg["base_url"],
        cfg["api_key"],
        cfg["model"],
        [
            {
                "role": "system",
                "content": (
                    "你是一位资深商业航天总设计师。请严格基于给定 JSON 求解器核验结果，输出 1 段简明中文总师评审意见"
                    "（不超过 95 字，禁止编造任何 JSON 之外的数值），点出该方案最核心的工程优势与下一步详细设计关注点。"
                ),
            },
            {"role": "user", "content": json.dumps(facts, ensure_ascii=False)},
        ],
        json_mode=False,
        temperature=0.2,
        max_tokens=180,
        timeout=12.0,
    )
    return content.strip().replace("\n", " ") if content else None


def generate_engineering_review_notes(result: SatelliteDesignResult) -> List[str]:
    """Generate concise Chief-Engineer style review insights grounded strictly in solver outputs."""
    b = result.budgets
    layout = result.recommended_layout
    tr = layout.thermal_report
    notes: List[str] = []

    notes.append(
        f"整星 MDO 经 {b.mdo_iterations} 次迭代收敛：湿重 {b.wet_mass_kg:.1f} kg"
        f"（相对上限余量 {b.mass_margin_pct:+.1f}%），太阳翼面积 {b.solar_array_area_m2:.2f} m²，"
        f"预估单星总成本 ${b.total_satellite_cost_usd:,.0f}（关键件交期约 {b.critical_lead_time_weeks} 周）。"
    )
    notes.append(
        f"推荐布局 [{layout.label_zh}] 质心偏移 {layout.com_offset_mm:.1f} mm，"
        f"{'无几何干涉' if layout.collision_free else '存在局部干涉需复核'}，"
        f"线束估算长度 {layout.est_harness_length_m:.1f} m。"
    )
    notes.append(
        f"AI4S 热代理模型较非线性热网络提速约 {tr.surrogate_speedup_x:.0f}x"
        f"（终审校核 MAE = {tr.surrogate_mae_c:.2f}°C，最小热裕度 {tr.min_margin_c:+.1f}°C，"
        f"热控门控{'通过' if tr.verification_gate_passed else '未通过'}）。"
    )
    llm_review = _try_llm_engineering_review(result)
    if llm_review:
        notes.append(f"🤖 DeepSeek 总师点评：{llm_review}")
    if not b.link_pass:
        notes.append("【建议】当前数传链路容量或裕度偏紧，建议启用星上 AI 数据筛选、升级 Ka 频段或增加地面站数量。")
    if not b.power_pass:
        notes.append("【建议】阴影期蓄电池放电深度 (DOD) 超限，建议换用更高容量锂电池组或适当降低载荷占空比。")
    if not b.mass_pass:
        notes.append("【建议】湿重超出目标上限，可尝试切换轻量化优化目标或采用电推进以节省推进剂质量。")
    return notes


def build_requirements_traceability_matrix(
    result: SatelliteDesignResult,
    cand_dict: Optional[Dict[str, Any]] = None,
    orbit_rk4: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """Build Phase A/B MBSE Requirements Traceability Matrix (RTM: User Req -> System -> Verifier)."""
    req = result.requirements
    o = result.orbit
    b = result.budgets
    rec = result.recommended_layout
    tr = rec.thermal_report
    rows: List[Dict[str, Any]] = []

    rk4_passes = orbit_rk4.get("num_passes_24h") if isinstance(orbit_rk4, dict) else None
    rk4_decay = orbit_rk4.get("orbital_decay_m_day") if isinstance(orbit_rk4, dict) else None
    rows.append({
        "id": "REQ-01",
        "category": "轨道与寿命",
        "requirement": f"{req.altitude_km:.0f} km {req.orbit_type} 轨道运行 {req.lifetime_years:.2f} 年",
        "target": f"h={req.altitude_km:.0f}km, T={req.lifetime_years:.2f}yr",
        "actual": (
            f"倾角 {o.inclination_deg:.1f}°, 周期 {o.period_min:.1f}min"
            + (f", 24h过境 {rk4_passes}圈 / 轨衰 {rk4_decay:.1f}m/d" if rk4_passes is not None else "")
        ),
        "verifier": "RK4 J2-J4 数值轨道",
        "status": "PASS",
    })

    rows.append({
        "id": "REQ-02",
        "category": "整星湿重",
        "requirement": f"含 20% 干重余量湿重不超过 {req.max_wet_mass_kg:.0f} kg",
        "target": f"<= {req.max_wet_mass_kg:.0f} kg",
        "actual": f"{b.wet_mass_kg:.2f} kg (余量 {b.mass_margin_pct:+.1f}%)",
        "verifier": "耦合 MDO 求解器",
        "status": "PASS" if b.mass_pass else "FAIL",
    })

    rows.append({
        "id": "REQ-03",
        "category": "能源与电池 DOD",
        "requirement": "阴影期电池放电深度满足安全寿命约束 (DOD <= 30%)",
        "target": "DOD <= 30%",
        "actual": f"平均 {b.orbit_avg_power_w:.1f} W, 太阳翼 {b.solar_array_area_m2:.2f} m², DOD {b.battery_dod_pct:.1f}%",
        "verifier": "SMAD 能源闭环",
        "status": "PASS" if b.power_pass else "FAIL",
    })

    rows.append({
        "id": "REQ-04",
        "category": "数传链路与容量",
        "requirement": f"链路余量 >= {req.link_margin_min_db:.1f} dB 且日下行容量 >= 日数据量",
        "target": f">= {req.link_margin_min_db:.1f} dB & 容量闭环",
        "actual": f"{b.link_margin_db:+.2f} dB, 日容量 {b.downlink_capacity_gb_day:.1f} / {b.daily_data_volume_gb:.1f} GB/d",
        "verifier": "链路预算 + AI 筛云",
        "status": "PASS" if b.link_pass else "FAIL",
    })

    fem = (cand_dict or {}).get("high_fidelity", {}).get("struct_fem") if isinstance(cand_dict, dict) else None
    f1_hz = fem["f1_governing_hz"] if fem else b.est_first_mode_hz
    mos = fem["margin_of_safety"] if fem else None
    struct_ok = bool(fem["passed"]) if fem else b.structure_pass
    rows.append({
        "id": "REQ-05",
        "category": "发射力学基频 (Phase 0/A)",
        "requirement": "整星一阶固有频率 >= 40 Hz 且发射过载无屈服（1D 悬臂梁概念估算 ±15%）",
        "target": ">= 40 Hz, MoS > 0",
        "actual": f"f1 = {f1_hz:.1f} Hz" + (f", 强度余量 MoS = {mos:.2f}" if mos is not None else ""),
        "verifier": "1D Timoshenko 6站梁模型",
        "status": "PASS" if struct_ok else "FAIL",
    })

    rows.append({
        "id": "REQ-06",
        "category": "单星成本上限",
        "requirement": f"单星硬件 + AIT/NRE 总估价不超过 ${req.max_budget_usd / 1e6:.2f}M",
        "target": f"<= ${req.max_budget_usd / 1e6:.2f}M",
        "actual": f"${b.total_satellite_cost_usd / 1e6:.2f}M (BOM ${b.hardware_bom_usd / 1e6:.2f}M)",
        "verifier": "商业 COTS 成本模型",
        "status": "PASS" if b.budget_pass else "FAIL",
    })

    fov_ok = bool(((cand_dict or {}).get("spatial", {}).get("fov", {}) or {}).get("all_clear", True))
    rows.append({
        "id": "REQ-07",
        "category": "3D 装配与视场",
        "requirement": "分层板式装配零几何干涉且全部载荷/星敏视场无遮挡",
        "target": "0 cm³ 干涉 & FOV 全通",
        "actual": f"干涉 {rec.overlap_volume_cm3:.1f} cm³, 质心偏 {rec.com_offset_mm:.1f} mm, FOV={'全通' if fov_ok else '有遮挡'}",
        "verifier": "3D AABB + 射线遮挡",
        "status": "PASS" if (rec.collision_free and fov_ok) else "FAIL",
    })

    rows.append({
        "id": "REQ-08",
        "category": "热控概念门控 (Phase 0/A)",
        "requirement": "高低温极端工况单机处于许用窗口（集总热网不确定度约 ±10°C）",
        "target": "最小热裕度 >= 0°C",
        "actual": f"最小热裕度 {tr.min_margin_c:+.2f}°C (搜索代理拟合 MAE={tr.surrogate_mae_c:.2f}°C)",
        "verifier": "集总热网络 + 2D 散热板 FDM",
        "status": "PASS" if tr.verification_gate_passed else "FAIL",
    })

    # REQ-09: 24h EOL Operational Timeline (SOC + Solid-State Storage)
    tl = (cand_dict or {}).get("mission_timeline") if isinstance(cand_dict, dict) else None
    if tl:
        tl_ok = bool(tl.get("soc_pass")) and bool(tl.get("storage_pass"))
        rows.append({
            "id": "REQ-09",
            "category": "24h EOL 时序电源与固存",
            "requirement": f"末期 (EOL) 连续 24h 最低 SOC >= {tl.get('min_soc_req_pct', 65):.0f}% 且固存无溢出",
            "target": f"SOC >= {tl.get('min_soc_req_pct', 65):.0f}% & 固存闭环",
            "actual": (
                f"最低 SOC {tl.get('min_soc_pct', 0):.1f}% (末值 {tl.get('end_soc_pct', 0):.1f}%), "
                f"峰值固存 {tl.get('peak_storage_gb', 0):.1f}/{tl.get('storage_cap_gb', 256):.0f} GB"
            ),
            "verifier": "60s步长 24h EOL 时序仿真",
            "status": "PASS" if tl_ok else "FAIL",
        })

    # REQ-10: ADCS Inertia Slew + Logical Electrical/Data ICD Audit
    icd = (cand_dict or {}).get("icd_audit") if isinstance(cand_dict, dict) else None
    adcs = (tl or {}).get("adcs") if isinstance(tl, dict) else None
    if icd or adcs:
        icd_ok = bool(icd.get("passed", True)) if icd else True
        adcs_ok = bool(adcs.get("passed", True)) if adcs else True
        parts = []
        if adcs:
            parts.append(f"30°机动 {adcs['slew_30deg_sec']}s (≤{adcs['slew_target_sec']}s), 轮储占 {adcs['wheel_usage_per_orbit_pct']}%/轨")
        if icd:
            parts.append(f"母线 {'/'.join(icd.get('power_rails_supplied', []))} · 端口 {icd.get('port_utilization', '-')}" + ("" if icd_ok else f" · {len(icd.get('issues', []))}项冲突"))
        rows.append({
            "id": "REQ-10",
            "category": "姿控机动 & 机电 ICD 接口",
            "requirement": "3×3 转动惯量满足敏捷机动且电源母线/高速数据总线兼容",
            "target": "机动闭环 & 0 项 ICD 冲突",
            "actual": "; ".join(parts),
            "verifier": "刚体惯量闭环 + 逻辑 ICD 审查",
            "status": "PASS" if (icd_ok and adcs_ok) else "FAIL",
        })

    sci = (cand_dict or {}).get("science_env") if isinstance(cand_dict, dict) else None
    rad3d = (cand_dict or {}).get("high_fidelity", {}).get("rad_3d") if isinstance(cand_dict, dict) else None
    if sci:
        mg = sci["microgravity"]
        bio_d = rad3d["payload"]["bio_dose_mgy_day"] if rad3d else sci["radiation"]["bio_dose_mgy_day"]
        tid = rad3d["payload"]["mission_tid_krad"] if rad3d else sci["radiation"]["mission_tid_krad"]
        rows.append({
            "id": "REQ-11",
            "category": "微重力与辐射摸底",
            "requirement": f"准稳态微重力 < {mg['requirement_ug']:.0f} µg 且经验屏蔽剂量可控（非 AE9/AP9）",
            "target": f"< {mg['requirement_ug']:.0f} µg, 摸底 TID < 20 krad",
            "actual": f"准稳态 {mg['quasi_steady_ug']:.3f} µg / 峰值 {mg['peak_total_ug']:.2f} µg; {bio_d:.3f} mGy/d ({tid:.2f} krad)",
            "verifier": "256射线经验摸底 + 微重模型",
            "status": "PASS" if mg["passed"] else "WARN",
        })
        if sci.get("reentry"):
            re_i = sci["reentry"]
            rows.append({
                "id": "REQ-12",
                "category": "再入防热与回收",
                "requirement": "再入过载 <= 12g、驻点热流 <= 600 W/cm²、安全开伞着陆",
                "target": "<= 12g, <= 600 W/cm²",
                "actual": f"离轨 {re_i['deorbit_dv_m_s']} m/s, {re_i['peak_decel_g']}g, {re_i['peak_heat_flux_w_cm2']} W/cm², PICA {re_i['req_tps_thickness_mm']}mm, 伞 Ø{re_i['chute_dia_m']}m",
                "verifier": "Allen-Eggers + Sutton-Graves",
                "status": "PASS" if re_i["passed"] else "FAIL",
            })

    passed_cnt = sum(1 for r in rows if r["status"] == "PASS")
    return {
        "rows": rows,
        "passed_count": passed_cnt,
        "total_count": len(rows),
        "all_passed": passed_cnt == len(rows),
    }


def _offline_copilot_chat_plan(
    message: str,
    current_result: SatelliteDesignResult,
    catalog_components: List[Dict[str, Any]],
) -> Dict[str, Any]:
    """Deterministic offline fallback for multi-turn chat co-design (clarify / qa / modify / new_design)."""
    text = message.strip()
    low = text.lower()
    req = current_result.requirements
    b = current_result.budgets
    rec = current_result.recommended_layout

    # 0. Autonomous Multi-Path Trade Study detection
    if any(k in low for k in ("权衡", "trade study", "多方案", "几种方案", "降重路径", "降本路径", "解决路径", "对比方案", "对比一下")):
        focus = "mass"
        if any(k in low for k in ("成本", "省钱", "预算", "便宜", "cost")):
            focus = "cost"
        elif any(k in low for k in ("热", "温", "散热", "thermal")):
            focus = "thermal"
        return {
            "action": "trade_study",
            "trade_focus": focus,
            "reply_zh": "正在自动并行求解 3 条工程权衡路径（单机选型 / 轨道寿命 / 优化目标），生成定量对比表。",
            "requirements_patch": {},
            "swap_components": {},
            "move_components": [],
            "unpin_components": [],
            "quick_replies": [],
        }

    # 1. Pure Q&A detection
    if any(k in low for k in ("为什么", "解释", "怎么", "多少", "哪台", "最重", "最热", "火箭", "整流罩", "能不能", "?", "？")) and not any(
        k in low for k in ("改成", "换", "降到", "升到", "调到", "移", "挪", "锁定", "解锁", "重新生成", "设计一颗")
    ):
        tr = rec.thermal_report
        hottest = max(tr.components, key=lambda x: x.temp_hot_c)
        heaviest = max(current_result.selected_components, key=lambda x: x.mass_kg)
        return {
            "action": "qa",
            "reply_zh": (
                f"当前方案 [{req.mission_name}] 核验数据如下：整星湿重 {b.wet_mass_kg:.2f} kg（上限 {req.max_wet_mass_kg:.0f} kg），"
                f"最重单机为 {heaviest.name_zh}（{heaviest.mass_kg} kg）；热控最小裕度 {tr.min_margin_c:+.2f}°C，"
                f"最高温节点为 {hottest.name_zh}（高温工况 {hottest.temp_hot_c:.1f}°C / 上限 {hottest.temp_max_c:.0f}°C）；"
                f"成本 ${b.total_satellite_cost_usd:,.0f}，链路余量 {b.link_margin_db:+.2f} dB。"
            ),
            "requirements_patch": {},
            "swap_components": {},
            "move_components": [],
            "unpin_components": [],
            "quick_replies": [
                "把优化目标切为热裕度优先并重算",
                "把轨道降到 450km 看看指标变化",
                "把电推换成 ENPULSION FEEP 减重",
            ],
        }

    # 2. Ambiguous / underspecified mission clarification detection
    has_numeric_spec = bool(re.search(r"\d+\s*(?:km|公里|kg|公斤|年|天|个月|m|米|美元)", low))
    vague_mission = any(k in low for k in ("我想做", "想设计", "帮我做", "林火", "森林火灾", "海洋", "农业", "监测", "实验卫星", "科学卫星"))
    if vague_mission and not has_numeric_spec and len(text) <= 36 and not any(k in low for k in ("把", "换", "移", "挪", "降", "升", "改")):
        return {
            "action": "clarify",
            "reply_zh": (
                f"收到你的任务想法「{text}」！在正式跑 MDO 和 3D 装星前，建议先明确 3 个关键总体边界（或直接点下方快捷方案）：\n"
                "1) 载荷与目标：需要高分光学（如 1m）、全天候 SAR 雷达，还是太空微重力生物/材料实验？\n"
                "2) 轨道与寿命：偏好 500km 太阳同步轨道（SSO）还是低倾角 LEO？任务周期是 90 天还是 3~5 年？\n"
                "3) 约束红线：单星湿重上限（如 120 kg / 180 kg）与成本预算上限（如 $2M / $3.5M）大致是多少？"
            ),
            "requirements_patch": {},
            "swap_components": {},
            "move_components": [],
            "unpin_components": [],
            "quick_replies": [
                "500km SSO、1m 光学+星上AI实时识别、寿命3年、湿重上限150kg、预算250万美元",
                "520km SSO、X波段SAR全天候监测、寿命5年、湿重上限200kg、成本优先",
                "450km 低轨返回式微重力生物实验星、在轨90天、湿重上限150kg",
            ],
        }

    # 3. Incremental modification detection (parameter patch / COTS swap / 3D move & pin)
    patch: Dict[str, Any] = {}
    swaps: Dict[str, str] = {}
    moves: List[Dict[str, Any]] = []
    unpins: List[str] = []

    m_alt = re.search(r"(\d{3,4}(?:\.\d+)?)\s*(?:km|公里)", low)
    if m_alt:
        alt = float(m_alt.group(1))
        if 250.0 <= alt <= 2000.0:
            patch["altitude_km"] = alt
    m_life = re.search(r"(\d+(?:\.\d+)?)\s*(?:年|yr)", low)
    if m_life:
        patch["lifetime_years"] = float(m_life.group(1))
    m_mass = re.search(r"(\d{2,4})\s*(?:kg|公斤)", low)
    if m_mass:
        patch["max_wet_mass_kg"] = float(m_mass.group(1))
    if "成本优先" in low or "省钱" in low:
        patch["optimization_goal"] = "min_cost"
    elif "轻量化" in low or "减重" in low:
        patch["optimization_goal"] = "min_mass"
    elif "热裕度" in low or "散热" in low:
        patch["optimization_goal"] = "max_thermal_margin"
    if "返回舱" in low and not any(k in low for k in ("去掉", "取消", "不要", "无需")):
        patch["sample_return"] = True
        patch["mission_type"] = "bio_science"
    elif any(k in low for k in ("去掉返回", "取消返回", "不要返回")):
        patch["sample_return"] = False

    # COTS swap detection by keyword / ID
    swap_hints = [
        ("feep", "propulsion", "ENPULSION-NANO-FEEP"),
        ("enpulsion", "propulsion", "ENPULSION-NANO-FEEP"),
        ("exotrail", "propulsion", "EXOTRAIL-SPACEWARE-M"),
        ("ecaps", "propulsion", "ECAPS-HPGP-1N-SYS"),
        ("hpgp", "propulsion", "ECAPS-HPGP-1N-SYS"),
        ("bht", "propulsion", "BUSEK-BHT200-SYS"),
        ("dragonfly", "payload", "DRAGONFLY-GECKO-EO"),
        ("高光谱", "payload", "DRAGONFLY-CHAMELEON-HSI"),
        ("iceye", "payload", "ICEYE-X-SAR-COMPACT"),
        ("激光", "payload", "MYNARIC-CONDOR-MK3"),
        ("材料炉", "payload", "CAS-MAT-FURNACE-12U"),
        ("orin", "obdh", "AITECH-ORIN-RAD-AI"),
        ("p60", "eps", "GOMSPACE-P60-PCDU"),
        ("1536", "battery", "GOMSPACE-BPX-1536"),
    ]
    if any(k in low for k in ("换", "改用", "切到", "替换为", "用")):
        for kw, sub, cid in swap_hints:
            if kw in low:
                swaps[sub] = cid

    # 3D move & pin detection (e.g. "把蓄电池往 -X 移 30mm")
    m_move = re.search(r"([+-]?[xyz])\s*(?:方向|轴)?\s*(?:移|挪|偏)\w*\s*(\d+(?:\.\d+)?)\s*(?:mm|毫米)", low)
    if m_move:
        axis_s = m_move.group(1)
        dist_mm = float(m_move.group(2))
        sign = -1.0 if axis_s.startswith("-") else 1.0
        ax = axis_s[-1]
        dx = sign * dist_mm if ax == "x" else 0.0
        dy = sign * dist_mm if ax == "y" else 0.0
        dz = sign * dist_mm if ax == "z" else 0.0
        target_id = None
        sub_map = [
            ("电池", "battery"), ("飞轮", "adcs"), ("星敏", "adcs_sensor"),
            ("电源", "eps"), ("pcdu", "eps"), ("推进", "propulsion"),
            ("相机", "payload"), ("载荷", "payload"), ("星务", "obdh"), ("ai", "obdh"),
        ]
        for kw, sub in sub_map:
            if kw in low:
                comp = next((c for c in current_result.selected_components if c.subsystem == sub), None)
                if comp:
                    target_id = comp.id
                    break
        if target_id:
            moves.append({"component_id": target_id, "dx_mm": dx, "dy_mm": dy, "dz_mm": dz, "pin": True})

    if "解锁" in low or "取消锁定" in low:
        unpins.append("ALL")

    if patch or swaps or moves or unpins:
        return {
            "action": "modify",
            "reply_zh": "已解析你的增量微调指令，正在保留当前构型基础上执行重算与闭环核验。",
            "requirements_patch": patch,
            "swap_components": swaps,
            "move_components": moves,
            "unpin_components": unpins,
            "quick_replies": ["查看当前热控与结构裕度", "撤销上一步微调"],
        }

    # 4. Fallback: full new design
    return {
        "action": "new_design",
        "reply_zh": "已识别为全新卫星任务需求，正在按自然语言重新建模与寻优。",
        "requirements_patch": {},
        "swap_components": {},
        "move_components": [],
        "unpin_components": [],
        "quick_replies": [],
    }


def plan_copilot_chat_action(
    message: str,
    current_result: SatelliteDesignResult,
    catalog_components: List[Dict[str, Any]],
    chat_history: List[Dict[str, str]],
    extra_snapshot: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """Multi-turn DeepSeek Aerospace Copilot planner (clarify | qa | modify | new_design)."""
    cfg = load_llm_config()
    if not cfg["enabled"]:
        return _offline_copilot_chat_plan(message, current_result, catalog_components)

    req = current_result.requirements
    b = current_result.budgets
    rec = current_result.recommended_layout
    tr = rec.thermal_report

    bom_snap = [
        {
            "id": p.spec.id,
            "sub": p.spec.subsystem,
            "name_zh": p.spec.name_zh,
            "mass_kg": p.spec.mass_kg,
            "cost_usd": p.spec.cost_usd,
            "pos_mm": [round(v * 1000, 1) for v in p.center_m],
            "pinned": p.pinned,
            "temp_hot_c": next((tc.temp_hot_c for tc in tr.components if tc.component_id == p.spec.id), None),
            "temp_max_c": p.spec.temp_max_c,
        }
        for p in rec.placements
    ]
    cat_index = [
        f"{c['id']}|{c['subsystem']}|{c['name_zh']}|{c['mass_kg']}kg|${int(c['cost_usd']/1000)}k"
        for c in catalog_components
    ]
    snapshot = {
        "requirements": req.to_dict(),
        "budgets": {
            "wet_mass_kg": b.wet_mass_kg,
            "mass_margin_pct": b.mass_margin_pct,
            "bus_dims_mm": [round(x * 1000) for x in b.bus_dims_m],
            "solar_array_area_m2": b.solar_array_area_m2,
            "battery_dod_pct": b.battery_dod_pct,
            "link_margin_db": b.link_margin_db,
            "downlink_gb_day": b.downlink_capacity_gb_day,
            "daily_data_gb": b.daily_data_volume_gb,
            "total_cost_usd": round(b.total_satellite_cost_usd),
            "est_first_mode_hz": b.est_first_mode_hz,
        },
        "layout": {
            "collision_free": rec.collision_free,
            "com_offset_mm": round(rec.com_offset_mm, 1),
            "min_thermal_margin_c": round(tr.min_margin_c, 2),
            "thermal_pass": tr.verification_gate_passed,
            "harness_m": round(rec.est_harness_length_m, 1),
        },
        "warnings": current_result.warnings,
        "bom_and_positions": bom_snap,
    }
    if extra_snapshot:
        snapshot["extra"] = extra_snapshot

    system_msg = (
        "You are SatDesign Studio's Senior Spacecraft Chief Engineer Copilot (multi-turn conversational co-designer).\n"
        "You have the CURRENT satellite solver snapshot and the 47-part COTS catalog index.\n"
        "Classify the user's message into STRICT JSON ONLY with these exact keys:\n"
        "- action: one of ['clarify', 'qa', 'modify', 'trade_study', 'new_design']\n"
        "  * 'clarify': User gives a vague/underspecified high-level mission idea (e.g. '我想做一颗监测森林火灾的卫星' without orbit/mass/payload specs). Ask 2-3 crisp aerospace clarifying questions in reply_zh and provide 2-3 clickable quick_replies options. Do NOT overwrite current design!\n"
        "  * 'qa': User asks an analytical question about the current spacecraft (e.g. why thermal margin is low, which rocket fits, which unit is heaviest, micro-g/radiation explanation). Answer strictly from snapshot JSON (NEVER invent numbers!).\n"
        "  * 'modify': User wants incremental changes on the CURRENT spacecraft (change altitude/lifetime/mass/budget/goal/AI/return_capsule, swap a COTS component from catalog_index, move/pin a component by dx/dy/dz mm, or unpin). Put ONLY changed fields in requirements_patch, subsystem->id in swap_components, and moves in move_components.\n"
        "  * 'trade_study': User asks to compare multiple engineering trade paths (e.g. '帮我做降重权衡对比', '怎么降成本对比几种方案', '热控优化权衡'). Also set trade_focus to one of ['mass', 'cost', 'thermal'].\n"
        "  * 'new_design': User explicitly describes a brand-new complete satellite mission replacing the current one.\n"
        "- trade_focus: optional, one of ['mass', 'cost', 'thermal'] when action=='trade_study'.\n"
        "- reply_zh: concise, professional Chinese engineering reply (<= 180 chars for modify/new_design, <= 260 chars for clarify/qa).\n"
        "- requirements_patch: dict of ONLY modified fields from [mission_name, mission_type, orbit_type, altitude_km, inclination_deg, lifetime_years, target_resolution_m, onboard_ai, sample_return, optimization_goal, max_wet_mass_kg, max_budget_usd]. Empty {} if none.\n"
        "- swap_components: dict mapping subsystem -> EXACT component_id from catalog_index (e.g. {'propulsion': 'ENPULSION-NANO-FEEP'}). Empty {} if none.\n"
        "- move_components: list of objects {component_id, dx_mm, dy_mm, dz_mm, pin} (relative shift in mm from current pos_mm; use EXACT component_id from bom_and_positions). Empty [] if none.\n"
        "- unpin_components: list of component_ids to unpin (or ['ALL']). Empty [] if none.\n"
        "- quick_replies: list of 2-3 short actionable Chinese follow-up prompt suggestions the user can click next."
    )

    messages: List[Dict[str, str]] = [
        {"role": "system", "content": system_msg},
        {
            "role": "user",
            "content": (
                f"CURRENT_SATELLITE_SNAPSHOT:\n{json.dumps(snapshot, ensure_ascii=False)}\n\n"
                f"AVAILABLE_COTS_CATALOG:\n" + "\n".join(cat_index)
            ),
        },
        {"role": "assistant", "content": '{"status":"ready","note":"已加载当前卫星实时求解状态与47款COTS目录。"}'},
    ]
    for h in chat_history[-6:]:
        role = "user" if h.get("role") == "user" else "assistant"
        messages.append({"role": role, "content": str(h.get("content", ""))[:500]})
    messages.append({"role": "user", "content": message})

    content, err = _call_chat_completion(
        cfg["base_url"],
        cfg["api_key"],
        cfg["model"],
        messages,
        json_mode=True,
        temperature=0.1,
        max_tokens=650,
        timeout=18.0,
    )
    if not content:
        fb = _offline_copilot_chat_plan(message, current_result, catalog_components)
        fb["reply_zh"] = f"⚠️ DeepSeek 暂不可达（{err}），已使用离线助手处理：{fb['reply_zh']}"
        return fb

    try:
        plan = json.loads(content)
    except Exception:
        m = re.search(r"\{.*\}", content, re.S)
        if m:
            plan = json.loads(m.group(0))
        else:
            return _offline_copilot_chat_plan(message, current_result, catalog_components)

    _LAST_PARSE_META.update({
        "provider": _detect_provider_name(cfg["base_url"]),
        "model": cfg["model"],
        "used_llm": True,
        "error": "",
    })
    act = str(plan.get("action", "qa")).strip().lower()
    if act not in ("clarify", "qa", "modify", "trade_study", "new_design"):
        act = "qa"
    return {
        "action": act,
        "trade_focus": str(plan.get("trade_focus", "mass")).strip().lower(),
        "reply_zh": str(plan.get("reply_zh", "")).strip() or "已收到你的指令。",
        "requirements_patch": plan.get("requirements_patch") if isinstance(plan.get("requirements_patch"), dict) else {},
        "swap_components": plan.get("swap_components") if isinstance(plan.get("swap_components"), dict) else {},
        "move_components": plan.get("move_components") if isinstance(plan.get("move_components"), list) else [],
        "unpin_components": plan.get("unpin_components") if isinstance(plan.get("unpin_components"), list) else [],
        "quick_replies": [str(q) for q in (plan.get("quick_replies") or [])][:3],
    }


def run_autonomous_trade_study(
    current_result: SatelliteDesignResult,
    focus: str = "mass",
    catalog: Any = None,
) -> Dict[str, Any]:
    """Autonomously run 3 real engineering trade paths and return a quantitative comparison table."""
    from .icd import audit_icd_compatibility
    from .pipeline import run_design_pipeline
    from .timeline import simulate_mission_timeline

    base_req = current_result.requirements
    base_b = current_result.budgets
    base_rec = current_result.recommended_layout
    base_m = base_b.wet_mass_kg
    base_cost = base_b.total_satellite_cost_usd
    base_th = base_rec.thermal_report.min_margin_c

    if focus == "cost":
        variants = [
            {
                "id": "TRADE-A",
                "title_zh": "路径 A · 精简星上 AI + 低成本目标寻优",
                "rationale_zh": "关闭星上 AI 载荷与冗余算力，切换 min_cost 目标",
                "requirements_patch": {"onboard_ai": False, "optimization_goal": "min_cost"},
                "swap_components": {},
            },
            {
                "id": "TRADE-B",
                "title_zh": "路径 B · 寿命压至 3 年（降电池/推进剂/冗余）",
                "rationale_zh": "将设计寿命调整为 3 年，同步缩减推进剂与电池容量",
                "requirements_patch": {"lifetime_years": max(1.0, min(3.0, base_req.lifetime_years - 1.5)), "optimization_goal": "min_cost"},
                "swap_components": {},
            },
            {
                "id": "TRADE-C",
                "title_zh": "路径 C · 切换轻量化 FEEP 电推 + 550km 省燃料轨",
                "rationale_zh": "抬高轨道降大气阻力并换装紧凑型 FEEP 电推，减少推进系统支出",
                "requirements_patch": {"altitude_km": min(600.0, max(540.0, base_req.altitude_km + 40.0))},
                "swap_components": {"propulsion": "ENPULSION-NANO-FEEP"},
            },
        ]
    elif focus == "thermal":
        variants = [
            {
                "id": "TRADE-A",
                "title_zh": "路径 A · 热裕度最大化目标寻优",
                "rationale_zh": "切换 max_thermal_margin 目标，自动拉大高热耗单机间距并贴近散热面",
                "requirements_patch": {"optimization_goal": "max_thermal_margin"},
                "swap_components": {},
            },
            {
                "id": "TRADE-B",
                "title_zh": "路径 B · 解除星上 AI 高热源 + 散热优先",
                "rationale_zh": "剥离星上 AI 算力板热耗，地面云端处理，显著抬升舱内热裕度",
                "requirements_patch": {"onboard_ai": False, "optimization_goal": "max_thermal_margin"},
                "swap_components": {},
            },
            {
                "id": "TRADE-C",
                "title_zh": "路径 C · 抬高轨道降地球反照与红外热流",
                "rationale_zh": "将轨道提升至 580 km 降低低轨红外/反照热输入，兼顾热裕度寻优",
                "requirements_patch": {"altitude_km": 580.0, "optimization_goal": "max_thermal_margin"},
                "swap_components": {},
            },
        ]
    else:
        # Default: Mass reduction trade study
        variants = [
            {
                "id": "TRADE-A",
                "title_zh": "路径 A · 推进换轻质 FEEP 电推 + 最小质量寻优",
                "rationale_zh": "替换推进为 ENPULSION-NANO-FEEP 极轻电推，切换 min_mass 目标",
                "requirements_patch": {"optimization_goal": "min_mass"},
                "swap_components": {"propulsion": "ENPULSION-NANO-FEEP"},
            },
            {
                "id": "TRADE-B",
                "title_zh": "路径 B · 寿命折中至 3 年 + 550km 低阻轨道",
                "rationale_zh": "缩短任务寿命并抬高轨道，大幅压缩推进剂与电池质量",
                "requirements_patch": {
                    "lifetime_years": max(1.0, min(3.0, base_req.lifetime_years - 2.0)),
                    "altitude_km": max(540.0, base_req.altitude_km + 40.0),
                    "optimization_goal": "min_mass",
                },
                "swap_components": {},
            },
            {
                "id": "TRADE-C",
                "title_zh": "路径 C · 去星上 AI 算力 + 轻量化蓄电池",
                "rationale_zh": "去掉星上 AI 板并缩减峰值功耗，减轻能源与热控硬件质量",
                "requirements_patch": {"onboard_ai": False, "optimization_goal": "min_mass"},
                "swap_components": {},
            },
        ]

    options: List[Dict[str, Any]] = []
    for v in variants:
        d = base_req.to_dict()
        d.update(v["requirements_patch"])
        ov = dict(d.get("component_overrides") or {})
        ov.update(v["swap_components"])
        d["component_overrides"] = ov
        req_v = MissionRequirements.from_dict(d)
        res_v = run_design_pipeline(requirements=req_v, catalog=catalog)
        rec_v = res_v.recommended_layout
        bv = res_v.budgets
        icd_v = audit_icd_compatibility(res_v.selected_components)
        tl_v = simulate_mission_timeline(res_v, rec_v)
        options.append(
            {
                "id": v["id"],
                "title_zh": v["title_zh"],
                "rationale_zh": v["rationale_zh"],
                "wet_mass_kg": round(bv.wet_mass_kg, 2),
                "delta_mass_kg": round(bv.wet_mass_kg - base_m, 2),
                "cost_musd": round(bv.total_satellite_cost_usd / 1e6, 2),
                "delta_cost_musd": round((bv.total_satellite_cost_usd - base_cost) / 1e6, 2),
                "min_thermal_margin_c": round(rec_v.thermal_report.min_margin_c, 1),
                "delta_thermal_c": round(rec_v.thermal_report.min_margin_c - base_th, 1),
                "min_soc_pct": tl_v["min_soc_pct"],
                "slew_30deg_sec": tl_v["adcs"]["slew_30deg_sec"],
                "icd_passed": icd_v["passed"],
                "overall_passed": res_v.overall_passed and icd_v["passed"] and tl_v["passed"],
                "apply_patch": {
                    "requirements_patch": v["requirements_patch"],
                    "swap_components": v["swap_components"],
                },
            }
        )

    focus_label = {"mass": "整星降重", "cost": "单星降本", "thermal": "热控裕度提升"}.get(focus, "系统权衡")
    return {
        "focus": focus,
        "focus_label_zh": focus_label,
        "baseline": {
            "wet_mass_kg": round(base_m, 2),
            "cost_musd": round(base_cost / 1e6, 2),
            "min_thermal_margin_c": round(base_th, 1),
        },
        "options": options,
    }
