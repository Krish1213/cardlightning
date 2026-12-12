"""打「开发交接包」：源码 + 文档 + 测试 + 打包脚本 + UI 基线截图。

    python build/package_dev.py

产物：release/英语快卡_开发包_beta0.1.0.zip
（不含 data/、dist/、release/、缓存等运行时产物）
"""
from __future__ import annotations

import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from app import paths  # noqa: E402

RELEASE = ROOT / "release"
TAG = f"{paths.CHANNEL}{paths.VERSION}"
NAME = f"{paths.APP_NAME}_开发包_{TAG}"
TOP = NAME

INCLUDE_DIRS = ["app", "web", "tests", "build", "assets", "docs", "runtime", ".github"]
INCLUDE_FILES = ["README.md", "CHANGELOG.md", "SECURITY.md", "LICENSE", "CONTRIBUTING.md",
                 "CODE_OF_CONDUCT.md", "THIRD-PARTY-NOTICES.md", "requirements.txt",
                 ".gitignore", ".gitattributes", "run_cardlightning.py"]

EXCLUDE_PARTS = {
    "__pycache__", "pyinstaller", ".shots", "data", "dist", "release",
    ".venv", "venv", ".pytest_cache", ".git",
}
EXCLUDE_SUFFIX = {".pyc", ".pyo", ".db", ".db-wal", ".db-shm", ".log"}
# 以 . 开头的中间产物目录（如改名避让时的 build/.old_pyi）一律不进包
EXCLUDE_DOT_DIRS = True

README_DEV = """{name} {en} · 开发交接包 {label}
==========================================

这是完整工程，包含：源码、前端资源、单元测试、打包脚本、全部文档与 UI 基线截图，
以及便携版用的 WebView2 引导安装器（runtime/）。

【30 秒上手】
  1. pip install -r requirements.txt -i https://mirrors.aliyun.com/pypi/simple/
  2. python run_cardlightning.py                              # 打开桌面窗口
     python run_cardlightning.py --server-only --port 8790     # 浏览器模式调前端（F12 可用）
  3. python -m unittest discover -s tests -v                   # 跑单测
  4. python build/build.py                                     # 出便携包

【版本怎么改】
  改 app/paths.py 的 VERSION / CHANNEL，再在 app/changelog.py 的 RELEASES 最前面加一条，
  然后 python build/build.py（会自动刷新 CHANGELOG.md、程序内更新记录与更新记录.txt）。

【先读哪篇】
  docs/dev/00-开发者入口.md      ← 从这里开始（代码地图 / 调试开关 / 出包）
  docs/dev/01-架构设计.md        分层、进程模型、设计取舍
  docs/dev/02-数据规范.md        三种标准化结构（唯一权威）
  docs/dev/04-卡片渲染规范.md    ★ 三条不变量：预览 == CSV == Anki
  docs/dev/07-测试与验收.md      人工验收清单（发布前逐条打勾）

【最容易踩的坑】
  · 卡片 HTML 只能由 app/renderer.py 生成，别在前端另写一套
  · 无头截图/自动化必须带 ?nomotion=1，否则截到动画中间帧
  · 打包入口是 run_cardlightning.py（不能直接拿 app/main.py 当入口）
  · 便携目录里绝不能出现 data/（本地测试数据）与个人信息

版本：{label}   交付日期：2026-12-11
"""


def keep(path: Path) -> bool:
    parts = set(path.parts)
    if parts & EXCLUDE_PARTS:
        return False
    if path.suffix in EXCLUDE_SUFFIX:
        return False
    if EXCLUDE_DOT_DIRS:
        # 目录层级里的隐藏目录不进包；.github 是正式交付目录，保留
        for d in path.parts[:-1]:
            if d.startswith(".") and d != ".github":
                return False
    return True


def main() -> int:
    RELEASE.mkdir(exist_ok=True)
    out = RELEASE / f"{NAME}.zip"
    if out.exists():
        out.unlink()
    count = 0
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED, compresslevel=6) as zf:
        for d in INCLUDE_DIRS:
            base = ROOT / d
            if not base.is_dir():
                print(f"skip missing dir: {d}")
                continue
            for f in sorted(base.rglob("*")):
                if f.is_dir() or not keep(f):
                    continue
                zf.write(f, arcname=f"{TOP}/{f.relative_to(ROOT)}")
                count += 1
        for name in INCLUDE_FILES:
            f = ROOT / name
            if f.is_file():
                zf.write(f, arcname=f"{TOP}/{name}")
                count += 1
        text = README_DEV.format(name=paths.APP_NAME, en=paths.APP_EN_NAME,
                                 label=paths.VERSION_LABEL)
        zf.writestr(f"{TOP}/开发包说明.txt", text.encode("utf-8"))
        count += 1
    size = out.stat().st_size / 1024 / 1024
    print(f"开发包：{out}  ({size:.1f} MB, {count} 个文件)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
