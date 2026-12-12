"""Strict geometry-first SVG admission for a small offline raster preview.

This is *not* a sandbox: untrusted XML and rendering are still parsed in-process.
Allowed primitives are intentionally small. Complex SVG features must be rasterized
by the user to PNG before uploading. Never interpret external references.
"""
from __future__ import annotations

import math
import re
import xml.etree.ElementTree as ET

MAX_SVG_BYTES = 512_000
MAX_SVG_ELEMENTS = 1200
MAX_OUTPUT_SIDE = 1600
MAX_OUTPUT_PIXELS = 2_400_000
MAX_PATH_CHARS = 4000
MAX_POLYLINE_CHARS = 4000
_ALLOWED_TAGS = frozenset({'svg', 'g', 'path', 'rect', 'circle', 'ellipse', 'line',
                           'polyline', 'polygon', 'text', 'tspan', 'defs',
                           'linearGradient', 'radialGradient', 'stop', 'title', 'desc'})
_FORBIDDEN = re.compile(rb'<!DOCTYPE|<!ENTITY|<\s*(?:script|image|use|foreignObject|iframe|object)\b|'
                        rb'\b(?:href|src)\s*=|url\s*\(|@import|@font-face|<\?(?!xml\b)', re.I)
_LENGTH = re.compile(r'^([0-9]+(?:\.[0-9]+)?)(px|pt|pc|mm|cm|in)?$', re.I)
_SCALE = {'px': 1., 'pt': 96./72, 'pc': 16., 'mm': 96./25.4,
          'cm': 96./2.54, 'in': 96.}


def _parse_size(value: str | None) -> float | None:
    if value is None:
        return None
    m = _LENGTH.fullmatch(value.strip())
    if not m:
        return None
    n = float(m.group(1)) * _SCALE.get((m.group(2) or 'px').lower(), 1.)
    return n if math.isfinite(n) and n > 0 else None


def safe_svg_render_size(data: bytes) -> tuple[int, int]:
    """Return bounded raster dimensions, or reject unsupported/unbounded SVG."""
    if not isinstance(data, bytes) or not 0 < len(data) <= MAX_SVG_BYTES:
        raise ValueError('SVG слишком большой (макс. 500 КБ) или пустой')
    if _FORBIDDEN.search(data):
        raise ValueError('SVG с внешними ссылками, скриптами и XML-объявлениями запрещён')
    try:
        root = ET.fromstring(data)
    except ET.ParseError as e:
        raise ValueError('Ошибка структуры SVG') from e
    if root.tag.rsplit('}', 1)[-1] != 'svg':
        raise ValueError('Файл не является SVG')
    elements = 0
    for el in root.iter():
        elements += 1
        name = el.tag.rsplit('}', 1)[-1]
        if elements > MAX_SVG_ELEMENTS or name not in _ALLOWED_TAGS:
            raise ValueError('Слишком сложный или неподдерживаемый SVG: используйте PNG')
        if any(k.rsplit('}', 1)[-1].lower() in {'href', 'src', 'onload', 'onerror', 'filter', 'mask'}
               for k in el.attrib):
            raise ValueError('Ссылки, обработчики и фильтры SVG запрещены')
        if any(len(str(v)) > 8000 for v in el.attrib.values()):
            raise ValueError('Слишком длинные параметры SVG')
        # Complexity budget in addition to pixel/element limits. An SVG with
        # tiny raster dimensions can still have extremely expensive paths.
        if name == 'path' and len(el.get('d', '')) > MAX_PATH_CHARS:
            raise ValueError('Слишком сложный SVG path: упростите контуры или используйте PNG')
        if name in ('polyline','polygon') and len(el.get('points','')) > MAX_POLYLINE_CHARS:
            raise ValueError('Слишком сложный SVG polyline: используйте PNG')
    box = root.get('viewBox')
    ratio = None
    if box:
        try:
            numbers = [float(v) for v in re.split(r'[\s,]+', box.strip())]
        except (ValueError, OverflowError) as e:
            raise ValueError('Некорректный viewBox') from e
        if len(numbers) != 4 or any(not math.isfinite(v) for v in numbers) or min(numbers[2:]) <= 0:
            raise ValueError('Некорректные размеры viewBox')
        ratio = numbers[2] / numbers[3]
    if ratio is None:
        width, height = _parse_size(root.get('width')), _parse_size(root.get('height'))
        if width is None or height is None:
            raise ValueError('Укажите ограниченные width/height или viewBox в SVG')
        ratio = width / height
    if not math.isfinite(ratio) or not 1/6 <= ratio <= 6:
        raise ValueError('Слишком вытянутый SVG: загрузите PNG')
    if ratio >= 1:
        w = MAX_OUTPUT_SIDE
        h = max(1, round(w / ratio))
    else:
        h = MAX_OUTPUT_SIDE
        w = max(1, round(h * ratio))
    if w * h > MAX_OUTPUT_PIXELS:
        scale = (MAX_OUTPUT_PIXELS / (w*h))**.5
        w, h = max(1, int(w*scale)), max(1, int(h*scale))
    return w, h


def supported_cairosvg_version(installed_version: str) -> bool:
    """CVE-2026-107378: refuse pre-2.9.1 SVG processing."""
    match = re.match(r'^(\d+)\.(\d+)\.(\d+)(?:$|[^0-9])', installed_version)
    return bool(match and tuple(map(int, match.groups())) >= (2, 9, 1))
