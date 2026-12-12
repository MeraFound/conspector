"""Build handwriting coordinates directly in the ORIGINAL camera photograph.

No perspective rectification and no alteration to original paper pixels.
Only an RGBA ink layer is later warped by `photo_ink` and composited.
This lightweight mode is intentionally conservative: if no reliable ruling is
found it rejects the image rather than placing text onto the table/keyboard.

The user-facing default is 'through one handwriting line': two-cell baseline separation by default (baseline every four cells). To change
this use `skip_lines=0` for standard dense two-cell line spacing.
"""
from __future__ import annotations
import io
from pathlib import Path
import numpy as np
from PIL import Image, ImageOps
import cv2
from notebook_cv import _binarize, _axis, _is_regular, _peaks
from photo_ink import red_margin_trace, estimate_surface
from grid_anchor import trace_grid


def _read_photo(source):
    if isinstance(source, Image.Image):
        im = source.copy()
    elif isinstance(source, (bytes, bytearray)):
        im = Image.open(io.BytesIO(source))
    else:
        im = Image.open(source)
    im = ImageOps.exif_transpose(im).convert('RGB')
    if min(im.size) < 500 or im.width * im.height > 28_000_000:
        raise ValueError('Нужна фотография одного листа с разрешением не ниже 500 px и не выше 28 Мп.')
    # no resizing, gamma, exposure correction, or automatic crop
    return im


def _observed_axis_lines(mask: np.ndarray, axis_info: dict, axis: int):
    """Return actually observed ruling peaks aligned to the fitted period.

    axis=0 -> horizontal rulings (y positions), axis=1 -> vertical rulings (x positions).
    Unlike fit["ys"], this does not extrapolate into blank margins.
    """
    if not (axis_info and axis_info.get("fit")):
        return np.empty(0, dtype=np.float32)
    h, w = mask.shape
    ym, xm = int(0.04 * h), int(0.03 * w)
    core = mask[ym:h - ym, xm:w - xm]
    prof = core.sum(axis=1 - axis)
    pk, _ = _peaks(prof)
    fit = axis_info["fit"]
    off = ym if axis == 0 else xm
    a = float(fit["a"] - off)
    b = float(fit["b"])
    if not np.isfinite(b) or b <= 0 or len(pk) == 0:
        return np.empty(0, dtype=np.float32)
    k = np.round((pk - a) / b)
    aligned = pk[np.abs(pk - (a + b * k)) < 0.20 * b] + off
    aligned = np.asarray(sorted(float(v) for v in aligned), dtype=np.float32)
    if len(aligned) >= 2:
        keep = [aligned[0]]
        for v in aligned[1:]:
            if v - keep[-1] >= 0.55 * b:
                keep.append(v)
            elif v > keep[-1]:
                keep[-1] = v
        aligned = np.asarray(keep, dtype=np.float32)
    return aligned


def _cell_margins_from_grid(mask: np.ndarray, ay: dict, ax: dict, pitch: float, w: int, h: int, margin, *, pad_cells: float = 1.0):
    """One-cell margins on a verified photographed grid, without red-line dependency.

    The central part of a notebook photograph may have strong grid lines while
    the faint outermost 2-3 lines evade peak detection. We therefore use the
    phase-fitted lattice only when it is close to genuinely observed peaks;
    never extrapolate arbitrary missing lines across a large empty background.
    """
    def limits(axis_info, observed, size, p):
        fit = axis_info.get('fit') if axis_info else None
        if not fit or len(observed) < 4:
            return None
        candidates = np.asarray(fit.get('ys', ()), dtype=float)
        if not len(candidates):
            return None
        candidates = candidates[(candidates > 0.025 * size) & (candidates < 0.975 * size)]
        if not len(candidates):
            return None
        lo = float(observed[0]); hi = float(observed[-1])
        first = float(candidates[0]); last = float(candidates[-1])
        # Do not extrapolate more than three cell widths beyond visible rulings.
        if lo - first > 3.25 * p: first = lo
        if last - hi > 3.25 * p: last = hi
        # Only trust ruled extent if we have observed enough lines.
        if last - first < 9 * p:
            return None
        return first, last

    left = int(max(.04 * w, 1.1 * pitch))
    right = int(max(.04 * w, 1.1 * pitch))
    top = float(max(.05 * h, 2 * pitch))
    bottom = float(h - max(.06 * h, 2 * pitch))

    ys = _observed_axis_lines(mask, ay, axis=0)
    limits_y = limits(ay, ys, h, pitch)
    if limits_y:
        first, last = limits_y
        # First actual handwriting baseline leaves one entire *row of cells*
        # above the text; the final baseline leaves one cell below it.
        top = first + 2 * pitch
        bottom = last - 1 * pitch

    xs = _observed_axis_lines(mask, ax, axis=1)
    limits_x = limits(ax, xs, w, pitch)
    if limits_x:
        first, last = limits_x
        left = int(round(first + pad_cells * pitch))
        right = int(round(w - last + pad_cells * pitch))

    if margin is not None:
        yy, xx, _ = margin
        red_at_mid = float(np.interp(h * .55, yy, xx))
        left = max(left, int(round(red_at_mid + 0.95 * pitch)))

    left = int(np.clip(left, max(8, .03 * w), max(8, .42 * w)))
    right = int(np.clip(right, max(8, .03 * w), max(8, .42 * w)))
    top = float(np.clip(top, 2 * pitch, h * .35))
    bottom = float(np.clip(bottom, h * .55, h - 1.3 * pitch))
    return left, right, top, bottom


def _font_scale_for_cell(pitch: float, *, grid: bool):
    """Initial font-size guess before metric calibration in drawer.py.

    Grid notebooks: lowercase should visually occupy ~95% of one cell, with
    uppercase naturally rising a little above one cell. Empirically this
    requires a font size around 1.9*cell for our handwriting font.
    """
    if grid:
        return (1.90 * pitch) / 45.0
    return (0.86 * pitch) / 45.0


def prepare_native_notebook(source, *, skip_lines: int = 0):
    """Compatible return shape with notebook_cv.prepare_custom_notebook().

    skip_lines=0 is the natural two-cell baseline interval.
    skip_lines=1 is legacy V4 four-cell interval.
    """
    try:
        im = _read_photo(source)
        w, h = im.size
        if w / h > 1.7:
            raise ValueError('Пожалуйста, сфотографируйте одну страницу вертикально, не разворот.')
        bgr = cv2.cvtColor(np.array(im), cv2.COLOR_RGB2BGR)
        mask = _binarize(bgr)
        ay = _axis(mask, 0)
        ax = _axis(mask, 1)
        analysis_enhanced = False
        # Analyze a contrast-enhanced COPY when poorly lit. Never use this
        # copy as the output paper texture; original camera pixels stay intact.
        if not _is_regular(ay, rho_min=0.32, frac_min=.62, count_min=10):
            lab = cv2.cvtColor(bgr, cv2.COLOR_BGR2LAB)
            lab[:,:,0] = cv2.createCLAHE(clipLimit=2.0, tileGridSize=(8,8)).apply(lab[:,:,0])
            enhanced=cv2.cvtColor(lab,cv2.COLOR_LAB2BGR)
            binary=_binarize(np.clip(enhanced.astype(np.float32)*1.5,0,255).astype(np.uint8))
            ay2 = _axis(binary,0);ax2=_axis(binary,1)
            if _is_regular(ay2, rho_min=0.32, frac_min=.62, count_min=10):
                ay,ax=ay2,ax2
                analysis_enhanced=True
        if not _is_regular(ay, rho_min=0.32, frac_min=.62, count_min=10):
            raise ValueError('Не удалось уверенно определить линии тетради на исходном снимке. Сделайте фото ровнее и при равномерном освещении.')
        fit = ay['fit']
        pitch = float(fit['b'])
        if not (12 <= pitch <= 85):
            raise ValueError('Разлиновка слишком мелкая/крупная для надёжного наложения.')
        grid = bool(_is_regular(ax, rho_min=.28, frac_min=.55, count_min=9) and
                    0.63 <= ax['fit']['b'] / pitch <= 1.45)
        # Confirm the ruled line geometry is present on enough of the page.
        # Fallback for ruled paper also requires strong horizontal evidence.
        margin = red_margin_trace(im)
        # Determine text box by notebook cells. This is especially important
        # for notebooks without red margins: one free cell from each border.
        left, right, top_limit, bottom_limit = _cell_margins_from_grid(mask, ay, ax, pitch, w, h, margin)
        if w - left - right < max(10 * pitch, w * .30):
            raise ValueError('Свободная область страницы слишком мала — попробуйте снять страницу без соседнего листа.')
        # A handwriting line normally takes ~two cells; through-one leaves
        # exactly one handwriting line empty.
        cells_per_line = (2 * (1 + int(bool(skip_lines)))) if grid else (1 + int(bool(skip_lines)))
        step = pitch * cells_per_line  # nominal fallback for spacing only
        # The actual baselines are obtained below from detected photographed
        # lines. Fixed repeated pixel increments must not be used for rows.
        font_size = 45.0 * _font_scale_for_cell(pitch, grid=grid)
        # Fit physically observed horizontal rulings in the native photo.
        # A single constant pixel step causes baseline drift under perspective.
        traced = trace_grid(im, pitch)
        if traced is None:
            raise ValueError('Линии сетки неоднозначны: невозможно надёжно привязать каждую строку. Снимите одну страницу ровнее при хорошем освещении.')
        rows = traced.baselines(skip_lines=skip_lines, grid=grid,
                                min_y=top_limit, max_y=bottom_limit)
        if len(rows) < 4:
            raise ValueError('Не удалось определить четыре пригодные для письма строки.')
        first = rows[0]
        surface = traced.surface
        warnings = []
        if analysis_enhanced:
            warnings.append('Сетка обнаружена после усиления контраста для анализа; оригинальная фотография не изменялась.')
        if margin is None:
            warnings.append('Красное поле не найдено, отступы рассчитаны по клеткам страницы (примерно по 1 клетке с краёв).')
        if surface.confidence <= 0:
            warnings.append('Изгиб клеток не определяется надёжно, наложение выполнится без локальной деформации.')
        if skip_lines:
            warnings.append('Включено письмо через строку.')
        return {'ok': True, 'reason': None, 'image': im,
                'layout': {'kind': 'grid' if grid else 'lines',
                           'native_photo': True, 'grid_anchored': True,
                           'rows': rows, 'start_y': rows[0],
                           'line_step': round(step,3), 'cell': round(pitch,2),
                           'left_margin': left, 'right_margin': right,
                           'bottom_margin': max(0, int(h - bottom_limit)),
                           'top_margin': int(round(top_limit)),
                           'pitch': pitch, 'font_scale': font_size/45.,
                           'margin_side': 'left' if margin is not None else None,
                           'skip_lines': int(bool(skip_lines)),
                           'size': [w,h]},
                'warnings': warnings,
                'debug': {'resolution': (w,h),'regularity': round(ay['rho'],3),
                          'surface_confidence':round(surface.confidence,3),
                          'red_margin':bool(margin),'grid':grid, 'rows':len(rows), 'grid_pitch_tracked':round(traced.pitch_median,2),
                          'line_tracking_residual':round(traced.residual,3),
                          'text_box': {'left': int(left), 'right': int(right), 'top': int(round(top_limit)), 'bottom_gap': int(max(0, h-bottom_limit))},
                          'photo_is_unchanged':True, 'contrast_analysis_only':analysis_enhanced}}
    except Exception as e:
        return {'ok': False, 'reason': str(e), 'image': None, 'layout': None, 'warnings': []}
