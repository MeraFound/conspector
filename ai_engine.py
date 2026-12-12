"""Optional AI content/CAD planner. Rendering is always deterministic and validated.

This module never creates drawing files and never claims GOST/ESKD certification.
Access to a free API model may be rate-limited, revoked, or unavailable.
"""
from __future__ import annotations

import json
import re

import httpx
import config

_ENDPOINT = 'https://openrouter.ai/api/v1/chat/completions'


class AIUnavailable(RuntimeError):
    pass


async def _complete(system: str, user: str, max_tokens: int = 3500) -> str:
    if not config.OPENROUTER_API_KEY:
        raise AIUnavailable('Не задан OPENROUTER_API_KEY: автоматическая генерация через ИИ недоступна.')
    if not config.OPENROUTER_MODELS:
        raise AIUnavailable('Не выбрана модель OPENROUTER_MODELS.')
    headers={'Authorization': 'Bearer '+config.OPENROUTER_API_KEY,
             'Content-Type': 'application/json'}
    errors=[]
    async with httpx.AsyncClient(timeout=httpx.Timeout(75.0, connect=15.0)) as client:
        for name in config.OPENROUTER_MODELS[:3]:
            try:
                res=await client.post(_ENDPOINT, headers=headers, json={
                    'model':name, 'messages':[{'role':'system','content':system},
                                              {'role':'user','content':user}],
                    'temperature':0.1, 'max_tokens':max_tokens,
                })
                res.raise_for_status()
                data=res.json()
                result=data['choices'][0]['message']['content']
                if not isinstance(result,str) or not result.strip():
                    raise ValueError('Пустой ответ модели')
                return result.strip()
            except (httpx.HTTPError, ValueError, TypeError, KeyError, IndexError) as exc:
                errors.append(f'{name}: {type(exc).__name__}')
    raise AIUnavailable('ИИ временно недоступен (лимит бесплатной модели/API). Попробуйте позже. '+', '.join(errors))


async def generate_study_notes(topic: str, lang: str = 'ru') -> str:
    language={'ru':'русском','kz':'казахском','en':'английском'}.get(lang,'русском')
    system=(f'Ты составляешь точные учебные конспекты на {language} языке для студента. '
            'Не выдавай догадки за факты. Структура: тема, определения, формулы обычным текстом, '
            'решённые примеры, краткий вывод. Не используй LaTeX или Markdown-блоки кода. '
            'Проверяй арифметику. Для подходящей функции можно вставить ОДИН отдельный блок '
            '[GRAPH: x^2-3*x+2 ; x in [-3,5]] с выражением, относящимся к примеру. '
            'Для компактных данных используй Markdown-таблицу с вертикальными чертами. '
            'Для простой геометрической схемы можно вставить [DIAGRAM: {"width":600,"height":300,'
            '"shapes":[{"type":"line","x1":40,"y1":50,"x2":450,"y2":50,"color":"blue"}]}], '
            'но только с корректными числовыми координатами и допустимыми типами элементов '
            '(line, arrow, circle, ellipse, rect, polyline, text). Не вставляй непроверяемые схемы. '
            'Не повторяй одни и те же абзацы для заполнения страниц. ')
    return await _complete(system,topic[:config.MAX_TEXT_CHARS],max_tokens=3900)


def _decode_scene(response: str) -> dict:
    cleaned=response.strip()
    cleaned=re.sub(r'^```(?:json)?\s*|\s*```$', '', cleaned,flags=re.I).strip()
    try:
        obj=json.loads(cleaned)
    except (ValueError,TypeError) as e:
        raise AIUnavailable('ИИ вернул невалидную CAD JSON-сцену — чертёж не создан.') from e
    if not isinstance(obj,dict) or not isinstance(obj.get('entities'),list) or not obj['entities']:
        raise AIUnavailable('ИИ не составил геометрическую спецификацию; нужны дополнительные размеры.')
    if len(obj['entities'])>350:
        raise AIUnavailable('ИИ предложил слишком много элементов (лимит 350).')
    return obj


async def plan_cad_scene(spec: str, lang: str = 'ru') -> dict:
    """Generate a *draft* scene, checked by cad_general.generate_cad_scene.

    Never silently guess missing critical dimensions. The model may still be wrong;
    users must verify all resulting dimensions, geometry and standards.
    """
    system=(
        'Ты помощник по черчению 2D, не сертифицирующий инженер. '
        'Ответ только JSON без Markdown: {"format":"A4","title":"...","entities":[...]}. '
        'Все единицы координат и размеров: миллиметры. Ось X направо, Y вверх. '
        'Разрешённые типы элементов: '
        '{"type":"line","p1":[x,y],"p2":[x,y]}, '
        '{"type":"polyline","points":[[x,y],[x,y]],"closed":false}, '
        '{"type":"rect","x":0,"y":0,"width":80,"height":40}, '
        '{"type":"circle","center":[x,y],"radius":10}, '
        '{"type":"arc","center":[x,y],"radius":10,"start_angle":0,"end_angle":90}, '
        '{"type":"ellipse","center":[x,y],"rx":20,"ry":10}, '
        '{"type":"dimension","p1":[x,y],"p2":[x,y],"offset":-10}, '
        '{"type":"text","point":[x,y],"height":3,"value":"..."}. '
        'Размеры бери только из текста пользователя. Нельзя выдумывать размеры, посадки, '
        'ГОСТ-обозначения, разрезы, материалы, допуски или виды. '
        'Если для построения без догадок не хватает размеров или запрошены 3D/сложные сборки, '
        'выдай {"format":"A4","title":"Не хватает исходных данных","entities":[], '
        '"missing":["что измерить или уточнить"]}. '
        'Не утверждай соответствие ГОСТ, не добавляй примечания о проверке внутри рисунка. '
        'Никаких объектов, не перечисленных в разрешённых типах.'
    )
    obj=_decode_scene(await _complete(system,spec[:10000],max_tokens=5000))
    return obj
