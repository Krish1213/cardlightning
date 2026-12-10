"""英语快卡 CardLightning · 启动入口。

用法：
    python -m app.main              # 打开桌面窗口
    python -m app.main --server-only # 只起本地服务（调试/自动化测试用）
    python -m app.main --self-check  # 环境自检（写 data/selfcheck.json 后退出）
"""
from __future__ import annotations

import argparse
import ctypes
import logging
import os
import subprocess
import sys
import time
from logging.handlers import RotatingFileHandler
from pathlib import Path

from . import paths, server

log = logging.getLogger("cardlightning")

WINDOW_TITLE = f"{paths.APP_NAME} {paths.APP_EN_NAME}"

ENV_HELP = (
    "请先双击程序目录里的「检查运行环境.bat」，它会检测并自动安装缺失的运行组件"
    "（主要是 Microsoft Edge WebView2 运行时）。\n\n"
    "装好后重新双击程序即可；也可以直接双击「备用启动-浏览器模式.bat」先用起来。"
)


def setup_logging() -> None:
    try:
        handler = RotatingFileHandler(paths.log_path(), maxBytes=1_500_000, backupCount=2,
                                      encoding="utf-8")
        handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s"))
        root = logging.getLogger()
        root.setLevel(logging.INFO)
        root.addHandler(handler)
    except Exception:
        pass
    if sys.stderr and not getattr(sys, "frozen", False):
        sh = logging.StreamHandler()
        sh.setFormatter(logging.Formatter("%(levelname)s %(message)s"))
        logging.getLogger().addHandler(sh)


def enable_dpi_awareness() -> None:
    if sys.platform != "win32":
        return
    for api in ("SetProcessDpiAwarenessContext", "SetProcessDpiAwareness", "SetProcessDPIAware"):
        try:
            if api == "SetProcessDpiAwarenessContext":
                ctypes.windll.user32.SetProcessDpiAwarenessContext(-4)  # PER_MONITOR_AWARE_V2
            elif api == "SetProcessDpiAwareness":
                ctypes.windll.shcore.SetProcessDpiAwareness(1)
            else:
                ctypes.windll.user32.SetProcessDPIAware()
            return
        except Exception:
            continue


def _messagebox(text: str, title: str = WINDOW_TITLE) -> None:
    try:
        ctypes.windll.user32.MessageBoxW(None, text, title, 0x10)
    except Exception:
        print(f"{title}: {text}", file=sys.stderr)


def _browser_candidates() -> list[str]:
    """找本机可用的 Edge / Chrome（不写死盘符与用户名）。"""
    found: list[str] = []
    for base in (os.environ.get("ProgramFiles(x86)"), os.environ.get("ProgramFiles"),
                 os.environ.get("LOCALAPPDATA")):
        if not base:
            continue
        for rel in (r"Microsoft\Edge\Application\msedge.exe",
                    r"Google\Chrome\Application\chrome.exe"):
            found.append(str(Path(base) / rel))
    # 环境变量缺失时（部分精简系统）再兜底两个标准位置
    found.append(r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe")
    found.append(r"C:\Program Files\Microsoft\Edge\Application\msedge.exe")
    seen: set[str] = set()
    out: list[str] = []
    for f in found:
        key = f.lower()
        if key in seen:
            continue
        seen.add(key)
        if Path(f).exists():
            out.append(f)
    return out


def _app_mode(url: str) -> bool:
    """无 pywebview / 无 WebView2 时的兜底：用 Edge/Chrome 的应用窗口打开。"""
    for exe in _browser_candidates():
        profile = paths.data_root() / "browser-profile"
        profile.mkdir(parents=True, exist_ok=True)
        try:
            subprocess.Popen([exe, f"--app={url}", "--window-size=1320,880",
                              f"--user-data-dir={profile}", "--no-first-run",
                              "--no-default-browser-check"])
            return True
        except Exception as e:  # noqa: BLE001
            log.warning("launch browser failed: %s", e)
    return False


def _open_plain_browser(url: str) -> None:
    import webbrowser

    try:
        webbrowser.open(url)
    except Exception:  # noqa: BLE001
        pass


def run_window(url: str) -> None:
    try:
        import webview  # noqa: PLC0415
    except Exception as e:  # noqa: BLE001
        log.warning("pywebview 不可用：%s", e)
        if not _app_mode(url):
            _open_plain_browser(url)
        return

    webview.create_window(
        WINDOW_TITLE,
        url,
        width=1340,
        height=880,
        min_size=(1080, 700),
        background_color="#f6f4fe",
        text_select=False,
        easy_drag=False,
        confirm_close=False,
    )
    try:
        webview.start(gui="edgechromium", private_mode=False, debug=False)
    except Exception as e:  # noqa: BLE001
        log.warning("WebView2 启动失败，回退浏览器模式：%s", e)
        if not _app_mode(url):
            _open_plain_browser(url)
            _messagebox(
                f"原生窗口启动失败（{e}）。\n\n已尝试用浏览器窗口打开；若没有出现，"
                f"请手动在浏览器访问：\n{url}\n\n{ENV_HELP}"
            )


def _webview2_version() -> str:
    """读 WebView2 运行时版本；读不到返回空串。

    三个位置都要看：64 位 HKLM、32 位视图 HKLM、当前用户安装（无管理员权限时落在 HKCU）。
    """
    try:
        import winreg  # noqa: PLC0415
    except Exception:
        return ""
    guid = "{F3017226-FE2A-4295-8BDF-00C3A9A7E4C5}"
    targets = [
        (winreg.HKEY_LOCAL_MACHINE, rf"SOFTWARE\WOW6432Node\Microsoft\EdgeUpdate\Clients\{guid}"),
        (winreg.HKEY_LOCAL_MACHINE, rf"SOFTWARE\Microsoft\EdgeUpdate\Clients\{guid}"),
        (winreg.HKEY_CURRENT_USER, rf"Software\Microsoft\EdgeUpdate\Clients\{guid}"),
    ]
    for hive, key_path in targets:
        try:
            with winreg.OpenKey(hive, key_path) as key:
                value, _ = winreg.QueryValueEx(key, "pv")
                if str(value).strip():
                    return str(value)
        except Exception:
            continue
    return ""


def environment_report() -> dict:
    """环境体检结果（自检模式与启动前判断共用）。"""
    import platform

    vc = "bundled" if (paths.resource_root() / "VCRUNTIME140.dll").exists() else "system"
    return {
        "os": platform.platform(),
        "python": sys.version.split()[0],
        "frozen": paths.is_frozen(),
        "webview2": _webview2_version(),
        "webview2_ok": bool(_webview2_version()),
        "vc_runtime": vc,
    }


def self_check() -> int:
    """诊断模式：不开窗口，把运行环境与关键依赖写进 data/selfcheck.json。"""
    import json
    import platform

    report: dict = {
        "app": paths.APP_NAME,
        "version": paths.VERSION,
        "label": paths.VERSION_LABEL,
        "frozen": paths.is_frozen(),
        "python": sys.version.split()[0],
        "platform": platform.platform(),
        "executable": sys.executable,
        "resource_root": str(paths.resource_root()),
        "data_root": str(paths.data_root()),
        "environment": environment_report(),
    }
    try:
        import webview  # noqa: PLC0415

        report["pywebview"] = getattr(webview, "__version__", "installed")
    except Exception as e:  # noqa: BLE001
        report["pywebview"] = f"IMPORT FAILED: {e}"
    try:
        import clr  # noqa: PLC0415,F401

        report["pythonnet"] = "ok"
    except Exception as e:  # noqa: BLE001
        report["pythonnet"] = f"IMPORT FAILED: {e}"
    report["webview2_runtime"] = _webview2_version() or "not found"
    try:
        from . import storage  # noqa: PLC0415

        storage.init()
        storage.stats()
        report["database"] = "ok"
    except Exception as e:  # noqa: BLE001
        report["database"] = f"FAILED: {e}"
    try:
        from . import params as _params  # noqa: PLC0415

        body, _notes = _params.build_body("deepseek", {"top_p": 0.9, "thinking": "enabled"},
                                          "deepseek-flash")
        report["params"] = ("ok" if body.get("top_p") == 0.9
                            and body.get("thinking") == {"type": "enabled"} else "unexpected")
    except Exception as e:  # noqa: BLE001
        report["params"] = f"FAILED: {e}"
    try:
        from . import renderer, models  # noqa: PLC0415

        pair = renderer.render_pair(models.finalize("word", {"headword": "test"}))
        report["renderer"] = "ok" if pair["front"] else "empty"
    except Exception as e:  # noqa: BLE001
        report["renderer"] = f"FAILED: {e}"
    try:
        from . import changelog as _changelog  # noqa: PLC0415

        report["changelog"] = f"{len(_changelog.RELEASES)} releases"
    except Exception as e:  # noqa: BLE001
        report["changelog"] = f"FAILED: {e}"
    try:
        httpd, port = server.start(port=0)
        report["http"] = f"ok:{port}"
        httpd.shutdown()
    except Exception as e:  # noqa: BLE001
        report["http"] = f"FAILED: {e}"

    target = paths.data_root() / "selfcheck.json"
    target.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    try:
        print(json.dumps(report, ensure_ascii=False, indent=2), flush=True)
    except Exception:
        pass
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="cardlightning", add_help=True)
    parser.add_argument("--server-only", action="store_true", help="只启动本地服务，不开窗口")
    parser.add_argument("--port", type=int, default=0, help="指定端口（默认自动）")
    parser.add_argument("--print-port", action="store_true", help="把端口打印到 stdout")
    parser.add_argument("--self-check", action="store_true", help="诊断模式：检查环境后退出")
    parser.add_argument("--browser", action="store_true", help="用浏览器应用窗口打开（不依赖 WebView2 组件）")
    args = parser.parse_args(argv)

    enable_dpi_awareness()
    setup_logging()
    if args.self_check:
        return self_check()

    httpd, port = server.start(port=args.port)
    url = f"http://127.0.0.1:{port}/"
    log.info("服务已启动：%s", url)
    if args.print_port:
        print(f"PORT={port}", flush=True)

    if args.browser:
        if not _app_mode(url):
            _open_plain_browser(url)
        log.info("浏览器模式已启动：%s", url)
        try:
            while True:
                time.sleep(3600)
        except KeyboardInterrupt:
            pass
        finally:
            httpd.shutdown()
        return 0

    if args.server_only:
        print(f"CardLightning server ready at {url}", flush=True)
        try:
            while True:
                time.sleep(3600)
        except KeyboardInterrupt:
            pass
        finally:
            httpd.shutdown()
        return 0

    try:
        run_window(url)
    except Exception as e:  # noqa: BLE001
        log.exception("窗口异常")
        _messagebox(f"启动失败：{e}\n\n日志：{paths.log_path()}\n\n{ENV_HELP}")
        return 1
    finally:
        try:
            httpd.shutdown()
        except Exception:
            pass
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
