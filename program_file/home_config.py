"""启动时加载一次智能家居配置，任何字段错误都回到模拟模式。"""
import json
import math
import re
from dataclasses import dataclass, fields
from ipaddress import IPv4Address
from pathlib import Path

# 从 VS Code、项目根目录或其他目录启动时，都读取同一个文件。
CONFIG_PATH = Path(__file__).resolve().with_name("config.json")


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
        return _validate(json.loads(text, object_pairs_hook=_unique_keys))
    except FileNotFoundError:
        return HomeConfig(notice="未找到 config.json，使用模拟模式和默认阈值")
    except (OSError, ValueError, TypeError, OverflowError, RecursionError):
        return HomeConfig(notice="config.json 无效或无法读取，使用模拟模式和默认阈值")


CONFIG = load_config()
