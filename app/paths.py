"""路径解析：兼顾开发态（源码运行）与冻结态（PyInstaller onedir 打包）。

便携原则：所有可写数据都落在程序目录下的 data/ 子目录，跟着文件夹走。
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

APP_ID = "cardlightning"
APP_NAME = "英语快卡"
APP_EN_NAME = "CardLightning"
VERSION = "0.2.0"
CHANNEL = "beta"
VERSION_LABEL = f"{CHANNEL} {VERSION}"

# 对外信息：设置 → 关于 里展示，也是「打开项目主页」的目标
PROJECT_URL = "https://github.com/Krish1213/CardLightning"
LICENSE_ID = "AGPL-3.0-or-later"

# 环境变量：新名字优先，兼容旧版（老脚本/老文档仍在用 LEXIFORGE_DATA_DIR）
ENV_DATA_DIR = "CARD_LIGHTNING_DATA_DIR"
ENV_DATA_DIR_LEGACY = "LEXIFORGE_DATA_DIR"


def is_frozen() -> bool:
    return bool(getattr(sys, "frozen", False))


def resource_root() -> Path:
    """只读资源根目录（web/、assets/ 所在处）。"""
    meipass = getattr(sys, "_MEIPASS", None)
    if meipass:
        return Path(meipass)
    return Path(__file__).resolve().parent.parent


def app_root() -> Path:
    """程序根目录（exe 所在目录；开发态为工程根）。"""
    if is_frozen():
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent.parent


_DATA_ROOT_CACHE: tuple[str, Path] | None = None


def _writable(p: Path) -> bool:
    """能否在该目录写文件。

    注意：只以「写得进去」为准，不要求「删得掉」——某些安全软件会拦截删除动作，
    若把删除失败当成不可写，程序会静默改存到用户目录，用户会以为数据丢了。
    """
    try:
        p.mkdir(parents=True, exist_ok=True)
        probe = p / f".write_probe_{os.getpid()}"
        probe.write_bytes(b"ok")
        try:
            probe.unlink()
        except Exception:
            pass
        return True
    except Exception:
        return False


def _data_dir_override() -> str:
    return (os.environ.get(ENV_DATA_DIR, "")
            or os.environ.get(ENV_DATA_DIR_LEGACY, ""))


def data_root() -> Path:
    """可写数据根目录。优先程序目录（真便携），不可写时回退到用户目录。

    可用环境变量 CARD_LIGHTNING_DATA_DIR 覆盖（自动化测试 / 多实例隔离用）。
    """
    global _DATA_ROOT_CACHE
    override = _data_dir_override()
    if _DATA_ROOT_CACHE and _DATA_ROOT_CACHE[0] == override:
        return _DATA_ROOT_CACHE[1]

    if override:
        p = Path(override).expanduser()
        p.mkdir(parents=True, exist_ok=True)
    else:
        candidate = app_root() / "data"
        if _writable(candidate):
            p = candidate
        else:
            p = Path(os.environ.get("LOCALAPPDATA", str(Path.home()))) / APP_EN_NAME / "data"
            p.mkdir(parents=True, exist_ok=True)
    _DATA_ROOT_CACHE = (override, p)
    return p


def exports_dir() -> Path:
    p = data_root() / "exports"
    p.mkdir(parents=True, exist_ok=True)
    return p


def backups_dir() -> Path:
    p = data_root() / "backups"
    p.mkdir(parents=True, exist_ok=True)
    return p


def db_path() -> Path:
    return data_root() / "cards.db"


def config_path() -> Path:
    return data_root() / "config.json"


def log_path() -> Path:
    return data_root() / "app.log"


def web_root() -> Path:
    return resource_root() / "web"
