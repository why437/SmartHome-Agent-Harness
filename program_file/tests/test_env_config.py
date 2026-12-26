"""临时 .env 和虚构密钥，测试全程不连接百炼或实验箱。"""
import json
import os
import runpy
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import home_config as config
from llm_agent import IntentError, LlmAgent


class EnvConfigTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.env = self.root / ".env"
        self.path = self.root / "program_file" / "config.json"
        self.path.parent.mkdir()
        example = config.CONFIG_PATH.with_name("config.example.json")
        self.data = json.loads(example.read_text(encoding="utf-8"))
        self.data["hardware"]["use_real_hardware"] = True
        # 只清除测试关注的变量，结束后恢复原进程状态。
        variables = patch.dict(os.environ)
        variables.start()
        self.addCleanup(variables.stop)
        for key in (*config.HARDWARE_SETTINGS.values(), "DASHSCOPE_API_KEY"):
            os.environ.pop(key, None)
        location = patch.object(config, "ENV_PATH", self.env)
        location.start()
        self.addCleanup(location.stop)

    def load(self):
        self.path.write_text(json.dumps(self.data), encoding="utf-8")
        return config.load_config(self.path)

    def test_system_environment_wins(self):
        self.env.write_text("DASHSCOPE_API_KEY=file-value\nSMARTHOME_BOX_HOST=192.0.2.2")
        os.environ.update(DASHSCOPE_API_KEY="system-value", SMARTHOME_BOX_HOST="192.0.2.3")
        self.assertEqual(config.read_setting("DASHSCOPE_API_KEY"), "system-value")
        self.assertEqual(self.load().hardware.host, "192.0.2.3")
        os.environ["DASHSCOPE_API_KEY"] = ""
        self.assertEqual(config.read_setting("DASHSCOPE_API_KEY"), "")

    def test_empty_paths_keep_json_values(self):
        self.env.write_text("SMARTHOME_REMOTE_DIR=\nSMARTHOME_BOX_PYTHON=\n")
        self.data["hardware"]["remote_dir"] = "/home/pi/custom"
        self.assertEqual(self.load().hardware.remote_dir, "/home/pi/custom")

    @unittest.skipIf(config.dotenv_values is None, "需要 python-dotenv")
    def test_startup_from_other_directory(self):
        # 复制加载器，在无关的工作目录下验证实际路径解析。
        module = self.path.with_name("home_config.py")
        shutil.copyfile(config.__file__, module)
        self.env.write_text('SMARTHOME_BOX_HOST=192.0.2.4\nSMARTHOME_REMOTE_DIR="/home/pi/my dir"\n'
                            'SMARTHOME_BOX_PYTHON=/opt/py38/python\n', encoding="utf-8-sig")
        self.load()
        cwd = Path.cwd()
        try:
            os.chdir(self.root.parent)
            hw = runpy.run_path(str(module))["CONFIG"].hardware
        finally:
            os.chdir(cwd)
        self.assertEqual((hw.host, hw.remote_dir, hw.python),
                         ("192.0.2.4", "/home/pi/my dir", "/opt/py38/python"))
        self.assertNotIn("SMARTHOME_BOX_HOST", os.environ)

    @unittest.skipIf(config.dotenv_values is None, "需要 python-dotenv")
    def test_invalid_override_disables_hardware(self):
        for setting in ("SMARTHOME_BOX_HOST=bad-ip", "SMARTHOME_REMOTE_DIR=relative",
                        "SMARTHOME_BOX_PYTHON=python"):
            with self.subTest(setting=setting):
                self.env.write_text(setting)
                self.assertFalse(self.load().hardware.use_real_hardware)

    def test_env_cannot_enable_hardware(self):
        self.env.write_text("USE_REAL_HARDWARE=true\nSMARTHOME_BOX_HOST=192.0.2.8")
        self.data["hardware"]["use_real_hardware"] = False
        self.assertFalse(self.load().hardware.use_real_hardware)
        self.data["hardware"]["use_real_hardware"] = True
        del self.data["hardware"]["host"]
        self.assertFalse(self.load().hardware.use_real_hardware)

    def test_missing_dotenv_keeps_local_control(self):
        self.env.write_text("DASHSCOPE_API_KEY=not-loaded")
        with patch.object(config, "dotenv_values", None):
            self.assertEqual(config.read_setting("DASHSCOPE_API_KEY"), "")
            self.assertEqual(self.load().thresholds, config.Thresholds())
            os.environ["SMARTHOME_BOX_HOST"] = "192.0.2.5"
            self.assertEqual(self.load().hardware.host, "192.0.2.5")

    @unittest.skipIf(config.dotenv_values is None, "需要 python-dotenv")
    def test_key_only_used_for_authentication(self):
        self.env.write_text("DASHSCOPE_API_KEY=fake-test-value\n")
        with patch("llm_agent.HTTPSConnection") as connect:
            client = connect.return_value
            client.getresponse.return_value.status = 401
            with self.assertRaises(IntentError) as error:
                LlmAgent().interpret("开灯")
            kwargs = client.request.call_args.kwargs
            self.assertEqual(kwargs["headers"]["Authorization"], "Bearer fake-test-value")
            self.assertNotIn(b"fake-test-value", kwargs["body"])
            self.assertNotIn("fake-test-value", str(error.exception))
            self.assertNotIn("fake-test-value", repr(self.load()))
            self.assertNotIn("DASHSCOPE_API_KEY", os.environ)
