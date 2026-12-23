# -*- coding: utf-8 -*-
"""
硬件桥接层：主机 PyQt5 通过 SSH 调用实验箱上的脚本，读写真实硬件。
设计原则：实验箱在线 → 真硬件；离线 → 自动用模拟值（保证程序不崩）。
"""
import subprocess

# ============ 按你的实验箱实际情况改这几项 ============
BOX_HOST = "192.168.43.106"    # 实验箱真实 IP（hostname -I 查到，与主机 WLAN 同网段）
BOX_USER = "pi"                # SSH 用户名（实验箱终端显示 pi@NanoPC-T6-LTS）
REMOTE_DIR = "/home/pi/python-sensor"       # 实验箱上驱动库与采集脚本的目录（已实测）
BOX_PYTHON = "/opt/archiconda3/envs/py38/bin/python"  # 实验箱上装了 smbus 的 Python（系统 python3 没有）
USE_REAL_HARDWARE = True       # True=真接实验箱；False=强制模拟（没箱子时改这里）
SSH_TIMEOUT = 5                # SSH 连接超时秒数
# ======================================================

import random

_connected_cache = None   # 缓存连接状态，避免每次都 ping


def _ssh(command, timeout=SSH_TIMEOUT):
    """执行一次远程命令，返回输出文本；失败返回 None"""
    cmd = [
        "ssh",
        "-o", "BatchMode=yes",              # 不用交互式输密码
        "-o", "ConnectTimeout=3",           # 3 秒连不上就放弃
        "-o", "StrictHostKeyChecking=no",
        f"{BOX_USER}@{BOX_HOST}",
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
        out = _ssh(f"cd {REMOTE_DIR} && {BOX_PYTHON} box_sensor_read.py", timeout=8)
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
            out = _ssh(f"cd {REMOTE_DIR} && {BOX_PYTHON} -c \"{py}\"")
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
            f"cd {REMOTE_DIR} && {BOX_PYTHON} box_gesture_read.py {window}",
            timeout=10,
        )
        if out:
            for line in out.splitlines():
                if line.startswith("GESTURE "):
                    name = line.split()[-1]
                    return (None if name == "NONE" else name), True
    return None, False
