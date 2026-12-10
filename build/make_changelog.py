"""从 app/changelog.py 生成 CHANGELOG.md（可选再生成便携版的 更新记录.txt）。

    python build/make_changelog.py            # 只刷新 CHANGELOG.md
    python build/make_changelog.py --plain <路径>   # 额外写一份纯文本更新记录
"""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from app import changelog  # noqa: E402


def _utf8_stdio() -> None:
    """强制 UTF-8 输出。

    GitHub Actions 的 Windows runner 控制台是 cp1252（英文 locale），
    直接 print 中文会抛 UnicodeEncodeError → 退出码 1 → CI 显示「检查失败」，
    但内容其实是好的。这一层是给 CI 兜底的。
    """
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")     # type: ignore[attr-defined]
        except (AttributeError, ValueError):
            pass


def _read_text(path: Path) -> str:
    """读文件并归一化：去 BOM、CRLF → LF（防 core.autocrlf 干扰比较）。"""
    raw = path.read_bytes()
    if raw.startswith(b"\xef\xbb\xbf"):
        raw = raw[3:]
    return raw.decode("utf-8", "replace").replace("\r\n", "\n")


def main(argv: list[str]) -> int:
    _utf8_stdio()
    target = ROOT / "CHANGELOG.md"
    expected = changelog.to_markdown()

    # --check：CI 用，只校验不写入（改了 changelog.py 却忘了刷新 CHANGELOG.md 时直接失败）
    if "--check" in argv:
        current = _read_text(target) if target.exists() else ""
        if current.strip() != expected.strip():
            print("CHANGELOG.md 与 app/changelog.py 不一致 —— 请运行 python build/make_changelog.py")
            return 1
        print("CHANGELOG.md 与版本数据一致")
        return 0

    target.write_text(expected, encoding="utf-8", newline="\n")
    print(f"changelog written: {target}")

    if "--plain" in argv:
        idx = argv.index("--plain")
        if idx + 1 < len(argv):
            out = Path(argv[idx + 1])
            out.parent.mkdir(parents=True, exist_ok=True)
            out.write_bytes(changelog.to_plain_text().encode("utf-8"))
            print(f"plain changelog written: {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
