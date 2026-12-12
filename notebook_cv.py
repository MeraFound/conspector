# -*- coding: utf-8 -*-
"""Подготовка пользовательской тетради по фото.

    prepare_custom_notebook(source) -> dict

source — путь к файлу или bytes. Результат:

    {"ok": bool, "reason": str | None,
     "image": PIL.Image (RGB, 1650x2340) | None,
     "layout": {...}, "warnings": [str, ...]}

Допущения (документированы намеренно):
  * в кадре ОДИН лист тетради (одиночная страница или разворот, из которого
    берётся самый заметный прямоугольник); верх листа сверху кадра, а для
    «лежачего» листа — верх листа слева (поворот на 90° по часовой стрелке
    у нас не определяется; перевёрнутый на 180° лист НЕ распознаётся);
  * разметка (клетка/линейка) нужна только чтобы определить шаг строк;
    рукописные записи на листе остаются на фоне как есть;
  * алгоритм детерминированный: numpy + OpenCV + Pillow, без ML.

layout (координаты в пикселях выпрямленного листа 1650x2340):
  kind          grid | lines | blank
  start_y       y линии, на которую «садится» первая строка (anchor 'ls')
  line_step     шаг строк текста (grid: 2*cell; lines: k*pitch, k — минимальное
                целое, при котором шаг >= ~70 px; blank: 45)
  cell          шаг разлиновки по вертикали (расстояние между линиями), либо None
  left_margin / right_margin / bottom_margin — отступы текста
  extra:        pitch (float), cell_x, font_scale (= line_step/40, масштаб шрифта
                относительно штатных фонов), margin_side ('left'|'right'|None)
"""
from __future__ import annotations

import io
import os

import cv2
import numpy as np
from PIL import Image, ImageOps

PAGE_W, PAGE_H = 1650, 2340
MAX_PIXELS = 80_000_000
DET_LONG = 1000      # длинная сторона картинки для поиска листа
FULL_LONG = 3200     # длинная сторона рабочей картинки для warp
MIN_TEXT_STEP = 70   # минимальный шаг строк для lines (≈6 мм на странице А5/А4)

cv2.setNumThreads(2)


class _Reject(Exception):
    def __init__(self, reason: str):
        super().__init__(reason)
        self.reason = reason


# ----------------------------------------------------------------------------
# загрузка
# ----------------------------------------------------------------------------
def _load(source) -> np.ndarray:
    try:
        if isinstance(source, (bytes, bytearray, memoryview)):
            fp = io.BytesIO(bytes(source))
        else:
            with open(os.fspath(source), "rb") as f:
                fp = io.BytesIO(f.read())
        im = Image.open(fp)
        w, h = im.size
    except Exception:
        raise _Reject("Не удалось открыть файл как фото. Отправьте снимок тетради в формате JPG или PNG.")
    if w * h > MAX_PIXELS:
        raise _Reject("Фото слишком большое (больше 80 Мп). Уменьшите разрешение камеры и отправьте снова.")
    if min(w, h) < 400:
        raise _Reject("Фото слишком маленькое. Нужен снимок хотя бы 800×600 пикселей.")
    try:
        if im.format == "JPEG":
            r = FULL_LONG / max(w, h)
            if r < 1:
                im.draft("RGB", (max(1, int(w * r)), max(1, int(h * r))))
        im = ImageOps.exif_transpose(im).convert("RGB")
        arr = np.ascontiguousarray(np.asarray(im)[:, :, ::-1])
    except Exception:
        raise _Reject("Не удалось прочитать фото. Попробуйте отправить другой снимок.")
    m = max(arr.shape[:2])
    if m > FULL_LONG:
        s = FULL_LONG / m
        arr = cv2.resize(arr, (int(arr.shape[1] * s), int(arr.shape[0] * s)), interpolation=cv2.INTER_AREA)
    return arr


# ----------------------------------------------------------------------------
# геометрия
# ----------------------------------------------------------------------------
def _order(q: np.ndarray) -> np.ndarray:
    """TL,TR,BR,BL (по часовой, старт — вершина с min x+y)."""
    q = np.asarray(q, np.float64).reshape(4, 2)
    c = q.mean(0)
    ang = np.arctan2(q[:, 1] - c[1], q[:, 0] - c[0])
    q = q[np.argsort(ang)]            # в координатах изображения (y вниз) это по часовой
    i = int(np.argmin(q.sum(1)))
    return np.roll(q, -i, axis=0)


def _intersect(a, b, c, d):
    r = b - a
    s = d - c
    den = r[0] * s[1] - r[1] * s[0]
    if abs(den) < 1e-9:
        return None
    t = ((c[0] - a[0]) * s[1] - (c[1] - a[1]) * s[0]) / den
    return a + t * r


def _hull_to_quad(hull: np.ndarray):
    peri = cv2.arcLength(hull, True)
    P = cv2.approxPolyDP(hull, 0.004 * peri, True).reshape(-1, 2).astype(np.float64)
    if len(P) < 4:
        return None
    c = P.mean(0)
    far = 3.0 * np.hypot(*(P.max(0) - P.min(0)))
    while len(P) > 4:
        n = len(P)
        best, best_i, best_p = None, None, None
        for i in range(n):
            a, b, cc, d = P[(i - 1) % n], P[i], P[(i + 1) % n], P[(i + 2) % n]
            p = _intersect(a, b, cc, d)
            if p is None or np.hypot(*(p - c)) > far:
                continue
            if np.dot(p - b, b - a) <= 0 or np.dot(p - cc, cc - d) <= 0:
                continue
            area = 0.5 * abs((p[0] - b[0]) * (cc[1] - b[1]) - (p[1] - b[1]) * (cc[0] - b[0]))
            if best is None or area < best:
                best, best_i, best_p = area, i, p
        if best is None:
            box = cv2.boxPoints(cv2.minAreaRect(hull))
            return box.astype(np.float64)
        i = best_i
        j = (i + 1) % n
        new = []
        for k in range(n):
            if k == i:
                new.append(best_p)
            elif k == j:
                continue
            else:
                new.append(P[k])
        P = np.array(new)
    return P


def _side_lengths(q):
    q = _order(q)
    top = np.hypot(*(q[1] - q[0]))
    right = np.hypot(*(q[2] - q[1]))
    bottom = np.hypot(*(q[2] - q[3]))
    left = np.hypot(*(q[3] - q[0]))
    return top, right, bottom, left


def _angles_ok(q) -> bool:
    q = _order(q)
    for i in range(4):
        v1 = q[(i - 1) % 4] - q[i]
        v2 = q[(i + 1) % 4] - q[i]
        cosv = np.dot(v1, v2) / (np.hypot(*v1) * np.hypot(*v2) + 1e-9)
        ang = np.degrees(np.arccos(np.clip(cosv, -1, 1)))
        if ang < 50 or ang > 130:
            return False
    return True


# ----------------------------------------------------------------------------
# кандидаты на границы листа
# ----------------------------------------------------------------------------
def _masks(det: np.ndarray):
    h, w = det.shape[:2]
    gray = cv2.cvtColor(det, cv2.COLOR_BGR2GRAY)
    blur = cv2.GaussianBlur(gray, (7, 7), 0)
    hsv = cv2.cvtColor(det, cv2.COLOR_BGR2HSV)
    lab = cv2.cvtColor(det, cv2.COLOR_BGR2LAB).astype(np.float32)
    out = []

    _, m = cv2.threshold(blur, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)
    out.append(("otsu+", m))
    out.append(("otsu-", 255 - m))

    sat = cv2.GaussianBlur(hsv[:, :, 1], (7, 7), 0)
    _, ms = cv2.threshold(sat, 0, 255, cv2.THRESH_BINARY_INV + cv2.THRESH_OTSU)
    out.append(("lowsat", ms))

    # расстояние до цвета рамки кадра (если лист не касается краёв — это стол)
    bw = max(4, int(0.03 * min(h, w)))
    ring = np.concatenate([lab[:bw].reshape(-1, 3), lab[-bw:].reshape(-1, 3),
                           lab[:, :bw].reshape(-1, 3), lab[:, -bw:].reshape(-1, 3)])
    med = np.median(ring, axis=0)
    dist = np.linalg.norm(lab - med, axis=2)
    dist8 = np.clip(dist * 4, 0, 255).astype(np.uint8)
    dist8 = cv2.GaussianBlur(dist8, (7, 7), 0)
    _, md = cv2.threshold(dist8, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)
    out.append(("border-dist", md))

    # k-means по цвету (маленькая картинка), «бумага» = светлый и малохроматичный кластер
    small = cv2.resize(lab, (160, int(160 * h / w)), interpolation=cv2.INTER_AREA).reshape(-1, 3)
    for k in (2, 3):
        cv2.setRNGSeed(12345)
        crit = (cv2.TERM_CRITERIA_EPS + cv2.TERM_CRITERIA_MAX_ITER, 20, 0.5)
        _, labels, centers = cv2.kmeans(small, k, None, crit, 3, cv2.KMEANS_PP_CENTERS)
        scores = centers[:, 0] - 0.7 * np.hypot(centers[:, 1] - 128, centers[:, 2] - 128)
        idx = int(np.argmax(scores))
        lm = (labels.reshape(-1) == idx).astype(np.uint8).reshape(small.shape[0] // 1, -1) if False else None
        sh = (int(160 * h / w), 160)
        lm = (labels.reshape(sh) == idx).astype(np.uint8) * 255
        lm = cv2.resize(lm, (w, h), interpolation=cv2.INTER_LINEAR)
        lm = cv2.threshold(lm, 127, 255, cv2.THRESH_BINARY)[1]
        out.append((f"kmeans{k}", lm))
    return out


def _quads_from_mask(mask: np.ndarray, topn: int = 2):
    h, w = mask.shape
    res = []
    if mask.mean() < 255 * 0.03 or mask.mean() > 255 * 0.985:
        return res
    kc = np.ones((9, 9), np.uint8)
    base = cv2.morphologyEx(mask, cv2.MORPH_CLOSE, kc)
    ko = max(5, int(0.025 * max(h, w))) | 1
    variants = [cv2.morphologyEx(base, cv2.MORPH_OPEN, np.ones((5, 5), np.uint8)),
                cv2.morphologyEx(base, cv2.MORPH_OPEN, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (ko, ko)))]
    for v in variants:
        cnts, _ = cv2.findContours(v, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
        cnts = sorted(cnts, key=cv2.contourArea, reverse=True)[:topn]
        for c in cnts:
            if cv2.contourArea(c) < 0.05 * h * w:
                continue
            q = _hull_to_quad(cv2.convexHull(c))
            if q is not None:
                res.append(_order(q))
    return res


class _Scorer:
    def __init__(self, det):
        self.h, self.w = det.shape[:2]
        gray = cv2.cvtColor(det, cv2.COLOR_BGR2GRAY)
        blur = cv2.GaussianBlur(gray, (5, 5), 0).astype(np.float32)
        self.gx = cv2.Sobel(blur, cv2.CV_32F, 1, 0, ksize=3) / 8.0
        self.gy = cv2.Sobel(blur, cv2.CV_32F, 0, 1, ksize=3) / 8.0
        self.lab = cv2.cvtColor(det, cv2.COLOR_BGR2LAB).astype(np.float32)
        self.gray = gray

    def poly_mask(self, q):
        m = np.zeros((self.h, self.w), np.uint8)
        pts = np.round(q).astype(np.int32)
        cv2.fillConvexPoly(m, pts, 255)
        return m

    def edge_support(self, q):
        pts_all = []
        norms = []
        for i in range(4):
            a, b = q[i], q[(i + 1) % 4]
            L = np.hypot(*(b - a))
            n = max(20, int(L / 5))
            t = (np.arange(n) + 0.5) / n
            p = a[None] + (b - a)[None] * t[:, None]
            d = (b - a) / (L + 1e-9)
            nrm = np.array([-d[1], d[0]])
            pts_all.append(p)
            norms.append(np.repeat(nrm[None], n, 0))
        P = np.concatenate(pts_all)
        N = np.concatenate(norms)
        m = 8
        inside = (P[:, 0] > m) & (P[:, 1] > m) & (P[:, 0] < self.w - 1 - m) & (P[:, 1] < self.h - 1 - m)
        if inside.mean() < 0.3:
            return 0.5, inside.mean()
        P, N = P[inside], N[inside]
        best = np.zeros(len(P), np.float32)
        for o in range(-4, 5):
            x = np.clip(np.round(P[:, 0] + N[:, 0] * o).astype(int), 0, self.w - 1)
            y = np.clip(np.round(P[:, 1] + N[:, 1] * o).astype(int), 0, self.h - 1)
            g = np.abs(self.gx[y, x] * N[:, 0] + self.gy[y, x] * N[:, 1])
            best = np.maximum(best, g)
        return float((best > 3.0).mean()), float(inside.mean())

    def contrast(self, qm):
        k_in = max(3, int(0.015 * max(self.h, self.w)))
        inner = cv2.erode(qm, np.ones((k_in, k_in), np.uint8))
        k1 = max(3, int(0.012 * max(self.h, self.w)))
        k2 = max(k1 + 4, int(0.05 * max(self.h, self.w)))
        ring = cv2.subtract(cv2.dilate(qm, np.ones((k2, k2), np.uint8)),
                            cv2.dilate(qm, np.ones((k1, k1), np.uint8)))
        n_in = int((inner > 0).sum())
        n_ring = int((ring > 0).sum())
        if n_in < 50 or n_ring < 0.02 * qm.size * 0.1:
            return 0.5, None
        a = np.median(self.lab[inner > 0], axis=0)
        b = np.median(self.lab[ring > 0], axis=0)
        de = float(np.linalg.norm(a - b))
        return float(np.clip(de / 35.0, 0, 1)), de

    def score(self, q, mask=None):
        qm = self.poly_mask(q)
        area = float((qm > 0).sum()) / (self.h * self.w)
        if area < 0.12:
            return 0.0, {}
        if not _angles_ok(q):
            return 0.0, {}
        e, vis = self.edge_support(q)
        c, de = self.contrast(qm)
        iou = 0.5
        if mask is not None:
            mm = cv2.morphologyEx(mask, cv2.MORPH_CLOSE, np.ones((9, 9), np.uint8)) > 0
            qq = qm > 0
            iou = float((mm & qq).sum() / max(1, (mm | qq).sum()))
        t, r, b, l = _side_lengths(q)
        long_, short_ = max((t + b) / 2, (l + r) / 2), min((t + b) / 2, (l + r) / 2)
        asp = long_ / (short_ + 1e-9)
        shape = 1.0 if 1.05 <= asp <= 2.1 else 0.55
        ext = float(np.max(np.abs(q - np.array([self.w / 2, self.h / 2])) / np.array([self.w, self.h])))
        if ext > 1.3:
            return 0.0, {}
        a_term = float(np.clip((area - 0.12) / 0.5, 0, 1))
        s = (0.35 * e + 0.25 * c + 0.20 * iou + 0.20 * a_term) * shape
        return s, {"area": area, "edge": e, "contrast": c, "de": de, "iou": iou, "vis": vis}


def _find_sheet(det: np.ndarray):
    sc = _Scorer(det)
    best = (0.0, None, None, {})
    for name, mask in _masks(det):
        for q in _quads_from_mask(mask):
            s, info = sc.score(q, mask)
            if s > best[0]:
                best = (s, q, name, info)
    return best


# ----------------------------------------------------------------------------
# warp + нормализация
# ----------------------------------------------------------------------------
def _warp(full: np.ndarray, quad_full: np.ndarray):
    q = _order(quad_full)
    t, r, b, l = _side_lengths(q)
    if (t + b) / 2 > (l + r) / 2:            # лист лежит — верх листа слева
        q = np.array([q[3], q[0], q[1], q[2]])
    ins = 0.012
    dst = np.array([[-ins * PAGE_W, -ins * PAGE_H],
                    [(1 + ins) * PAGE_W - 1, -ins * PAGE_H],
                    [(1 + ins) * PAGE_W - 1, (1 + ins) * PAGE_H - 1],
                    [-ins * PAGE_W, (1 + ins) * PAGE_H - 1]], np.float32)
    # inset: чуть сужаем квад, чтобы не захватить край стола
    M = cv2.getPerspectiveTransform(q.astype(np.float32), dst)
    img = cv2.warpPerspective(full, M, (PAGE_W, PAGE_H), flags=cv2.INTER_LINEAR,
                              borderMode=cv2.BORDER_CONSTANT, borderValue=(0, 0, 0))
    ones = np.full(full.shape[:2], 255, np.uint8)
    valid = cv2.warpPerspective(ones, M, (PAGE_W, PAGE_H), flags=cv2.INTER_NEAREST,
                                borderMode=cv2.BORDER_CONSTANT, borderValue=0)
    valid = cv2.erode(valid, np.ones((5, 5), np.uint8))
    return img, valid


def _normalize(img: np.ndarray, valid: np.ndarray) -> np.ndarray:
    H, W = img.shape[:2]
    work = img.copy()
    if (valid == 0).any():                      # залить пустоту средним по листу
        mean = cv2.mean(img, mask=valid)[:3]
        work[valid == 0] = np.array(mean, np.uint8)
    small = cv2.resize(work, (W // 2, H // 2), interpolation=cv2.INTER_AREA)
    bg = cv2.dilate(small, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (15, 15)))
    bg = cv2.medianBlur(bg, 21)
    bg = cv2.GaussianBlur(bg, (0, 0), 12)
    bg = cv2.resize(bg, (W, H), interpolation=cv2.INTER_LINEAR).astype(np.float32)
    bg = np.maximum(bg, 30.0)
    out = np.clip(work.astype(np.float32) / bg * 255.0, 0, 255)
    out = np.clip((out - 12) * (255.0 / (255 - 12)), 0, 255)      # лёгкий подъём белого
    out = out.astype(np.uint8)
    out[valid == 0] = 255
    return out


# ----------------------------------------------------------------------------
# разлиновка
# ----------------------------------------------------------------------------
def _ink(img: np.ndarray) -> np.ndarray:
    return 255 - img.min(axis=2)


def _estimate_skew(ink_bin_half: np.ndarray) -> float:
    h, w = ink_bin_half.shape
    c = (w / 2, h / 2)
    angles = np.arange(-5.0, 5.001, 0.25)
    y0, y1, x0, x1 = int(.05 * h), int(.95 * h), int(.05 * w), int(.95 * w)
    sc = []
    for a in angles:
        M = cv2.getRotationMatrix2D(c, float(a), 1.0)
        r = cv2.warpAffine(ink_bin_half, M, (w, h), flags=cv2.INTER_LINEAR, borderValue=0)
        p = r[y0:y1, x0:x1].sum(1)
        sc.append(float(np.sum(np.diff(p) ** 2)))
    sc = np.array(sc)
    i = int(np.argmax(sc))
    i0 = int(np.argmin(np.abs(angles)))
    if sc[i] < 1.03 * sc[i0]:
        return 0.0
    if 0 < i < len(angles) - 1:
        a, b, cc = sc[i - 1], sc[i], sc[i + 1]
        den = a - 2 * b + cc
        off = 0.5 * (a - cc) / den if abs(den) > 1e-9 else 0.0
        return float(angles[i] + off * 0.25)
    return float(angles[i])


def _periodic(profile: np.ndarray, lmin=24, lmax=110):
    p = profile.astype(np.float64)
    n = len(p)
    p = p - p.mean()
    if np.allclose(p, 0):
        return None, 0.0
    f = np.fft.rfft(p, 2 * n)
    acf = np.fft.irfft(f * np.conj(f))[:n]
    acf = acf / (n - np.arange(n))
    acf = acf / acf[0]
    hi = min(lmax, n // 3)
    seg = acf[lmin:hi + 1]
    if len(seg) < 5:
        return None, 0.0
    loc = [i for i in range(1, len(seg) - 1) if seg[i] > seg[i - 1] and seg[i] >= seg[i + 1]]
    if not loc:
        return None, 0.0
    rmax = max(seg[i] for i in loc)
    if rmax <= 0:
        return None, 0.0
    cand = [i for i in loc if seg[i] >= 0.7 * rmax]
    if not cand:
        return None, 0.0
    i = min(cand)
    lag = lmin + i
    a, b, c = acf[lag - 1], acf[lag], acf[lag + 1]
    den = a - 2 * b + c
    off = 0.5 * (a - c) / den if abs(den) > 1e-9 else 0.0
    return float(lag + np.clip(off, -1, 1)), float(seg[i])


def _peaks(profile: np.ndarray):
    ps = cv2.GaussianBlur(profile.astype(np.float32).reshape(-1, 1), (0, 0), 1.3).reshape(-1)
    lev = np.percentile(ps, 92)
    thr = 0.45 * lev
    idx = [i for i in range(1, len(ps) - 1) if ps[i] > ps[i - 1] and ps[i] >= ps[i + 1] and ps[i] > thr]
    return np.array(idx, np.float64), ps


def _fit_lines(peaks: np.ndarray, lag: float, n: int):
    if len(peaks) < 5:
        return None
    b = lag
    ph = np.angle(np.sum(np.exp(2j * np.pi * peaks / b))) / (2 * np.pi) * b
    a = ph
    inl = None
    for _ in range(5):
        k = np.round((peaks - a) / b)
        res = peaks - (a + b * k)
        inl = np.abs(res) < 0.18 * b
        if inl.sum() < 5:
            return None
        A = np.vstack([np.ones(inl.sum()), k[inl]]).T
        (a, b), *_ = np.linalg.lstsq(A, peaks[inl], rcond=None)
    k = np.round((peaks - a) / b)
    inl = np.abs(peaks - (a + b * k)) < 0.18 * b
    kin = k[inl]
    span = kin.max() - kin.min() + 1
    frac = float(len(np.unique(kin)) / max(1.0, span))
    ks = np.arange(np.ceil((0 - a) / b), np.floor((n - 1 - a) / b) + 1)
    return {"a": float(a), "b": float(b), "frac": frac, "count": int(len(np.unique(kin))),
            "ys": a + b * ks, "kmin": float(kin.min()), "kmax": float(kin.max())}


def _axis(ink_bin: np.ndarray, axis: int):
    H, W = ink_bin.shape
    ym, xm = int(0.04 * H), int(0.03 * W)
    core = ink_bin[ym:H - ym, xm:W - xm]
    prof = core.sum(axis=1 - axis)
    # axis=0 -> строки (горизонтальные линии): сумма по x; axis=1 -> столбцы
    lag, rho = _periodic(prof, 24, 110 if axis == 0 else 130)
    if lag is None:
        return None
    pk, _ = _peaks(prof)
    fit = _fit_lines(pk, lag, len(prof))
    if fit is None:
        return {"rho": rho, "lag": lag, "fit": None}
    off = ym if axis == 0 else xm
    fit["ys"] = fit["ys"] + off
    fit["a"] += off
    return {"rho": rho, "lag": lag, "fit": fit}


def _is_regular(ax, rho_min=0.28, frac_min=0.6, count_min=8):
    return bool(ax and ax["fit"] and ax["rho"] >= rho_min and ax["fit"]["frac"] >= frac_min
                and ax["fit"]["count"] >= count_min)


def _binarize(img: np.ndarray) -> np.ndarray:
    ink = _ink(img).astype(np.float32)
    thr = max(18.0, 0.4 * float(np.percentile(ink, 99)))
    return (ink > thr).astype(np.float32)


def _red_margin(img: np.ndarray):
    H, W = img.shape[:2]
    hsv = cv2.cvtColor(img, cv2.COLOR_BGR2HSV)
    hh, ss, vv = hsv[:, :, 0], hsv[:, :, 1], hsv[:, :, 2]
    red = (((hh <= 8) | (hh >= 168)) & (ss >= 55) & (vv >= 90)).astype(np.float32)
    col = red[int(.03 * H):int(.97 * H)].sum(0)
    col = cv2.GaussianBlur(col.reshape(1, -1), (0, 0), 2.0).reshape(-1)
    cand = []
    for lo, hi in ((0.03, 0.40), (0.60, 0.97)):
        a, bnd = int(lo * W), int(hi * W)
        x = a + int(np.argmax(col[a:bnd]))
        cand.append((col[x], x))
    v, x = max(cand)
    if v >= 0.30 * H and v >= 4 * (np.median(col) + 1):
        return int(x)
    return None


def _curvature(bin_img: np.ndarray, fit) -> float:
    """Разброс фазы линий по вертикальным полосам, в долях шага."""
    H, W = bin_img.shape
    b = fit["b"]
    offs = []
    n = 6
    ys = fit["ys"]
    for s in range(n):
        x0 = int(W * (0.04 + 0.92 * s / n))
        x1 = int(W * (0.04 + 0.92 * (s + 1) / n))
        prof = bin_img[:, x0:x1].sum(1)
        ps = cv2.GaussianBlur(prof.astype(np.float32).reshape(-1, 1), (0, 0), 1.3).reshape(-1)
        best, bo = -1.0, 0
        for o in np.arange(-0.5 * b, 0.5 * b + 0.01, 1.0):
            yy = np.clip(np.round(ys + o).astype(int), 0, H - 1)
            v = float(ps[yy].sum())
            if v > best:
                best, bo = v, o
        offs.append(bo / b)
    return float(max(offs) - min(offs))


def _analyze(img: np.ndarray, warnings: list):
    """-> (img (возможно повёрнут/выровнен), info). Информация о разлиновке."""
    H, W = img.shape[:2]
    for attempt in range(2):
        bin_full = _binarize(img)
        half = cv2.resize(bin_full, (W // 2, H // 2), interpolation=cv2.INTER_AREA)
        ang = _estimate_skew(half)
        if abs(ang) >= 3.0:
            warnings.append(f"Линии на листе сильно наклонены (≈{ang:.1f}°). Снимите тетрадь ровнее, сверху.")
        elif abs(ang) >= 0.2:
            M = cv2.getRotationMatrix2D((W / 2, H / 2), ang, 1.0)
            img = cv2.warpAffine(img, M, (W, H), flags=cv2.INTER_LINEAR, borderValue=(255, 255, 255))
            bin_full = _binarize(img)
        ay = _axis(bin_full, 0)
        ax = _axis(bin_full, 1)
        ry, rx = _is_regular(ay), _is_regular(ax)
        if not ry and rx and attempt == 0:
            # линейка идёт вертикально: лист повёрнут на 90°
            img = np.ascontiguousarray(np.rot90(img, -1))
            img = cv2.resize(img, (W, H), interpolation=cv2.INTER_AREA)
            warnings.append("Лист был повёрнут на 90° — исправлено автоматически.")
            continue
        break
    info = {"ay": ay, "ax": ax, "ry": ry, "rx": rx, "bin": bin_full}
    return img, info


def _layout(img, info, warnings):
    H, W = img.shape[:2]
    ay, ax, ry, rx = info["ay"], info["ax"], info["ry"], info["rx"]
    margin_x = _red_margin(img)
    left = int(0.08 * W)
    right = int(0.05 * W)
    side = None
    if margin_x is not None:
        if margin_x < W / 2:
            left = int(margin_x + 0.018 * W)
            side = "left"
        else:
            right = int(W - margin_x + 0.018 * W)
            side = "right"
    left = min(left, int(0.4 * W))
    right = min(right, int(0.4 * W))
    bottom = int(0.04 * H)

    if not ry:
        return {"kind": "blank", "start_y": 150, "line_step": 45, "cell": None,
                "left_margin": left, "right_margin": right, "bottom_margin": bottom,
                "pitch": None, "cell_x": None, "font_scale": 45 / 40.0, "margin_side": side}

    fit = ay["fit"]
    p = fit["b"]
    if not (25 <= p <= 100):
        warnings.append(f"Необычный шаг разлиновки ({p:.0f}px) — проверьте результат.")
    ys = fit["ys"]
    first = ys[ys >= 0.045 * H]
    start_y = int(round(first[0])) if len(first) else int(round(ys[0]))

    kind = "lines"
    cell_x = None
    if rx:
        px = ax["fit"]["b"]
        ratio = px / p
        if 0.43 <= ratio <= 1.9:
            kind = "grid"
            cell_x = round(px, 1)
            # An autocorrelation harmonic: horizontal profile can skip every
            # other grid line on photographed, faintly printed square paper.
            if 0.43 <= ratio <= 0.60:
                p = p / 2.0
                warnings.append("Горизонтальный шаг клетки уточнён по вертикальной сетке.")
    if kind == "grid":
        step = int(round(2 * p))
    else:
        k = max(1, int(np.ceil(MIN_TEXT_STEP / p - 0.12)))
        step = int(round(k * p))

    curv = _curvature(info["bin"], fit)
    if curv > 0.22:
        warnings.append("Лист заметно изогнут: строки могут идти чуть неровно относительно линий тетради.")
    return {"kind": kind, "start_y": start_y, "line_step": step, "cell": int(round(p)),
            "left_margin": left, "right_margin": right, "bottom_margin": bottom,
            "pitch": round(p, 2), "cell_x": cell_x, "font_scale": round(step / 40.0, 3),
            "margin_side": side}


# ----------------------------------------------------------------------------
# качество
# ----------------------------------------------------------------------------
def _sharpness(det_gray: np.ndarray, qmask: np.ndarray | None) -> float:
    lap = cv2.Laplacian(det_gray, cv2.CV_32F, ksize=3)
    if qmask is not None and qmask.sum() > 0:
        return float(lap[qmask > 0].var())
    return float(lap.var())


def prepare_custom_notebook(source) -> dict:
    warnings: list = []
    try:
        full = _load(source)
        h0, w0 = full.shape[:2]
        if w0 / h0 > 2.0:
            raise _Reject('Слишком широкий кадр: возможно, загружен разворот или коллаж страниц. Для шаблона отправьте одну пустую страницу тетради отдельным фото.')
        det_scale = DET_LONG / max(h0, w0)
        det = cv2.resize(full, (int(w0 * det_scale), int(h0 * det_scale)), interpolation=cv2.INTER_AREA) \
            if det_scale < 1 else full.copy()
        sd = w0 / det.shape[1]
        gray = cv2.cvtColor(det, cv2.COLOR_BGR2GRAY)

        if float(gray.mean()) < 35:
            raise _Reject("Фото слишком тёмное. Включите свет или вспышку и сфотографируйте тетрадь заново.")

        score, quad, how, info = _find_sheet(det)
        frame_fallback = False
        if quad is None or score < 0.40:
            frame_fallback = True
            quad = np.array([[0, 0], [det.shape[1] - 1, 0], [det.shape[1] - 1, det.shape[0] - 1], [0, det.shape[0] - 1]], np.float64)
            info = {"area": 1.0}
        area = info.get("area", 0.0)
        if not frame_fallback and area < 0.20:
            raise _Reject("Тетрадь слишком далеко: лист занимает меньше четверти кадра. Подойдите ближе так, чтобы лист занимал большую часть фото.")

        qm = np.zeros(gray.shape, np.uint8)
        cv2.fillConvexPoly(qm, np.round(quad).astype(np.int32), 255)
        if float(gray[qm > 0].mean()) < 45:
            raise _Reject("Фото слишком тёмное. Включите свет или вспышку и сфотографируйте тетрадь заново.")

        sides = _side_lengths(quad)
        t, r, b, l = sides
        ratio = max(max(t, b) / (min(t, b) + 1e-9), max(l, r) / (min(l, r) + 1e-9))
        if ratio > 2.2:
            warnings.append("Очень сильный наклон камеры: края листа сильно искажены. Лучше снимать сверху, строго над тетрадью.")
        elif ratio > 1.5:
            warnings.append("Тетрадь снята под углом — перспектива выправлена, но качество может быть ниже.")
        vis = info.get("vis", 1.0)
        if not frame_fallback and (vis < 0.9):
            warnings.append("Часть листа не попала в кадр или край плохо виден — углы достроены по границам.")

        warped, valid = _warp(full, quad * sd)
        norm = _normalize(warped, valid)
        norm, ainfo = _analyze(norm, warnings)

        if frame_fallback:
            if not (ainfo["ry"] or ainfo["rx"]):
                if _sharpness(gray, None) < 15:
                    raise _Reject("Фото размытое. Держите телефон ровно, дождитесь фокусировки и снимите заново.")
                raise _Reject("Не удалось найти лист тетради. Положите тетрадь на контрастный стол (тёмный или светлый) и снимите её целиком сверху.")
            warnings.append("Границы листа не найдены — взят весь кадр. Для лучшего результата снимайте тетрадь целиком на контрастном фоне.")

        layout = _layout(norm, ainfo, warnings)
        if layout["kind"] == "blank" and not frame_fallback:
            sh = _sharpness(gray, qm)
            if sh < 8:
                raise _Reject("Фото размытое: разлиновку не видно. Держите телефон ровно, дождитесь фокусировки и снимите заново.")

        # Preserve real illumination and paper colour. A fully normalized
        # background makes perfectly blue handwriting look digitally pasted on;
        # blend the rectified photograph with the detection-friendly white paper.
        photo=cv2.addWeighted(warped,0.48,norm,0.52,0)
        photo[valid==0]=norm[valid==0]
        image = Image.fromarray(photo[:, :, ::-1].copy())
        if image.size != (PAGE_W, PAGE_H):
            image = image.resize((PAGE_W, PAGE_H), Image.LANCZOS)
        return {"ok": True, "reason": None, "image": image, "layout": layout, "warnings": warnings,
                "debug": {"score": round(float(score), 3), "how": how, "quad": (quad * sd).round(1).tolist(),
                          "frame_fallback": frame_fallback}}
    except _Reject as e:
        return {"ok": False, "reason": e.reason, "image": None, "layout": None, "warnings": warnings}
    except Exception as e:  # защита бота от неожиданных падений
        return {"ok": False, "reason": "Не удалось обработать фото тетради. Попробуйте снять заново: тетрадь целиком, ровный свет, без бликов.",
                "image": None, "layout": None, "warnings": warnings, "error": repr(e)}
