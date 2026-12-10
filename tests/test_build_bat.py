"""打包脚本的「批处理落盘」契约：GBK + CRLF。

0.0.5 的 `检查运行环境.bat` 只写了 LF，cmd 解析 `if ... ( ... ) else ( ... )`
块时按 CRLF 算行偏移，多字节中文一掺就整体错位：满屏「'xxx' 不是内部或外部命令」，
最后 `pause` 也没执行到，窗口一闪就关。这里把「必须 CRLF」钉进测试。
"""
from __future__ import annotations

import importlib.util
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))


def _load_build():
    spec = importlib.util.spec_from_file_location("cl_build_under_test", ROOT / "build" / "build.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


class TestBatchFiles(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.build = _load_build()
        cls.fmt = dict(name="英语快卡", en="CardLightning", exe="英语快卡", label="beta 0.0.6")

    def test_crlf_only(self):
        for tpl in (self.build.ENV_CHECK_BAT, self.build.BROWSER_BAT):
            raw = self.build.bat_bytes(tpl.format(**self.fmt))
            self.assertGreater(raw.count(b"\r\n"), 5)
            self.assertEqual(raw.count(b"\n") - raw.count(b"\r\n"), 0, "批处理里不能有裸 LF")

    def test_gbk_decodable(self):
        for tpl in (self.build.ENV_CHECK_BAT, self.build.BROWSER_BAT):
            raw = self.build.bat_bytes(tpl.format(**self.fmt))
            self.assertFalse(raw.startswith(b"\xef\xbb\xbf"), "不能有 UTF-8 BOM")
            raw.decode("gbk")            # 不能抛

    def test_env_check_keeps_pause_visible(self):
        """末尾的 pause 不能被 >nul 吞掉提示，否则用户看不到「按任意键继续」。"""
        text = self.build.ENV_CHECK_BAT.format(**self.fmt)
        self.assertIn("\npause\n", text)
        self.assertNotIn("pause >nul", text)


if __name__ == "__main__":
    unittest.main()
