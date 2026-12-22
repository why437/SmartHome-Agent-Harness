#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
这个脚本放到实验箱上运行，读取真实传感器并打印成固定格式。
主机通过 SSH 执行它，解析输出即可拿到硬件数据。

放到实验箱的目录：和 Escene.py / Dscene.py / Cscene.py 同一个文件夹
运行方式：python3 box_sensor_read.py
"""
import sys
import time

# 实验箱上这些库和本脚本在同一目录，能直接 import
import Escene
import Dscene

DHT_PORT = 4        # 温湿度传感器接数字口 D4
DHT_BLUE = 0        # 蓝色款传感器
LIGHT_PORT = 1      # 光敏电阻接模拟口 A1

Dscene.pinMode(LIGHT_PORT, "INPUT")


def read_sensors():
    """读一次所有传感器，返回 (温度, 湿度, 光照)"""
    temp, humidity = Escene.dht(DHT_PORT, DHT_BLUE)
    light = Dscene.analogRead(LIGHT_PORT)
    return temp, humidity, light


if __name__ == '__main__':
    # 连续读 3 次，取有效值（DHT11 偶尔读失败，重试更稳）
    for _ in range(3):
        try:
            t, h, l = read_sensors()
            if t == t and h == h:   # 排除 NaN（读失败时是 nan）
                print("DATA %.1f %.1f %d" % (t, h, l))
                break
        except IOError:
            time.sleep(0.2)
    else:
        print("DATA -- -- --")   # 全失败，返回占位符
