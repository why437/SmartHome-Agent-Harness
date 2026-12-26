# -*- coding: utf-8 -*-
"""
硬件桥接层：主机 PyQt5 通过 SSH 调用实验箱上的脚本，读写真实硬件。
默认模拟。仅配置明确启用真机且实验箱在线时使用真实硬件。
"""
import random
import shlex
import subprocess
from contextlib import contextmanager
from threading import RLock, local
from time import monotonic

from home_config import CONFIG

HW = CONFIG.hardware
USE_REAL_HARDWARE = HW.use_real_hardware


def _remote_python():
    # SSH 在远端通过 shell 解释命令，含空格的路径需要单独引用。
    return f"cd {shlex.quote(HW.remote_dir)} && {shlex.quote(HW.python)}"


RETRY_SECONDS = 5
_connected_cache = None
_retry_at = 0.0
# 探测本身也会调用 _ssh，失败时同一线程需要再次获取锁。
_probe_lock = RLock()
_worker = local()


@contextmanager
def stop_on(event):
    """只为当前工作线程登记停止事件，不影响其他线程或独立调用。"""
    previous = getattr(_worker, "stop", None)
    _worker.stop = event
    try:
        yield
    finally:
        _worker.stop = previous


def _offline():
    global _connected_cache, _retry_at
    with _probe_lock:
        _connected_cache = False
        _retry_at = monotonic() + RETRY_SECONDS


def _ssh(command, timeout=None):
    """执行一次远程命令，返回输出文本；失败返回 None"""
    # 一次采集可能先探测再读传感器。关窗后不启动下一条 SSH。
    stop = getattr(_worker, "stop", None)
    if not USE_REAL_HARDWARE or (stop is not None and stop.is_set()):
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
        # 远端脚本自身报错不应让其他传感器也停止工作。
        if r.returncode == 255:
            _offline()
    except (OSError, subprocess.SubprocessError):
        _offline()
    return None


def is_box_online():
    """离线后由下一轮读写触发重试，多个线程共享一次探测。"""
    global _connected_cache, _retry_at
    if not USE_REAL_HARDWARE:
        return False
    with _probe_lock:
        if _connected_cache is True:
            return True
        if monotonic() < _retry_at:
            return False
        if _ssh("echo OK") != "OK":
            _offline()
            return False
        _connected_cache = True
        _retry_at = 0.0
        return True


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
