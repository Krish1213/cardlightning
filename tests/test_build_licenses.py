"""打包合规：便携包必须带许可文件（0.1.0 起）。

BSD-3 与 MIT 都要求「二进制分发时复现版权声明与许可」，所以 `第三方许可.txt`
必须由打包脚本自动生成，不能靠手工记得加。这个测试守两件事：

1. 文件一定被生成，且包含各家组件的标题；
2. 组件原文能读到就写原文（读不到至少给项目地址），不能是空章节。
"""
from __future__ import annotations

import importlib.util
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))


def _load_build():
    spec = importlib.util.spec_from_file_location("cl_build_license_test", ROOT / "build" / "build.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


class TestThirdPartyLicenses(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.build = _load_build()
        cls.tmp = Path(tempfile.mkdtemp(prefix="cl_lic_"))
        cls.path = cls.build.collect_licenses(cls.tmp)
        cls.text = cls.path.read_text(encoding="utf-8-sig")

    def test_file_written(self):
        self.assertTrue(self.path.is_file())
        self.assertEqual(self.path.stat().st_size > 2000, True)

    def test_headers_present(self):
        for key in ("Python", "pywebview", "pythonnet", "clr-loader", "PyInstaller", "WebView2"):
            self.assertIn(key, self.text, key)

    def test_package_text_or_link(self):
        """每家组件要么有原文，要么有项目地址 —— 不能是空章节。"""
        for key, url in (("pywebview", "github.com/r0x0r/pywebview"),
                         ("pythonnet", "github.com/pythonnet/pythonnet"),
                         ("clr-loader", "github.com/pythonnet/clr-loader")):
            self.assertIn(key, self.text)
            self.assertIn(url, self.text)

    def test_pywebview_bsd_text_included(self):
        """装了 pywebview 的环境里，必须真的把 BSD 原文抄进去（含版权人）。"""
        try:
            from importlib import metadata

            metadata.distribution("pywebview")
        except Exception:                       # noqa: BLE001
            self.skipTest("本机未安装 pywebview")
        self.assertIn("Roman Sirokov", self.text)
        self.assertIn("Redistribution and use in source and binary forms", self.text)

    def test_project_license_copied(self):
        dst = self.tmp / "LICENSE.txt"
        self.assertTrue(dst.is_file(), "便携目录必须带 LICENSE.txt")
        self.assertIn("GNU AFFERO GENERAL PUBLIC LICENSE", dst.read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
