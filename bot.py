# -*- coding: utf-8 -*-
"""
Главный модуль запуска и маршрутизации Telegram-бота Conspector.
Объединяет все модули системы: db, config, drawer, notebook_cv, graph_engine, safe_expr, pencil.
"""

import asyncio
import json
import os
import re
import time
import io
import uuid
from contextlib import suppress
from datetime import datetime
from pathlib import Path

import fitz  # PyMuPDF
from PIL import Image, ImageOps, UnidentifiedImageError
from fontTools.ttLib import TTFont

from aiogram import Bot, Dispatcher, F
from aiogram.filters import Command, CommandObject
from aiogram.types import (
    Message, 
    CallbackQuery, 
    InlineKeyboardMarkup, 
    InlineKeyboardButton, 
    FSInputFile,
    BufferedInputFile,
    BotCommand,
    LabeledPrice,
    PreCheckoutQuery,
)
from aiogram.exceptions import TelegramForbiddenError, TelegramBadRequest

# Импорт всех внутренних модулей проекта
import config
from db import DB
from drawer import render_handwritten_pdf, custom_notebook, TooManyPages
from notebook_cv import prepare_custom_notebook
from native_photo import prepare_native_notebook
from graph_engine import generate_function_graph
from content_parser import parse_content_and_graphs
from math_solver import solve_math_task, analyze_circuit_spec
from cad_parametric import generate_from_request, CADSpecificationError
from cad_general import generate_cad_scene, CADSceneError
from ai_engine import generate_study_notes, plan_cad_scene, AIUnavailable
from pencil import to_pencil
from svg_safety import safe_svg_render_size, supported_cairosvg_version
from audio_engine import transcribe_audio
from rlc_schematic import generate_example, CircuitSpecError
from reference_frame import inspect_reference_pdf, TemplateValidationError
from pdf_cad_input import inspect_pdf, trace_reference_pdf, PDFCADInputError
from cad_assignment import inspect_student_assignment
from student_fields import parse_cadexample
from eskd_templates_v9 import new_a3, build_multipage_specification, SpecificationItem
from reference_frame_v10 import SourceA3Frame, StamperData

# --- ИНИЦИАЛИЗАЦИЯ БОТА И БАЗЫ ДАННЫХ ---
bot = Bot(token=config.BOT_TOKEN)
dp = Dispatcher()
db = DB()

FONTS = {
    "font_mera": {"name": "Мера ✍️", "path": str(config.FONTS_DIR / "mera.ttf")},
    "font_kana": {"name": "Кана ✍️", "path": str(config.FONTS_DIR / "kana.ttf")},
    "font_egor": {"name": "Егор ✍️", "path": str(config.FONTS_DIR / "egor.ttf")}
}

BACKGROUNDS = {
    "bg_grid": {"name": {"kz": "Тор 📐", "ru": "Клетка 📐", "en": "Grid 📐"}},
    "bg_lines": {"name": {"kz": "Жол 📏", "ru": "Линейка 📏", "en": "Lines 📏"}},
    "bg_a4": {"name": {"kz": "Таза A4 📄", "ru": "Чистый A4 📄", "en": "Blank A4 📄"}}
}

TEXTS = {
    "kz": {
        "welcome": "Conspector сервисіне кош келдіңіз! ✍️",
        "terms_title": "📜 **ПАТАЛАНУШЫ КЕЛІСІМІ ВЕ СЕРВИС ПОЛИТИКАСЫ «CONSPECTOR»**\n\n1. Сервис тек техникалық графикалық редактор болып табылады.\n2. Құжаттарды қолдан жасауға ҚАТАҢ ТЫЙЫМ САЛЫНАДЫ.\n\n⚖️ ҚР ҚК 385-бабы бойынша жауапкершілік қарастырылған.",
        "accept": "✅ Келісімді қабылдау",
        "decline": "❌ Бас тарту",
        "sub_active": "✅ Жазылым белсенді:",
        "sub_none": "❌ Жазылым белсенді емес. Кілтті белсендіру: `/activate КІЛТ`",
        "prompt_send": "Мәтін, PDF/TXT файлын немесе **өз дәптеріңіздің фотосын** жіберіңіз!",
        "btn_font": "── ✍️ ҚОЛЖАЗБАНЫ ТАҢДАҢЫЗ ──",
        "btn_bg": "── 📄 ДӘПТЕРДІ ТАҢДАҢЫЗ ──",
        "btn_terms": "📜 Келісім шарттар (Conspector)",
        "btn_change_lang": "🌐 Тілді ауыстыру",
        "mode_title": "⚙️ Өңдеу режимін таңдаңыз:",
        "mode_plain": "📝 Қолмен қайта жазу",
        "mode_solve": "🧮 Math AI арқылы шешу",
        "mode_notes": "📚 ИИ конспект құрастырады",
        "mode_cad": "📐 Схеманы сызу (CAD / МЕМСТ)",
        "generating_cad": "📐 DXF/PDF сызбасының алғашқы нұсқасын дайындау...",
        "generating_math": "🧠 NVIDIA Nemotron тапсырманы шешуде...",
        "rendering": "✍️ Қолжазба дайындалуда..."
    },
    "ru": {
        "welcome": "Добро пожаловать в Conspector! ✍️",
        "terms_title": "📜 **ПОЛЬЗОВАТЕЛЬСКОЕ СОГЛАШЕНИЕ И ПОЛИТИКА СЕРВИСА «CONSPECTOR»**\n\n1. Сервис является исключительно техническим редактором.\n2. Запрещено использовать для подделки документов.\n\n⚖️ Ответственность по Ст. 385 УК РК.",
        "accept": "✅ Принять соглашение",
        "decline": "❌ Отклонить",
        "sub_active": "✅ Подписка активна до:",
        "sub_none": "❌ Подписка не активна. Активация ключа: `/activate КЛЮЧ`",
        "prompt_send": "Отправьте текст, PDF/TXT файл или **фото своей тетради**!",
        "btn_font": "── ✍️ ВЫБЕРИТЕ ПОЧЕРК ──",
        "btn_bg": "── 📄 ВЫБЕРИТЕ ТЕТРАДЬ ──",
        "btn_terms": "📜 Условия и Политика (Conspector)",
        "btn_change_lang": "🌐 Сменить язык",
        "mode_title": "⚙️ Выберите способ обработки:",
        "mode_plain": "📝 Переписать рукописью",
        "mode_solve": "🧮 Решить через Math AI",
        "mode_notes": "📚 Создать конспект через ИИ",
        "mode_cad": "📐 Начертить схему (CAD / ГОСТ)",
        "generating_cad": "📐 Создаю предварительный CAD-чертёж в DXF/PDF...",
        "generating_math": "🧠 NVIDIA Nemotron решает задачу...",
        "rendering": "✍️ Отрисовка рукописи..."
    },
    "en": {
        "welcome": "Welcome to Conspector! ✍️",
        "terms_title": "📜 **CONSPECTOR TERMS OF SERVICE & POLICY**\n\n1. The service is a graphical editor for notes.\n2. Forgery of official documents is STRICTLY PROHIBITED.\n\n⚖️ Liability under Art. 385 of the Criminal Code of Kazakhstan.",
        "accept": "✅ Accept Terms",
        "decline": "❌ Decline",
        "sub_active": "✅ Active subscription until:",
        "sub_none": "❌ Subscription inactive. Activate key: `/activate KEY`",
        "prompt_send": "Send text, PDF/TXT file or **photo of your notebook**!",
        "btn_font": "── ✍️ CHOOSE HANDWRITING ──",
        "btn_bg": "── 📄 CHOOSE NOTEBOOK ──",
        "btn_terms": "📜 Terms & Policy (Conspector)",
        "btn_change_lang": "🌐 Change Language",
        "mode_title": "⚙️ Choose processing mode:",
        "mode_plain": "📝 Convert to Handwriting",
        "mode_solve": "🧮 Solve via Math AI",
        "mode_notes": "📚 Generate AI study notes",
        "mode_cad": "📐 Draw Schematic (CAD / GOST)",
        "generating_cad": "📐 Generating a preliminary DXF/PDF drawing...",
        "generating_math": "🧠 NVIDIA Nemotron is solving the task...",
        "rendering": "✍️ Rendering handwriting..."
    }
}

pending_user_tasks = {}
pending_image_upload = {}  # uid -> pencil color graphite/blue/red/green/color
pending_cad_pdf = {}  # uid -> timestamp until next uploaded PDF
pending_admin_actions = {}  # admin_id -> (action, deadline); in-memory dialog
pending_admin_confirms = {}  # owner_id -> (grant/revoke, target_id, deadline)
active_jobs = set()  # одна тяжёлая задача на пользователя; без await перед добавлением
render_semaphore = asyncio.Semaphore(config.MAX_CONCURRENT_JOBS)
ai_semaphore = asyncio.Semaphore(config.MAX_CONCURRENT_AI)
ai_active_jobs = set()
ai_last_started = {}

# --- УТИЛИТЫ И ПАРСЕР ТЕКСТА ---
def get_user_lang(user_id: int) -> str:
    u = db.user(user_id)
    return u.get("lang", "ru") if u and u.get("lang") else "ru"


def get_settings_keyboard(user_id: int):
    lang = get_user_lang(user_id)
    t = TEXTS[lang]
    u = db.user(user_id) or {}
    user_font = u.get("font", "font_mera")
    user_bg = u.get("bg", "bg_grid")

    font_btns = [
        InlineKeyboardButton(
            text=f"{'✅ ' if user_font == key else ''}{data['name']}", 
            callback_data=f"set_{key}"
        ) for key, data in FONTS.items() if os.path.isfile(data["path"])
    ]
    for record in db.user_fonts(user_id):
        if os.path.isfile(record["path"]):
            font_btns.append(InlineKeyboardButton(
                text=f"{'✅ ' if user_font == record['id'] else ''}{record['name']}",
                callback_data=f"choose_font_{record['id']}",
            ))
    
    bg_btns = [
        InlineKeyboardButton(
            text=f"{'✅ ' if user_bg == key else ''}{data['name'][lang]}", 
            callback_data=f"set_{key}"
        ) for key, data in BACKGROUNDS.items()
    ]
    
    nb = db.notebook(user_id)
    if nb:
        bg_btns.append(InlineKeyboardButton(
            text=f"{'✅ ' if user_bg == 'bg_custom' else ''}Моя тетрадь 📸", 
            callback_data="set_bg_custom"
        ))
    
    keyboard = [
        [InlineKeyboardButton(text=t['btn_font'], callback_data="none")],
        font_btns,
        [InlineKeyboardButton(text=t['btn_bg'], callback_data="none")],
        bg_btns,
        [InlineKeyboardButton(text=t['btn_change_lang'], callback_data="open_lang_menu")],
        [InlineKeyboardButton(text=t['btn_terms'], callback_data="show_terms")],
        [InlineKeyboardButton(text="💎 Тарифы", callback_data="show_tariffs")],
        [InlineKeyboardButton(text="🎁 Подарочные доступы", callback_data="gift_access")],
    ]
    
    if db.is_admin(user_id):
        keyboard.append([InlineKeyboardButton(text="👑 Админ-панель", callback_data="staff_admin")])
    elif db.is_manager(user_id):
        keyboard.append([InlineKeyboardButton(text="🤝 Панель отдела продаж", callback_data="staff_manager")])
    return InlineKeyboardMarkup(inline_keyboard=keyboard)


async def send_main_menu(chat_id: int, user_id: int, first_name: str):
    lang = get_user_lang(user_id)
    t = TEXTS[lang]

    if db.is_admin(user_id):
        status_text = "👑 **Администратор · безлимитный доступ**"
    elif db.is_manager(user_id):
        status_text = "🤝 **Отдел продаж · безлимитный доступ**"
    elif db.is_active(user_id):
        sub = db.sub(user_id)
        expire_date = datetime.fromtimestamp(sub["expires_at"]).strftime("%d.%m.%Y %H:%M")
        status_text = f"{t['sub_active']} **{expire_date}** (Осталось страниц: {sub['pages_left']})"
    else:
        status_text = t['sub_none']

    # Avoid a regex literal inside an f-string expression (Python <=3.11).
    safe_name = re.sub(r'[*_`\[\]]', '', first_name)
    menu_text = (
        f"{t['welcome']}, {safe_name}!\n\n"
        f"{status_text}\n\n"
        f"{t['prompt_send']}"
    )
    await bot.send_message(
        chat_id=chat_id,
        text=menu_text,
        reply_markup=get_settings_keyboard(user_id),
        parse_mode="Markdown"
    )

# --- ХЭНДЛЕРЫ КОМАНД И МЕНЮ ---
@dp.message(Command("start"))
async def cmd_start(message: Message, command: CommandObject):
    user_id = message.from_user.id
    db.ensure_user(user_id, message.from_user.first_name)

    if command.args and command.args.startswith("pr_"):
        attached = db.attach_partner(user_id, command.args.removeprefix("pr_"))
        if attached:
            await message.answer("🎉 Партнёрская скидка 30% закреплена за вашим аккаунтом. Тарифы: /tariffs")
        elif db.user_partner(user_id):
            await message.answer("🤝 Ваша партнёрская скидка уже активна: /tariffs")
        else:
            await message.answer("Ссылка партнёра недействительна либо ваш аккаунт уже закреплён за другим каналом.")
    elif command.args and command.args.startswith("ref_"):
        db.attach_referrer(user_id, command.args.removeprefix("ref_"))
    elif command.args and command.args.startswith("gift_"):
        ok, reason = db.claim_gift(user_id, command.args.removeprefix("gift_"))
        await message.answer("🎁 Подарочный доступ активирован: 5 дней и 100 листов." if ok
                             else {"used":"Приглашение уже использовано", "active":"Подарок доступен только без активной подписки",
                                   "self_or_staff":"Нельзя активировать собственный подарок", "invalid":"Неверная подарочная ссылка"}.get(reason,"Невозможно активировать приглашение"))

    u = db.user(user_id)
    if not u.get("lang"):
        lang_keyboard = InlineKeyboardMarkup(inline_keyboard=[
            [
                InlineKeyboardButton(text="🇰🇿 Қазақша", callback_data="lang_kz"),
                InlineKeyboardButton(text="🇷🇺 Русский", callback_data="lang_ru"),
                InlineKeyboardButton(text="🇬🇧 English", callback_data="lang_en")
            ]
        ])
        await message.answer("🌐 **Выберите язык / Select language / Тілді таңдаңыз:**", reply_markup=lang_keyboard, parse_mode="Markdown")
        return

    if not u.get("terms"):
        lang = get_user_lang(user_id)
        t = TEXTS[lang]
        terms_keyboard = InlineKeyboardMarkup(inline_keyboard=[
            [
                InlineKeyboardButton(text=t["accept"], callback_data="accept_terms"),
                InlineKeyboardButton(text=t["decline"], callback_data="decline_terms")
            ]
        ])
        await message.answer(t["terms_title"], reply_markup=terms_keyboard, parse_mode="Markdown")
        return

    await send_main_menu(message.chat.id, user_id, message.from_user.first_name)

@dp.callback_query(F.data.startswith("lang_"))
async def handle_language_choice(callback: CallbackQuery):
    lang_code = callback.data.replace("lang_", "")
    user_id = callback.from_user.id
    db.set_lang(user_id, lang_code)
    
    await callback.answer()
    await callback.message.delete()
    
    t = TEXTS[lang_code]
    terms_keyboard = InlineKeyboardMarkup(inline_keyboard=[
        [
            InlineKeyboardButton(text=t["accept"], callback_data="accept_terms"),
            InlineKeyboardButton(text=t["decline"], callback_data="decline_terms")
        ]
    ])
    await callback.message.answer(t["terms_title"], reply_markup=terms_keyboard, parse_mode="Markdown")

@dp.callback_query(F.data == "show_terms")
async def show_terms(callback: CallbackQuery):
    lang=get_user_lang(callback.from_user.id)
    await callback.message.answer(TEXTS[lang]["terms_title"],parse_mode="Markdown")
    await callback.answer()

@dp.callback_query(F.data == "none")
async def decorative_heading(callback: CallbackQuery):
    await callback.answer()

@dp.callback_query(F.data == "open_lang_menu")
async def open_lang_menu(callback: CallbackQuery):
    lang_keyboard = InlineKeyboardMarkup(inline_keyboard=[
        [
            InlineKeyboardButton(text="🇰🇿 Қазақша", callback_data="lang_kz"),
            InlineKeyboardButton(text="🇷🇺 Русский", callback_data="lang_ru"),
            InlineKeyboardButton(text="🇬🇧 English", callback_data="lang_en")
        ]
    ])
    await callback.message.answer("🌐 **Выберите язык / Select language / Тілді таңдаңыз:**", reply_markup=lang_keyboard, parse_mode="Markdown")
    await callback.answer()

@dp.callback_query(F.data == "accept_terms")
async def handle_accept_terms(callback: CallbackQuery):
    user_id = callback.from_user.id
    db.accept_terms(user_id)
    await callback.answer("✅ Accepted!")
    await callback.message.delete()
    await send_main_menu(callback.message.chat.id, user_id, callback.from_user.first_name)

@dp.callback_query(F.data == "decline_terms")
async def handle_decline_terms(callback: CallbackQuery):
    lang = get_user_lang(callback.from_user.id)
    await callback.answer("❌", show_alert=True)
    await callback.message.edit_text("🚫 Доступ заблокирован без принятия условий.", parse_mode="Markdown")

@dp.callback_query(F.data.startswith("set_"))
async def handle_settings_change(callback: CallbackQuery):
    user_id = callback.from_user.id
    data = callback.data.replace("set_", "")
    
    if data in FONTS and os.path.isfile(FONTS[data]["path"]):
        db.set_pref(user_id, font=data)
    elif data in BACKGROUNDS or (data == "bg_custom" and db.notebook(user_id)):
        db.set_pref(user_id, bg=data)
    else:
        await callback.answer("Этот вариант недоступен", show_alert=True)
        return
        
    await callback.message.edit_reply_markup(reply_markup=get_settings_keyboard(user_id))
    await callback.answer("OK!")

@dp.callback_query(F.data.startswith("choose_font_"))
async def choose_uploaded_font(callback: CallbackQuery):
    font_id = callback.data.removeprefix("choose_font_")
    record = db.font(font_id)
    if not record or record["owner_id"] != callback.from_user.id or not os.path.isfile(record["path"]):
        await callback.answer("Шрифт не найден", show_alert=True)
        return
    db.set_pref(callback.from_user.id, font=font_id)
    await callback.message.edit_reply_markup(reply_markup=get_settings_keyboard(callback.from_user.id))
    await callback.answer("Шрифт выбран")

@dp.message(Command("draw"))
async def cmd_draw(message: Message):
    args=(message.text or '').split(maxsplit=1)
    color=args[1].strip().lower() if len(args)>1 else 'graphite'
    if color not in ('graphite','blue','red','green','color'):
        await message.answer('Режимы: /draw graphite, /draw blue, /draw red, /draw green, /draw color')
        return
    pending_image_upload[message.from_user.id]=color
    await message.answer('🖼 Пришлите PNG/JPG/SVG либо PDF с векторным чертежом (до 5 страниц). '
                         f'Стиль карандаша: {color}. Готовый рисунок будет размещён на листе тетради. '
                         'Чтобы загрузить фон тетради, отправьте фото без /draw.')

@dp.message(Command("notebook"))
async def cmd_notebook(message: Message):
    pending_image_upload.pop(message.from_user.id,None)
    await message.answer("📄 Отправьте фото тетради целиком: на контрастном фоне, при ровном освещении. Я попытаюсь определить углы, выровнять перспективу и шаг разлиновки.")

async def _send_drawn_image(message: Message, data: bytes, filename: str = "image", color_mode: str = "graphite"):
    uid = message.from_user.id
    if not db.is_active(uid):
        await message.answer("Для генерации требуется активная подписка: /activate КЛЮЧ")
        return
    try:
        if filename.lower().endswith(".svg"):
            try:
                out_w, out_h = safe_svg_render_size(data)
            except ValueError as ex:
                await message.answer(f'Небезопасный/сложный SVG: {ex}')
                return
            try:
                import cairosvg
                from importlib.metadata import version
                if not supported_cairosvg_version(version('CairoSVG')):
                    await message.answer('Обработка SVG временно отключена: требуется CairoSVG 2.9.1 или новее. Загрузите PNG.')
                    return
            except Exception:
                await message.answer('SVG недоступен: проверьте CairoSVG 2.9.1+ или загрузите PNG.')
                return
            # Raster SVG under the same CPU semaphore as other drawings, and
            # enforce output pixel dimensions BEFORE cairo allocates the bitmap.
            async with render_semaphore:
                data = await asyncio.to_thread(cairosvg.svg2png, bytestring=data,
                                                output_width=out_w, output_height=out_h)
        def prepare():
            with Image.open(io.BytesIO(data)) as im:
                if im.width * im.height > 20_000_000:
                    raise ValueError("Слишком большое изображение: максимум 20 Мпикс.")
                im.load()
                im = ImageOps.exif_transpose(im).convert("RGBA")
                im.thumbnail((1600, 1600))
                return to_pencil(im, color=None if color_mode=='color' else color_mode)
        async with render_semaphore:
            pict = await asyncio.to_thread(prepare)
        status = await message.answer("✏️ Переношу рисунок в тетрадь...")
        await process_and_send_handwriting(uid,[{"type":"image", "image":pict}],status)
    except Exception as ex:
        await message.answer(f"Не удалось прочитать изображение: {str(ex)[:150]}")

# --- ОБРАБОТКА ФОТО ТЕТРАДИ (notebook_cv.py) ---
@dp.message(F.photo)
async def handle_notebook_photo(message: Message):
    user_id = message.from_user.id
    if message.photo[-1].file_size and message.photo[-1].file_size > config.MAX_UPLOAD_MB * 1024 * 1024:
        await message.answer("⚠️ Фото слишком большое")
        return
    if user_id in pending_image_upload:
        color_mode=pending_image_upload.pop(user_id,'graphite')
        downloaded = await bot.download(message.photo[-1].file_id)
        await _send_drawn_image(message, downloaded.read(),color_mode=color_mode)
        return
    status_msg = await message.answer("🔍 Ищу разлиновку на исходном фото, не изменяя перспективу бумаги...")

    try:
        photo = message.photo[-1]
        file_info = await bot.get_file(photo.file_id)
        downloaded_file = await bot.download_file(file_info.file_path)
        photo_bytes = downloaded_file.read()

        async with render_semaphore:
            res = await asyncio.to_thread(prepare_native_notebook, photo_bytes, skip_lines=0)

        if not res["ok"]:
            await status_msg.edit_text(f"⚠️ {res['reason']}")
            return

        nb_path = str(config.NOTEBOOKS_DIR / f"custom_{user_id}.png")
        await asyncio.to_thread(res["image"].save, nb_path)
        
        db.set_notebook(user_id, path=nb_path, layout_json=json.dumps(res["layout"]))
        db.set_pref(user_id, bg="bg_custom")

        # Actual rectified page preview so user can spot misplaced edges/grid before a paid render.
        thumb=res["image"].copy()
        thumb.thumbnail((760,1080))
        buf=io.BytesIO()
        thumb.save(buf,format="JPEG",quality=78,optimize=True)
        with suppress(Exception):
            await message.answer_photo(BufferedInputFile(buf.getvalue(),filename="notebook_preview.jpg"),
                                       caption="Исходная фотография без деформации. Проверьте, что видны клетки и красное поле.")

        warn_text = "\n".join([f"• {w}" for w in res.get("warnings", [])])
        extra_warn = f"\n\n💡 **Примечания:**\n{warn_text}" if warn_text else ""

        await status_msg.edit_text(
            f"🎉 **Тетрадь успешно распознана!**\n\n"
            f"Тип разлиновки: `{res['layout']['kind']}`\n"
            f"Шаг строк: `{res['layout']['line_step']} px`{extra_warn}\n\n"
            f"Теперь все конспекты будут автоматически вырисовываться на **вашей тетради**!",
            reply_markup=get_settings_keyboard(user_id),
            parse_mode="Markdown"
        )

    except Exception as e:
        await status_msg.edit_text(f"⚠️ Ошибка при обработке фото: {str(e)}")

@dp.message(Command("delnotebook"))
async def cmd_delnotebook(message: Message):
    uid=message.from_user.id
    saved=db.clear_notebook(uid)
    if saved:
        # Only delete files inside the project's custom notebooks directory.
        target=Path(saved).resolve()
        if target.parent==config.NOTEBOOKS_DIR.resolve():
            target.unlink(missing_ok=True)
    db.set_pref(uid,bg='bg_grid')
    await message.answer('Фон пользовательской тетради удалён. Выбрана стандартная клетка.')

@dp.message(Command("delfont"))
async def cmd_delfont(message: Message):
    uid=message.from_user.id
    u=db.user(uid) or {}
    font_id=u.get('font')
    rec=db.font(font_id) if font_id else None
    if not rec or rec['owner_id']!=uid:
        await message.answer('Выберите загруженный вами шрифт в настройках, затем отправьте /delfont.')
        return
    saved=db.delete_font(font_id,uid)
    if saved:
        target=Path(saved).resolve()
        if target.parent==config.FONTS_DIR.resolve():
            target.unlink(missing_ok=True)
    db.set_pref(uid,font='font_mera')
    await message.answer('Ваш шрифт удалён из бота. Выбран стандартный шрифт.')

@dp.message(F.voice)
async def handle_voice(message: Message):
    uid=message.from_user.id
    if not db.is_active(uid):
        await message.answer("Для голосового ввода нужна активная подписка. /activate КЛЮЧ")
        return
    if message.voice.duration > config.MAX_AUDIO_SECONDS:
        await message.answer("Слишком длинный аудиофайл (максимум 10 минут).")
        return
    if message.voice.file_size and message.voice.file_size > config.MAX_UPLOAD_MB * 1024 * 1024:
        await message.answer("Слишком большой аудиофайл.")
        return
    status=await message.answer("🎙 Распознаю аудио локально...")
    path=config.OUTPUT_DIR/("voice_"+uuid.uuid4().hex+".ogg")
    try:
        info=await bot.get_file(message.voice.file_id)
        await bot.download_file(info.file_path,destination=str(path))
        transcript=await transcribe_audio(str(path))
        if not transcript:
            await status.edit_text("Не удалось распознать речь. Попробуйте более чёткую запись.")
            return
        if len(transcript)>config.MAX_TEXT_CHARS:
            await status.edit_text("Распознанный текст слишком большой.")
            return
        await status.edit_text("🎙 Распознано: "+transcript[:1500])
        if db.has_math(uid) or db.has_cad(uid):
            pending_user_tasks[uid]=(transcript,time.time())
            buttons=[[InlineKeyboardButton(text="📝 Перенести в тетрадь",callback_data="mode_plain")]]
            if db.has_math(uid):
                buttons.append([InlineKeyboardButton(text="🧮 Решить Math AI",callback_data="mode_solve")])
                buttons.append([InlineKeyboardButton(text="📚 Создать конспект ИИ",callback_data="mode_notes")])
            if db.has_cad(uid):buttons.append([InlineKeyboardButton(text="📐 Создать CAD",callback_data="mode_cad")])
            await message.answer("Как обработать голосовой запрос?",reply_markup=InlineKeyboardMarkup(inline_keyboard=buttons))
        else:
            status2=await message.answer("✍️ Готовлю конспект...")
            await process_and_send_handwriting(uid,[{"type":"text","content":transcript}],status2)
    except Exception as e:
        with suppress(Exception):await status.edit_text(f"⚠️ Ошибка голоса: {str(e)[:160]}")
    finally:
        path.unlink(missing_ok=True)

# --- АКТИВАЦИЯ КЛЮЧЕЙ И АДМИНКА ---
@dp.message(Command("activate"))
async def cmd_activate(message: Message):
    user_id = message.from_user.id
    args = message.text.split(maxsplit=1)

    if len(args) < 2:
        await message.answer("⚠️ Пример: `/activate HAND-A1B2-C3D4`", parse_mode="Markdown")
        return

    key_input = args[1].strip().upper()
    success, reason, plan = db.activate(user_id, key_input)

    if not success:
        reasons_map = {
            "invalid": "❌ **Несуществующий ключ!**",
            "used": "⚠️ **Этот ключ уже был активирован ранее.**",
            "already_claimed": "⚠️ **Вы уже использовали этот общий промоключ.**",
            "not_recipient": "⚠️ **Этот ключ выдан другому клиенту.**",
            "revoked": "⚠️ **Ключ отменён вместе с заказом. Обратитесь к администратору.**",
            "expired": "⏳ **Срок действия ключа истёк.**"
        }
        await message.answer(reasons_map.get(reason, "❌ Ошибка активации."))
        return

    await message.answer(
        f"🎉 **Ключ активирован!**\n\n"
        f"Тариф: **{plan['title']}**\n"
        f"Добавлено дней: **{plan['days']}**\n"
        f"Лимит страниц: **{plan['pages']}**\n"
        f"Подарочных доступов: **{plan.get('gifts',0)}**", 
        parse_mode="Markdown"
    )

# --------------------- Публичные тарифы и подарочные ссылки V12 ---------------------
def tariff_text(uid=None):
    """Catalogue in KZT. No automatic payments or Stars."""
    partner=db.user_partner(uid) if uid else None
    lines=['🤝 Для приглашённых PR-партнёром действует скидка 30%.\n'
           if partner else '💎 ТАРИФЫ CONSPECTOR\n']
    for code in ('d7','d20','d30','d30m','d30c','d365'):
        q=db.quote(uid,code) if uid else dict(plan=config.PLANS[code],
            original_kzt=config.PLANS[code]['price'],payable_kzt=config.PLANS[code]['price'])
        plan=q['plan']
        price=(f"{q['payable_kzt']:,} ₸ (вместо {q['original_kzt']:,} ₸)"
               if partner else f"{q['payable_kzt']:,} ₸")
        features=[]
        if plan.get('math'):features.append('Math AI')
        if plan.get('cad'):features.append('CAD')
        lines.append(f"{plan['title']} · /buy {code}\n{price} · {plan['days']} дней · "
                     f"{plan['pages']} страниц"+(' · '+', '.join(features) if features else ''))
    lines.append(f"\nОформление вручную с администратором: {config.SALES_CONTACT}. "
                 "После проверки оплаты вам выдадут одноразовый код для /activate.")
    return '\n\n'.join(lines).replace(',', ' ')

@dp.message(Command('tariffs'))
async def cmd_tariffs(message: Message):
    await message.answer(tariff_text(message.from_user.id))

@dp.callback_query(F.data == 'show_tariffs')
async def cb_tariffs(callback: CallbackQuery):
    await callback.message.answer(tariff_text(callback.from_user.id))
    await callback.answer()

@dp.message(Command('buy'))
async def cmd_buy(message: Message):
    parts=(message.text or '').split()
    if len(parts)<2 or parts[1].lower() not in ('d7','d20','d30','d30m','d30c','d365'):
        await message.answer('Выберите тариф через /tariffs, затем /buy КОД (например /buy d30).')
        return
    try:
        o=db.create_order(message.from_user.id,parts[1].lower())
        note=(f"🧾 Заказ №{o['id']} · {config.PLANS[o['plan_code']]['title']}\n"
              f"К оплате по ручной процедуре: {o['payable_kzt']} ₸\n"
              f"Скидка: {o['discount_kzt']} ₸\n"
              f"Свяжитесь с администратором: {config.SALES_CONTACT}.\n"
              "После проверки поступления денег администратор выдаст вам ключ. "
              "Не отправляйте секретные данные карты.")
        await message.answer(note)
        with suppress(Exception):
            await bot.send_message(config.PRIMARY_ADMIN_ID,
                f"🧾 Новый ручной заказ №{o['id']} от {o['user_id']}: "
                f"{o['plan_code']}, {o['payable_kzt']} ₸; PR №{o['partner_id'] or '—'}. "
                f"После проверки поступления денег: /approve_order {o['id']}")
    except (ValueError, PermissionError) as e:
        await message.answer(f'Не удалось оформить заказ: {e}')

@dp.message(Command('orders'))
async def cmd_my_orders(message: Message):
    rows=db.orders_for_user(message.from_user.id)
    await message.answer('Ваши заказы:\n'+('\n'.join(
        f"№{o['id']} · {o['plan_code']} · {o['payable_kzt']} ₸ · {o['state']}" for o in rows)
        if rows else 'Заказов пока нет. Смотрите /tariffs'))

@dp.message(Command('paysupport'))
async def cmd_paysupport(message: Message):
    await message.answer(f'Связь по вопросам оплаты и ключей: {config.SALES_CONTACT}. '
                         'Укажите номер заказа; не пересылайте данные банковской карты.')


# --------------------- Панели сотрудников V11 ---------------------
def admin_panel_keyboard(user_id=None):
    rows = [
        [InlineKeyboardButton(text="🟢 START / 🔵 STANDARD / 🟣 PREMIUM", callback_data="plans_base")],
        [InlineKeyboardButton(text="🧮 Математика / 📐 Чертежи", callback_data="plans_addons")],
        [InlineKeyboardButton(text="💠 Годовой тариф", callback_data="plans_annual")],
        [InlineKeyboardButton(text="🎁 Промо 3, 5 и 10 дней", callback_data="plans_promo")],
        [InlineKeyboardButton(text="🗓 Свой срок — ввести число дней", callback_data="staff_customdays")],
        [InlineKeyboardButton(text="🧰 Архивные админ-тарифы", callback_data="plans_legacy")],
        [InlineKeyboardButton(text="👥 Назначить менеджера", callback_data="staff_addmanager")],
        [InlineKeyboardButton(text="📋 Список менеджеров", callback_data="staff_listmanagers")],
        [InlineKeyboardButton(text="📊 Учёт продаж", callback_data="show_sales")],
        [InlineKeyboardButton(text="🧾 Ручная продажа (команда /new_sale)", callback_data="manual_sale_help")],
        [InlineKeyboardButton(text="🤝 Партнёрский PR · скидка 30% / комиссия 18%", callback_data="staff_pr")],
    ]
    if db.is_primary_admin(user_id):
        rows.extend([
            [InlineKeyboardButton(text="👑 Передать админ-панель по ID", callback_data="staff_addadmin")],
            [InlineKeyboardButton(text="🔐 Управление администраторами", callback_data="staff_listadmins")],
        ])
    return InlineKeyboardMarkup(inline_keyboard=rows)


def manager_panel_keyboard():
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="🔗 Создать / получить свою ссылку", callback_data="staff_reflink")],
        [InlineKeyboardButton(text="📊 Моя статистика и комиссия", callback_data="staff_managerstats")],
        [InlineKeyboardButton(text="🧾 Мои продажи", callback_data="show_sales")],
    ])


async def show_admin_panel(message, uid=None):
    await message.answer(
        "👑 Админ-панель Conspector\n"
        "Обычный ключ действует 5 минут; промокоды 3/5/10 дней общие.\n"
        "Комиссия менеджера по действующей схеме — 30% от подтверждённых покупок.\n"
        "Промо и произвольные ключи бесплатны и не участвуют в комиссиях.\n"
        "Публичные тарифы: /tariffs"
        , reply_markup=admin_panel_keyboard(uid))


async def show_manager_panel(message, uid: int):
    await message.answer(
        "🤝 Панель отдела продаж Conspector\n"
        "Все функции бота доступны без лимитов.\n"
        "Персональная ссылка фиксирует пришедших пользователей.\n"
        "Комиссия — 30% от подтверждённых администратором продаж в тенге."
        , reply_markup=manager_panel_keyboard())


@dp.message(Command("admin"))
async def cmd_admin(message: Message):
    uid = message.from_user.id
    if not db.is_admin(uid):
        await message.answer("Админ-панель доступна только администратору. Используйте /manager для панели продаж." if db.is_manager(uid) else "Нет доступа к админ-панели.")
        return
    await show_admin_panel(message,uid=uid)


def pr_panel_keyboard():
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text='➕ Добавить PR-партнёра',callback_data='pr_new')],
        [InlineKeyboardButton(text='📋 Партнёры и статистика',callback_data='pr_partners')],
        [InlineKeyboardButton(text='🧾 Последние заказы',callback_data='pr_orders')],
        [InlineKeyboardButton(text='◀️ Админ-панель',callback_data='staff_admin')],
    ])

@dp.callback_query(F.data == 'manual_sale_help')
async def cb_manual_sale_help(callback: CallbackQuery):
    if not db.is_admin(callback.from_user.id):
        await callback.answer('Нет доступа',show_alert=True);return
    await callback.message.answer('Ручная продажа:\n'
        '1. Клиент открывает бота /start.\n'
        '2. Владелец создаёт заказ: /new_sale TELEGRAM_ID d30.\n'
        '3. После фактической проверки Kaspi: /approve_order ID.\n'
        '4. Передайте код клиенту. Клиент вводит /activate КОД.\n'
        'PR-скидка и комиссия определяются по закреплённому за клиентом партнёру.\n'
        'Команды подтверждения доступны только главному администратору.')
    await callback.answer()

@dp.callback_query(F.data == 'staff_pr')
async def cb_pr_panel(callback:CallbackQuery):
    if not db.is_primary_admin(callback.from_user.id):
        await callback.answer('Доступ только владельцу',show_alert=True);return
    await callback.message.answer('🤝 Партнёрский PR\n30% скидка на все платные тарифы.\n'
        '18% комиссии от подтверждённого перевода в ₸ после скидки.\n'
        'Оплаты проверяются администратором вручную; доступ выдаётся по коду.\n'
        'Команды: /approve_order ID, /prpaid ID, /prdisable ID, /prenable ID',reply_markup=pr_panel_keyboard())
    await callback.answer()

@dp.callback_query(F.data == 'pr_new')
async def cb_pr_new(callback:CallbackQuery):
    uid=callback.from_user.id
    if not db.is_primary_admin(uid):
        await callback.answer('Нет доступа',show_alert=True);return
    if getattr(callback.message.chat,'type','private')!='private':
        await callback.answer('Только в личном чате',show_alert=True);return
    pending_admin_actions[uid]=('newpartner',time.time()+300)
    await callback.message.answer('Отправьте: Название партнёра | Telegram ID (необязательно).\n'
                                  'Например: Студенческий блог | 123456789\nОтмена: /cancel')
    await callback.answer()

@dp.callback_query(F.data == 'pr_partners')
async def cb_pr_partners(callback:CallbackQuery):
    if not db.is_primary_admin(callback.from_user.id):
        await callback.answer('Нет доступа',show_alert=True);return
    lines=['🤝 Партнёры PR:']
    for p in db.partners()[:20]:
        st=db.partner_stats(p['id'])
        referrals=st['referrals']
        lines.append(f"№{p['id']} {p['name']} ({'активен' if p['active'] else 'выкл.'})\n"
                     f"Переходов с привязкой: {referrals} · продаж: {st['confirmed']} · "
                     f"выручка: {st['revenue']} ₸ · комиссия к выплате: {st['unpaid']} ₸\n"
                     f"{db.partner_link(p['id'])}")
    await callback.message.answer('\n\n'.join(lines)[:3900])
    await callback.answer()

@dp.callback_query(F.data == 'pr_orders')
async def cb_pr_orders(callback:CallbackQuery):
    if not db.is_primary_admin(callback.from_user.id):
        await callback.answer('Нет доступа',show_alert=True);return
    rows=db.recent_orders(12)
    lines=['🧾 Последние заказы:']
    for o in rows:
        lines.append(f"№{o['id']} · пользователь {o['user_id']} · {o['plan_code']} · "
                     f"{o['payable_kzt']} ₸ · {o['state']} · PR {o['partner_id'] or '—'}")
    lines.append('Подтверждение после ручной сверки Kaspi: /approve_order ID')
    await callback.message.answer('\n'.join(lines)[:3900]);await callback.answer()

@dp.message(Command('new_sale'))
async def cmd_new_sale(message: Message):
    """Owner creates a manual KZT order on behalf of a known Telegram client."""
    if not db.is_primary_admin(message.from_user.id) or message.chat.type != 'private':
        return
    try:
        parts=(message.text or '').split()
        uid=int(parts[1]); code=parts[2].lower()
        if uid <= 0 or not db.user(uid):
            await message.answer('Клиент должен сначала открыть бота (/start).');return
        o=db.create_order(uid,code)
        await message.answer(f"🧾 Заказ №{o['id']} для {uid} · {o['plan_code']}\n"
                             f"Цена: {o['payable_kzt']} ₸ · скидка: {o['discount_kzt']} ₸\n"
                             f"PR №{o['partner_id'] or '—'}\n"
                             f"После сверки реального поступления Kaspi: /approve_order {o['id']}")
    except (ValueError, IndexError, PermissionError) as e:
        await message.answer(f'Используйте /new_sale TELEGRAM_ID КОД_ТАРИФА. {e}')

@dp.message(Command('approve_order'))
async def cmd_approve_order(message: Message):
    if not db.is_primary_admin(message.from_user.id) or message.chat.type != 'private':
        return
    try:
        order_id=int((message.text or '').split()[1])
        order=db.order(order_id)
        if not order:
            await message.answer('Заказ не найден.');return
        key=db.approve_order(order_id,message.from_user.id)
        if not key:
            await message.answer('Заказ уже подтверждён, отменён или срок ожидания истёк.');return
        await message.answer(
            f"✅ Оплата по заказу №{order_id} отмечена вручную.\n"
            f"Клиент: {order['user_id']}\nТариф: {order['plan_code']}\n"
            f"Сумма: {order['payable_kzt']} ₸\n"
            f"Ключ: `{key}`\n"
            f"Передайте ключ только этому клиенту. Срок активации 5 минут.",
            parse_mode='Markdown')
    except (ValueError, IndexError, PermissionError) as e:
        await message.answer(f'Используйте /approve_order ID только после сверки Kaspi. {e}')

@dp.message(Command('reissue_order'))
async def cmd_reissue_order(message: Message):
    if not db.is_primary_admin(message.from_user.id) or message.chat.type != 'private':
        return
    try:
        oid=int((message.text or '').split()[1])
        key=db.reissue_order_key(oid,message.from_user.id)
        await message.answer(f'🔑 Новый ключ заказа №{oid}: `{key}`\n'
                             'Предыдущий ключ истёк; комиссия повторно не начисляется.\n'
                             'Передайте новый код клиенту; он действует 5 минут.',
                             parse_mode='Markdown')
    except (ValueError, IndexError, PermissionError) as e:
        await message.answer(f'Используйте /reissue_order ID для ИСТЁКШЕГО и неиспользованного ключа. {e}')

@dp.message(Command('prpaid'))
async def cmd_pr_paid(message: Message):
    if not db.is_primary_admin(message.from_user.id) or message.chat.type != 'private':
        return
    try:
        partner_id=int((message.text or '').split()[1])
        amount=db.mark_partner_paid(partner_id,message.from_user.id)
        await message.answer(f'✅ Отмечено выплаченным партнёру №{partner_id}: {amount} ₸. '
                             'Перевод должен быть выполнен отдельно.')
    except (ValueError, IndexError, PermissionError) as e:
        await message.answer(f'Используйте /prpaid ID после реального перевода партнёру. {e}')

@dp.message(Command('prdisable','prenable'))
async def cmd_pr_change(message:Message):
    if not db.is_primary_admin(message.from_user.id) or message.chat.type!='private':return
    try:
        name=message.text.split()[0].split('@')[0].lstrip('/')
        target=int(message.text.split()[1]);uid=message.from_user.id
        if name=='prdisable':ok=db.toggle_partner(target,False,uid);reply='Партнёр отключён.'
        elif name=='prenable':ok=db.toggle_partner(target,True,uid);reply='Партнёр включён.'
        else:
            raise ValueError('Неизвестная операция')
        await message.answer(reply if ok else 'Не найдено или операция запрещена.')
    except (ValueError,IndexError,PermissionError) as e:
        await message.answer(f'Синтаксис: /prdisable ID, /prenable ID. {e}')

@dp.message(Command('partnerstats'))
async def cmd_partner_stats(message:Message):
    uid=message.from_user.id
    partners=[p for p in db.partners() if p['telegram_id']==uid]
    if not partners:
        await message.answer('Партнёрский профиль не найден.')
        return
    lines=[]
    for p in partners:
        st=db.partner_stats(p['id'])
        referrals=st['referrals']
        lines.append(f"{p['name']}: пользователей {referrals}, продаж {st['confirmed']}, "
                     f"выручка {st['revenue']} ₸, комиссия {st['commission']} ₸, невыплачено {st['unpaid']} ₸")
    await message.answer('\n'.join(lines))

@dp.callback_query(F.data == "staff_admin")
async def cb_admin_panel(callback: CallbackQuery):
    if not db.is_admin(callback.from_user.id):
        await callback.answer("Нет доступа", show_alert=True)
        return
    await show_admin_panel(callback.message,uid=callback.from_user.id)
    await callback.answer()


@dp.callback_query(F.data == "staff_manager")
async def cb_manager_panel(callback: CallbackQuery):
    uid = callback.from_user.id
    if not db.is_manager(uid):
        await callback.answer("Нет доступа", show_alert=True)
        return
    await show_manager_panel(callback.message, uid)
    await callback.answer()


@dp.callback_query(F.data.startswith("plans_"))
async def cb_plan_group(callback: CallbackQuery):
    if not db.is_admin(callback.from_user.id):
        await callback.answer("Только администратор", show_alert=True)
        return
    group = callback.data.removeprefix("plans_")
    if group not in config.PLAN_GROUPS:
        await callback.answer("Неизвестная категория", show_alert=True)
        return
    rows = [[InlineKeyboardButton(text=f"🔑 {config.PLANS[code]['title']}", callback_data=f"genkey_{code}")]
            for code in config.PLAN_GROUPS[group]]
    rows.append([InlineKeyboardButton(text="◀️ К админ-панели", callback_data="staff_admin")])
    await callback.message.answer("Выбери тариф для выпуска одноразового ключа:",
                                  reply_markup=InlineKeyboardMarkup(inline_keyboard=rows))
    await callback.answer()


@dp.message(Command("manager"))
async def cmd_manager(message: Message):
    uid=message.from_user.id
    if db.is_admin(uid):
        await message.answer("👑 Для управления отделом продаж используйте /admin.")
    elif db.is_manager(uid):
        await show_manager_panel(message,uid)
    else:
        await message.answer("Панель продаж доступна назначенным менеджерам.")


@dp.callback_query(F.data == "staff_reflink")
async def cb_manager_reflink(callback: CallbackQuery):
    uid=callback.from_user.id
    if not db.is_manager(uid):
        await callback.answer("Нет доступа", show_alert=True)
        return
    link=db.ref_link(uid)
    if not link:
        await callback.answer("Нет реферального кода", show_alert=True)
        return
    await callback.message.answer("🔗 Ваша персональная реферальная ссылка (постоянная):\n"+link+
                                  "\n\nОтправляйте её студентам. Учёт фиксируется при /start по ссылке.")
    await callback.answer()


@dp.callback_query(F.data == "staff_managerstats")
async def cb_manager_stats(callback: CallbackQuery):
    uid=callback.from_user.id
    if not db.is_manager(uid):
        await callback.answer("Нет доступа", show_alert=True)
        return
    st=db.manager_stats(uid)
    await callback.message.answer(
        f"📊 Моя статистика\nРегистраций по ссылке: {st['referrals']}\n"
        f"Платных ключей активировано: {st['sales']}\n"
        f"Ожидают подтверждения оплаты: {st['pending']}\n"
        f"Подтверждённая выручка: {st['revenue']} ₸\n"
        f"Комиссия по прежним ключам: {st['commission']} ₸\n"
        f"К выплате: {st['unpaid']} ₸")
    await callback.answer()


# ------------------- Делегирование администраторов V13 -------------------
def is_private_chat(message):
    return getattr(getattr(message,'chat',None),'type',None) == 'private'


async def prompt_admin_confirmation(message, owner_id: int, action: str, target_id: int):
    """Second explicit step prevents accidental grants/revocations from a mistyped ID."""
    if not db.is_primary_admin(owner_id) or not is_private_chat(message):
        await message.answer('Назначать администраторов можно только владельцу в личном чате.')
        return
    if type(target_id) is not int or not 0 < target_id < 2**63 or target_id==owner_id:
        await message.answer('Некорректный ID либо это ID главного администратора.')
        return
    if action=='grant' and db.is_admin(target_id):
        await message.answer('Этот пользователь уже администратор.')
        return
    if action=='revoke' and not any(x['user_id']==target_id for x in db.delegated_admins()):
        await message.answer('Назначенный администратор не найден.')
        return
    if action not in ('grant','revoke'):
        raise ValueError('Недопустимое действие')
    pending_admin_confirms[owner_id]=(action,target_id,time.time()+300)
    verb='НАЗНАЧИТЬ' if action=='grant' else 'ОТОЗВАТЬ ПРАВА у'
    await message.answer(f'⚠️ Подтвердите: {verb} администратора ID {target_id}?\n'
                         'Действие подтверждается только владельцем, действует 5 минут.',
                         reply_markup=InlineKeyboardMarkup(inline_keyboard=[
                             [InlineKeyboardButton(text='✅ Подтвердить', callback_data='staff_adminconfirm_yes')],
                             [InlineKeyboardButton(text='❌ Отмена', callback_data='staff_adminconfirm_no')],
                         ]))


@dp.callback_query(F.data == 'staff_addadmin')
async def cb_add_admin_prompt(callback: CallbackQuery):
    owner=callback.from_user.id
    if not db.is_primary_admin(owner) or not is_private_chat(callback.message):
        await callback.answer('Только владелец в личном чате',show_alert=True)
        return
    pending_admin_actions[owner]=('addadmin',time.time()+300)
    await callback.message.answer('👑 Отправьте числовой Telegram ID нового администратора одним сообщением.\n'
                                  'Далее понадобится подтверждение. Отмена: /cancel')
    await callback.answer()


@dp.callback_query(F.data == 'staff_listadmins')
async def cb_list_admins(callback: CallbackQuery):
    owner=callback.from_user.id
    if not db.is_primary_admin(owner) or not is_private_chat(callback.message):
        await callback.answer('Только владелец в личном чате',show_alert=True)
        return
    admins=db.delegated_admins()
    lines=[f'👑 Главный администратор: {config.PRIMARY_ADMIN_ID} (неудаляемый)',
           'Переданные доступы:']
    rows=[]
    for a in admins:
        target=a['user_id']
        lines.append(f'• ID {target}' + (' (ранее менеджер)' if a['previous_role']=='manager' else ''))
        rows.append([InlineKeyboardButton(text=f'🔒 Отозвать доступ: {target}',callback_data=f'staff_revokeadmin_{target}')])
    if not admins:
        lines.append('Других администраторов нет.')
    rows.append([InlineKeyboardButton(text='◀️ Админ-панель',callback_data='staff_admin')])
    await callback.message.answer('\n'.join(lines)[:3900],reply_markup=InlineKeyboardMarkup(inline_keyboard=rows))
    await callback.answer()


@dp.callback_query(F.data.startswith('staff_revokeadmin_'))
async def cb_revoke_admin_prompt(callback: CallbackQuery):
    owner=callback.from_user.id
    if not db.is_primary_admin(owner) or not is_private_chat(callback.message):
        await callback.answer('Только владелец в личном чате',show_alert=True)
        return
    try:
        target=int(callback.data.removeprefix('staff_revokeadmin_'))
    except (ValueError,TypeError):
        await callback.answer('Некорректный ID',show_alert=True)
        return
    await prompt_admin_confirmation(callback.message,owner,'revoke',target)
    await callback.answer()


@dp.callback_query(F.data.in_({'staff_adminconfirm_yes','staff_adminconfirm_no'}))
async def cb_admin_confirmation(callback: CallbackQuery):
    owner=callback.from_user.id
    if not db.is_primary_admin(owner) or not is_private_chat(callback.message):
        await callback.answer('Только владелец в личном чате',show_alert=True)
        return
    item=pending_admin_confirms.pop(owner,None)
    if callback.data=='staff_adminconfirm_no':
        await callback.message.answer('Действие отменено.')
        await callback.answer()
        return
    if not item or time.time()>item[2]:
        await callback.answer('Подтверждение истекло; повторите действие',show_alert=True)
        return
    action,target,_=item
    try:
        if action=='grant':
            changed=db.grant_admin(target,actor_id=owner)
            msg=(f'✅ Администратор ID {target} назначен.\n'
                 'Попросите его открыть бота через /start, затем /admin.\n'
                 'Отзыв: 👑 Админ-панель → Управление администраторами.' if changed
                 else 'Этот пользователь уже администратор.')
        else:
            changed=db.revoke_admin(target,actor_id=owner)
            msg=(f'✅ Права администратора ID {target} отозваны.' if changed
                 else 'Нет такого назначенного администратора.')
    except (ValueError,PermissionError) as exc:
        msg=str(exc)
    await callback.message.answer(msg)
    await callback.answer()


@dp.message(Command('addadmin'))
async def cmd_add_admin(message: Message):
    owner=message.from_user.id
    if not db.is_primary_admin(owner) or not is_private_chat(message):
        await message.answer('Нет доступа. Только главный администратор в личном чате.')
        return
    parts=(message.text or '').split()
    if len(parts)!=2 or not re.fullmatch(r'[1-9][0-9]{0,18}',parts[1]):
        await message.answer('Формат: /addadmin 123456789')
        return
    await prompt_admin_confirmation(message,owner,'grant',int(parts[1]))


@dp.message(Command('removeadmin'))
async def cmd_remove_admin(message: Message):
    owner=message.from_user.id
    if not db.is_primary_admin(owner) or not is_private_chat(message):
        await message.answer('Нет доступа. Только главный администратор в личном чате.')
        return
    parts=(message.text or '').split()
    if len(parts)!=2 or not re.fullmatch(r'[1-9][0-9]{0,18}',parts[1]):
        await message.answer('Формат: /removeadmin 123456789')
        return
    await prompt_admin_confirmation(message,owner,'revoke',int(parts[1]))


@dp.callback_query(F.data == "staff_customdays")
async def cb_customdays_prompt(callback: CallbackQuery):
    uid=callback.from_user.id
    if not db.is_admin(uid):
        await callback.answer("Нет доступа", show_alert=True)
        return
    if getattr(getattr(callback.message, 'chat', None), 'type', 'private') != 'private':
        await callback.answer('Создавайте ключи только в личном чате с ботом', show_alert=True)
        return
    pending_admin_actions[uid]=('customdays',time.time()+300)
    await callback.message.answer(
        f"🗓 Укажите число дней одним сообщением ({config.ADMIN_CUSTOM_MIN_DAYS}–{config.ADMIN_CUSTOM_MAX_DAYS}).\n"
        "Ключ откроет все функции, включая Math AI и CAD.\n"
        f"Технический лимит: {config.ADMIN_CUSTOM_PAGES:,} листов.\n"
        "Ключ бесплатный, действует 5 минут после создания. Отмена: /cancel")
    await callback.answer()

@dp.callback_query(F.data == "staff_addmanager")
async def cb_add_manager_prompt(callback: CallbackQuery):
    uid=callback.from_user.id
    if not db.is_admin(uid):
        await callback.answer("Нет доступа",show_alert=True)
        return
    pending_admin_actions[uid]=('addmanager',time.time()+300)
    await callback.message.answer("👥 Отправьте Telegram ID нового менеджера одним сообщением.\n"
                                  "После назначения он получит безлимит и собственную реферальную ссылку.\n"
                                  "Для отмены: /cancel")
    await callback.answer()


@dp.message(Command("cancel"))
async def cmd_cancel_staff(message: Message):
    pending_admin_actions.pop(message.from_user.id,None)
    pending_admin_confirms.pop(message.from_user.id,None)
    await message.answer("Действие отменено.")


@dp.message(lambda msg: bool(msg.text) and not msg.text.startswith('/') and
            db.is_admin(msg.from_user.id) and msg.from_user.id in pending_admin_actions)
async def handle_add_manager_id(message: Message):
    """Single guarded handler for the two administrator text input dialogs."""
    uid=message.from_user.id
    if getattr(getattr(message, 'chat', None), 'type', 'private') != 'private':
        await message.answer('Продолжите действие в личном чате с ботом.')
        return
    action,deadline=pending_admin_actions.pop(uid)
    if time.time()>deadline:
        await message.answer("⌛ Время ввода истекло. Откройте панель ещё раз.")
        return
    if action=='customdays':
        raw=(message.text or '').strip()
        if not re.fullmatch(r'[0-9]{1,4}',raw):
            await message.answer(f"Введите целое число от {config.ADMIN_CUSTOM_MIN_DAYS} до {config.ADMIN_CUSTOM_MAX_DAYS}.")
            return
        days=int(raw)
        try:
            key=db.make_custom_key(days,created_by=uid)
        except (ValueError,PermissionError) as exc:
            await message.answer(str(exc))
            return
        await message.answer(f"✅ Полный доступ на {days} дней\nКлюч: `{key}`\n"
                             f"Лимит: {config.ADMIN_CUSTOM_PAGES} листов · Math AI и CAD ✅\n"
                             "Действует 5 минут, одноразовый. Не денежная продажа.",parse_mode='Markdown')
        return
    if action=='newpartner':
        if not db.is_primary_admin(uid):
            await message.answer('Только главный администратор управляет партнёрами.')
            return
        parts=[x.strip() for x in (message.text or '').split('|')]
        try:
            partner_id=int(parts[1]) if len(parts)>1 and parts[1] else None
            partner=db.create_partner(parts[0],uid,partner_id)
        except (ValueError,IndexError) as e:
            await message.answer(f'Ошибка: {e}. Повторите через панель.')
            return
        await message.answer(f"✅ Партнёр №{partner['id']}: {partner['name']}\n"
                             f"Ссылка: {db.partner_link(partner['id'])}\n"
                             'Скидка 30%, комиссия партнёру 18% от суммы после скидки.')
        return
    if action=='addadmin':
        if not db.is_primary_admin(uid):
            await message.answer("Только главный администратор может назначать других администраторов.")
            return
        raw=(message.text or '').strip()
        if not re.fullmatch(r'[1-9][0-9]{0,18}',raw):
            await message.answer("Введите положительный числовой Telegram ID. Попробуйте заново через панель.")
            return
        target=int(raw)
        await prompt_admin_confirmation(message,uid,'grant',target)
        return
    if action!='addmanager':
        await message.answer("Неизвестное действие.")
        return
    try:
        manager_id=int(message.text.strip())
        db.add_manager(manager_id)
    except (ValueError,TypeError) as e:
        await message.answer("Неверный Telegram ID: "+str(e)[:120]+". Повторите назначение через панель.")
        return
    await message.answer(f"✅ Менеджер ID {manager_id} назначен.\nЕго ссылка: {db.ref_link(manager_id)}\n"
                         "Отправьте ему /manager для открытия панели.")


@dp.callback_query(F.data == "staff_listmanagers")
async def cb_list_managers(callback: CallbackQuery):
    uid=callback.from_user.id
    if not db.is_admin(uid):
        await callback.answer("Нет доступа", show_alert=True)
        return
    managers=db.managers()
    lines=["👥 Менеджеры отдела продаж:"]
    if not managers: lines.append("Менеджеров пока нет.")
    for r in managers:
        st=db.manager_stats(r['user_id'])
        lines.append(f"ID {r['user_id']}: {st['referrals']} регистраций; {st['sales']} продаж; "
                     f"комиссия {st['commission']} ₸, к выплате {st['unpaid']} ₸; "
                     f"Подтверждённые продажи: {st['sales']}")
    lines.append("Удаление менеджера: /removemanager ID")
    await callback.message.answer("\n".join(lines)[:3900])
    await callback.answer()


@dp.message(Command("addmanager"))
async def cmd_addmanager(message: Message):
    if not db.is_admin(message.from_user.id):return
    try:
        uid=int(message.text.split()[1]);code=db.add_manager(uid)
        await message.answer(f"✅ Менеджер {uid} добавлен. Ссылка:\n{db.ref_link(uid)}")
    except (ValueError, IndexError) as e:
        await message.answer(f"Используйте /addmanager ID. {str(e)[:80]}")

@dp.message(Command("removemanager"))
async def cmd_removemanager(message: Message):
    if not db.is_admin(message.from_user.id):return
    try:
        uid=int(message.text.split()[1]); result=db.remove_manager(uid)
        await message.answer("Удалён" if result else "Менеджер не найден")
    except (ValueError,IndexError):
        await message.answer("Используйте /removemanager ID")

@dp.message(Command("confirm_sale"))
async def cmd_confirm_sale(message: Message):
    if not db.is_admin(message.from_user.id):return
    try:
        sid=int(message.text.split()[1]); result=db.confirm_sale(sid)
        await message.answer("✅ Оплата подтверждена, комиссия учтена." if result else "Продажа не найдена либо уже подтверждена.")
    except (ValueError,IndexError):
        await message.answer("Используйте /confirm_sale ID после фактического получения оплаты.")

@dp.message(Command("markpaid"))
async def cmd_markpaid(message: Message):
    if not db.is_admin(message.from_user.id):return
    try:
        uid=int(message.text.split()[1]); amount=db.mark_paid(uid)
        await message.answer(f"Комиссия менеджера {uid} отмечена выплаченной: {amount} ₸. Используйте только ПОСЛЕ реального перевода.")
    except (ValueError,IndexError):
        await message.answer("Используйте /markpaid ID после фактического перевода менеджеру.")

@dp.callback_query(F.data == "show_sales")
async def handle_sales(callback: CallbackQuery):
    uid=callback.from_user.id
    if not db.is_staff(uid):
        await callback.answer("Нет доступа",show_alert=True);return
    st=db.totals() if db.is_admin(uid) else db.manager_stats(uid)
    recent=db.recent_sales(None if db.is_admin(uid) else uid,10)
    lines=[f"📊 Статистика: {st}","Последние активации (❔ без подтверждения оплаты):"]
    for row in recent:
        lines.append(f"ID {row['id']} / клиент {row['user_id']} / {row['price']} ₸ / {'✅ подтверждено' if row['confirmed'] else '❔ требуется /confirm_sale '+str(row['id'])}")
    await callback.message.answer("\n".join(lines)[:3900])
    await callback.answer()

@dp.callback_query(F.data.startswith("genkey_"))
async def handle_admin_genkey(callback: CallbackQuery):
    user_id = callback.from_user.id
    if not db.is_admin(user_id):
        await callback.answer("Нет доступа",show_alert=True)
        return
    if getattr(getattr(callback.message, 'chat', None), 'type', 'private') != 'private':
        await callback.answer('Выдавайте ключи только в личном чате с ботом', show_alert=True)
        return
    plan_code = callback.data.removeprefix("genkey_")
    if plan_code not in config.PLANS:
        await callback.answer("Неверный тариф", show_alert=True)
        return
    new_key = db.make_key(plan_code, created_by=user_id)
    pkg = config.PLANS[plan_code]
    await callback.message.answer(
        f"🔑 **Ключ создан ({pkg['title']}):**\n\n`{new_key}`\n\n"
        + ("♾ Общий промоключ: без ограничения числа пользователей и без срока активации. Каждый пользователь — один раз.\n"
           if plan_code in ("d3promo", "d5promo", "d10promo")
           else "⏱ Активируйте за 5 минут.\n")
        + "⚠️ Выдача ключа сама по себе не подтверждает оплату. "
          "Для PR-учёта платных продаж используйте /new_sale и /approve_order.\n"
        + ("💰 Цена не задана: не отражается как платная продажа." if pkg['price'] == 0 else f"💰 Стоимость по прайсу: {pkg['price']} ₸"), parse_mode="Markdown"
    )
    await callback.answer()

@dp.message(Command('cadframe'))
async def cmd_cad_frame_v9(message: Message):
    """/cadframe a3h | ФИО | группа | вариант | проверил
    Educational standalone parametric frame, not an exact import of user DWG.
    """
    uid=message.from_user.id
    if not db.has_cad(uid):
        await message.answer('Нужен CAD-тариф.')
        return
    vals=[v.strip() for v in (message.text or '').partition(' ')[2].split('|')]
    if not vals or vals[0].lower() not in ('a3h','a3v'):
        await message.answer('Формат: /cadframe a3h | ФИО | 05-062-26-21 | 17 | Проверяющий. Формат a3v — вертикальный.')
        return
    orientation='landscape' if vals[0].lower()=='a3h' else 'portrait'
    author=(vals[1] if len(vals)>1 and vals[1] else message.from_user.full_name)[:80]
    group=(vals[2] if len(vals)>2 and vals[2] else '05-062-26-21')
    variant=(vals[3] if len(vals)>3 and vals[3] else '17')
    checker=(vals[4] if len(vals)>4 else '')[:80]
    if not re.fullmatch(r'[0-9-]{6,32}',group) or not re.fullmatch(r'[0-9]{1,3}',variant):
        await message.answer('Некорректная группа или номер варианта.')
        return
    prefix=str(config.OUTPUT_DIR/('cad_a3_'+uuid.uuid4().hex))
    if uid in active_jobs: return await message.answer('Уже есть активная генерация.')
    active_jobs.add(uid)
    try:
        async with render_semaphore:
            def render():
                reference=Path(os.getenv('CONSPECTOR_A3_REFERENCE_PDF', str(config.BASE_DIR / 'assets' / 'a3_landscape_reference.pdf')))
                if orientation=='landscape' and reference.is_file():
                    fontzip=Path(os.getenv('CONSPECTOR_GOST_ZIP',str(config.BASE_DIR/'fonts-GOST.zip')))
                    if not fontzip.is_file():
                        raise ValueError('Для нового А3-шаблона скопируйте fonts-GOST.zip в папку бота либо укажите CONSPECTOR_GOST_ZIP')
                    src=SourceA3Frame(reference,str(fontzip),os.getenv('CONSPECTOR_GOST_FACE_FILE','ГОСТ тип А наклонный.ttf'))
                    src.fill(StamperData(group=group,variant=variant,student=author,checker=checker,title='Учебный чертёж',
                                        subtitle='Схема электрическая принципиальная',scale=''))
                    return src.save(prefix,preview=False)
                # Vertical A3 uses an explicitly labelled parametric fallback, no false claim of exact source.
                return new_a3(prefix,orientation=orientation,group=group,variant=variant,author=author,checker=checker,
                              title='Учебный чертёж',subtitle='Шаблон листа А3',scale='').finish()
            output=await asyncio.to_thread(render)
        await bot.send_document(message.chat.id,FSInputFile(output['pdf'],filename='Conspector_A3.pdf'))
        await bot.send_document(message.chat.id,FSInputFile(output['dxf'],filename='Conspector_A3.dxf'))
        if orientation=='landscape' and output.get('geometry'):
            await message.answer('А3: импортирован исходный векторный PDF «Форма 3», DXF содержит геометрию рамки. Это не подтверждение соответствия всех реквизитов ГОСТ.')
        else:
            await message.answer('А3 вертикальный: параметрический шаблон, геометрия из DWG не импортирована.')
    except Exception as e:
        await message.answer('CAD A3: '+str(e)[:200])
    finally:
        active_jobs.discard(uid)
        for suffix in ('.pdf','.dxf'):Path(prefix+suffix).unlink(missing_ok=True)

@dp.message(Command('cadspec'))
async def cmd_cad_spec_v9(message: Message):
    """First line: /cadspec | ФИО | группа | проверил
    Following lines: Раздел; позиция; обозначение; наименование; количество.
    Never invent parts from a PDF assignment.
    """
    uid=message.from_user.id
    if not db.has_cad(uid):return await message.answer('Нужен CAD-тариф.')
    lines=(message.text or '').splitlines()
    rows=[]
    try:
        for raw in lines[1:]:
            if not raw.strip():continue
            bits=[v.strip() for v in raw.split(';')]
            if len(bits)!=5:raise ValueError('Формат строки: Раздел; позиция; обозначение; наименование; количество')
            section,pos,code,name,amount=bits
            if not section or not name or not amount.isdigit() or int(amount)<1:
                raise ValueError('Нужны раздел, наименование и положительное количество')
            rows.append(SpecificationItem(section=section,position=pos,designation=code,name=name,quantity=amount))
        if not rows:
            await message.answer('Пример:\n/cadspec | ФИО | 05-062-26-21 | Проверяющий\nДетали;1;Д.01;Вал;1\nСтандартные изделия;2;;Болт М8;4')
            return
        if len(rows)>150:raise ValueError('Не более 150 позиций за один запрос')
        meta=[v.strip() for v in lines[0].split('|')]
        author=meta[1] if len(meta)>1 and meta[1] else message.from_user.full_name
        group=meta[2] if len(meta)>2 and meta[2] else '05-062-26-21'
        checker=meta[3] if len(meta)>3 else ''
        if not re.fullmatch(r'[0-9-]{6,32}',group):raise ValueError('Некорректный формат номера группы')
        sections=[]
        for item in rows:
            if not sections or sections[-1][0]!=item.section:sections.append((item.section,[]))
            sections[-1][1].append(item)
    except ValueError as e:return await message.answer(str(e))
    if uid in active_jobs:return await message.answer('Уже есть активная генерация.')
    active_jobs.add(uid)
    prefix=str(config.OUTPUT_DIR/('cad_spec_'+uuid.uuid4().hex))
    paths=[]
    try:
        async with render_semaphore:
            result=await asyncio.to_thread(build_multipage_specification,prefix,sections,
                                           author=author,group=group,checker=checker,title='Спецификация')
        paths=[result['pdf']]+result['dxf_pages']
        await bot.send_document(message.chat.id,FSInputFile(result['pdf'],filename='Conspector_Specification.pdf'))
        for index,f in enumerate(result['dxf_pages'],1):
            await bot.send_document(message.chat.id,FSInputFile(f,filename=f'Conspector_Specification_{index}.dxf'))
        await message.answer(f"Сформировано {result['sheets']} лист(ов), {result['items']} позиций. Проверь по методичке — исходный DWG не декодирован.")
    except Exception as e:await message.answer('Спецификация: '+str(e)[:200])
    finally:
        active_jobs.discard(uid)
        for path in paths+[prefix+'.pdf']:
            Path(path).unlink(missing_ok=True)
        for f in Path(prefix).parent.glob(Path(prefix).name+'_page_*'):
            if f.suffix in ('.pdf','.dxf'):f.unlink(missing_ok=True)

@dp.message(Command("cadexample"))
async def cmd_cad_example_v6(message: Message):
    """Experimental educational samples, not arbitrary PDF-to-netlist automation."""
    uid=message.from_user.id
    if not db.has_cad(uid):
        await message.answer('Для CAD нужен активный CAD-тариф.')
        return
    try:
        fields=parse_cadexample(message.text or '',(message.from_user.full_name or 'Учебный образец'))
    except ValueError as exc:
        await message.answer(str(exc))
        return
    variant=str(fields.variant)
    if uid in active_jobs:
        await message.answer('Предыдущее задание ещё выполняется.')
        return
    active_jobs.add(uid)
    prefix=str(config.OUTPUT_DIR / ('cad_v8_'+uuid.uuid4().hex))
    try:
        status=await message.answer('Создаю векторный пример RLC...')
        async with render_semaphore:
            result=await asyncio.to_thread(generate_example,prefix,int(variant),
                fields.author,fields.checker,fields.group,
                reference_pdf=str(config.BASE_DIR / 'assets' / 'a4_frame_reference.pdf')
                if (config.BASE_DIR / 'assets' / 'a4_frame_reference.pdf').exists() else None)
        await bot.send_document(uid,FSInputFile(result['pdf'],filename=f'Conspector_RLC_{variant}.pdf'))
        await bot.send_document(uid,FSInputFile(result['dxf'],filename=f'Conspector_RLC_{variant}.dxf'))
        if result.get('dynamic_font_mode') != 'exact_ISOCPEUR':
            await status.edit_text('PDF/DXF построены по оригинальной рамке. ВНИМАНИЕ: ISOCPEUR.ttf не установлен; новые подписи созданы шрифтом-заменой '+str(result.get('dynamic_font_mode'))+'. Для строгого задания добавьте настоящий ISOCPEUR.ttf. Полный аудит ЕСКД не проводился.')
        else:
            await status.edit_text('Готово. Динамические подписи выполнены ISOCPEUR, исходная рамка сохранена. Чертёж требует проверки по методичке и ЕСКД.')
    except Exception as e:
        await message.answer('CAD V6: '+str(e)[:180])
    finally:
        active_jobs.discard(uid)
        for ext in ('.pdf','.dxf'):Path(prefix+ext).unlink(missing_ok=True)

@dp.message(Command('cadpdf'))
async def cmd_cad_pdf_v6(message: Message):
    """Opt-in PDF inspection, preserving privacy; no ungrounded redraw."""
    uid=message.from_user.id
    if not db.has_cad(uid):
        await message.answer('Для анализа CAD-PDF нужен активный CAD-тариф.')
        return
    pending_cad_pdf[uid]=time.time()
    await message.answer('Пришлите PDF в течение 15 минут. Проверю формат, векторную геометрию, извлекаемые подписи и отправлю DXF-подложку, если в PDF есть векторные линии. Подложка не восстанавливает электрические соединения автоматически.')

# --- ВХОДЯЩИЕ ДОКУМЕНТЫ И ТЕКСТ ---
@dp.message(F.document)
async def handle_document_upload(message: Message):
    uid=message.from_user.id
    document=message.document
    name=(document.file_name or "file").lower()
    ext=os.path.splitext(name)[-1]
    if document.file_size and document.file_size > config.MAX_UPLOAD_MB * 1024 * 1024:
        await message.answer(f"Файл слишком большой: максимум {config.MAX_UPLOAD_MB} МБ")
        return
    if uid in pending_cad_pdf:
        started=pending_cad_pdf.pop(uid)
        if time.time()-started>900:
            await message.answer('Окно CAD-PDF истекло. Введите /cadpdf ещё раз.')
            return
        if ext!='.pdf':
            await message.answer('После /cadpdf нужно отправить PDF.')
            return
        prefix=str(config.OUTPUT_DIR/('cad_pdf_'+uuid.uuid4().hex))
        src=prefix+'.pdf';ref=prefix+'.dxf'
        try:
            data=(await bot.download(document.file_id)).read()
            async with render_semaphore:
                report=await asyncio.to_thread(inspect_pdf,data)
            pg=report['pages'][0]
            lines=[f"Страниц: {len(report['pages'])}",
                   f"Лист 1: {pg['format'] or 'нестандартный'} {pg['orientation']} ({pg['width_mm']}×{pg['height_mm']} мм)",
                   f"Векторных контуров: {pg['vector_paths']}, слов: {pg['text_words']}",
                   f"Найденные варианты в тексте: {pg['variants_in_text']}",
                   f"Группа: {pg['groups_in_text']}",
                   'Смысл схемы автоматически НЕ восстановлен: необходимо подтвердить соединения и размеры.']
            assignment=await asyncio.to_thread(inspect_student_assignment,data)
            if assignment['candidate_variant'] is not None:
                lines.append(f"Кандидат варианта: {assignment['candidate_variant']} (нужна проверка)")
            if assignment['candidate_group']:
                lines.append(f"Кандидат группы: {assignment['candidate_group']}")
            lines.append(f"Тип задания: {assignment['candidate_type']}")
            if assignment['warnings']:
                lines.append('Недостаточно данных: '+'; '.join(assignment['warnings'])[:350])
            lines.append('Для проверки поддерживаемого образца: /cadexample 1 | ФИО | Проверил | 05-062-26-21')
            await message.answer('\n'.join(lines)[:3500])
            if pg['vector_paths']:
                Path(src).write_bytes(data)
                async with render_semaphore:
                    result=await asyncio.to_thread(trace_reference_pdf,src,ref,0)
                await bot.send_document(uid,FSInputFile(ref,filename='Conspector_PDF_Vector_Reference.dxf'),
                  caption='Векторная подложка без семантики CAD, не готовый чертёж по ЕСКД.')
        except (PDFCADInputError,Exception) as e:
            await message.answer('Не удалось проанализировать CAD-PDF: '+str(e)[:150])
        finally:
            for p in (src,ref):Path(p).unlink(missing_ok=True)
        return
    # Пользовательский шрифт принимаем готовым TTF/OTF. Фото почерка не равно TTF.
    if ext in (".ttf", ".otf"):
        if len(db.user_fonts(uid)) >= config.MAX_CUSTOM_FONTS_PER_USER:
            await message.answer("Лимит: не более 3 шрифтов на пользователя.")
            return
        try:
            data=(await bot.download(document.file_id)).read()
            if len(data) > 4*1024*1024:raise ValueError("Шрифт слишком большой")
            from PIL import ImageFont
            def valid_font():
                ft=TTFont(io.BytesIO(data),lazy=False)
                try:
                    if 'cmap' not in ft:raise ValueError("Нет cmap")
                    ImageFont.truetype(io.BytesIO(data),30)
                finally: ft.close()
            await asyncio.to_thread(valid_font)
            fid="user_"+uuid.uuid4().hex[:12]
            path=config.FONTS_DIR / f"{uid}_{fid}{ext}"
            path.write_bytes(data)
            db.add_font(fid,uid,(document.file_name or "Мой шрифт")[:35],str(path))
            db.set_pref(uid,font=fid)
            await message.answer("✅ Шрифт загружен и выбран. Теперь можно отправить текст.",reply_markup=get_settings_keyboard(uid))
        except Exception as e:
            await message.answer(f"Не удалось открыть шрифт: {str(e)[:140]}")
        return
    if ext in (".png",".jpg",".jpeg",".webp",".svg"):
        if uid not in pending_image_upload:
            await message.answer("Для переноса рисунка на страницу сначала отправьте /draw, затем файл PNG/JPG/SVG.")
            return
        mode=pending_image_upload.pop(uid,'graphite')
        data=(await bot.download(document.file_id)).read()
        await _send_drawn_image(message,data,name,color_mode=mode)
        return
    if ext=='.pdf' and uid in pending_image_upload:
        mode=pending_image_upload.pop(uid,'graphite')
        if not db.is_active(uid):
            await message.answer('Нужна активная подписка: /activate КЛЮЧ')
            return
        try:
            data=(await bot.download(document.file_id)).read()
            def raster_pdf():
                pics=[]
                with fitz.open(stream=data,filetype='pdf') as pdf:
                    if not 1<=len(pdf)<=5:
                        raise ValueError('Для /draw PDF допускается от 1 до 5 страниц')
                    for page in pdf:
                        if page.rect.width*page.rect.height*1.35**2 > 8_000_000:
                            raise ValueError('Страница PDF слишком большая')
                        pix=page.get_pixmap(matrix=fitz.Matrix(1.35,1.35),colorspace=fitz.csRGB,alpha=False)
                        if pix.width*pix.height>8_000_000:
                            raise ValueError('Страница PDF слишком большая')
                        im=Image.frombytes('RGB',[pix.width,pix.height],pix.samples)
                        im.thumbnail((1600,1600))
                        pics.append({'type':'image','image':to_pencil(im,color=None if mode=='color' else mode)})
                return pics
            async with render_semaphore:
                blocks=await asyncio.to_thread(raster_pdf)
            status=await message.answer('✏️ Переношу страницы PDF в тетрадь...')
            await process_and_send_handwriting(uid,blocks,status)
        except Exception as ex:
            await message.answer(f'⚠️ Ошибка переноса рисунка PDF: {str(ex)[:150]}')
        return
    if ext not in (".pdf", ".txt"):
        await message.answer("Поддерживаются PDF, TXT, TTF, OTF и рисунки PNG/JPG/SVG (после /draw).")
        return
    if not db.is_active(uid):
        await message.answer("Для генерации требуется подписка: /activate КЛЮЧ")
        return
    status=await message.answer("📄 Чтение документа...")
    path=config.OUTPUT_DIR / ("upload_"+uuid.uuid4().hex+ext)
    try:
        info=await bot.get_file(document.file_id)
        await bot.download_file(info.file_path,destination=str(path))
        def extract():
            if ext==".pdf":
                with fitz.open(str(path)) as pdf:
                    if len(pdf)>200: raise ValueError("Больше 200 страниц во входном PDF")
                    return "\n".join(page.get_text() for page in pdf)[:config.MAX_TEXT_CHARS+1]
            return path.read_text(encoding="utf-8",errors="replace")[:config.MAX_TEXT_CHARS+1]
        text=await asyncio.to_thread(extract)
        if len(text)>config.MAX_TEXT_CHARS:
            await status.edit_text(f"⚠️ Слишком много текста: максимум {config.MAX_TEXT_CHARS} символов на запрос")
            return
        if not text.strip():
            await status.edit_text("⚠️ Не удалось извлечь текст. Сканированные PDF пока требуют OCR.")
            return
        if db.has_math(uid) or db.has_cad(uid):
            pending_user_tasks[uid]=(text,time.time())
            buttons=[[InlineKeyboardButton(text=TEXTS[get_user_lang(uid)]["mode_plain"],callback_data="mode_plain")]]
            if db.has_math(uid):
                buttons.append([InlineKeyboardButton(text="🧮 Math AI",callback_data="mode_solve")])
                buttons.append([InlineKeyboardButton(text="📚 Конспект через ИИ",callback_data="mode_notes")])
            if db.has_cad(uid):buttons.append([InlineKeyboardButton(text="📐 CAD",callback_data="mode_cad")])
            await status.edit_text("Выберите режим:",reply_markup=InlineKeyboardMarkup(inline_keyboard=buttons))
        else:
            await process_and_send_handwriting(uid,[{"type":"text","content":text}],status)
    except Exception as e:
        with suppress(Exception): await status.edit_text(f"⚠️ Ошибка чтения документа: {str(e)[:180]}")
    finally:
        path.unlink(missing_ok=True)

@dp.message(F.text & ~F.text.startswith("/"))
async def handle_text_input(message: Message):
    user_id = message.from_user.id
    text_content = message.text.strip()
    if not db.is_active(user_id):
        await message.answer("❌ Нет действующей подписки. Активация: /activate КЛЮЧ")
        return
    if len(text_content) > config.MAX_TEXT_CHARS:
        await message.answer(f"Слишком много текста: максимум {config.MAX_TEXT_CHARS} символов")
        return
    lang = get_user_lang(user_id)
    t = TEXTS[lang]

    if db.has_cad(user_id) or db.has_math(user_id):
        pending_user_tasks[user_id] = (text_content, time.time())
        buttons = [[InlineKeyboardButton(text=t["mode_plain"], callback_data="mode_plain")]]
        if db.has_math(user_id):
            buttons.append([InlineKeyboardButton(text=t["mode_solve"], callback_data="mode_solve")])
            buttons.append([InlineKeyboardButton(text=t["mode_notes"], callback_data="mode_notes")])
        if db.has_cad(user_id):
            buttons.append([InlineKeyboardButton(text=t["mode_cad"], callback_data="mode_cad")])

        kb = InlineKeyboardMarkup(inline_keyboard=buttons)
        await message.answer(t["mode_title"], reply_markup=kb, parse_mode="Markdown")
        return

    status_msg = await message.answer("⏳...")
    await process_and_send_handwriting(user_id, [{"type": "text", "content": text_content}], status_msg)

@dp.callback_query(F.data.in_({"mode_plain", "mode_solve", "mode_notes", "mode_cad"}))
async def handle_mode_choice(callback: CallbackQuery):
    uid=callback.from_user.id
    lang=get_user_lang(uid)
    task=pending_user_tasks.pop(uid,None)
    if not task or time.time()-task[1]>900:
        await callback.answer("Запрос устарел. Отправьте текст заново.",show_alert=True)
        return
    raw_text=task[0]
    if not db.is_active(uid):
        await callback.answer("Нет подписки",show_alert=True)
        return
    if callback.data=="mode_cad" and not db.has_cad(uid):
        await callback.answer("Недоступен CAD-тариф",show_alert=True)
        return
    if callback.data in ("mode_solve", "mode_notes") and not db.has_math(uid):
        await callback.answer("Недоступен Math AI",show_alert=True)
        return
    await callback.answer()
    status=await callback.message.answer("⏳ Подготавливаю...")
    if callback.data == "mode_cad":
        if uid in active_jobs:
            await status.edit_text("У вас уже выполняется задача.")
            return
        if len(active_jobs)>=config.MAX_PENDING_JOBS:
            await status.edit_text('Сервис сейчас перегружен. Повторите запрос позже.')
            return
        active_jobs.add(uid)
        prefix=str(config.OUTPUT_DIR/("cad_"+uuid.uuid4().hex))
        paths={"dxf":prefix+".dxf","pdf":prefix+".pdf"}
        try:
            await status.edit_text("📐 Строю параметрический DXF/PDF...")
            # Deterministic CAD for supported shapes; AI planner for other dimensioned
            # 2D requests only. AI never draws or certifies the result itself.
            # Fail closed on engineering semantics absent from the verified CAD engine.
            from cad_quality_v15 import guard_text_request, UnsupportedEngineeringTask
            try:
                guard_text_request(raw_text)
            except UnsupportedEngineeringTask as exc:
                raise CADSpecificationError(str(exc)) from exc
            try:
                async with render_semaphore:
                    result=await asyncio.to_thread(generate_from_request,prefix,raw_text)
            except CADSpecificationError as first_error:
                # V15 default: do not create arbitrary engineering geometry via
                # an unverified LLM scene planner. The opt-in is explicitly
                # experimental and still returns a preliminary sketch only.
                if os.getenv('CONSPECTOR_EXPERIMENTAL_AI_CAD','0') != '1':
                    raise CADSpecificationError(
                        str(first_error) + '\nЭкспериментальный CAD-планировщик отключён до инженерной проверки.'
                    ) from first_error
                if raw_text.lstrip().startswith('{') or not config.OPENROUTER_API_KEY:
                    raise first_error
                # Without any dimensional data, generative CAD would fabricate a drawing.
                if not re.search(r'\d+(?:[.,]\d+)?\s*(?:мм|mm|см|cm|м\b|m\s*=|диаметр|длина|ширина)|'
                                 r'(?:диаметр|длина|ширина|радиус)\s*[:=]?\s*\d+',raw_text,re.I):
                    raise CADSpecificationError('Для CAD укажите измеренные размеры в мм, тип проекции и техническое задание. ИИ не будет придумывать размеры.')
                scene=await plan_cad_scene(raw_text,lang=lang)
                async with render_semaphore:
                    result=await asyncio.to_thread(generate_cad_scene,prefix,scene)
                result.setdefault('notes',[]).append('Геометрия предложена ИИ: обязательно сверьте все размеры и виды с исходным ТЗ.')
            for typ,title in (("pdf","Conspector_Drawing.pdf"),("dxf","Conspector_Drawing.dxf")):
                await bot.send_document(uid,FSInputFile(result[typ],filename=title))
            notes="\n".join(result.get("notes",[]))
            if notes:await bot.send_message(uid,"⚠️ "+notes[:800])
            await status.delete()
        except (CADSpecificationError, CADSceneError, AIUnavailable) as e:
            await status.edit_text(f"⚠️ {e}")
        except Exception as e:
            await status.edit_text(f"⚠️ CAD ошибка: {str(e)[:170]}")
        finally:
            active_jobs.discard(uid)
            for path in paths.values():
                Path(path).unlink(missing_ok=True)
        return
    if callback.data=="mode_notes":
        await status.edit_text("📚 Генерирую конспект с примерами и возможными графиками...")
        try:
            if uid in ai_active_jobs or len(ai_active_jobs) >= config.MAX_PENDING_AI:
                await status.edit_text('AI сейчас занят. Повторите запрос позже.');return
            now_ai=time.monotonic()
            if now_ai - ai_last_started.get(uid,0) < config.MIN_SECONDS_BETWEEN_JOBS:
                await status.edit_text('Слишком частые запросы AI.');return
            ai_last_started[uid]=now_ai
            if len(ai_last_started)>1200:
                ai_last_started.clear()
            ai_active_jobs.add(uid)
            try:
                async with ai_semaphore:
                    notes=await asyncio.wait_for(generate_study_notes(raw_text,lang=lang),timeout=config.AI_TIMEOUT_SECONDS)
            finally:
                ai_active_jobs.discard(uid)
        except (AIUnavailable,asyncio.TimeoutError) as e:
            await status.edit_text(f"⚠️ {e}")
            return
        await process_and_send_handwriting(uid,[{"type":"text","content":notes}],status)
    elif callback.data=="mode_solve":
        await status.edit_text("🧮 Решаю через Math AI...")
        if uid in ai_active_jobs or len(ai_active_jobs) >= config.MAX_PENDING_AI:
            await status.edit_text('AI сейчас занят. Повторите запрос позже.');return
        now_ai=time.monotonic()
        if now_ai - ai_last_started.get(uid,0) < config.MIN_SECONDS_BETWEEN_JOBS:
            await status.edit_text('Слишком частые запросы AI.');return
        ai_last_started[uid]=now_ai
        if len(ai_last_started)>1200:
            ai_last_started.clear()
        ai_active_jobs.add(uid)
        try:
            async with ai_semaphore:
                solution=await asyncio.wait_for(solve_math_task(raw_text,lang=lang),timeout=config.AI_TIMEOUT_SECONDS)
        except asyncio.TimeoutError:
            await status.edit_text('Время ожидания ответа AI превышено. Попробуйте позже.');return
        finally:
            ai_active_jobs.discard(uid)
        if not solution or solution.startswith("⚠️"):
            await status.edit_text(solution or "⚠️ Ошибка AI. Попробуйте позднее.")
            return
        await process_and_send_handwriting(uid,[{"type":"text","content":solution}],status)
    else:
        await process_and_send_handwriting(uid,[{"type":"text","content":raw_text}],status)

# --- ГЕНЕРАЦИЯ И ОТПРАВКА ГОТОВОГО PDF ---
async def process_and_send_handwriting(user_id: int, extracted_data: list, status_msg: Message):
    if not db.is_active(user_id):
        await status_msg.edit_text("❌ Действующая подписка не найдена. /activate КЛЮЧ")
        return
    if user_id in active_jobs:
        await status_msg.edit_text("У вас уже выполняется задача. Дождитесь завершения в Telegram.")
        return
    if not db.touch_job(user_id,config.MIN_SECONDS_BETWEEN_JOBS):
        await status_msg.edit_text("Слишком частые запросы. Попробуйте ещё раз через несколько секунд.")
        return
    if len(active_jobs)>=config.MAX_PENDING_JOBS:
        await status_msg.edit_text('Слишком много генераций одновременно. Повторите запрос позже.')
        return
    active_jobs.add(user_id)
    u=db.user(user_id) or {}
    font_key=u.get("font") or "font_mera"
    custom=db.font(font_key)
    if custom and custom["owner_id"]==user_id:
        font_path=custom["path"]
        font_name=custom["name"]
    else:
        default=FONTS.get(font_key,FONTS["font_mera"])
        font_path=default["path"]
        font_name=default["name"]
    bg_choice=u.get("bg","bg_grid")
    path=config.OUTPUT_DIR/("handwritten_"+uuid.uuid4().hex+".pdf")
    try:
        if not Path(font_path).is_file():
            raise ValueError("Файл шрифта не найден: загрузите TTF или восстановите mera.ttf")
        await status_msg.edit_text(f"✍️ Отрисовка ({font_name})...")
        async with render_semaphore:
            # Вся тяжёлая обработка вне event-loop; иначе 500 пользователей блокируют Telegram.
            def render():
                parsed=[]
                for entry in extracted_data:
                    if entry.get("type")=="text":parsed.extend(parse_content_and_graphs(entry["content"]))
                    else:parsed.append(entry)
                notebook=None
                if bg_choice=="bg_custom":
                    rec=db.notebook(user_id)
                    if rec and Path(rec["path"]).is_file():
                        with Image.open(rec["path"]) as pic:
                            notebook=custom_notebook(pic.copy(),json.loads(rec["layout_json"]))
                n=render_handwritten_pdf(parsed,font_path,str(path),notebook=notebook,
                                         notebook_type=bg_choice)
                if not db.is_staff(user_id) and n>db.pages_left(user_id):
                    raise TooManyPages(f"Недостаточно страниц в тарифе: нужно {n}, осталось {db.pages_left(user_id)}")
                return n
            n_pages=await asyncio.to_thread(render)
        if path.stat().st_size > 48*1024*1024:
            raise ValueError("PDF превышает безопасный размер для отправки Telegram (48 МБ). Разделите конспект.")
        reserved = False
        if not db.is_staff(user_id):
            if not db.consume_pages(user_id,n_pages):
                raise TooManyPages('Недостаточно листов: другая задача уже потратила доступный остаток.')
            reserved = True
        try:
            await bot.send_document(status_msg.chat.id,FSInputFile(str(path),filename="Conspector_Handwritten.pdf"),caption=f"🎉 Готово: {n_pages} стр. · {font_name}")
        except Exception:
            if reserved:
                db.restore_pages(user_id,n_pages)
            raise
        with suppress(Exception):await status_msg.delete()
    except TooManyPages as e:
        with suppress(Exception):await status_msg.edit_text(f"⚠️ {e}")
    except Exception as e:
        with suppress(Exception):await status_msg.edit_text(f"⚠️ Ошибка генерации: {str(e)[:170]}")
    finally:
        path.unlink(missing_ok=True)
        active_jobs.discard(user_id)

# --- ГЛОБАЛЬНЫЙ ОБРАБОТЧИК ОШИБОК ---
@dp.error()
async def global_error_handler(event):
    if isinstance(event.exception, TelegramForbiddenError):
        return True
    print(f"⚠️ Ошибка апдейта: {event.exception}")
    return True

async def main():
    await bot.set_my_commands([
        BotCommand(command="start", description="Главное меню Conspector"),
        BotCommand(command="activate", description="Активировать ключ"),
        BotCommand(command="admin", description="Админ-панель (для администратора)"),
        BotCommand(command="manager", description="Панель отдела продаж"),
        BotCommand(command="tariffs", description="Тарифы Conspector"),
        BotCommand(command="buy", description="Оформить заявку на подписку"),
        BotCommand(command="paysupport", description="Поддержка по оплате"),
        BotCommand(command="gift", description="Подарить доступ другу"),
        BotCommand(command="cancel", description="Отмена действия"),
        BotCommand(command="draw", description="Перенести рисунок на страницу"),
        BotCommand(command="notebook", description="Загрузить фото тетради"),
        BotCommand(command="delnotebook", description="Удалить свой шаблон страницы"),
        BotCommand(command="delfont", description="Удалить выбранный шрифт")
    ])
    print("Бот Conspector полностью собран и запущен!")
    await dp.start_polling(bot)

if __name__ == "__main__":
    asyncio.run(main())
