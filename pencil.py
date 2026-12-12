"""Превращает картинку (график, чертёж, схему) в «рисунок карандашом» с прозрачным фоном.

Вход: любое PIL-изображение на светлом/прозрачном фоне. Выход: RGBA, где белое стало прозрачным,
а тёмное/цветное — штрихом карандаша с лёгкой зернистостью бумаги.
"""
from __future__ import annotations

import numpy as np
import cv2
from PIL import Image, ImageFilter

PENCIL_RGB = (75, 80, 85)                       # простой графитовый карандаш
PENCIL_COLORS = {
    "graphite": PENCIL_RGB,
    "blue": (40, 70, 170),
    "red": (190, 45, 45),
    "green": (40, 130, 70),
}


def to_pencil(im: Image.Image, color: tuple | str | None = "graphite", strength: float = 0.92,
              grain: float = 0.22, seed: int = 7) -> Image.Image:
    """color=None — сохранить исходные цвета (цветные карандаши), иначе — один цвет карандаша."""
    if isinstance(color, str):
        color = PENCIL_COLORS.get(color, PENCIL_RGB)
    rgba = np.asarray(im.convert("RGBA"), dtype=np.float32) / 255.0
    rgb, a = rgba[..., :3], rgba[..., 3]
    white = rgb.min(axis=2)                              # 1 = белая бумага
    ink = (1.0 - white) * a                              # «сколько грифеля» в пикселе
    ink = np.clip(ink * 1.15, 0, 1)
    out = np.zeros(rgba.shape, dtype=np.float32)
    if color is None:
        denom = np.maximum(1.0 - white, 1e-3)[..., None]
        base = np.clip((rgb - white[..., None]) / denom, 0, 1)      # «чистый» цвет без белой подмеси
        out[..., :3] = base * 0.85                                   # цветной карандаш чуть приглушён
    else:
        out[..., :3] = np.array(color, dtype=np.float32) / 255.0
    rng = np.random.default_rng(seed)
    noise = rng.random(ink.shape).astype(np.float32)
    noise = np.asarray(Image.fromarray((noise * 255).astype(np.uint8)).filter(ImageFilter.GaussianBlur(0.6)),
                       dtype=np.float32) / 255.0
    tex = 1.0 - grain * (noise - 0.5) * 2.0 * (ink > 0.05)           # зерно только на штрихах
    out[..., 3] = np.clip(ink * strength * tex, 0, 1)
    rgba_out=(out * 255).astype(np.uint8)
    # Organic line tremor. Deliberately bounded to ~1.5 source pixels:
    # graph points stay mathematically accurate within display resolution.
    h,w=rgba_out.shape[:2]
    if w>=160 and h>=120:
        field_rng=np.random.default_rng(seed+31)
        gh=max(3,int(h/75));gw=max(3,int(w/75))
        xx=field_rng.normal(0,1,(gh,gw)).astype(np.float32)
        yy=field_rng.normal(0,1,(gh,gw)).astype(np.float32)
        xx=cv2.resize(xx,(w,h),interpolation=cv2.INTER_CUBIC)
        yy=cv2.resize(yy,(w,h),interpolation=cv2.INTER_CUBIC)
        xx=np.clip(xx,-1.6,1.6)*0.85
        yy=np.clip(yy,-1.6,1.6)*0.85
        mx=np.broadcast_to(np.arange(w,dtype=np.float32),(h,w)) + xx
        my=np.broadcast_to(np.arange(h,dtype=np.float32)[:,None],(h,w)) + yy
        rgba_out=cv2.remap(rgba_out,mx,my,cv2.INTER_LINEAR,borderMode=cv2.BORDER_CONSTANT,borderValue=(0,0,0,0))
    return Image.fromarray(rgba_out, "RGBA")


def figure_to_image(fig, dpi: int = 220) -> Image.Image:
    """matplotlib-фигура -> RGBA с белым фоном (дальше to_pencil)."""
    import io
    buf = io.BytesIO()
    fig.savefig(buf, format="png", dpi=dpi, facecolor="white", bbox_inches="tight", pad_inches=0.05)
    buf.seek(0)
    return Image.open(buf).convert("RGBA")
