"""启动时加载一次智能家居配置，任何字段错误都回到模拟模式。"""
import json
import math
import os
import re
from dataclasses import dataclass, fields
from ipaddress import IPv4Address
from pathlib import Path

try:
    from dotenv import dotenv_values
except ImportError:
    # 没有安装 python-dotenv 时，系统环境变量和本地 JSON 仍可用。
    dotenv_values = None

# 从 VS Code、项目根目录或其他目录启动时，都读取同一个文件。
CONFIG_PATH = Path(__file__).resolve().with_name("config.json")
ENV_PATH = CONFIG_PATH.parent.parent / ".env"
HARDWARE_SETTINGS = {
    "host": "SMARTHOME_BOX_HOST",
    "remote_dir": "SMARTHOME_REMOTE_DIR",
    "python": "SMARTHOME_BOX_PYTHON",
}


def _read_env():
    """只解析项目根目录的文件，不搜索父目录或修改进程环境。"""
    if dotenv_values is None or not ENV_PATH.is_file():
        return {}
    # 禁用变量插值，避免把其他环境变量的内容拼进路径或密钥。
    return dotenv_values(ENV_PATH, encoding="utf-8-sig", interpolate=False)


def read_setting(name, values=None):
    """系统变量优先，显式设置为空也会屏蔽文件中的同名值。"""
    if name not in HARDWARE_SETTINGS.values() and name != "DASHSCOPE_API_KEY":
        raise ValueError("未知配置项")
    if name in os.environ:
        return os.environ[name].strip()
    if values is None:
        values = _read_env()
    return (values.get(name) or "").strip()


@dataclass(frozen=True)
class Hardware:
    use_real_hardware: bool = False
    host: str = "192.0.2.10"
    user: str = "pi"
    remote_dir: str = "/home/pi/python-sensor"
    python: str = "/opt/archiconda3/envs/py38/bin/python"
    connect_timeout: int = 3
    ssh_timeout: int = 5
    sensor_timeout: int = 8
    gesture_timeout: int = 10


@dataclass(frozen=True)
class Thresholds:
    light_low: float = 350
    light_high: float = 450
    humidity_low: float = 50
    humidity_high: float = 60
    temperature_low: float = 24
    temperature_high: float = 28


@dataclass(frozen=True)
class HomeConfig:
    hardware: Hardware = Hardware()
    thresholds: Thresholds = Thresholds()
    notice: str = "模拟模式，未启用 SSH"


def _unique_keys(pairs):
    # JSON 默认保留最后一个同名字段，可能悄悄覆盖硬件开关。
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError
        result[key] = value
    return result


def _validate(data):
    if not isinstance(data, dict) or set(data) != {"hardware", "thresholds"}:
        raise ValueError
    for section, cls in (("hardware", Hardware), ("thresholds", Thresholds)):
        values = data[section]
        if not isinstance(values, dict) or set(values) != {f.name for f in fields(cls)}:
            raise ValueError

    hw = Hardware(**data["hardware"])
    # 字符串 "false" 在 Python 条件判断中为真，因此必须严格检查类型。
    if type(hw.use_real_hardware) is not bool or not isinstance(hw.host, str):
        raise ValueError
    IPv4Address(hw.host)
    if not re.fullmatch(r"[a-zA-Z_][a-zA-Z0-9_-]*", hw.user):
        raise ValueError
    for path in (hw.remote_dir, hw.python):
        if not isinstance(path, str) or not path.startswith("/") or not path.isprintable():
            raise ValueError
    for seconds in (hw.connect_timeout, hw.ssh_timeout, hw.sensor_timeout, hw.gesture_timeout):
        if type(seconds) is not int or seconds <= 0:
            raise ValueError

    for number in data["thresholds"].values():
        if type(number) not in (int, float) or not math.isfinite(number):
            raise ValueError
    t = Thresholds(**data["thresholds"])
    if not (0 <= t.light_low < t.light_high <= 1023
            and 0 <= t.humidity_low < t.humidity_high <= 100
            and t.temperature_low < t.temperature_high):
        raise ValueError
    notice = "允许连接实验箱，连接状态以采集结果为准" if hw.use_real_hardware else "模拟模式，未启用 SSH"
    return HomeConfig(hw, t, notice)


def load_config(path=CONFIG_PATH):
    """整份验证通过后才使用本地配置，错误提示不包含文件内容。"""
    try:
        text = Path(path).read_text(encoding="utf-8-sig")
        data = json.loads(text, object_pairs_hook=_unique_keys)
        # 不能用环境变量修补损坏的 JSON 并意外开启真机。
        _validate(data)
        values = _read_env()
        for field, name in HARDWARE_SETTINGS.items():
            value = read_setting(name, values)
            if value:
                data["hardware"][field] = value
        return _validate(data)
    except FileNotFoundError:
        return HomeConfig(notice="未找到 config.json，使用模拟模式和默认阈值")
    except (OSError, ValueError, TypeError, OverflowError, RecursionError):
        return HomeConfig(notice="配置文件或环境参数无效，使用模拟模式和默认阈值")


CONFIG = load_config()
