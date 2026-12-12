import os
from pathlib import Path
import config

import httpx
from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent
load_dotenv(BASE_DIR / ".env")
OPENROUTER_API_KEY = config.OPENROUTER_API_KEY

async def solve_math_task(problem_text: str, lang: str = "ru") -> str:
    if not OPENROUTER_API_KEY:
        return "⚠️ Не настроен OPENROUTER_API_KEY. Добавьте его в файл .env."
    url = "https://openrouter.ai/api/v1/chat/completions"
    headers = {
        "Authorization": f"Bearer {OPENROUTER_API_KEY}",
        "Content-Type": "application/json",
    }
    
    lang_instruction = {
        "kz": "Жауапты ҚАЗАҚ ТІЛІНДЕ жаз.",
        "ru": "Пиши ответ на РУССКОМ ЯЗЫКЕ.",
        "en": "Write the answer in ENGLISH."
    }.get(lang, "Пиши ответ на РУССКОМ ЯЗЫКЕ.")

    system_prompt = (
        f"Ты — студент, который оформляет решение задачи в тетради в клетку. {lang_instruction}\n"
        "ПРАВИЛА ОФОРМЛЕНИЯ:\n"
        "1. НЕ пиши никаких вступлений, приветствий и текста от лица ИИ.\n"
        "2. Для простых примеров (5+5) сразу пиши краткий ответ и равенство.\n"
        "3. Для задач пиши строго по структуре:\n"
        "   - 'Дано:' / 'Берілгені:' / 'Given:'\n"
        "   - 'Решение:' / 'Шешуі:' / 'Solution:'\n"
        "   - 'Ответ:' / 'Жауабы:' / 'Answer:'\n"
        "4. Не используй теги LaTeX. Пиши простыми символами: =, +, -, ×, /, ^, sqrt(), lim, integral.\n"
        "5. Только математика без лишней воды."
        "6. Когда нужен график функции, добавь ОТДЕЛЬНУЮ строку [GRAPH: sin(x)] или [GRAPH: x^2], "
        "не вставляй LaTeX/ASCII-график. Для рисунков, не выражаемых математической функцией, "
        "не обещай их автоматическую генерацию."
    )

    payload = {
        "model": config.OPENROUTER_MODELS[0] if config.OPENROUTER_MODELS else "nvidia/nemotron-3.5-super-vl:free",
        "messages": [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": f"Реши задачу:\n{problem_text}"}
        ],
        "reasoning": {"enabled": True}
    }

    try:
        async with httpx.AsyncClient(timeout=60.0) as client:
            response = await client.post(url, headers=headers, json=payload)
            response.raise_for_status()
            response_json = response.json()
            
            if "choices" in response_json and len(response_json["choices"]) > 0:
                solution_text = response_json["choices"][0]["message"].get("content", "")
                return solution_text.strip() if solution_text else "⚠️ Error"
            else:
                return "⚠️ API Error"
    except httpx.HTTPStatusError as e:
        return f"⚠️ Ошибка OpenRouter API (HTTP {e.response.status_code}). Проверьте ключ и доступность модели."
    except (httpx.RequestError, ValueError) as e:
        return "⚠️ Не удалось получить корректный ответ от OpenRouter. Проверьте интернет и настройки API."
    except Exception:
        return "⚠️ Произошла непредвиденная ошибка при обработке запроса."

async def analyze_circuit_spec(description_text: str, lang: str = "ru") -> str:
    if not OPENROUTER_API_KEY:
        return "⚠️ Не настроен OPENROUTER_API_KEY. Добавьте его в файл .env."
    url = "https://openrouter.ai/api/v1/chat/completions"
    headers = {
        "Authorization": f"Bearer {OPENROUTER_API_KEY}",
        "Content-Type": "application/json",
    }
    
    lang_instruction = {
        "kz": "Жауапты ҚАЗАҚ ТІЛІНДЕ жаз.",
        "ru": "Пиши ответ на РУССКОМ ЯЗЫКЕ.",
        "en": "Write the answer in ENGLISH."
    }.get(lang, "Пиши ответ на РУССКОМ ЯЗЫКЕ.")

    system_prompt = (
        f"Ты — Главный Конструктор и Инженер-Схемотехник сервиса Conspector. {lang_instruction}\n"
        "Сформируй спецификацию элементов по ГОСТ 2.701-2008 по описанию цепи.\n"
        "Структура ответа:\n"
        "1. ПЕРЕЧЕНЬ ЭЛЕМЕНТОВ (Поз. обозначение, Наименование, Кол-во, Примечание).\n"
        "2. РАСЧЕТНЫЕ ПАРАМЕТРЫ (Токи, напряжения, мощности).\n"
        "3. КРАТКОЕ ОПИСАНИЕ РАБОТЫ СХЕМЫ."
    )

    payload = {
        "model": config.OPENROUTER_MODELS[0] if config.OPENROUTER_MODELS else "nvidia/nemotron-3.5-super-vl:free",
        "messages": [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": f"Сформируй спецификацию цепи:\n{description_text}"}
        ],
        "reasoning": {"enabled": True}
    }

    try:
        async with httpx.AsyncClient(timeout=60.0) as client:
            response = await client.post(url, headers=headers, json=payload)
            response.raise_for_status()
            response_json = response.json()
            if "choices" in response_json and len(response_json["choices"]) > 0:
                return response_json["choices"][0]["message"].get("content", "").strip()
            return "⚠️ Error"
    except httpx.HTTPStatusError as e:
        return f"⚠️ Ошибка OpenRouter API (HTTP {e.response.status_code}). Проверьте ключ и доступность модели."
    except (httpx.RequestError, ValueError) as e:
        return "⚠️ Не удалось получить корректный ответ от OpenRouter. Проверьте интернет и настройки API."
    except Exception:
        return "⚠️ Произошла непредвиденная ошибка при обработке запроса."
