"""Conspector CAD V15: validation of requests and preview-grade gear geometry.

A DXF that opens is not automatically a correct engineering drawing.
This module deliberately distinguishes demonstrated drawing from certified design.
"""
from __future__ import annotations
import math
import re
from dataclasses import dataclass

class UnsupportedEngineeringTask(ValueError):
    """Insufficient verified semantics to reconstruct a technical drawing."""

# High-impact categories cannot be replaced with arbitrary rectangles or
# hallucinated electrical connectivity generated from prose.
UNSUPPORTED_RE = re.compile(
    r"(?:электрическ\w*\s+(?:принципиальн\w*\s+)?схем\w*|"
    r"схем\w*\s+(?:электрическ\w*|соединен\w*|управлен\w*|питан\w*)|"
    r"сборочн\w*\s+черт[её]ж|монтажн\w*\s+схем|"
    r"(?:пр\.?\s*№\s*8|практическ\w*\s+(?:работ\w*\s*)?№?\s*8).*?(?:вариант\w*\s*17|вар\.?\s*17)|"
    r"(?:вариант\w*\s*17|вар\.?\s*17).*?(?:пр\.?\s*№\s*8|практическ\w*\s+(?:работ\w*\s*)?№?\s*8)|"
    r"esp32.*?i2c|i2c.*?esp32)", re.I | re.S)

def guard_text_request(text: str) -> None:
    if UNSUPPORTED_RE.search(text or ''):
        raise UnsupportedEngineeringTask(
            "Это электрическая/сборочная схема, для которой пока нет проверенного "
            "семантического построителя. Нужны подтверждённые соединения/обозначения "
            "и модель деталей. Бот не должен выдавать шаблон за выполненное ТЗ."
        )

STANDARD_MODULES = (0.5, 0.6, 0.8, 1.0, 1.25, 1.5, 2.0, 2.5, 3.0, 4.0, 5.0, 6.0, 8.0, 10.0, 12.0, 16.0, 20.0)

@dataclass(frozen=True)
class GearQA:
    warnings: tuple[str, ...]
    summary: dict
    permitted: bool
    classification: str = 'educational_preview_only'

def inspect_gear(m: float, z: int, outside_diameter: float, hole: float, pressure_angle: float=20.) -> GearQA:
    vals=(m, outside_diameter, hole, pressure_angle)
    if any(not math.isfinite(float(x)) for x in vals) or not isinstance(z,int):
        raise ValueError('Некорректные числовые параметры')
    if m <=0 or outside_diameter<=0 or z<3 or z>150 or hole<0:
        raise ValueError('Некорректные параметры колеса')
    calc=m*(z+2)
    if abs(calc-outside_diameter)>0.05:
        raise ValueError(f'Наружный диаметр {outside_diameter:.2f} мм не равен m(z+2)={calc:.2f} мм')
    root_d=max(0.,m*(z-2.5))
    if hole>=root_d and hole>0:
        raise ValueError('Отверстие пересекает расчетную окружность впадин')
    if not 14<=pressure_angle<=30:
        raise ValueError('Нестандартный угол для текущей параметрической модели')
    warnings=['Показанный контур — упрощённая эвольвентная аппроксимация без проверенной переходной кривой/галтели.']
    # 20-degree full depth unshifted gear can undercut below ~17 teeth;
    # exact threshold depends on cutter and profile modifications.
    zmin=2/(math.sin(math.radians(pressure_angle))**2)
    if z < zmin:
        warnings.append(f'Риск подрезания зубьев: z={z}, оценочный предел ~{zmin:.1f} для некорригированного профиля.')
    if min(abs(m-v) for v in STANDARD_MODULES)>0.005:
        warnings.append(f'Модуль m={m:.4f} мм не входит в набор распространённых предпочтительных модулей; согласуйте до изготовления.')
    if hole==0:
        warnings.append('Диаметр отверстия не указан — отверстие не создаётся и не угадывается.')
    warnings.append('Нет толщины, материала, посадок, класса точности и требований к зубчатому венцу.')
    return GearQA(tuple(warnings), {'z':z,'m':m,'da':outside_diameter,'d':m*z,'df':root_d,'hole':hole}, True)
