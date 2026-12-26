# -*- coding: utf-8 -*-
"""
硬件桥接层：主机 PyQt5 通过 SSH 调用实验箱上的脚本，读写真实硬件。
默认模拟。仅配置明确启用真机且实验箱在线时使用真实硬件。
"""
import random
import shlex
import subprocess

from home_config import CONFIG

HW = CONFIG.hardware
USE_REAL_HARDWARE = HW.use_real_hardware


def _remote_python():
    # SSH 在远端通过 shell 解释命令，含空格的路径需要单独引用。
    return f"cd {shlex.quote(HW.remote_dir)} && {shlex.quote(HW.python)}"


_connected_cache = None   # 缓存连接状态，避免每次都 ping


def _ssh(command, timeout=None):
    """执行一次远程命令，返回输出文本；失败返回 None"""
    if not USE_REAL_HARDWARE:
        return None
    if timeout is None:
        timeout = HW.ssh_timeout
    cmd = [
        "ssh",
        "-o", "BatchMode=yes",              # 不用交互式输密码
        "-o", f"ConnectTimeout={HW.connect_timeout}",
        "-o", "StrictHostKeyChecking=no",
        f"{HW.user}@{HW.host}",
        command,
    ]
    try:
        r = subprocess.run(
            cmd, capture_output=True, text=True,
            timeout=timeout, encoding="utf-8", errors="replace"
        )
        if r.returncode == 0:
            return r.stdout.strip()
    except Exception:
        pass
    return None


def is_box_online():
    """检测实验箱是否在线（只检测一次，缓存结果）"""
    global _connected_cache
    if not USE_REAL_HARDWARE:
        return False
    if _connected_cache is None:
        out = _ssh("echo OK")
        _connected_cache = (out == "OK")
    return _connected_cache


def read_sensors():
    """
    读取温湿度、光照。
    返回 (温度, 湿度, 光照, 是否真实硬件)
    """
    if USE_REAL_HARDWARE and is_box_online():
        out = _ssh(f"{_remote_python()} box_sensor_read.py", timeout=HW.sensor_timeout)
        if out and "DATA" in out:
            parts = out.split("DATA")[-1].strip().split()
            if len(parts) == 3 and parts[0] != "--":
                try:
                    return float(parts[0]), float(parts[1]), int(parts[2]), True
                except ValueError:
                    pass
    # 退路：模拟数据
    return (round(random.uniform(20, 30), 1),
            round(random.uniform(40, 70), 1),
            random.randint(200, 500),
            False)


def control_device(device, action):
    """
    控制执行器。
    device: 'led' / 'humidifier' / 'aircon'
    action: 'on' / 'off'
    返回 (命令是否成功, 是否尝试远程控制)，不代表设备回读。
    """
    if USE_REAL_HARDWARE and is_box_online():
        # 实验箱上对应的控制脚本（按引脚）
        script = {
            "led":         ("Cscene", "digitalWrite(7, %d)" % (1 if action == "on" else 0)),
            "humidifier":  ("Cscene", "digitalWrite(6, %d)" % (1 if action == "on" else 0)),
            "aircon":      ("Dscene", "Servo_Write(3, %d)" % (90 if action == "on" else 0)),
        }.get(device)
        if script:
            lib, code = script
            py = f"import {lib}; {lib}.{code}" if lib == "Dscene" else f"from {lib} import *; {code}"
            out = _ssh(f"{_remote_python()} -c \"{py}\"")
            return out is not None, True
    return False, False


def read_gesture(window=1.5):
    """
    读实验箱 PAJ7620U2 手势传感器（短轮询一次）。
    返回 (手势名 或 None, 是否真实硬件)
    手势名：Up / Down / Left / Right / Forward / Backward / Clockwise ...
    """
    if USE_REAL_HARDWARE and is_box_online():
        out = _ssh(
            f"{_remote_python()} box_gesture_read.py {window}",
            timeout=HW.gesture_timeout,
        )
        if out:
            for line in out.splitlines():
                if line.startswith("GESTURE "):
                    name = line.split()[-1]
                    return (None if name == "NONE" else name), True
    return None, False
