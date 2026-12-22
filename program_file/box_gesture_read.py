#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
放到实验箱上运行：短轮询读一次手势，输出固定格式供主机解析。
用法：python box_gesture_read.py [轮询秒数，默认 1.5]
输出：GESTURE Up   /   GESTURE NONE
"""
import sys
import time
import io
from contextlib import redirect_stdout

import gesture   # 同目录的 PAJ7620U2 驱动

# check_gesture() 返回的手势码 → 名字（与 gesture.py 里的映射一致）
GESTURE_NAME = {
    0x01: "Left", 0x02: "Right", 0x04: "Down", 0x08: "Up",
    0x10: "Forward", 0x20: "Backward", 0x40: "Clockwise",
    0x80: "AntiClockwise", 0x100: "Wave",
}


def main():
    window = float(sys.argv[1]) if len(sys.argv) > 1 else 1.5

    # 初始化和 check_gesture() 内部都有 print，重定向吞掉，避免污染输出格式
    with redirect_stdout(io.StringIO()):
        sensor = gesture.PAJ7620U2()

    end = time.time() + window
    while time.time() < end:
        with redirect_stdout(io.StringIO()):
            data = sensor.check_gesture()
        if data in GESTURE_NAME:
            print("GESTURE " + GESTURE_NAME[data])
            return
        time.sleep(0.05)

    print("GESTURE NONE")


if __name__ == '__main__':
    main()
