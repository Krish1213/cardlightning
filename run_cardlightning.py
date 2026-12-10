"""源码启动脚本（也是 PyInstaller 的打包入口）。

    python run_cardlightning.py                          # 打开桌面窗口
    python run_cardlightning.py --server-only --port 8790  # 仅本地服务（调试）
    python run_cardlightning.py --self-check              # 环境自检

等价的模块方式： python -m app.main
"""
from __future__ import annotations

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from app.main import main  # noqa: E402

if __name__ == "__main__":
    raise SystemExit(main())
