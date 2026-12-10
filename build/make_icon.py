"""生成应用图标：扁平化风格「魔杖」。

设计要点
--------
* 底板：紫→粉对角渐变圆角方块（与界面强调色同源）
* 主体：一支斜置魔杖，白色杖身 + 浅粉握柄，视觉重心在右上角的四角星
* 全部纯几何绘制 + 4 倍超采样后逐尺寸 LANCZOS 下采样，16 px 也不糊
* 不依赖任何外部素材，重装环境一键复现

    python build/make_icon.py
"""
from __future__ import annotations

import math
from pathlib import Path

from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parent.parent
ASSETS = ROOT / "assets"

GRAD_A = (123, 92, 255)      # #7B5CFF
GRAD_B = (255, 94, 168)      # #FF5EA8
WAND = (255, 255, 255)
GRIP = (255, 217, 236)       # #FFD9EC
GRIP_BAND = (255, 139, 191)  # #FF8BBF
SS = 4                       # 超采样倍数

ICO_SIZES = [(256, 256), (128, 128), (64, 64), (48, 48), (32, 32), (24, 24), (16, 16)]


# ----------------------------------------------------------------- 基础工具
def gradient_square(size: int) -> Image.Image:
    """对角（左上→右下）线性渐变。小尺寸画再放大：渐变本身平滑，省时间。"""
    base = 512
    img = Image.new("RGB", (base, base))
    px = img.load()
    for y in range(base):
        for x in range(base):
            t = (x + y) / (2 * (base - 1))
            px[x, y] = (
                round(GRAD_A[0] + (GRAD_B[0] - GRAD_A[0]) * t),
                round(GRAD_A[1] + (GRAD_B[1] - GRAD_A[1]) * t),
                round(GRAD_A[2] + (GRAD_B[2] - GRAD_A[2]) * t),
            )
    return img.resize((size, size), Image.BICUBIC)


def rounded_mask(size: int, radius: float) -> Image.Image:
    mask = Image.new("L", (size, size), 0)
    ImageDraw.Draw(mask).rounded_rectangle([0, 0, size - 1, size - 1], radius=radius, fill=255)
    return mask


def capsule(draw: ImageDraw.ImageDraw, a: tuple[float, float], b: tuple[float, float],
            half_width: float, fill) -> None:
    """圆头粗线 = 中心线 + 两端圆。"""
    draw.line([a, b], fill=fill, width=int(half_width * 2))
    for cx, cy in (a, b):
        r = half_width
        draw.ellipse([cx - r, cy - r, cx + r, cy + r], fill=fill)


def star4(draw: ImageDraw.ImageDraw, center: tuple[float, float], outer: float,
          inner_ratio: float, fill) -> None:
    """四角星（尖角向外、凹边向内的 sparkle）。"""
    cx, cy = center
    inner = outer * inner_ratio
    pts = []
    for i in range(8):
        ang = -math.pi / 2 + i * math.pi / 4
        r = outer if i % 2 == 0 else inner
        pts.append((cx + r * math.cos(ang), cy + r * math.sin(ang)))
    draw.polygon(pts, fill=fill)


# ----------------------------------------------------------------- 绘制
def build_master() -> Image.Image:
    size = 1024 * SS
    bg = gradient_square(size).convert("RGBA")
    icon = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    icon.paste(bg, (0, 0), rounded_mask(size, size * 0.235))

    draw = ImageDraw.Draw(icon, "RGBA")

    # ---- 魔杖：从左下到右上，握柄在左下 ----
    p0 = (size * 0.222, size * 0.812)   # 柄尾
    p1 = (size * 0.585, size * 0.450)   # 杖尖
    half_w = size * 0.050
    split = 0.32                         # 握柄占杖长的比例

    mid = (p0[0] + (p1[0] - p0[0]) * split, p0[1] + (p1[1] - p0[1]) * split)
    capsule(draw, p0, mid, half_w, GRIP)
    capsule(draw, mid, p1, half_w, WAND)

    # 握柄上的细纹（两条，斜向随杖身）
    dx, dy = p1[0] - p0[0], p1[1] - p0[1]
    length = math.hypot(dx, dy)
    ux, uy = dx / length, dy / length
    nx, ny = -uy, ux
    for t in (0.145, 0.245):
        cx, cy = p0[0] + dx * t, p0[1] + dy * t
        band = half_w * 0.80
        capsule(draw,
                (cx - nx * band, cy - ny * band),
                (cx + nx * band, cy + ny * band),
                size * 0.0075, GRIP_BAND)

    # ---- 杖尖火花：主星 + 两颗小星 ----
    star4(draw, (size * 0.747, size * 0.288), size * 0.152, 0.26, WAND)
    star4(draw, (size * 0.487, size * 0.292), size * 0.072, 0.28, (255, 255, 255, 240))

    return icon


def main() -> int:
    ASSETS.mkdir(parents=True, exist_ok=True)
    master = build_master()

    big = master.resize((1024, 1024), Image.LANCZOS)
    big.resize((512, 512), Image.LANCZOS).save(ASSETS / "icon.png", "PNG", optimize=True)

    big.save(ASSETS / "icon.ico", format="ICO", sizes=ICO_SIZES)
    print(f"icon.ico / icon.png written to {ASSETS}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
