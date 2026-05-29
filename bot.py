import asyncio
import json
import os
import random
import logging
from datetime import datetime
from aiogram import Bot, Dispatcher, F
from aiogram.types import Message, CallbackQuery, InlineKeyboardMarkup, InlineKeyboardButton, ReplyKeyboardMarkup, KeyboardButton, FSInputFile
from aiogram.filters import CommandStart, Command
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.fsm.storage.memory import MemoryStorage

from tiktok_parser import get_user_info, get_user_posts, aggregate_stats
from youtube_parser import get_channel_info, get_channel_videos, aggregate_yt_stats
from token_manager import load_tokens, save_tokens, get_active_token, rotate_token


from dotenv import load_dotenv
load_dotenv()
logging.basicConfig(level=logging.INFO)
BOT_TOKEN = os.getenv("BOT_TOKEN", "YOUR_BOT_TOKEN")
ADMIN_IDS = list(map(int, os.getenv("ADMIN_IDS", "0").split(",")))
CHANNEL_URL = os.getenv("CHANNEL_URL", "https://t.me/yourchannel")
MENU_PHOTO = os.path.join(os.path.dirname(__file__), "menu.jpg")
DB_FILE = "users.json"


def load_db():
    if not os.path.exists(DB_FILE):
        return {"users": {}}
    with open(DB_FILE, "r", encoding="utf-8") as f:
        return json.load(f)

def save_db(db):
    with open(DB_FILE, "w", encoding="utf-8") as f:
        json.dump(db, f, ensure_ascii=False, indent=2)

def reg_user(user_id: int, username: str):
    db = load_db()
    if str(user_id) not in db["users"]:
        db["users"][str(user_id)] = {
            "username": username,
            "joined": datetime.now().isoformat()
        }
        save_db(db)

def get_all_users():
    db = load_db()
    return list(db["users"].keys())


bot = Bot(token=BOT_TOKEN)
dp = Dispatcher(storage=MemoryStorage())



class TikTokCheck(StatesGroup):
    waiting_username = State()

class YouTubeCheck(StatesGroup):
    waiting_handle = State()

class BroadcastState(StatesGroup):
    waiting_content = State()

class TokenAddState(StatesGroup):
    waiting_token = State()

class TokenDeleteState(StatesGroup):
    waiting_index = State()


def main_menu():
    return ReplyKeyboardMarkup(
        keyboard=[
            [KeyboardButton(text="Чекер TikTok 👀"), KeyboardButton(text="Чекер YouTube🔴")],
            [KeyboardButton(text="Наш канал 📢")],
        ],
        resize_keyboard=True
    )

def fmt_num(n):
    if n is None:
        return "N/A"
    n = int(n)
    if n >= 1_000_000_000:
        return f"{n/1_000_000_000:.1f}B"
    if n >= 1_000_000:
        return f"{n/1_000_000:.1f}M"
    if n >= 10_000:
        return f"{n/1000:.1f}K"
    return f"{n:,}".replace(",", "\u00a0")

def get_flag(code):
    flags = {
        "US": "🇺🇸", "RU": "🇷🇺", "BY": "🇧🇾", "KZ": "🇰🇿", "UA": "🇺🇦",
        "DE": "🇩🇪", "GB": "🇬🇧", "FR": "🇫🇷", "AE": "🇦🇪", "TR": "🇹🇷",
        "PL": "🇵🇱", "IT": "🇮🇹", "ES": "🇪🇸", "CN": "🇨🇳", "JP": "🇯🇵",
        "KR": "🇰🇷", "IN": "🇮🇳", "BR": "🇧🇷", "MX": "🇲🇽", "CA": "🇨🇦",
        "AU": "🇦🇺", "NL": "🇳🇱", "SE": "🇸🇪", "NO": "🇳🇴", "FI": "🇫🇮",
        "LT": "🇱🇹", "LV": "🇱🇻", "EE": "🇪🇪",
    }
    return flags.get(str(code).upper(), "🏳")

def token_list_text() -> str:
    tokens = load_tokens()
    if not tokens:
        return "Список токенов пуст."
    lines = []
    for i, t in enumerate(tokens, 1):
        status = "✅ активен" if t.get("active") else "❌"
        tok = t["token"]
        masked = tok[:4] + "..." + tok[-4:] if len(tok) > 8 else tok
        lines.append(f"{i}. {masked} — {status}")
    return "\n".join(lines)

def admin_keyboard():
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="📊 Статистика", callback_data="admin:stats")],
        [InlineKeyboardButton(text="📣 Рассылка", callback_data="admin:broadcast")],
        [InlineKeyboardButton(text="🔑 Управление токенами", callback_data="admin:tokens")],
    ])

def tokens_keyboard():
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="➕ Добавить токен", callback_data="tokens:add")],
        [InlineKeyboardButton(text="🗑 Удалить токен", callback_data="tokens:delete")],
        [InlineKeyboardButton(text="📋 Список токенов", callback_data="tokens:list")],
        [InlineKeyboardButton(text="◀️ Назад", callback_data="admin:back")],
    ])



def format_post(post, index, username):
    ptype = post.get("type", "video")
    pid = post.get("id", "")
    url = post.get("url", f"https://www.tiktok.com/@{username}/video/{pid}")
    ts = post.get("create_time", 0)
    try:
        dt = datetime.utcfromtimestamp(int(ts))
        time_str = dt.strftime("%H:%M:%S %d.%m.%y")
    except:
        time_str = "N/A"

    geo = post.get("geo", "N/A")
    geo_flag = get_flag(geo)
    shadow_ban = post.get("shadow_ban", False)
    sb_str = "Да ⚠️" if shadow_ban else "Нет 💜"
    views = fmt_num(post.get("views", 0))
    likes = fmt_num(post.get("likes", 0))
    comments = fmt_num(post.get("comments", 0))
    shares = fmt_num(post.get("shares", 0))
    saves = fmt_num(post.get("saves", 0))
    is_pinned = post.get("pinned", False)
    pin_icon = "📌 " if is_pinned else ""

    if ptype == "image":
        type_icon = f"{pin_icon}🖼 🎞 Фото"
    elif ptype == "carousel":
        type_icon = f"{pin_icon}🗂 🎞 Карусель"
    else:
        type_icon = f"{pin_icon}📹 🎞 Видео"

    return (
        f"{type_icon}: {index} ({url})\n"
        f"├ Загружено в: {time_str}\n"
        f"├ ГЕО : {geo} {geo_flag}\n"
        f"├ Теневой бан: {sb_str}\n"
        f"└ 👁 : {views} ❤️ : {likes} 💬 : {comments} 📢 : {shares} 💾 : {saves}"
    )

def format_summary(info, username, posts):
    agg = aggregate_stats(posts)
    info.update(agg)
    short_id = info.get("short_id", "N/A")
    views = fmt_num(info.get("total_views", 0))
    likes = fmt_num(info.get("total_likes", 0))
    comments = fmt_num(info.get("total_comments", 0))
    shares = fmt_num(info.get("total_shares", 0))
    saves = fmt_num(info.get("total_saves", 0))
    warnings = info.get("warnings", 0)
    reg_ts = info.get("create_time", 0)
    try:
        dt = datetime.utcfromtimestamp(int(reg_ts))
        reg_str = dt.strftime("%H:%M %d.%m.%y")
    except:
        reg_str = "N/A"
    region = info.get("region", "N/A")
    language = info.get("language", "N/A")
    video_count = info.get("video_count", len(posts))
    followers = fmt_num(info.get("followers", 0))
    url = f"https://www.tiktok.com/@{username}"
    flower = random.choice(["🌸", "🌺", "🌼", "🌻", "🌹", "💐"])

    return (
        f"{flower} Общая стата аккаунта: \n"
        f"@{username} ({url}) | #{short_id}\n"
        f"├ 👁 : {views} ❤️ : {likes} 💬 : {comments}\n"
        f"├ 📢 : {shares} 💾 : {saves} ⚠️ : {warnings}\n"
        f"├ 📅 : {reg_str}\n"
        f"├ 🌍 : {region}  🧪 : {language}\n"
        f"└ 📹 : {video_count} 🫂 : {followers}"
    )

def format_extra(info, username):
    uid = info.get("uid", "N/A")
    short_id2 = info.get("short_id", uid[-12:] if uid != "N/A" else "N/A")
    warnings = info.get("warnings", 0)
    bio_link = info.get("bio_link")
    reg_ts = info.get("create_time", 0)
    is_business = info.get("is_business", False)
    try:
        dt = datetime.utcfromtimestamp(int(reg_ts))
        date_str = dt.strftime("%d.%m.%Y")
        time_str = dt.strftime("%H:%M:%S")
    except:
        date_str = time_str = "N/A"

    url = f"https://www.tiktok.com/@{username}"
    link_line = ""
    if bio_link:
        link_line = f"\n     └  🔗 БИО Линк: Открыть ↗️ ({bio_link})"

    business_str = "Вкл ✅" if is_business else "Выкл ❌"

    return (
        f"ℹ️ Информация:\n"
        f"├ ⚠️ Замечания аккаунта: {warnings}\n"
        f"└ 🛡 TikTok Link Safety:{' нет ссылки' if not bio_link else ''}{link_line}\n\n"
        f"Доп. инфа аккаунта:\n"
        f"@{username} ({url}) | #{short_id2}\n"
        f"├ 📅 Дата реги: {date_str}\n"
        f"├ 🕰 Время реги: {time_str}\n"
        f"└ 💼 Бизнес аккаунт: {business_str}"
    )

def posts_keyboard(username):
    return InlineKeyboardMarkup(inline_keyboard=[
        [
            InlineKeyboardButton(text="🔄 Обновить информацию", callback_data=f"refresh:{username}"),
            InlineKeyboardButton(text="ℹ️ Доп инфа", callback_data=f"extra:{username}"),
        ]
    ])

def yt_video_keyboard(handle):
    return InlineKeyboardMarkup(inline_keyboard=[
        [
            InlineKeyboardButton(text="🔄 Обновить", callback_data=f"yt_refresh:{handle}"),
            InlineKeyboardButton(text="ℹ️ Доп инфа", callback_data=f"yt_extra:{handle}"),
        ]
    ])

def format_yt_video(video, index):
    ptype = video.get("type", "video")
    url = video.get("url", "")
    ts = video.get("create_time", 0)
    try:
        dt = datetime.utcfromtimestamp(int(ts))
        time_str = dt.strftime("%H:%M:%S %d.%m.%y")
    except:
        time_str = "N/A"

    duration = video.get("duration", "N/A")
    restriction = video.get("restriction", "Нет")
    views = fmt_num(video.get("views", 0))
    likes = fmt_num(video.get("likes", 0))
    comments = fmt_num(video.get("comments", 0))

    if restriction == "18+":
        rest_str = "18+ 🔞"
    elif restriction == "Kids":
        rest_str = "Kids 👶"
    else:
        rest_str = "Нет 💜"

    if ptype == "short":
        type_icon = "📱 Shorts"
    elif ptype == "stream":
        type_icon = "📡 Стрим"
    else:
        type_icon = "📹 Видео"

    return (
        f"{type_icon}: {index}\n"
        f"├ Загружено в: {time_str}\n"
        f"├ Длительность: {duration}\n"
        f"├ Ограничения: {rest_str}\n"
        f"└ 👁 : {views} ❤️ : {likes} 💬 : {comments}"
    )

def format_yt_summary(info, videos):
    agg = aggregate_yt_stats(videos)
    handle = info.get("handle", "N/A")
    channel_id = info.get("channel_id", "")
    short_id = channel_id[:14] if channel_id else "N/A"
    views = fmt_num(agg.get("total_views", 0))
    likes = fmt_num(agg.get("total_likes", 0))
    comments = fmt_num(agg.get("total_comments", 0))
    reg_ts = info.get("create_time", 0)
    try:
        dt = datetime.utcfromtimestamp(int(reg_ts))
        reg_str = dt.strftime("%H:%M %d.%m.%Y")
    except:
        reg_str = "N/A"
    country = info.get("country", "N/A")
    country_flag = get_flag(country)
    video_count = info.get("video_count", len(videos))
    subscribers = fmt_num(info.get("subscribers", 0))
    url = f"https://www.youtube.com/{handle}"
    flower = random.choice(["🌸", "🌺", "🌼", "🌻", "🌹", "💐"])

    return (
        f"{flower} Общая стата канала (по спаршенным видео):\n"
        f"{handle} ({url}) | #{short_id}\n"
        f"├ 👁 : {views} ❤️ : {likes} 💬 : {comments}\n"
        f"├ 📅 : {reg_str}\n"
        f"├ 🌍 : {country} {country_flag}\n"
        f"└ 📹 Всего видео: {video_count} 🫂 : {subscribers}"
    )

def format_yt_extra(info):
    handle = info.get("handle", "N/A")
    channel_id = info.get("channel_id", "")
    url = f"https://www.youtube.com/{handle}"
    reg_ts = info.get("create_time", 0)
    try:
        dt = datetime.utcfromtimestamp(int(reg_ts))
        date_str = dt.strftime("%d.%m.%Y")
        time_str_reg = dt.strftime("%H:%M:%S")
    except:
        date_str = time_str_reg = "N/A"

    links = info.get("links", [])
    links_str = ", ".join(links) if links else "не найдены"
    topics = info.get("topics", [])
    topics_str = ", ".join(topics[:3]) if topics else "N/A"
    keywords = info.get("keywords", "")
    keywords_short = keywords[:100] + "..." if len(keywords) > 100 else keywords or "N/A"
    made_for_kids = info.get("made_for_kids", False)
    kids_str = "Да 👶" if made_for_kids else "Нет ❌"
    total_views_ch = fmt_num(info.get("total_views_channel", 0))
    long_uploads = info.get("long_uploads_status", "N/A")

    return (
        f"ℹ️ Информация о канале:\n"
        f"├ ⚠️ Статус: Активен\n"
        f"└ 🛡 Ссылки в шапке: {links_str}\n\n"
        f"Доп. инфа канала:\n"
        f"{handle} ({url}) | #{channel_id[:14]}\n"
        f"├ 📅 Дата создания: {date_str}\n"
        f"├ 🕰 Время создания: {time_str_reg}\n"
        f"├ 👁 Всего просмотров (канал): {total_views_ch}\n"
        f"├ 🎭 Тематики: {topics_str}\n"
        f"├ 🔑 Ключевые слова: {keywords_short}\n"
        f"├ 👶 Для детей: {kids_str}\n"
        f"└ 📡 Длинные видео: {long_uploads}"
    )



@dp.message(CommandStart())
async def start(message: Message, state: FSMContext):
    reg_user(message.from_user.id, message.from_user.username or "")
    await state.clear()
    await bot.send_chat_action(message.chat.id, "typing")
    await asyncio.sleep(0.3)
    try:
        await bot.send_dice(message.chat.id, emoji="❤")
        await asyncio.sleep(0.5)
    except:
        pass

    if os.path.exists(MENU_PHOTO):
        await message.answer_photo(
            photo=FSInputFile(MENU_PHOTO),
            caption="Добро пожаловать в Checker | {sh}! 💜",
            reply_markup=main_menu()
        )
    else:
        await message.answer("Добро пожаловать в Checker | {sh}! 💜", reply_markup=main_menu())


@dp.message(F.text == "Наш канал 📢")
async def our_channel(message: Message):
    kb = InlineKeyboardMarkup(inline_keyboard=[[InlineKeyboardButton(text="Открыть канал 📢", url=CHANNEL_URL)]])
    await message.answer("Наш канал:", reply_markup=kb)



@dp.message(F.text == "Чекер TikTok 👀")
async def tiktok_checker(message: Message, state: FSMContext):
    await state.set_state(TikTokCheck.waiting_username)
    await message.answer("Введи юзернейм TikTok аккаунта (без @):")


@dp.message(TikTokCheck.waiting_username)
async def process_tiktok_username(message: Message, state: FSMContext):
    username = message.text.strip().lstrip("@")
    await state.clear()

    status_msg = await message.answer(f"⏳ Собираю данные по @{username}...")

    rotate_log = []

    def on_rotate(new_token, attempt, error):
        rotate_log.append(f"⚠️ Попытка #{attempt}")

    try:
        info = await asyncio.get_event_loop().run_in_executor(
            None, lambda: get_user_info(username, notify_rotate=on_rotate)
        )

        for msg in rotate_log:
            await message.answer(msg)
        rotate_log.clear()

        if not info or not info.get("uid"):
            await status_msg.delete()
            await message.answer("❌ Не удалось найти пользователя. Проверь юзернейм.")
            return

        posts = await asyncio.get_event_loop().run_in_executor(
            None, lambda: get_user_posts(username, info.get("sec_uid", ""), notify_rotate=on_rotate)
        )

        for msg in rotate_log:
            await message.answer(msg)
        rotate_log.clear()

        await status_msg.delete()

        if not posts:
            await message.answer("❌ Не удалось получить посты. Аккаунт может быть приватным.")
            return

        for i, post in enumerate(posts[:10], 1):
            await message.answer(format_post(post, i, username), disable_web_page_preview=True)

        summary = format_summary(info, username, posts)
        await message.answer(summary, reply_markup=posts_keyboard(username), disable_web_page_preview=True)

    except Exception as e:
        logging.exception(e)
        try:
            await status_msg.delete()
        except:
            pass
        await message.answer(f"❌ Ошибка при парсинге: {str(e)}")


@dp.callback_query(F.data.startswith("refresh:"))
async def refresh_info(call: CallbackQuery):
    username = call.data.split(":", 1)[1]
    await call.answer("⏳ Обновляю...")

    rotate_log = []
    def on_rotate(new_token, attempt, error):
        rotate_log.append(f"⚠️ Попытка #{attempt}")

    try:
        info = await asyncio.get_event_loop().run_in_executor(
            None, lambda: get_user_info(username, notify_rotate=on_rotate)
        )
        posts = await asyncio.get_event_loop().run_in_executor(
            None, lambda: get_user_posts(username, info.get("sec_uid", ""), notify_rotate=on_rotate)
        )

        for msg in rotate_log:
            await call.message.answer(msg)

        summary = format_summary(info, username, posts)
        await call.message.edit_text(summary, reply_markup=posts_keyboard(username), disable_web_page_preview=True)
    except Exception as e:
        await call.answer(f"Ошибка: {e}", show_alert=True)


@dp.callback_query(F.data.startswith("extra:"))
async def extra_info(call: CallbackQuery):
    username = call.data.split(":", 1)[1]
    await call.answer()

    rotate_log = []
    def on_rotate(new_token, attempt, error):
        rotate_log.append(f"⚠️ Попытка #{attempt}")

    try:
        info = await asyncio.get_event_loop().run_in_executor(
            None, lambda: get_user_info(username, notify_rotate=on_rotate)
        )
        posts = await asyncio.get_event_loop().run_in_executor(
            None, lambda: get_user_posts(username, info.get("sec_uid", ""), notify_rotate=on_rotate)
        )

        for msg in rotate_log:
            await call.message.answer(msg)

        agg = aggregate_stats(posts)
        info.update(agg)
        text = format_extra(info, username)
        await call.message.answer(text, disable_web_page_preview=True)
    except Exception as e:
        await call.answer(f"Ошибка: {e}", show_alert=True)



@dp.message(F.text == "Чекер YouTube🔴")
async def youtube_checker(message: Message, state: FSMContext):
    await state.set_state(YouTubeCheck.waiting_handle)
    await message.answer("Введи @хендл или ID канала YouTube:")


@dp.message(YouTubeCheck.waiting_handle)
async def process_youtube_handle(message: Message, state: FSMContext):
    handle = message.text.strip().lstrip("@")
    await state.clear()

    status_msg = await message.answer(f"⏳ Собираю данные по @{handle}...")

    try:
        info = await asyncio.get_event_loop().run_in_executor(None, get_channel_info, handle)

        if not info or not info.get("channel_id"):
            await status_msg.delete()
            await message.answer("❌ Канал не найден. Проверь хендл или ID.")
            return

        videos = await asyncio.get_event_loop().run_in_executor(None, get_channel_videos, info)
        await status_msg.delete()

        if not videos:
            await message.answer("❌ Не удалось получить видео. Канал может быть пустым или приватным.")
            return

        for i, video in enumerate(videos[:10], 1):
            await message.answer(format_yt_video(video, i), disable_web_page_preview=True)

        summary = format_yt_summary(info, videos)
        await message.answer(summary, reply_markup=yt_video_keyboard(handle), disable_web_page_preview=True)

    except Exception as e:
        logging.exception(e)
        try:
            await status_msg.delete()
        except:
            pass
        await message.answer(f"❌ Ошибка при парсинге: {str(e)}")


@dp.callback_query(F.data.startswith("yt_refresh:"))
async def yt_refresh(call: CallbackQuery):
    handle = call.data.split(":", 1)[1]
    await call.answer("⏳ Обновляю...")
    try:
        info = await asyncio.get_event_loop().run_in_executor(None, get_channel_info, handle)
        videos = await asyncio.get_event_loop().run_in_executor(None, get_channel_videos, info)
        summary = format_yt_summary(info, videos)
        await call.message.edit_text(summary, reply_markup=yt_video_keyboard(handle), disable_web_page_preview=True)
    except Exception as e:
        await call.answer(f"Ошибка: {e}", show_alert=True)


@dp.callback_query(F.data.startswith("yt_extra:"))
async def yt_extra(call: CallbackQuery):
    handle = call.data.split(":", 1)[1]
    await call.answer()
    try:
        info = await asyncio.get_event_loop().run_in_executor(None, get_channel_info, handle)
        text = format_yt_extra(info)
        await call.message.answer(text, disable_web_page_preview=True)
    except Exception as e:
        await call.answer(f"Ошибка: {e}", show_alert=True)


from aiogram.filters import CommandStart, Command, StateFilter
@dp.message(Command("admin"), StateFilter("*"))
async def admin_panel(message: Message, state: FSMContext):
    if message.from_user.id not in ADMIN_IDS:
        return
    await state.clear()  # сбрасываем любой активный стейт
    await message.answer("👑 Админ-панель:", reply_markup=admin_keyboard())


@dp.callback_query(F.data == "admin:back")
async def admin_back(call: CallbackQuery):
    if call.from_user.id not in ADMIN_IDS:
        return
    await call.answer()
    await call.message.edit_text("👑 Админ-панель:", reply_markup=admin_keyboard())


@dp.callback_query(F.data == "admin:stats")
async def admin_stats(call: CallbackQuery):
    if call.from_user.id not in ADMIN_IDS:
        return
    await call.answer()
    db = load_db()
    users = db.get("users", {})
    count = len(users)

    today = datetime.now().date().isoformat()
    today_count = sum(
        1 for u in users.values()
        if u.get("joined", "").startswith(today)
    )

    await call.message.answer(
        f"📊 Статистика бота:\n"
        f"├ 👥 Всего пользователей: {count}\n"
        f"└ 🆕 Новых сегодня: {today_count}"
    )



@dp.callback_query(F.data == "admin:broadcast")
async def admin_broadcast_start(call: CallbackQuery, state: FSMContext):
    if call.from_user.id not in ADMIN_IDS:
        return
    await call.answer()
    await state.set_state(BroadcastState.waiting_content)
    await call.message.answer(
        "📣 Отправь сообщение для рассылки.\n"
        "Поддерживается: текст, фото с подписью.\n\n"
        "Для отмены напиши /cancel"
    )


@dp.message(Command("cancel"))
async def cancel_handler(message: Message, state: FSMContext):
    current = await state.get_state()
    if current is None:
        return
    await state.clear()
    await message.answer("❌ Действие отменено.")


@dp.message(BroadcastState.waiting_content)
async def admin_broadcast_send(message: Message, state: FSMContext):
    if message.from_user.id not in ADMIN_IDS:
        await state.clear()
        return

    await state.clear()
    users = get_all_users()
    total = len(users)
    success = fail = 0

    progress_msg = await message.answer(f"📣 Начинаю рассылку для {total} пользователей...")

    for i, uid in enumerate(users, 1):
        try:
            if message.photo:
                await bot.send_photo(
                    int(uid),
                    message.photo[-1].file_id,
                    caption=message.caption or ""
                )
            elif message.text:
                await bot.send_message(int(uid), message.text)
            success += 1
        except:
            fail += 1
        await asyncio.sleep(0.05)

        if i % 50 == 0:
            try:
                await progress_msg.edit_text(
                    f"📣 Рассылка... {i}/{total}\n"
                    f"├ ✅ Успешно: {success}\n"
                    f"└ ❌ Не доставлено: {fail}"
                )
            except:
                pass

    await progress_msg.edit_text(
        f"✅ Рассылка завершена.\n"
        f"├ 👥 Всего: {total}\n"
        f"├ ✅ Успешно: {success}\n"
        f"└ ❌ Не доставлено: {fail}"
    )



@dp.callback_query(F.data == "admin:tokens")
async def admin_tokens(call: CallbackQuery):
    if call.from_user.id not in ADMIN_IDS:
        return
    await call.answer()
    text = f"🔑 Управление токенами EnsembleData:\n\n{token_list_text()}"
    await call.message.edit_text(text, reply_markup=tokens_keyboard())


@dp.callback_query(F.data == "tokens:list")
async def tokens_list(call: CallbackQuery):
    if call.from_user.id not in ADMIN_IDS:
        return
    await call.answer()
    text = f"🔑 Текущие токены:\n\n{token_list_text()}"
    await call.message.edit_text(text, reply_markup=tokens_keyboard())


@dp.callback_query(F.data == "tokens:add")
async def tokens_add_start(call: CallbackQuery, state: FSMContext):
    if call.from_user.id not in ADMIN_IDS:
        return
    await call.answer()
    await state.set_state(TokenAddState.waiting_token)
    await call.message.answer(
        "➕ Введи новый токен EnsembleData:\n\n"
        "Для отмены напиши /cancel"
    )


@dp.message(TokenAddState.waiting_token)
async def tokens_add_finish(message: Message, state: FSMContext):
    if message.from_user.id not in ADMIN_IDS:
        await state.clear()
        return

    new_token = message.text.strip()
    await state.clear()

    if not new_token or len(new_token) < 8:
        await message.answer("❌ Некорректный токен. Попробуй снова через меню.")
        return

    tokens = load_tokens()

    # Проверка на дубликат
    if any(t["token"] == new_token for t in tokens):
        await message.answer("⚠️ Такой токен уже есть в списке.")
        return

    tokens.append({"token": new_token, "active": False})
    save_tokens(tokens)

    await message.answer(
        f"✅ Токен добавлен!\n\n"
        f"🔑 Текущие токены:\n{token_list_text()}"
    )


@dp.callback_query(F.data == "tokens:delete")
async def tokens_delete_start(call: CallbackQuery, state: FSMContext):
    if call.from_user.id not in ADMIN_IDS:
        return
    await call.answer()

    tokens = load_tokens()
    if not tokens:
        await call.message.answer("Список токенов пуст.")
        return

    await state.set_state(TokenDeleteState.waiting_index)
    await call.message.answer(
        f"🗑 Введи номер токена для удаления:\n\n"
        f"{token_list_text()}\n\n"
        f"Для отмены напиши /cancel"
    )


@dp.message(TokenDeleteState.waiting_index)
async def tokens_delete_finish(message: Message, state: FSMContext):
    if message.from_user.id not in ADMIN_IDS:
        await state.clear()
        return

    await state.clear()

    try:
        idx = int(message.text.strip()) - 1
    except ValueError:
        await message.answer("❌ Введи числовой номер токена.")
        return

    tokens = load_tokens()

    if idx < 0 or idx >= len(tokens):
        await message.answer(f"❌ Неверный номер. Доступны: 1–{len(tokens)}")
        return

    if len(tokens) == 1:
        await message.answer("❌ Нельзя удалить единственный токен.")
        return

    removed = tokens.pop(idx)
    masked = removed["token"][:4] + "..." + removed["token"][-4:]

    if removed.get("active") and tokens:
        tokens[0]["active"] = True

    save_tokens(tokens)

    await message.answer(
        f"✅ Токен {masked} удалён.\n\n"
        f"🔑 Текущие токены:\n{token_list_text()}"
    )



async def main():
    await dp.start_polling(bot)

if __name__ == "__main__":
    asyncio.run(main())