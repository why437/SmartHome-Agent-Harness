"""临时文件代替个人配置，所有 SSH 进程均由 Mock 代替。"""
import json
import os
import runpy
import shutil
import tempfile
import unittest
from pathlib import Path
from subprocess import CompletedProcess
from unittest.mock import patch

import hardware_bridge as bridge
import home_config as config
import main_threads as app


class ConfigTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        # 按真实项目结构创建临时根目录，避免读到个人 .env 或系统设备设置。
        root = Path(folder.name)
        (root / "program_file").mkdir()
        self.path = root / "program_file" / "config.json"
        env_path = patch.object(config, "ENV_PATH", root / ".env")
        env_path.start()
        self.addCleanup(env_path.stop)
        env = patch.dict(os.environ, {key: "" for key in config.HARDWARE_SETTINGS.values()})
        env.start()
        self.addCleanup(env.stop)
        example = config.CONFIG_PATH.with_name("config.example.json")
        self.data = json.loads(example.read_text(encoding="utf-8"))
        process = patch.object(bridge.subprocess, "run")
        self.run_ssh = process.start()
        self.addCleanup(process.stop)

    def save(self):
        self.path.write_text(json.dumps(self.data), encoding="utf-8-sig")
        return config.load_config(self.path)

    def test_example_matches_defaults(self):
        self.assertEqual(self.save(), config.HomeConfig())

    def test_startup_from_another_directory(self):
        # 复制加载器，验证默认路径，整个测试不改动用户的 config.json。
        module = self.path.with_name("home_config.py")
        shutil.copyfile(config.__file__, module)
        self.data["thresholds"]["light_low"] = 123
        self.save()
        cwd = Path.cwd()
        try:
            os.chdir(self.path.parent.parent)
            loaded = runpy.run_path(str(module))["CONFIG"]
        finally:
            os.chdir(cwd)
        self.assertEqual(loaded.thresholds.light_low, 123)

    def assert_simulated(self, loaded):
        self.assertEqual(loaded.hardware, config.Hardware())
        self.assertEqual(loaded.thresholds, config.Thresholds())
        # 即使曾经缓存了在线结果，也不能让模拟模式触发 SSH。
        with patch.multiple(bridge, HW=loaded.hardware, _connected_cache=True,
                            USE_REAL_HARDWARE=loaded.hardware.use_real_hardware):
            self.assertFalse(bridge.is_box_online())
            self.assertIsNone(bridge._ssh("echo OK"))
            self.assertFalse(bridge.read_sensors()[-1])
            self.assertEqual(bridge.read_gesture(), (None, False))
            self.assertEqual(bridge.control_device("led", "on"), (False, False))
        self.run_ssh.assert_not_called()

    def test_missing_broken_duplicate_or_incomplete(self):
        self.assert_simulated(config.load_config(self.path))
        self.data["hardware"]["use_real_hardware"] = True
        valid = json.dumps(self.data)
        del self.data["hardware"]["host"]
        for text in ("{", "[]", valid.replace('"host":', '"host":"192.0.2.1","host":'),
                     json.dumps(self.data)):
            self.path.write_text(text, encoding="utf-8")
            self.assert_simulated(config.load_config(self.path))

    def test_invalid_field_disables_entire_config(self):
        hw = self.data["hardware"]
        hw["use_real_hardware"] = True
        self.data["thresholds"]["light_low"] = 300
        for key, value in [
            ("use_real_hardware", "false"), ("use_real_hardware", 1),
            ("user", "-user"), ("host", "invalid"), ("remote_dir", "relative"),
            ("python", None), ("ssh_timeout", True), ("connect_timeout", 0),
            ("sensor_timeout", -1), ("gesture_timeout", 1.5), ("typo", 42),
            ("light_high", 300), ("humidity_low", 61), ("humidity_high", 101),
            ("temperature_high", float("nan")), ("temperature_low", "24"),
        ]:
            section = self.data["thresholds"] if key in self.data["thresholds"] else hw
            with self.subTest(key=key, value=value), patch.dict(section, {key: value}):
                self.assert_simulated(self.save())

    def test_custom_ssh_parameters(self):
        self.data["hardware"].update(
            use_real_hardware=True, host="192.0.2.20", user="student",
            remote_dir="/home/test dir", python="/opt/my python",
            connect_timeout=4, ssh_timeout=7, sensor_timeout=9, gesture_timeout=11)
        hw = self.save().hardware
        self.run_ssh.side_effect = [
            CompletedProcess([], 0, output)
            for output in ("OK", "DATA 25 55 400", "GESTURE Up", "")]
        with patch.multiple(bridge, HW=hw, USE_REAL_HARDWARE=hw.use_real_hardware,
                            _connected_cache=None, _retry_at=0.0):
            self.assertEqual(bridge.read_sensors(), (25, 55, 400, True))
            self.assertEqual(bridge.read_gesture(), ("Up", True))
            self.assertEqual(bridge.control_device("led", "on"), (True, True))
        calls = self.run_ssh.call_args_list
        self.assertEqual([c.kwargs["timeout"] for c in calls], [7, 9, 11, 7])
        for c in calls:
            self.assertIn("ConnectTimeout=4", c.args[0])
            self.assertEqual(c.args[0][-2], "student@192.0.2.20")
        for c in calls[1:]:
            self.assertTrue(c.args[0][-1].startswith("cd '/home/test dir' && '/opt/my python' "))

    def test_custom_thresholds(self):
        # 原本处于默认滞回区的一组读数，在新配置下应触发三条指令。
        self.data["thresholds"].update(light_low=410, light_high=420,
                                       humidity_low=56, humidity_high=57,
                                       temperature_low=20, temperature_high=25)
        from unittest.mock import Mock
        window = Mock(mode="自动", display_real=False, closing=False)
        submit = window.control_thread.enqueue
        window.harness = app.AgentHarness(submit, window.log)
        with patch.object(app, "CONFIG", self.save()):
            for sample, expected in [
                ((26, 55, 400), ["开灯", "加湿", "制冷"]),
                ((25, 56, 410), []), ((20, 57, 420), []),
                ((19, 58, 421), ["关灯", "停止加湿", "停止制冷"]),
            ]:
                submit.reset_mock()
                app.MainApp.on_data(window, *sample, False)
                self.assertEqual([c.args[0].command for c in submit.call_args_list], expected)
