from pathlib import Path
import re

import httpx
from dotenv import load_dotenv

import config
from verifier import SymbolicVerifier

BASE_DIR = Path(__file__).resolve().parent
load_dotenv(BASE_DIR / ".env")
OPENROUTER_API_KEY = config.OPENROUTER_API_KEY
_VERIFIER = SymbolicVerifier()


async def solve_math_task(problem_text: str, lang: str = "en") -> str:
    if not OPENROUTER_API_KEY:
        return "⚠️ OPENROUTER_API_KEY is not configured. Add it to your .env file."
    url = "https://openrouter.ai/api/v1/chat/completions"
    headers = {
        "Authorization": f"Bearer {OPENROUTER_API_KEY}",
        "Content-Type": "application/json",
    }

    lang_instruction = {
        "kz": "Жауапты ҚАЗАҚ ТІЛІНДЕ жаз.",
        "ru": "Пиши ответ на РУССКОМ ЯЗЫКЕ.",
        "en": "Write the answer in ENGLISH.",
    }.get(lang, "Write the answer in ENGLISH.")

    system_prompt = (
        f"You are a student writing a clean solution on grid notebook paper. {lang_instruction}\n"
        "FORMATTING RULES:\n"
        "1. Do NOT write introductions, greetings, or conversational filler.\n"
        "2. For simple arithmetic expressions (e.g., 5+5), write the equation and concise result immediately.\n"
        "3. For full problems, follow this strict structure:\n"
        "   - 'Given:' / 'Дано:' / 'Берілгені:'\n"
        "   - 'Solution:' / 'Решение:' / 'Шешуі:'\n"
        "   - 'Answer:' / 'Ответ:' / 'Жауабы:'\n"
        "4. Do NOT use LaTeX tags. Use plain symbols: =, +, -, ×, /, ^, sqrt(), lim, integral.\n"
        "5. Output mathematics only.\n"
        "6. When a function plot is needed, add a SEPARATE line [GRAPH: sin(x)] or [GRAPH: x^2]. "
        "Do not insert ASCII or LaTeX plots, and do not promise automatic generation for non-functional drawings."
    )

    payload = {
        "model": config.OPENROUTER_MODELS[0] if config.OPENROUTER_MODELS else "nvidia/nemotron-3.5-super-vl:free",
        "messages": [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": f"Solve the problem:\n{problem_text}"},
        ],
        "reasoning": {"enabled": True},
    }

    try:
        async with httpx.AsyncClient(timeout=60.0) as client:
            response = await client.post(url, headers=headers, json=payload)
            response.raise_for_status()
            response_json = response.json()

            if "choices" in response_json and len(response_json["choices"]) > 0:
                solution_text = (response_json["choices"][0]["message"].get("content", "") or "").strip()
                if not solution_text:
                    return "⚠️ Error"

                check = _VERIFIER.verify_equation_solution(problem_text, solution_text)
                if check.status == "MISMATCH" and check.verified_answer:
                    ans_label = {"kz": "Жауабы", "ru": "Ответ"}.get(lang, "Answer")
                    solution_text = re.sub(
                        r"(?:Ответ|Жауабы|Answer)\s*:.*",
                        f"{ans_label}: {check.verified_answer} [SymPy verified]",
                        solution_text,
                        flags=re.IGNORECASE,
                    )
                elif check.status == "VERIFIED":
                    solution_text += "\n[SymPy verified]"

                return solution_text
            return "⚠️ API Error"
    except httpx.HTTPStatusError as e:
        return f"⚠️ OpenRouter API error (HTTP {e.response.status_code}). Check your API key and model availability."
    except (httpx.RequestError, ValueError):
        return "⚠️ Failed to receive a valid response from OpenRouter. Check network and API settings."
    except Exception:
        return "⚠️ An unexpected error occurred while processing the request."


async def analyze_circuit_spec(description_text: str, lang: str = "en") -> str:
    if not OPENROUTER_API_KEY:
        return "⚠️ OPENROUTER_API_KEY is not configured. Add it to your .env file."
    url = "https://openrouter.ai/api/v1/chat/completions"
    headers = {
        "Authorization": f"Bearer {OPENROUTER_API_KEY}",
        "Content-Type": "application/json",
    }

    lang_instruction = {
        "kz": "Жауапты ҚАЗАҚ ТІЛІНДЕ жаз.",
        "ru": "Пиши ответ на РУССКОМ ЯЗЫКЕ.",
        "en": "Write the answer in ENGLISH.",
    }.get(lang, "Write the answer in ENGLISH.")

    system_prompt = (
        f"You are the Lead Circuit Design Engineer for Conspector. {lang_instruction}\n"
        "Generate a bill of materials and circuit specification aligned with GOST 2.701-2008 from the circuit description.\n"
        "Response structure:\n"
        "1. BILL OF MATERIALS (Ref. Designator, Component Name, Qty, Notes).\n"
        "2. CALCULATED PARAMETERS (Currents, Voltages, Power Ratings).\n"
        "3. CIRCUIT OPERATION SUMMARY."
    )

    payload = {
        "model": config.OPENROUTER_MODELS[0] if config.OPENROUTER_MODELS else "nvidia/nemotron-3.5-super-vl:free",
        "messages": [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": f"Generate circuit specification:\n{description_text}"},
        ],
        "reasoning": {"enabled": True},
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
        return f"⚠️ OpenRouter API error (HTTP {e.response.status_code}). Check your API key and model availability."
    except (httpx.RequestError, ValueError):
        return "⚠️ Failed to receive a valid response from OpenRouter. Check network and API settings."
    except Exception:
        return "⚠️ An unexpected error occurred while processing the request."