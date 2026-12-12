"""Опциональное локальное распознавание голосовых сообщений Whisper на CPU.

`pip install -r requirements_voice.txt` загружает пакет; модель tiny может быть
скачана при первом запуске, но за API не платим. Если это нежелательно,
задайте WHISPER_MODEL=/local/path/to/model. Ничего не грузится при импорте bot.py.
"""
from __future__ import annotations
import asyncio
import os
import threading
from pathlib import Path

_model = None
_lock = threading.Lock()


def _transcribe(path: str) -> str:
    global _model
    if not Path(path).is_file():
        raise FileNotFoundError(path)
    try:
        from faster_whisper import WhisperModel
    except ImportError as exc:
        raise RuntimeError("Голосовой модуль не установлен: pip install -r requirements_voice.txt") from exc
    with _lock:
        if _model is None:
            model_name = os.getenv("WHISPER_MODEL", "tiny")
            _model = WhisperModel(model_name, device="cpu", compute_type="int8")
        segments, _ = _model.transcribe(path, beam_size=3, vad_filter=True)
        return " ".join(seg.text.strip() for seg in segments).strip()


async def transcribe_audio(path: str) -> str:
    return await asyncio.to_thread(_transcribe, path)
