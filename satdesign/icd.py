"""Electrical Power Rail & Data Bus Interface (ICD) Compatibility Auditor.

Performs Phase 0/A logical Interface Control Document (ICD) checks across the selected
COTS Bill of Materials so incompatible voltage buses or missing OBC data interfaces
are caught immediately instead of passing silently.
"""

from __future__ import annotations

from typing import Any, Dict, List, Set

from .schema import ComponentSpec


def infer_component_icd(comp: ComponentSpec) -> Dict[str, Any]:
    """Return explicit or inferred electrical rail and data bus ICD metadata."""
    specs = comp.specs or {}
    sub = comp.subsystem
    cid = comp.id.upper()

    # 1. Voltage bus inference (explicit spec overrides heuristic; normalize numeric values)
    if "bus_voltage_v" in specs:
        raw_v = specs["bus_voltage_v"]
        if isinstance(raw_v, (int, float)):
            v_num = float(raw_v)
            if sub == "eps":
                voltage = "28V/12V/5V" if v_num >= 24.0 else "12V/5V/3.3V"
            else:
                voltage = f"{int(round(v_num))}V"
        else:
            voltage = str(raw_v).strip()
            if voltage.replace(".", "", 1).isdigit():
                v_num = float(voltage)
                voltage = ("28V/12V/5V" if v_num >= 24.0 else "12V/5V/3.3V") if sub == "eps" else f"{int(round(v_num))}V"
    elif sub == "eps":
        if comp.mass_kg < 0.8 or "CUBESAT" in cid or "NANO" in cid or "PYCUBED" in cid:
            voltage = "3.3V/5V/12V"
        else:
            voltage = "28V/12V/5V"
    elif sub == "battery":
        voltage = "28V" if comp.mass_kg >= 2.0 else "12V"
    elif sub in ("payload", "propulsion", "comms"):
        if comp.power_peak_w >= 45.0 or comp.mass_kg >= 4.0:
            voltage = "28V"
        elif comp.power_peak_w >= 12.0:
            voltage = "12V/28V"
        else:
            voltage = "5V/12V"
    elif sub == "adcs":
        voltage = "28V" if comp.mass_kg >= 2.5 else "12V/28V"
    elif sub == "ttc":
        voltage = "12V/28V" if comp.power_peak_w >= 10.0 else "5V/12V"
    else:
        # OBC, adcs_sensor, ai_compute
        voltage = "5V/12V"

    # 2. Data interface inference
    if "data_bus" in specs:
        raw_bus = specs["data_bus"]
        buses = [str(x) for x in raw_bus] if isinstance(raw_bus, list) else [str(raw_bus)]
    elif sub in ("obc", "obdh"):
        if "PYCUBED" in cid or "NANO" in cid or "CUBESAT" in cid or comp.mass_kg < 0.30:
            buses = ["CAN", "RS422", "SPI/I2C", "UART"]
        else:
            buses = ["SpaceWire", "LVDS", "CAN", "RS422", "Ethernet"]
    elif sub == "payload":
        label_all = f"{cid} {comp.name.upper()} {comp.name_zh}"
        if any(k in label_all for k in ("SAR", "OPTIC", "ISIM", "CAM", "HYPER", "IMAGER", "KA-", "相机", "雷达", "光谱")):
            buses = ["SpaceWire", "RS422"] if comp.mass_kg >= 3.0 else ["LVDS", "CAN"]
        elif "REENTRY" in cid or "返回" in comp.name_zh:
            buses = ["RS422", "Discrete-Sep"]
        else:
            buses = ["RS422", "CAN"]
    elif sub == "comms":
        rate_mbps = float(specs.get("max_rate_mbps", specs.get("throughput_mbps", specs.get("downlink_mbps", 100.0))))
        buses = ["SpaceWire", "CAN"] if (rate_mbps >= 150.0 or "XLINK" in cid or "KA" in cid) else ["RS422", "CAN"]
    elif sub == "ai_compute":
        buses = ["SpaceWire", "Ethernet", "CAN"]
    elif sub in ("adcs", "adcs_sensor", "propulsion", "eps", "ttc"):
        buses = ["CAN", "RS422"]
    elif sub == "battery":
        buses = ["CAN"]
    else:
        buses = ["CAN"]

    # 3. OBC/OBDH channel capacity
    is_flight_cpu = sub in ("obc", "obdh")
    is_tiny_obc = is_flight_cpu and ("PYCUBED" in cid or "NANO" in cid or comp.mass_kg < 0.30)
    max_ports = int(specs.get("max_data_ports", 6 if is_tiny_obc else (16 if is_flight_cpu else 8)))
    return {
        "bus_voltage_v": voltage,
        "data_buses": buses,
        "max_data_ports": max_ports,
        "mount_face": comp.mount_face,
    }


def _parse_rails(rail_str: str) -> Set[str]:
    return {tok.strip().upper() for tok in rail_str.replace(",", "/").split("/") if tok.strip()}


def audit_icd_compatibility(components: List[ComponentSpec]) -> Dict[str, Any]:
    """Audit power-rail compatibility, OBC/OBDH data-bus matching, and logical Pin-to-Pin harness table."""
    eps = next((c for c in components if c.subsystem == "eps"), None)
    obc = next((c for c in components if c.subsystem in ("obdh", "obc")), None)
    bat = next((c for c in components if c.subsystem == "battery"), None)

    eps_icd = infer_component_icd(eps) if eps else {"bus_voltage_v": "28V/12V/5V"}
    obc_icd = infer_component_icd(obc) if obc else {"data_buses": ["SpaceWire", "CAN", "RS422"], "max_data_ports": 16}
    supplied_rails = _parse_rails(eps_icd["bus_voltage_v"])
    obc_buses = {b.upper() for b in obc_icd["data_buses"]}

    issues: List[str] = []
    warnings: List[str] = []
    interface_matrix: List[Dict[str, Any]] = []
    data_port_count = 0

    for comp in components:
        icd = infer_component_icd(comp)
        req_rails = _parse_rails(icd["bus_voltage_v"])
        rail_ok = True
        matched_rail = icd["bus_voltage_v"]

        if comp.subsystem not in ("eps",):
            overlap = supplied_rails.intersection(req_rails)
            if overlap:
                # Pick highest common voltage rail (prefer 28V for lower harness current)
                for pref in ("28V", "12V", "5V", "3.3V"):
                    if pref in overlap:
                        matched_rail = pref
                        break
            else:
                rail_ok = False
                issues.append(
                    f"电源母线不兼容：{comp.name_zh} ({comp.id}) 需要 {icd['bus_voltage_v']}，但当前 EPS "
                    f"({eps.id if eps else 'N/A'}) 仅输出 {eps_icd['bus_voltage_v']}。"
                )

        bus_ok = True
        matched_bus = icd["data_buses"][0] if icd["data_buses"] else "CAN"
        if comp.subsystem not in ("obc", "obdh"):
            data_port_count += 1
            comp_buses = [b.upper() for b in icd["data_buses"]]
            # High-speed payloads/comms require at least one high-speed bus match if SpaceWire/LVDS is primary
            primary_hs = comp_buses[0] if comp_buses and comp_buses[0] in ("SPACEWIRE", "LVDS", "ETHERNET") else None
            if primary_hs and primary_hs not in obc_buses:
                # Check if OBC has any high-speed alternative
                if not obc_buses.intersection({"SPACEWIRE", "LVDS", "ETHERNET"}):
                    bus_ok = False
                    issues.append(
                        f"高速数据总线不兼容：{comp.name_zh} ({comp.id}) 需要 {icd['data_buses'][0]} 高速通道，"
                        f"但星务计算机 ({obc.id if obc else 'N/A'}) 仅支持 {'/'.join(obc_icd['data_buses'])}。"
                    )
                else:
                    warnings.append(
                        f"协议桥接提示：{comp.name_zh} 主接口为 {icd['data_buses'][0]}，需经星务高速接口转接。"
                    )
            else:
                common = [b for b in icd["data_buses"] if b.upper() in obc_buses]
                if common:
                    matched_bus = common[0]
                else:
                    bus_ok = False
                    issues.append(
                        f"控制总线不兼容：{comp.name_zh} ({comp.id}) 支持 {'/'.join(icd['data_buses'])}，"
                        f"与星务 ({obc.id if obc else 'N/A'}) 不匹配。"
                    )

        status = "PASS" if (rail_ok and bus_ok) else "FAIL"
        interface_matrix.append(
            {
                "component_id": comp.id,
                "name_zh": comp.name_zh,
                "subsystem": comp.subsystem,
                "power_source": eps.id if (eps and comp.subsystem != "eps") else "SOLAR/BAT",
                "voltage_rail": matched_rail,
                "data_host": obc.id if (obc and comp.subsystem not in ("obc", "obdh")) else "MASTER",
                "data_bus": matched_bus,
                "power_peak_w": round(comp.power_peak_w, 1),
                "mount_face": comp.mount_face,
                "status": status,
            }
        )

    # Battery-EPS voltage alignment check
    if bat and eps:
        bat_rails = _parse_rails(infer_component_icd(bat)["bus_voltage_v"])
        if not supplied_rails.intersection(bat_rails):
            issues.append(
                f"电池-配电母线电压不匹配：蓄电池 {bat.id} 为 {infer_component_icd(bat)['bus_voltage_v']}，"
                f"与 EPS ({eps.id}) 架构不一致。"
            )

    if data_port_count > obc_icd["max_data_ports"]:
        warnings.append(
            f"星务通道余量偏紧：挂载单机数 {data_port_count} 超过标称直连端口数 {obc_icd['max_data_ports']}，需增加 CAN 集线器或远程终端 (RTU)。"
        )

    return {
        "fidelity_tier": "Phase 0/A Logical ICD Audit",
        "passed": len(issues) == 0,
        "eps_id": eps.id if eps else "N/A",
        "obc_id": obc.id if obc else "N/A",
        "power_rails_supplied": sorted(supplied_rails),
        "obc_buses_supported": obc_icd["data_buses"],
        "port_utilization": f"{data_port_count}/{obc_icd['max_data_ports']}",
        "issues": issues,
        "warnings": warnings,
        "interface_matrix": interface_matrix,
        "limitations": [
            "仅校核逻辑母线电压、协议族与通道数；未涵盖接插件型号（如 Micro-D/D-Sub）、接地隔离及 EMC 滤波设计。"
        ],
    }
