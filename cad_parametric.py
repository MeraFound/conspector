"""Предварительные параметрические CAD-чертежи. Единицы DXF: мм.

В текущей версии реализовано прямозубое эвольвентное колесо. Входы: m, z,
угол зацепления (по умолчанию 20°), отверстие. Это НЕ заключение о соответствии ГОСТ:
требуются допуски, посадки, материал, точность, проверка технологом.
"""
from __future__ import annotations
from plot_lock import locked_plot
import math
import re
from pathlib import Path

import ezdxf
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from ezdxf.addons.drawing import RenderContext, Frontend
from ezdxf.addons.drawing.matplotlib import MatplotlibBackend
from ezdxf.addons.drawing.config import Configuration, ColorPolicy, BackgroundPolicy


class CADSpecificationError(ValueError):
    pass


def _number(pattern: str, text: str) -> float | None:
    m = re.search(pattern, text, re.I)
    return float(m.group(1).replace(",", ".")) if m else None


def parse_gear_request(spec: str) -> dict | None:
    text = (spec or "").lower()
    if not any(t in text for t in ("шестер", "зубчат", "gear", "spur gear")):
        return None
    # This renderer is for an external straight-tooth spur gear only.
    # Explicitly reject different tooth/topology families instead of silently
    # drawing a spur profile as though it matched the user's specification.
    if re.search(r"косозуб|коническ|червячн|helical|bevel|worm\s*gear|внутренн\w*\s+зацеплен", text):
        raise CADSpecificationError('Пока поддержан только прямозубый цилиндрический эскиз; косозубые, конические, червячные и внутренние передачи не моделируются.')
    alpha = _number(r"(?:угол(?:\s+зацепления|\s+профиля)?|pressure\s+angle|alpha|α)\s*[:=]?\s*(\d+(?:[.,]\d+)?)", text)
    if alpha is None:
        alpha = 20.0
    if not 14 <= alpha <= 30:
        raise CADSpecificationError('Для учебной модели допустим угол зацепления 14–30 градусов.')
    m = _number(r"(?:\bмодул[ьяе]\w*|\bmodule|\bm\s*=)\s*[:=]?\s*(\d+(?:[.,]\d+)?)", text)
    z = _number(r"(?:\bколичество зубьев|\bчисло зубьев|\bзубьев|\bзубцов|\bteeth|\bz\s*=)\s*[:=]?\s*(\d+)", text)
    if z is None:
        z = _number(r"(?:на|с)\s*(\d+)\s*зуб(?:цов|ьев|а)?", text)
    if z is None:
        z = _number(r"(\d+)\s*зуб(?:цов|ьев|а)?", text)
    # Extract bore diameter first; a generic "диаметр" must not be mistaken
    # for outside gear diameter in "отверстие диаметром 10 мм".
    bore_re = (r"(?:(?:\bотверсти\w*|\bhole|\bbore)\s*(?:диаметр(?:ом)?\s*)?"
               r"(?:[Ø⌀]\s*)?|диаметр\s+отверсти\w*\s*)[:=]?\s*(\d+(?:[.,]\d+)?)")
    hole = _number(bore_re, text)
    outside_text = re.sub(bore_re, ' ', text, flags=re.I)
    d = _number(r"(?:\bнаружн\w*\s+диаметр|\bвнешн\w*\s+диаметр|\bдиаметр(?:ом)?(?:\s+в)?|\bouter diameter|\bdiameter|\bda\s*=)\s*[:=]?\s*(\d+(?:[.,]\d+)?)", outside_text)
    assumed = []
    if m is None and z is None and d is not None:
        raise CADSpecificationError('Невозможно определить количество зубьев из одного диаметра. Укажите z или модуль m; бот не будет выбирать их произвольно.')
    if m is not None and z is None and d is not None:
        teeth = d / m - 2
        if abs(teeth - round(teeth)) > 0.01:
            raise CADSpecificationError("Наружный диаметр не согласуется с модулем: для прямозубого колеса da=m(z+2). Уточните модуль/число зубьев.")
        z = round(teeth)
    if m is None and z is not None and d is not None:
        m = d / (z + 2)
        assumed.append(f"Модуль m={m:.4f} мм рассчитан из da и z; это не утверждённый стандартный модуль")
    if m is None or z is None:
        raise CADSpecificationError("Для колеса укажите модуль m и число зубьев z (например: 'шестерня m=2 z=28 отверстие 10 мм') либо наружный диаметр и модуль.")
    if z != int(z) or not (6 <= z <= 150) or not (0.3 <= m <= 12):
        raise CADSpecificationError("Для учебного эскиза допускается 6–150 зубьев и модуль 0,3–12 мм для предварительного эскиза.")
    z = int(z)
    da = m * (z + 2)
    if d is not None and abs(da - d) > 0.01:
        raise CADSpecificationError(f"Несогласованное ТЗ: рассчитанный da={da:g} мм, указан {d:g} мм.")
    if hole is None:
        hole = 0.0
        assumed.append('Отверстие не указано: на эскизе его не будет')
    if hole < 0 or hole >= m * (z - 2.5):
        raise CADSpecificationError("Некорректный диаметр отверстия: оно не должно пересекать окружность впадин.")
    if da > 130:
        raise CADSpecificationError("Эскиз на листе А3 рассчитан на наружный диаметр до 130 мм. Нужен другой формат/масштаб.")
    return {"module": m, "teeth": z, "outside_diameter": da, "hole": hole, "pressure_angle": alpha, "assumptions": assumed}


def _inv(r: float, rb: float) -> float:
    a = math.acos(min(1.0, rb / r))
    return math.tan(a) - a


def gear_outline(m: float, z: int, pressure_angle: float = 20.0) -> list[tuple[float, float]]:
    """Профиль зубьев из эвольвентных фланков, вершин и впадин (мм)."""
    rp = m * z / 2
    ra = m * (z + 2) / 2
    rf = max(m * (z - 2.5) / 2, 0.1)
    rb = rp * math.cos(math.radians(pressure_angle))
    r0 = max(rb, rf)
    pitch_inv = _inv(rp, rb)
    half_pitch = math.pi / (2 * z)

    def half(r: float) -> float:
        return half_pitch + pitch_inv - _inv(r, rb)

    pts = []
    for k in range(z):
        mid = 2 * math.pi * k / z
        left = mid - half(r0)
        right = mid + half(r0)
        pts.append((rf * math.cos(left), rf * math.sin(left)))
        radii = [r0 + (ra - r0) * j / 16 for j in range(17)]
        for r in radii:
            t = mid - half(r)
            pts.append((r * math.cos(t), r * math.sin(t)))
        left_a, right_a = mid - half(ra), mid + half(ra)
        for j in range(1, 7):
            a = left_a + (right_a - left_a) * j / 6
            pts.append((ra * math.cos(a), ra * math.sin(a)))
        for r in reversed(radii[:-1]):
            t = mid + half(r)
            pts.append((r * math.cos(t), r * math.sin(t)))
        pts.append((rf * math.cos(right), rf * math.sin(right)))
        next_left = 2 * math.pi * (k + 1) / z - half(r0)
        # Do not append the final root point: the next tooth begins at exactly
        # that mathematical point. Due to floating-point rounding, two almost
        # identical consecutive vertices can make the DXF polygon self-intersect
        # (e.g. 15 teeth at pressure angle 20 degrees).
        for j in range(1, 6):
            a = right + (next_left - right) * j / 6
            pts.append((rf * math.cos(a), rf * math.sin(a)))
    return pts


def generate_gear_drawing(prefix: str, spec: dict, author: str = "Conspector") -> dict:
    """Generate an A3 checked preview using the user's vector source frame."""
    from cad_gear_v15 import generate_gear_drawing_v15
    return generate_gear_drawing_v15(prefix, spec, author)


def generate_from_request(prefix: str, text: str, author: str = "Conspector") -> dict:
    gear = parse_gear_request(text)
    if gear is not None:
        return generate_gear_drawing(prefix,gear,author)
    from cad_quality_v15 import guard_text_request, UnsupportedEngineeringTask
    try:
        guard_text_request(text)
    except UnsupportedEngineeringTask as exc:
        raise CADSpecificationError(str(exc)) from exc
    from cad_general import generate_cad_scene, parse_simple_shape, CADSceneError
    try:
        if text.lstrip().startswith('{'):
            return generate_cad_scene(prefix,text)
        scene=parse_simple_shape(text)
        if scene is not None:
            return generate_cad_scene(prefix,scene)
    except CADSceneError as exc:
        raise CADSpecificationError(str(exc)) from exc
    raise CADSpecificationError("Из свободного текста надёжно поддержаны шестерни, окружности, прямоугольники но не электрические схемы по тексту. Для сложных чертежей используйте CAD JSON (линии, дуги, окружности, полилинии, размеры, текст); неподдерживаемое ТЗ нельзя заменять догадкой.")
