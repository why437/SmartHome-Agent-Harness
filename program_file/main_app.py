import sys
import random
from PyQt5.QtWidgets import QApplication, QMainWindow
from PyQt5.QtCore import QTimer
from Ui_smarthome import Ui_mainWindow


class MainApp(QMainWindow, Ui_mainWindow):
    def __init__(self):
        super().__init__()
        self.setupUi(self)

        # ---------- 界面初始设置 ----------
        self.text_log.setReadOnly(True)          # 日志区只读，防止手动输入
        self.setWindowTitle("智能家居 - 实训演示")

        # 把控件调宽：.ui 里默认太窄，中文会被截断
        self.label_temp.setGeometry(50, 80, 180, 30)
        self.label_humidity.setGeometry(50, 140, 180, 30)
        self.label_light.setGeometry(50, 200, 180, 30)
        self.btn_auto.setGeometry(50, 260, 140, 32)
        self.text_log.setGeometry(250, 80, 500, 420)

        # ---------- 状态变量 ----------
        self.auto_mode = True        # 自动联动开关：True=开, False=关
        self.temperature = 26.0
        self.humidity = 55.0
        self.light = 400

        # ---------- 按钮信号连接 ----------
        self.btn_auto.clicked.connect(self.toggle_auto)

        # ---------- 定时器：每 1 秒触发一次 ----------
        self.timer = QTimer(self)                        # 建一个定时器，归属当前窗口
        self.timer.timeout.connect(self.refresh_data)    # timeout 信号 → 刷新函数
        self.timer.start(1000)                           # 1000 毫秒 = 1 秒

        self.btn_auto.setText("自动联动：开")
        self.log("系统已启动，自动联动已开启")
        self.refresh_data()      # 立即刷新一次，不用等 1 秒

    def log(self, msg):
        """往日志区加一行；超过 50 行自动清空，防止刷屏"""
        if self.text_log.document().lineCount() > 50:
            self.text_log.clear()
        self.text_log.append(msg)

    def toggle_auto(self):
        """点击按钮：切换自动联动开 / 关"""
        self.auto_mode = not self.auto_mode   # True 变 False，False 变 True
        state = "开" if self.auto_mode else "关"
        self.btn_auto.setText("自动联动：" + state)
        self.log("自动联动已" + state)

    def refresh_data(self):
        """每秒被调用：生成模拟数据 → 更新标签 → 判断阈值"""
        # 1. 模拟传感器读数（random.uniform 产生指定范围内的随机小数）
        self.temperature = round(random.uniform(20, 30), 1)
        self.humidity = round(random.uniform(40, 70), 1)
        self.light = random.randint(200, 500)

        # 2. 更新标签文字（f-string：{变量} 会自动替换成变量的值）
        self.label_temp.setText(f"温度：{self.temperature} ℃")
        self.label_humidity.setText(f"湿度：{self.humidity} %")
        self.label_light.setText(f"光照：{self.light} lux")

        # 3. 自动联动开启时，才判断阈值
        if self.auto_mode:
            self.check_threshold()

    def check_threshold(self):
        """阈值联动规则（培训文档里写死的规则）"""
        if self.light < 350:
            self.log(f"光照 {self.light} < 350 → 开灯")
        if self.humidity < 50:
            self.log(f"湿度 {self.humidity} < 50 → 启动加湿器")
        if self.temperature < 25:
            self.log(f"温度 {self.temperature} < 25 → 空调制冷")


if __name__ == '__main__':
    app = QApplication(sys.argv)
    window = MainApp()
    window.show()
    sys.exit(app.exec_())
