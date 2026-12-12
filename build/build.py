"""一键打包：生成便携版应用（onedir + 内嵌 Python 运行时）。

    python build/build.py              # 完整流程：图标 → 版本号 → PyInstaller → 组装便携目录
    python build/build.py --skip-pyinstaller   # 只重新组装目录（复用上次 dist）

产物：
    dist/英语快卡/                       便携目录（双击 英语快卡.exe 即可运行）
    release/英语快卡_beta0.1.0_便携版.zip

便携目录里刻意**不含** data/（运行期数据）与 文档/（开发文档只进开发包），
只保留程序本体 + 使用说明 + 更新记录 + 许可文件 + 运行环境检查脚本 + WebView2 引导安装器。
"""
from __future__ import annotations

import argparse
import os
import shutil
import subprocess
import sys
import time
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from app import changelog, paths  # noqa: E402

DIST = ROOT / "dist"
BUILD = ROOT / "build" / "pyinstaller"
RELEASE = ROOT / "release"
RUNTIME_SRC = ROOT / "runtime"
APP_EXE = paths.APP_NAME
ZIP_TAG = f"{paths.CHANNEL}{paths.VERSION}"     # beta0.1.0


def run(cmd: list[str], **kw) -> None:
    print("$", " ".join(cmd), flush=True)
    subprocess.run(cmd, check=True, cwd=str(ROOT), **kw)


def make_icon() -> None:
    run([sys.executable, str(ROOT / "build" / "make_icon.py")])


def make_changelog() -> None:
    run([sys.executable, str(ROOT / "build" / "make_changelog.py")])


def version_file() -> Path:
    """生成 exe 的版本资源（右键属性里显示产品名 / 版本 / 说明）。"""
    BUILD.mkdir(parents=True, exist_ok=True)
    nums = [int(x) for x in paths.VERSION.split(".")[:3]]
    while len(nums) < 4:
        nums.append(0)
    vs = tuple(nums)
    text = f"""VSVersionInfo(
  ffi=FixedFileInfo(
    filevers={vs}, prodvers={vs},
    mask=0x3f, flags=0x0, OS=0x40004, fileType=0x1, subtype=0x0, date=(0, 0)
  ),
  kids=[
    StringFileInfo([StringTable('080404b0', [
      StringStruct('CompanyName', '{paths.APP_EN_NAME}'),
      StringStruct('FileDescription', '{paths.APP_NAME} {paths.APP_EN_NAME}（便携版）'),
      StringStruct('FileVersion', '{paths.VERSION}'),
      StringStruct('InternalName', '{paths.APP_ID}'),
      StringStruct('OriginalFilename', '{APP_EXE}.exe'),
      StringStruct('ProductName', '{paths.APP_NAME} {paths.APP_EN_NAME}'),
      StringStruct('ProductVersion', '{paths.VERSION_LABEL}')])]),
    VarFileInfo([VarStruct('Translation', [2052, 1200])])
  ]
)
"""
    target = BUILD / "version_info.txt"
    target.write_text(text, encoding="utf-8")
    return target


def pyinstaller() -> None:
    cmd = [
        sys.executable, "-m", "PyInstaller",
        "--noconfirm", *(["--clean"] if os.environ.get("LF_CLEAN_BUILD") else []),
        "--onedir", "--windowed",
        "--name", APP_EXE,
        "--icon", str(ROOT / "assets" / "icon.ico"),
        "--version-file", str(version_file()),
        "--distpath", str(DIST),
        "--workpath", str(BUILD),
        "--specpath", str(BUILD),
        "--add-data", f"{ROOT / 'web'};web",
        "--add-data", f"{ROOT / 'assets'};assets",
        "--hidden-import", "clr",
        "--collect-submodules", "webview",
        "--exclude-module", "tkinter",
        "--exclude-module", "unittest",
        "--exclude-module", "pydoc",
        "--exclude-module", "test",
        str(ROOT / "run_cardlightning.py"),
    ]
    run(cmd)


README_TXT = """{name} {en} {label}（便携版）
==================================================

【运行】双击「{exe}.exe」即可，无需安装 Python 或任何依赖。
        整个文件夹可以拷到 U 盘 / 另一台 Windows 10/11 电脑直接使用。

【第一次用不了？】
        双击「检查运行环境.bat」，它会自动检查并安装缺失的组件
        （主要是 Microsoft Edge WebView2 运行时）。

【首次使用】
1. 打开「设置 → AI 模型」，选择服务商（如 DeepSeek），填入 API Key，点「测试连接」；
2. 回到「卡片制作」页，粘贴内容 → 点「提交」（卡片是空白时即 AI 制卡）
   → 核对卡片 → 导入卡片库；
3. 到「卡片库」勾选卡片 → 导出卡片为 CSV；
4. 打开 Anki → 文件 → 导入 → 选该 CSV → 笔记类型「基础」
   → 字段分隔符「逗号」→ 勾选「允许 HTML 字段」→ 导入。

【数据位置】data\\ 目录：cards.db（卡片库）、config.json（配置，Key 经 DPAPI 加密）、
            exports\\（导出的 CSV）。整个文件夹搬走 = 数据一起搬走。

【其他】
        · 不要删除 _internal 目录，那是运行时。
        · 窗口打不开时：① 程序会自动改用 Edge 应用窗口；
          ② 仍不行就双击「备用启动-浏览器模式.bat」。
        · 本版本新增了哪些功能，见「更新记录.txt」，或软件内「设置 → 关于 → 查看更新记录」。
        · 许可：本程序以 GNU AGPL-3.0-or-later 发布，见 LICENSE.txt；
          随包第三方组件许可见「第三方许可.txt」。
"""

ENV_CHECK_BAT = """@echo off
chcp 936 >nul
setlocal enabledelayedexpansion
title {name} {en} - 运行环境检查
cd /d "%~dp0"

echo ============================================================
echo    {name} {en} {label}  运行环境检查
echo ============================================================
echo.

set "PROBLEM=0"

rem ---------- 1. 程序本体 ----------
if exist "%~dp0{exe}.exe" (
  echo [1/4] 主程序              : 正常
) else (
  echo [1/4] 主程序              : 缺失  {exe}.exe
  echo       这个 bat 必须和 {exe}.exe 放在同一个文件夹里。
  set "PROBLEM=1"
)

if exist "%~dp0_internal\\python313.dll" (
  echo [2/4] 内嵌运行时          : 正常
) else (
  echo [2/4] 内嵌运行时          : 缺失  _internal 目录
  echo       请重新解压完整的压缩包，不要只挑其中几个文件。
  set "PROBLEM=1"
)

rem ---------- 3. WebView2 运行时 ----------
set "WV2="
reg query "HKLM\\SOFTWARE\\WOW6432Node\\Microsoft\\EdgeUpdate\\Clients\\{{F3017226-FE2A-4295-8BDF-00C3A9A7E4C5}}" /v pv >nul 2>&1
if not errorlevel 1 set "WV2=1"
if not defined WV2 (
  reg query "HKLM\\SOFTWARE\\Microsoft\\EdgeUpdate\\Clients\\{{F3017226-FE2A-4295-8BDF-00C3A9A7E4C5}}" /v pv >nul 2>&1
  if not errorlevel 1 set "WV2=1"
)
if not defined WV2 (
  reg query "HKCU\\Software\\Microsoft\\EdgeUpdate\\Clients\\{{F3017226-FE2A-4295-8BDF-00C3A9A7E4C5}}" /v pv >nul 2>&1
  if not errorlevel 1 set "WV2=1"
)

if defined WV2 (
  echo [3/4] WebView2 运行时     : 已安装
) else (
  echo [3/4] WebView2 运行时     : 未安装  ^(原生窗口需要它^)
  if exist "%~dp0runtime\\MicrosoftEdgeWebView2Setup.exe" (
    echo       正在自动安装，需要联网，大约 1-2 分钟，请稍候...
    start /wait "" "%~dp0runtime\\MicrosoftEdgeWebView2Setup.exe" /silent /install
    reg query "HKCU\\Software\\Microsoft\\EdgeUpdate\\Clients\\{{F3017226-FE2A-4295-8BDF-00C3A9A7E4C5}}" /v pv >nul 2>&1
    if errorlevel 1 (
      echo       安装未完成。可以先双击「备用启动-浏览器模式.bat」正常使用，
      echo       稍后再联网重跑本脚本。
      set "PROBLEM=1"
    ) else (
      echo       安装完成。
    )
  ) else (
    echo       未找到内置安装器。请打开下面的地址手动安装后重试：
    echo       https://developer.microsoft.com/microsoft-edge/webview2/
    set "PROBLEM=1"
  )
)

rem ---------- 4. 数据目录可写 ----------
if not exist "%~dp0data" mkdir "%~dp0data" >nul 2>&1
(echo probe) > "%~dp0data\\.write_test.tmp" 2>nul
if exist "%~dp0data\\.write_test.tmp" (
  del /q "%~dp0data\\.write_test.tmp" >nul 2>&1
  echo [4/4] 数据目录可写        : 正常  data\\
) else (
  echo [4/4] 数据目录可写        : 不可写
  echo       程序在只读目录^（如压缩包内直接双击^）里无法保存数据，
  echo       请把整个文件夹解压到桌面或 D 盘后再运行。
  set "PROBLEM=1"
)

echo.
if "%PROBLEM%"=="0" (
  echo 环境检查通过，可以正常使用。
) else (
  echo 上面标了问题的地方处理好之后，再运行本脚本复查一次。
)
echo.
echo ------------------------------------------------------------
echo 按回车启动 {name}；不想现在启动就直接关闭本窗口。
pause
if exist "%~dp0{exe}.exe" start "" "%~dp0{exe}.exe"
"""

BROWSER_BAT = """@echo off
chcp 936 >nul
cd /d "%~dp0"
echo 正在用浏览器窗口启动 {name} ...
start "" "%~dp0{exe}.exe" --browser
timeout /t 2 >nul
"""


def bat_bytes(text: str) -> bytes:
    """批处理文件的正确落盘格式：GBK 编码 + **CRLF** 换行。

    踩过的坑：只写 LF 的话，cmd 解析 `if ... ( ... ) else ( ... )` 这类块时会
    按 CRLF 算行偏移，多字节中文一掺就整体错位 —— 表现为满屏
    「'xxx' 不是内部或外部命令」的碎片报错，最后 `pause` 也没执行到，
    窗口一闪就关（用户看到的就是「弹窗快速闪退」）。
    """
    normalized = text.replace("\r\n", "\n").replace("\n", "\r\n")
    return normalized.encode("gbk")


THIRD_PARTY = [
    # (importlib.metadata 名, 展示名, 许可证, 项目地址)
    ("pywebview", "pywebview", "BSD 3-Clause", "https://github.com/r0x0r/pywebview"),
    ("pythonnet", "pythonnet", "MIT", "https://github.com/pythonnet/pythonnet"),
    ("clr-loader", "clr-loader", "MIT", "https://github.com/pythonnet/clr-loader"),
]


def _dist_license_text(name: str) -> tuple[str, str]:
    """返回 (版本, 许可原文)。先读 dist-info/licenses/LICENSE*，再退回 METADATA 的 License 字段。

    打包版必须随附这些原文：BSD-3 与 MIT 都要求「二进制分发时复现版权声明与许可」。
    """
    from importlib import metadata

    try:
        dist = metadata.distribution(name)
    except metadata.PackageNotFoundError:
        return "", ""
    info = Path(getattr(dist, "_path", ""))
    if info.is_dir():
        for sub in (info / "licenses", info):
            if not sub.is_dir():
                continue
            for p in sorted(sub.iterdir()):
                if p.is_file() and p.name.upper().startswith(("LICENSE", "COPYING", "NOTICE")):
                    try:
                        return dist.version, p.read_text(encoding="utf-8", errors="replace").strip()
                    except OSError:
                        pass
    return dist.version, str(dist.metadata.get("License") or "").strip()


def _python_license_text() -> str:
    for cand in (Path(sys.base_prefix) / "LICENSE.txt", Path(sys.base_prefix) / "LICENSE"):
        if cand.is_file():
            try:
                return cand.read_text(encoding="utf-8", errors="replace").strip()
            except OSError:
                pass
    return ""


def collect_licenses(app_dir: Path) -> Path:
    """生成 第三方许可.txt，并把本项目 LICENSE 一起放进便携目录。"""
    lines = [
        f"{paths.APP_NAME} {paths.APP_EN_NAME} 第三方许可与声明",
        "=" * 60,
        "",
        f"本程序以 GNU AGPL-3.0-or-later 授权发布（见同目录 LICENSE.txt）。",
        "随包分发的第三方组件著作权归各自作者所有，按下列许可证分发。",
        "本文件为汇总，完整条款见各节原文。",
        "",
        "—— 1. Python 运行时（PSF License） ——",
        f"版本：{sys.version.split()[0]}    许可：Python Software Foundation License",
        "https://docs.python.org/3/license.html",
        "",
        _python_license_text() or "（未找到 Python 许可原文，请参考上面的地址）",
        "",
    ]
    for dist_name, label, lic, url in THIRD_PARTY:
        version, text = _dist_license_text(dist_name)
        lines += [
            f"—— {label}（{lic}） ——",
            f"版本：{version or '未知'}    项目：{url}",
            "",
            text or f"（未找到许可原文，请参考 {url}）",
            "",
        ]
    lines += [
        "—— PyInstaller 引导器（GPLv2 + bootloader exception） ——",
        "发行包内的 exe 引导器来自 PyInstaller，其许可含「打包产物可用任意许可分发」的例外条款，",
        "因此不会影响本程序的授权，也无须公开本程序源码。",
        "https://pyinstaller.org/en/stable/license.html",
        "",
        "—— Microsoft Edge WebView2 Runtime 引导安装器 ——",
        "runtime/MicrosoftEdgeWebView2Setup.exe 为微软官方原版安装器（数字签名：Microsoft Corporation），",
        "按微软的再分发条款随本程序提供，未做任何修改；该文件不适用本程序的许可证。",
        "https://developer.microsoft.com/microsoft-edge/webview2/",
        "",
    ]
    out = app_dir / "第三方许可.txt"
    out.write_text("\n".join(lines), encoding="utf-8-sig")
    lic_src = ROOT / "LICENSE"
    if lic_src.is_file():
        shutil.copy2(lic_src, app_dir / "LICENSE.txt")
    return out


def assemble_portable() -> Path:
    app_dir = DIST / APP_EXE
    if not app_dir.is_dir():
        raise SystemExit(f"未找到打包产物：{app_dir}")

    # 运行期数据绝不打进发布包
    for junk in ("data", "文档"):
        p = app_dir / junk
        if p.exists():
            shutil.rmtree(p, ignore_errors=True)

    (app_dir / "使用说明.txt").write_text(
        README_TXT.format(name=paths.APP_NAME, en=paths.APP_EN_NAME, exe=APP_EXE,
                          label=paths.VERSION_LABEL),
        encoding="utf-8-sig",
    )
    (app_dir / "更新记录.txt").write_bytes(changelog.to_plain_text().encode("utf-8-sig"))
    collect_licenses(app_dir)

    fmt = dict(name=paths.APP_NAME, en=paths.APP_EN_NAME, exe=APP_EXE,
               label=paths.VERSION_LABEL)
    (app_dir / "备用启动-浏览器模式.bat").write_bytes(
        bat_bytes(BROWSER_BAT.format(**fmt)))
    (app_dir / "检查运行环境.bat").write_bytes(
        bat_bytes(ENV_CHECK_BAT.format(**fmt)))

    # WebView2 引导安装器（约 1.9 MB）：没装运行时的机器可以直接离线安装
    if RUNTIME_SRC.is_dir():
        (app_dir / "runtime").mkdir(exist_ok=True)
        for f in RUNTIME_SRC.iterdir():
            if f.is_file():
                shutil.copy2(f, app_dir / "runtime" / f.name)
    return app_dir


def make_zip(src: Path, name: str) -> Path:
    RELEASE.mkdir(exist_ok=True)
    out = RELEASE / name
    if out.exists():
        out.unlink()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED, compresslevel=6) as zf:
        for path in sorted(src.rglob("*")):
            if path.is_dir():
                continue
            if "__pycache__" in path.parts:
                continue
            rel = path.relative_to(src)
            if rel.parts and rel.parts[0] == "data":
                continue          # 双保险：运行期数据不进包
            zf.write(path, arcname=str(Path(src.name) / rel))
    return out


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--skip-pyinstaller", action="store_true")
    args = parser.parse_args()

    started = time.time()
    make_changelog()
    if not args.skip_pyinstaller:
        make_icon()
        pyinstaller()
    app_dir = assemble_portable()
    size = sum(f.stat().st_size for f in app_dir.rglob("*") if f.is_file()) / 1024 / 1024
    print(f"便携目录：{app_dir}  ({size:.1f} MB)")
    p = make_zip(app_dir, f"{APP_EXE}_{ZIP_TAG}_便携版.zip")
    print(f"发布包：{p}  ({p.stat().st_size / 1024 / 1024:.1f} MB)")
    print(f"耗时 {time.time() - started:.1f}s")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
