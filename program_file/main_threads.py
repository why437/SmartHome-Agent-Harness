import sys
import random
from collections import deque
from threading import Condition, Event
from PyQt5.QtWidgets import (QApplication, QMainWindow, QPushButton, QLabel,
                             QFrame, QGroupBox, QHBoxLayout, QVBoxLayout, QWidget)
from PyQt5.QtCore import QThread, QTimer, pyqtSignal, Qt
from Ui_smarthome import Ui_mainWindow
import hardware_bridge
from home_config import CONFIG


# 深色科技风样式表（Qt Style Sheets，语法与 CSS 类似）
DARK_QSS = """
QMainWindow, QWidget {
    background: #0d1117; color: #e6edf3;
    font-family: "Microsoft YaHei"; font-size: 13px;
}
QFrame#sensorCard {
    background: #161b22; border: 1px solid #30363d; border-radius: 10px;
}
QLabel#cardTitle { color: #8b949e; font-size: 13px; }
QLabel#cardValue { color: #e6edf3; font-size: 26px; font-weight: 600; }
QLabel#cardUnit  { color: #8b949e; font-size: 13px; }
QLabel#appTitle  { color: #e6edf3; font-size: 17px; font-weight: 600; }
QLabel#appSub    { color: #6e7681; font-size: 12px; }
QLabel#badgeOk   { background: #12261e; color: #3fb950; border: 1px solid #238636;
                   border-radius: 10px; padding: 4px 10px; font-size: 12px; }
QLabel#badgeWarn { background: #2d1f00; color: #e3b341; border: 1px solid #9e6a03;
                   border-radius: 10px; padding: 4px 10px; font-size: 12px; }
QLabel#badgeInfo { background: #0c2d6b; color: #58a6ff; border: 1px solid #1f6feb;
                   border-radius: 10px; padding: 4px 10px; font-size: 12px; }
QPushButton {
    background: #21262d; color: #c9d1d9; border: 1px solid #30363d;
    border-radius: 6px; padding: 9px 0; font-size: 13px;
}
QPushButton:hover { background: #2d333b; }
QPushButton[active="true"] {
    background: #1f6feb; color: #ffffff; border: 1px solid #1f6feb; font-weight: 600;
}
QGroupBox {
    border: 1px solid #30363d; border-radius: 10px; margin-top: 14px;
    padding-top: 12px; color: #8b949e; font-size: 13px;
}
QGroupBox::title { subcontrol-origin: margin; left: 12px; padding: 0 4px; }
QTextEdit {
    background: #010409; color: #7ee787; border: 1px solid #30363d;
    border-radius: 8px; font-family: "Consolas"; font-size: 12px; padding: 6px;
}
"""


class StoppableThread(QThread):
    """停止事件同时唤醒轮询等待，并阻止后续 SSH 调用。"""
    def __init__(self):
        super().__init__()
        self.stop_event = Event()

    def run(self):
        with hardware_bridge.stop_on(self.stop_event):
            self.work()

    def stop(self):
        self.stop_event.set()


class CollectThread(StoppableThread):
    """采集线程：优先读实验箱真实传感器，离线时自动用模拟数据"""
    data_ready = pyqtSignal(float, float, int, bool)   # 温度、湿度、光照、是否真实

    def work(self):
        while not self.stop_event.is_set():
            temp, hum, light, real = hardware_bridge.read_sensors()
            if self.stop_event.is_set():
                break
            self.data_ready.emit(temp, hum, light, real)   # 发信号给主线程
            self.stop_event.wait(1)


class RecognizeThread(StoppableThread):
    """识别线程：读实验箱真实手势传感器；语音识别未接入，仍用模拟指令"""
    command_ready = pyqtSignal(str, str, bool)  # 模式、指令、是否为真实输入
    gesture_ready = pyqtSignal(str)        # 信号携带：检测到的手势名

    # 手势名 → 控制指令映射
    GESTURE_CMD = {
        "Up": "开灯", "Down": "关灯",
        "Left": "加湿", "Right": "制冷",
        "Forward": "加湿", "Backward": "制冷",
        "Clockwise": "开灯", "AntiClockwise": "关灯",
        "Wave": "开灯",
    }

    def work(self):
        while not self.stop_event.is_set():
            name, real = hardware_bridge.read_gesture()
            if self.stop_event.is_set():
                break
            if real:
                if name:
                    self.gesture_ready.emit(name)
                    cmd = self.GESTURE_CMD.get(name)
                    if cmd:
                        self.command_ready.emit("手势", cmd, True)
            else:
                # 即使 SSH 在线，手势脚本也可能失败。
                self.command_ready.emit("手势", random.choice(["开灯", "关灯", "加湿", "制冷"]), False)
            # 语音识别尚未接入，保留一条模拟指令用于演示互斥
            if self.stop_event.wait(2):
                break
            self.command_ready.emit("语音", random.choice(["开灯", "关灯", "加湿", "制冷"]), False)


class ControlThread(StoppableThread):
    """按提交顺序执行指令，空闲时等待新指令或停止通知。"""
    action_ready = pyqtSignal(str, bool, bool)  # 指令、成功、尝试远程控制
    state_changed = pyqtSignal()  # 只通知窗口刷新，状态以锁内最新快照为准
    DEVICE_MAP = {
        "开灯": ("led", "on"), "关灯": ("led", "off"),
        "加湿": ("humidifier", "on"),
        "停止加湿": ("humidifier", "off"),
        "制冷": ("aircon", "on"),
        "停止制冷": ("aircon", "off"),
    }

    def __init__(self):
        super().__init__()
        self.is_running = True
        self.pending = deque()
        self.active = None
        # (设备, 是否真实输入) -> (阶段, 目标)。失败时目标置空，允许下次重试。
        self.results = {}
        self.condition = Condition()  # 同一把锁保护队列和运行标志

    def _state_locked(self, device, real_input):
        """调用者持有 condition。开、关、开快速到达时以最后排队的目标为准。"""
        for cmd, source in reversed(self.pending):
            target, action = self.DEVICE_MAP[cmd]
            if target == device and source == real_input:
                return "排队中", action
        if self.active is not None:
            cmd, source = self.active
            target, action = self.DEVICE_MAP[cmd]
            if target == device and source == real_input:
                return "执行中", action
        return self.results.get((device, real_input), ("未知", None))

    def snapshot(self, real_input):
        """主线程读取状态副本，避免在持锁时操作界面。"""
        with self.condition:
            return {device: self._state_locked(device, real_input)
                    for device in ("led", "humidifier", "aircon")}

    def set_command(self, cmd, real_input, *, automatic=False):
        """只对自动采集去重，用户再次发出的手势仍可执行。"""
        if cmd not in self.DEVICE_MAP:
            return
        device, action = self.DEVICE_MAP[cmd]
        real_input = real_input is True
        with self.condition:
            if not self.is_running:
                return
            if automatic and self._state_locked(device, real_input)[1] == action:
                return
            self.pending.append((cmd, real_input))
            self.condition.notify()
        self.state_changed.emit()

    def clear_pending(self):
        """切换模式时取消尚未取出的指令，已取出的动作继续执行。"""
        with self.condition:
            self.pending.clear()
        self.state_changed.emit()

    def work(self):
        while self.process_next(wait=True):
            pass

    def process_next(self, wait=False):
        """处理队首一条指令。停止或非阻塞调用时队列为空则返回 False。"""
        with self.condition:
            if wait:
                self.condition.wait_for(lambda: self.pending or not self.is_running)
            if not self.is_running or not self.pending:
                return False
            cmd, real_input = self.pending.popleft()
            self.active = (cmd, real_input)
        self.state_changed.emit()

        # SSH 可能阻塞，先释放队列锁，让界面仍能提交、切换模式和停止。
        device, action = self.DEVICE_MAP[cmd]
        if real_input:
            ok, real = hardware_bridge.control_device(device, action)
        else:
            ok, real = True, False
        with self.condition:
            self.active = None
            self.results[device, real_input] = ("成功", action) if ok else ("失败", None)
        self.action_ready.emit(cmd, ok, real)
        self.state_changed.emit()
        return True

    def stop(self):
        with self.condition:
            super().stop()
            self.is_running = False
            self.pending.clear()
            self.condition.notify_all()  # 空队列上的线程也需要被唤醒才能退出


class MainApp(QMainWindow, Ui_mainWindow):
    def __init__(self):
        super().__init__()
        self.setupUi(self)
        self.text_log.setReadOnly(True)

        # 互斥模式按钮（自动来自 .ui，手势/语音这里新建）
        self.mode = "自动"
        self.display_real = True
        self.btn_gesture = QPushButton("手势")
        self.btn_voice = QPushButton("语音")
        self.btn_auto.clicked.connect(lambda: self.set_mode("自动"))
        self.btn_gesture.clicked.connect(lambda: self.set_mode("手势"))
        self.btn_voice.clicked.connect(lambda: self.set_mode("语音"))

        # 重建深色界面（布局 + 样式）
        self._build_ui()

        # 创建三个线程
        self.collect_thread = CollectThread()
        self.recognize_thread = RecognizeThread()
        self.control_thread = ControlThread()
        self.workers = (self.control_thread, self.collect_thread, self.recognize_thread)
        self.closing = False
        self.close_timer = QTimer(self)
        self.close_timer.setInterval(50)
        self.close_timer.timeout.connect(self.close)
        self.set_mode("自动")

        # 连接信号槽：子线程信号 → 主线程函数
        self.collect_thread.data_ready.connect(self.on_data)
        self.recognize_thread.command_ready.connect(self.on_command)
        self.recognize_thread.gesture_ready.connect(self.on_gesture)
        self.control_thread.action_ready.connect(self.on_action)
        self.control_thread.state_changed.connect(self.refresh_states)

        # 启动三个线程
        self.collect_thread.start()
        self.recognize_thread.start()
        self.control_thread.start()

        self.log("系统启动：采集/识别/控制三线程运行中")
        self.log(CONFIG.notice)

    # ---------- 界面搭建（只改外观，不动逻辑） ----------

    def _build_ui(self):
        self.setWindowTitle("智慧家居 · 三线程版")
        self.resize(780, 600)
        self.setStyleSheet(DARK_QSS)
        self.menubar.hide()
        self.statusbar.hide()

        # 顶部：标题 + 两个状态徽章
        title = QLabel("智慧家居控制台"); title.setObjectName("appTitle")
        sub = QLabel("RK3588 实验箱 · I2C-8 · SSH 桥接"); sub.setObjectName("appSub")
        title_box = QVBoxLayout()
        title_box.setSpacing(2)
        title_box.addWidget(title)
        title_box.addWidget(sub)

        self.badge_src = QLabel("数据源：检测中…"); self.badge_src.setObjectName("badgeInfo")
        self.badge_mode = QLabel("当前模式：自动"); self.badge_mode.setObjectName("badgeInfo")

        top = QHBoxLayout()
        top.addLayout(title_box)
        top.addStretch()
        top.addWidget(self.badge_src)
        top.addWidget(self.badge_mode)

        # 三张传感器卡片（沿用 .ui 里的三个 label，换到卡片布局里）
        sensor_row = QHBoxLayout()
        sensor_row.setSpacing(12)
        sensor_row.addWidget(self._make_sensor_card("温度", self.label_temp, "℃", "#ff7b72"))
        sensor_row.addWidget(self._make_sensor_card("湿度", self.label_humidity, "%", "#58a6ff"))
        sensor_row.addWidget(self._make_sensor_card("光照", self.label_light, "lux", "#e3b341"))

        # 左侧：控制方式 + 执行器状态
        self.st_led_l = self._make_state_label()
        self.st_hum_l = self._make_state_label()
        self.st_air_l = self._make_state_label()

        ctrl = QGroupBox("控制方式（互斥）")
        ctrl_lay = QVBoxLayout(ctrl)
        ctrl_lay.setSpacing(10)
        for b in (self.btn_auto, self.btn_gesture, self.btn_voice):
            ctrl_lay.addWidget(b)
        ctrl_lay.addSpacing(6)
        ctrl_lay.addWidget(self._make_status_row("照明灯 D7", self.st_led_l))
        ctrl_lay.addWidget(self._make_status_row("加湿器 D6", self.st_hum_l))
        ctrl_lay.addWidget(self._make_status_row("空调舵机 D3", self.st_air_l))
        ctrl_lay.addStretch()

        # 右侧：运行日志
        log_box = QGroupBox("运行日志")
        log_lay = QVBoxLayout(log_box)
        log_lay.addWidget(self.text_log)

        bottom = QHBoxLayout()
        bottom.setSpacing(12)
        bottom.addWidget(ctrl, 4)
        bottom.addWidget(log_box, 6)

        main = QVBoxLayout(self.centralwidget)
        main.setContentsMargins(18, 16, 18, 16)
        main.setSpacing(14)
        main.addLayout(top)
        main.addLayout(sensor_row)
        main.addLayout(bottom, 1)

    def _make_sensor_card(self, title, value_label, unit, accent):
        """把 .ui 里的 label 装进一张卡片：标题 + 彩色圆点 + 大数字 + 单位"""
        card = QFrame()
        card.setObjectName("sensorCard")
        lay = QVBoxLayout(card)
        lay.setContentsMargins(14, 12, 14, 12)
        lay.setSpacing(6)

        t = QLabel(title); t.setObjectName("cardTitle")
        dot = QLabel()
        dot.setFixedSize(10, 10)
        dot.setStyleSheet(f"background:{accent};border-radius:5px;")
        top = QHBoxLayout()
        top.addWidget(t)
        top.addStretch()
        top.addWidget(dot)

        value_label.setObjectName("cardValue")
        value_label.setText("--")
        u = QLabel(unit); u.setObjectName("cardUnit")
        bottom = QHBoxLayout()
        bottom.addWidget(value_label, 0, Qt.AlignBottom)
        bottom.addWidget(u, 0, Qt.AlignBottom)
        bottom.addStretch()

        lay.addLayout(top)
        lay.addLayout(bottom)
        return card

    def _make_state_label(self):
        lab = QLabel("状态未知")
        lab.setStyleSheet("color:#6e7681")
        return lab

    def _make_status_row(self, name, state_label):
        w = QWidget()
        lay = QHBoxLayout(w)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.addWidget(QLabel(name))
        lay.addStretch()
        lay.addWidget(state_label)
        return w

    def _set_state(self, state_label, on, real):
        text = "● 开" if on else "○ 关"
        state_label.setText(text + ("（命令成功，未回读）" if real else "（模拟）"))
        state_label.setStyleSheet("color:#3fb950" if on else "color:#6e7681")

    def refresh_states(self):
        """仅显示当前输入来源的状态，模拟结果不能证明真机已动作。"""
        states = self.control_thread.snapshot(self.display_real)
        for device, label in (("led", self.st_led_l), ("humidifier", self.st_hum_l),
                              ("aircon", self.st_air_l)):
            stage, action = states[device]
            if stage == "成功":
                self._set_state(label, action == "on", self.display_real)
                continue
            if stage in ("排队中", "执行中"):
                text = stage + ("（开）" if action == "on" else "（关）")
            else:
                text = "状态未知（执行失败）" if stage == "失败" else "状态未知"
            label.setText(text + ("" if self.display_real else "（模拟）"))
            label.setStyleSheet("color:#6e7681" if stage == "未知" else "color:#d29922")

    def _refresh_badges(self, real):
        src = "真实硬件" if real else "模拟数据"
        self.setWindowTitle(f"智慧家居 · 三线程版（数据源：{src}）")
        self.badge_src.setText(f"数据源：{src}")
        self.badge_src.setObjectName("badgeOk" if real else "badgeWarn")
        self.badge_src.style().unpolish(self.badge_src)
        self.badge_src.style().polish(self.badge_src)

    # ---------- 逻辑（与旧版一致） ----------

    def log(self, msg):
        if self.text_log.document().lineCount() > 50:
            self.text_log.clear()
        self.text_log.append(msg)

    def set_mode(self, mode):
        """切换控制模式：三种模式互斥，切一个就关其他"""
        if mode != self.mode:
            self.display_real = True
            self.control_thread.clear_pending()
        self.mode = mode
        for btn, m in [(self.btn_auto, "自动"),
                       (self.btn_gesture, "手势"),
                       (self.btn_voice, "语音")]:
            btn.setProperty("active", "true" if m == mode else "false")
            btn.style().unpolish(btn)
            btn.style().polish(btn)
            btn.setText(m + (" [当前]" if m == mode else ""))
        self.badge_mode.setText(f"当前模式：{mode}")
        self.log("控制模式 → " + mode + "（其他模式已互斥关闭）")

    def on_data(self, temp, hum, light, real):
        """收到采集线程的数据：更新界面 + 自动模式下判断阈值"""
        if self.closing:
            return
        self.label_temp.setText(f"{temp}")
        self.label_humidity.setText(f"{hum}")
        self.label_light.setText(f"{light}")
        self._refresh_badges(real)
        if self.mode != "自动":
            return
        if self.display_real != real:
            self.display_real = real
            self.refresh_states()
        # 两个阈值之间（含边界）不提交指令，保留上次的目标。
        limits = CONFIG.thresholds
        if light < limits.light_low:
            self.control_thread.set_command("开灯", real, automatic=True)
        elif light > limits.light_high:
            self.control_thread.set_command("关灯", real, automatic=True)
        if hum < limits.humidity_low:
            self.control_thread.set_command("加湿", real, automatic=True)
        elif hum > limits.humidity_high:
            self.control_thread.set_command("停止加湿", real, automatic=True)
        if temp > limits.temperature_high:
            self.control_thread.set_command("制冷", real, automatic=True)
        elif temp < limits.temperature_low:
            self.control_thread.set_command("停止制冷", real, automatic=True)

    def on_command(self, source, cmd, real_input):
        """收到识别线程的指令：只有匹配当前模式才执行（互斥的核心）"""
        if self.closing:
            return
        if self.mode == source:
            self.display_real = real_input
            tag = "真实" if real_input else "模拟"
            self.log(f"{tag}{source} → {cmd}（当前模式匹配）")
            self.control_thread.set_command(cmd, real_input)
        else:
            self.log(f"忽略{source}指令（当前模式：{self.mode}）")

    def on_gesture(self, name):
        if self.closing:
            return
        self.log(f"检测到真实手势：{name}（PAJ7620U2 / i2c-8 0x73）")

    def on_action(self, cmd, ok, real):
        # 历史结果只写日志，标签由 refresh_states 读取最新状态。
        if not ok:
            reason = "远程命令失败或超时" if real else "未下发硬件"
            self.log(f"执行失败：{cmd}（{reason}，设备状态未知）")
            return
        tag = "命令成功，未回读" if real else "模拟输入，未下发硬件"
        self.log(f"执行动作：{cmd}（{tag}）")

    def closeEvent(self, event):
        """保留窗口和线程引用，等待已发出的 SSH 返回或超时。"""
        if not self.closing:
            self.closing = True
            for worker in self.workers:
                worker.stop()
            self.setEnabled(False)
            self.log("正在等待工作线程退出…")
        # 让 Qt 继续处理界面事件，重复点击关闭也只用一个定时器。
        if any(worker.isRunning() for worker in self.workers):
            event.ignore()
            if not self.close_timer.isActive():
                self.close_timer.start()
            return
        self.close_timer.stop()
        event.accept()


if __name__ == '__main__':
    app = QApplication(sys.argv)
    window = MainApp()
    window.show()
    sys.exit(app.exec_())
