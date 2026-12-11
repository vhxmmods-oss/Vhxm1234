from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta
from http.server import BaseHTTPRequestHandler, HTTPServer
import logging
import os
import secrets
import sqlite3
import string
import threading
import time

import requests
import telebot
from telebot import apihelper
from telebot.apihelper import ApiTelegramException
from telebot.types import (
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    KeyboardButton,
    ReplyKeyboardMarkup,
)

# ==========================================
# ⚙️ CONFIGURATION (WIN STICKER + PHOTO + CLEAN CARD + RENDER PORT FIX)
# ==========================================
BOT_TOKEN = "9078867425:AAGtfsw82JHwawQC_NILpuq2QlprwTwioes"
ADMIN_ID = 7313956938
ADMIN_PASSWORD = "VHXM_OWNER_786"
TELEGRAM_CHANNEL_LINK = "https://t.me/+FIccYpyutxliMGU1"
TELEGRAM_CHANNEL_ID = -1002529421903
BUY_KEY_USERNAME = "@PromoterVijayOfficial"

# Photo File Name (apni photo folder mein rakhein ya bot ko bhej kar cache karein)
SIGNAL_PHOTO_PATH = "153104.jpg"

# Win Sticker ID (Win hone par send hoga)
WIN_STICKER_ID = "CAACAgUAAxkBAAElcPZrGohAE3mvqZMMtAXZ_ugqXsJArwACJB0AAv6uSFQUxpCTg0Kz-T0E"

# Live API Endpoints
API_30S = "https://draw.ar-lottery01.com/WinGo/WinGo_30S/GetHistoryIssuePage.json"
API_1M = "https://draw.ar-lottery01.com/WinGo/WinGo_1M/GetHistoryIssuePage.json"
API_K3_1M = "https://draw.ar-lottery01.com/K3/K3_1M/GetHistoryIssuePage.json"

MODES = ["30S", "1M", "K3_1M"]
MAX_ADMIN_FAILED_ATTEMPTS = 5
ADMIN_LOCKOUT_SECONDS = 300

# ==========================================
# 🌐 RENDER FREE WEB SERVICE PORT BINDING (FIXES PORT SCAN TIMEOUT)
# ==========================================
class HealthCheckHandler(BaseHTTPRequestHandler):
    def do_GET(self):
        self.send_response(200)
        self.send_header("Content-type", "text/plain; charset=utf-8")
        self.end_headers()
        self.wfile.write(b"VHXM PREDICTOR AUTOBET BOT IS RUNNING LIVE!")

    def do_HEAD(self):
        self.send_response(200)
        self.end_headers()

    def log_message(self, format, *args):
        return

def start_keepalive_server():
    port = int(os.environ.get("PORT", 10000))
    server = HTTPServer(("0.0.0.0", port), HealthCheckHandler)
    print(f"🌐 RENDER HEALTH SERVER BOUND ON PORT {port}")
    server.serve_forever()

threading.Thread(target=start_keepalive_server, daemon=True).start()

# ==========================================
# 🧠 CENTRAL EDITABLE CALCULATION BLOCK
# (WINGO 30 SECOND CALCULATION • WINGO 1 MINUTE CALCULATION • K3 WINGO CALCULATION)
# Zero Random • Under 2/3 Level • Yahan se values edit kar sakte hain
# ==========================================
CALCULATION_RULES = {
    "WINGO 30 SECOND CALCULATION": {
        "mode_code": "30S",
        "title": "WINGO 30S",
        "history_limit": 40,
        "max_level": 3,
        "dragon_min": 4,
        "streak_flip": 3,
        "big_threshold": 5,
        "w_pivot": 4.5,
        "w_margin": 0.25,
        "mod_divisor": 10,
        "mod_big_from": 5,
    },
    "WINGO 1 MINUTE CALCULATION": {
        "mode_code": "1M",
        "title": "WINGO 1M",
        "history_limit": 40,
        "max_level": 3,
        "dragon_min": 4,
        "streak_flip": 3,
        "big_threshold": 5,
        "w_pivot": 4.5,
        "w_margin": 0.25,
        "mod_divisor": 10,
        "mod_big_from": 5,
    },
    "K3 WINGO CALCULATION": {
        "mode_code": "K3_1M",
        "title": "K3 WINGO",
        "history_limit": 40,
        "max_level": 2,
        "dragon_min": 4,
        "streak_flip": 3,
        "big_threshold": 11,
        "w_pivot": 10.5,
        "w_margin": 0.40,
        "mod_divisor": 2,
        "mod_big_from": 1,
    },
}

CODE_TO_RULE_KEY = {
    cfg["mode_code"]: rule_name for rule_name, cfg in CALCULATION_RULES.items()
}

# Fast Network Timeout & Clean Logging
apihelper.CONNECT_TIMEOUT = 10
apihelper.READ_TIMEOUT = 35
telebot.logger.setLevel(logging.CRITICAL)

bot = telebot.TeleBot(BOT_TOKEN, parse_mode="HTML", threaded=True, num_threads=12)

# Fast Keep-Alive HTTP Session
api_session = requests.Session()
api_session.headers.update({
    "User-Agent": "Mozilla/5.0 (Linux; Android 13; SM-G991B) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Mobile Safari/537.36",
    "Accept": "application/json, text/plain, */*",
    "Connection": "keep-alive",
})

# Photo Cache & Security Lockout State
photo_cache_lock = threading.Lock()
cached_photo_file_id = None
resolved_photo_path = None

security_lock = threading.Lock()
admin_logged_in = set()
admin_failed_attempts = {}
admin_locked_until = {}
user_states = {}

# Channel Single-Mode Selection ("30S", "1M", "K3_1M", or "OFF")
channel_active_mode = "30S"
channel_disabled_until = 0.0
channel_not_found_notified = False
channel_state_lock = threading.Lock()

# ==========================================
# 🖼️ PHOTO RESOLVE, CACHE & SEND HELPERS
# ==========================================
def find_local_photo(preferred_path=SIGNAL_PHOTO_PATH):
    global resolved_photo_path
    candidates = []
    if preferred_path:
        candidates.append(preferred_path)
        base_name = os.path.basename(preferred_path)
        candidates.extend([
            base_name,
            os.path.join(os.getcwd(), base_name),
            os.path.join("/sdcard/Download", base_name),
            os.path.join("/storage/emulated/0/Download", base_name),
            os.path.join("/sdcard/Pictures", base_name),
        ])
    for path in candidates:
        if path and os.path.isfile(path) and os.path.getsize(path) > 0:
            resolved_photo_path = path
            return path
    return None

def set_cached_photo_id(file_id):
    global cached_photo_file_id
    with photo_cache_lock:
        cached_photo_file_id = file_id

def get_cached_photo_id():
    with photo_cache_lock:
        return cached_photo_file_id

# ==========================================
# 🛡️ SAFE NETWORK SEND HELPERS (NO CRASH)
# ==========================================
def get_channel_mode():
    with channel_state_lock:
        return channel_active_mode

def set_channel_mode(new_mode):
    global channel_active_mode
    with channel_state_lock:
        channel_active_mode = new_mode

def is_channel_ready(force_check=False):
    with channel_state_lock:
        if not TELEGRAM_CHANNEL_ID or channel_active_mode == "OFF":
            return False
        if force_check:
            return True
        return time.time() >= channel_disabled_until

def handle_channel_not_found():
    global channel_disabled_until, channel_not_found_notified
    with channel_state_lock:
        channel_disabled_until = time.time() + 300
        should_notify_admin = not channel_not_found_notified
        channel_not_found_notified = True

    print(f"ℹ️ CHANNEL {TELEGRAM_CHANNEL_ID} NOT ACCESSIBLE YET (BOT KO ADMIN BANAYEIN). 5M BAAD RETRY HOGA.")
    if should_notify_admin:
        try:
            bot.send_message(
                ADMIN_ID,
                f"<b>✦ PREDICTOR AUTOBET • CHANNEL NOTICE ✦</b>\n"
                f"<b>◈ CHANNEL ID: <code>{TELEGRAM_CHANNEL_ID}</code></b>\n"
                f"<b>◈ STATUS: <code>CHAT NOT FOUND</code></b>\n"
                f"<b>CHANNEL MEIN BOT KO ADMIN (POST MESSAGES) BANAYEIN.</b>"
            )
        except Exception:
            pass

def mark_channel_healthy():
    global channel_not_found_notified
    with channel_state_lock:
        channel_not_found_notified = False

def safe_send_message(chat_id, text, reply_markup=None, retries=2, is_channel=False, force_channel=False):
    if is_channel and not is_channel_ready(force_check=force_channel):
        return None

    for attempt in range(1, retries + 1):
        try:
            msg = bot.send_message(chat_id, text, reply_markup=reply_markup)
            if is_channel:
                mark_channel_healthy()
            return msg
        except ApiTelegramException as e:
            if is_channel and e.error_code == 400 and "chat not found" in str(e).lower():
                handle_channel_not_found()
                return None
            if attempt == retries:
                return None
            time.sleep(0.5 * attempt)
        except Exception:
            if attempt == retries:
                return None
            time.sleep(0.5 * attempt)

def safe_send_sticker(chat_id, sticker_id, retries=2, is_channel=False, force_channel=False):
    if not sticker_id:
        return None
    if is_channel and not is_channel_ready(force_check=force_channel):
        return None

    for attempt in range(1, retries + 1):
        try:
            st = bot.send_sticker(chat_id, sticker_id)
            if is_channel:
                mark_channel_healthy()
            return st
        except ApiTelegramException as e:
            if is_channel and e.error_code == 400 and "chat not found" in str(e).lower():
                handle_channel_not_found()
                return None
            if attempt == retries:
                return None
            time.sleep(0.5 * attempt)
        except Exception:
            if attempt == retries:
                return None
            time.sleep(0.5 * attempt)

def safe_send_photo_caption(chat_id, caption, reply_markup=None, retries=2, is_channel=False, force_channel=False):
    if is_channel and not is_channel_ready(force_check=force_channel):
        return None

    cached_id = get_cached_photo_id()
    file_path = find_local_photo(SIGNAL_PHOTO_PATH) if not cached_id else None

    if not cached_id and not file_path:
        return safe_send_message(
            chat_id,
            caption,
            reply_markup=reply_markup,
            retries=retries,
            is_channel=is_channel,
            force_channel=force_channel,
        )

    for attempt in range(1, retries + 1):
        try:
            if cached_id:
                msg = bot.send_photo(chat_id, cached_id, caption=caption, reply_markup=reply_markup)
            else:
                with open(file_path, "rb") as img_file:
                    msg = bot.send_photo(chat_id, img_file, caption=caption, reply_markup=reply_markup)
                if getattr(msg, "photo", None):
                    set_cached_photo_id(msg.photo[-1].file_id)

            if is_channel:
                mark_channel_healthy()
            return msg
        except ApiTelegramException as e:
            err_text = str(e).lower()
            if is_channel and e.error_code == 400 and "chat not found" in err_text:
                handle_channel_not_found()
                return None
            if cached_id and e.error_code == 400:
                set_cached_photo_id(None)
                file_path = find_local_photo(SIGNAL_PHOTO_PATH)
            if attempt == retries:
                return safe_send_message(
                    chat_id,
                    caption,
                    reply_markup=reply_markup,
                    retries=1,
                    is_channel=is_channel,
                    force_channel=force_channel,
                )
            time.sleep(0.5 * attempt)
        except Exception:
            if attempt == retries:
                return safe_send_message(
                    chat_id,
                    caption,
                    reply_markup=reply_markup,
                    retries=1,
                    is_channel=is_channel,
                    force_channel=force_channel,
                )
            time.sleep(0.5 * attempt)

# ==========================================
# 🗄️ UNLIMITED SQLITE DATABASE SETUP
# ==========================================
conn = sqlite3.connect("vhxm_prediction_db.sqlite", check_same_thread=False)
cursor = conn.cursor()
db_lock = threading.Lock()

def init_db():
    with db_lock:
        cursor.execute('''CREATE TABLE IF NOT EXISTS users (
                            user_id INTEGER PRIMARY KEY,
                            username TEXT,
                            expiry_date TEXT,
                            is_logged_in INTEGER DEFAULT 0,
                            active_mode TEXT DEFAULT 'NONE',
                            wins INTEGER DEFAULT 0,
                            losses INTEGER DEFAULT 0
                          )''')
        cursor.execute("PRAGMA table_info(users)")
        columns = [col[1] for col in cursor.fetchall()]
        if "is_logged_in" not in columns:
            cursor.execute("ALTER TABLE users ADD COLUMN is_logged_in INTEGER DEFAULT 0")

        cursor.execute('''CREATE TABLE IF NOT EXISTS license_keys (
                            key_code TEXT PRIMARY KEY,
                            days INTEGER,
                            is_used INTEGER DEFAULT 0,
                            used_by INTEGER
                          )''')
        cursor.execute('''CREATE TABLE IF NOT EXISTS history (
                            id INTEGER PRIMARY KEY AUTOINCREMENT,
                            mode TEXT,
                            period TEXT UNIQUE,
                            number INTEGER,
                            size TEXT,
                            dice_info TEXT DEFAULT '',
                            timestamp DATETIME DEFAULT CURRENT_TIMESTAMP
                          )''')
        cursor.execute("PRAGMA table_info(history)")
        h_cols = [col[1] for col in cursor.fetchall()]
        if "dice_info" not in h_cols:
            cursor.execute("ALTER TABLE history ADD COLUMN dice_info TEXT DEFAULT ''")

        conn.commit()

init_db()

# ==========================================
# ⚡ CENTRAL UNDER 2/3 LEVEL CALCULATION ENGINE
# ==========================================
def streak_length(sizes):
    if not sizes:
        return 0
    first = sizes[0]
    count = 0
    for s in sizes:
        if s == first:
            count += 1
        else:
            break
    return count

def compute_under_level(sizes, max_level):
    capped_max = 3 if max_level >= 3 else 2
    if not sizes:
        return 1, capped_max
    s_len = streak_length(sizes)
    if s_len >= 2:
        lvl = min(capped_max, 2) if capped_max == 2 else min(capped_max, s_len)
        return lvl, capped_max
    return 1, capped_max

def run_unified_calculation(mode, live_period="", live_number=0, live_dice=""):
    rule_key = CODE_TO_RULE_KEY.get(mode, "WINGO 30 SECOND CALCULATION")
    cfg = CALCULATION_RULES[rule_key]

    limit = int(cfg.get("history_limit", 40))
    max_lvl = int(cfg.get("max_level", 3))
    dragon_min = int(cfg.get("dragon_min", 4))
    streak_flip = int(cfg.get("streak_flip", 3))
    w_pivot = float(cfg.get("w_pivot", 4.5))
    w_margin = float(cfg.get("w_margin", 0.25))
    mod_div = max(2, int(cfg.get("mod_divisor", 10)))
    mod_big_from = int(cfg.get("mod_big_from", 5))

    with db_lock:
        cursor.execute(
            "SELECT number, size, dice_info FROM history WHERE mode=? ORDER BY id DESC LIMIT ?",
            (mode, limit)
        )
        rows = cursor.fetchall()

    if not rows:
        p_sum = sum(int(ch) for ch in str(live_period) if ch.isdigit())
        base_idx = (int(live_number) + p_sum) % mod_div
        pred = "BIG" if base_idx >= mod_big_from else "SMALL"
        lvl, cap = compute_under_level([], max_lvl)
        return pred, f"L{lvl}/{cap}"

    vals = [int(r[0]) for r in rows]
    sizes = [str(r[1]) for r in rows]
    s_len = streak_length(sizes)
    lvl, cap = compute_under_level(sizes, max_lvl)

    latest_dice = str(rows[0][2] or live_dice or "")
    dice_parts = [int(p.strip()) for p in latest_dice.split(",") if p.strip().isdigit()]
    if mode == "K3_1M" and len(dice_parts) == 3 and len(set(dice_parts)) == 1:
        pred = "SMALL" if sizes[0] == "BIG" else "BIG"
        return pred, f"L{min(cap, max(2, lvl))}/{cap}"

    if s_len >= dragon_min:
        pred = sizes[0]
        return pred, f"L{lvl}/{cap}"

    if s_len == streak_flip:
        pred = "SMALL" if sizes[0] == "BIG" else "BIG"
        return pred, f"L{min(cap, 2)}/{cap}"

    if len(sizes) >= 4 and (
        sizes[0] != sizes[1]
        and sizes[1] != sizes[2]
        and sizes[2] != sizes[3]
    ):
        pred = "SMALL" if sizes[0] == "BIG" else "BIG"
        return pred, f"L{lvl}/{cap}"

    if len(sizes) >= 4 and (
        sizes[0] == sizes[1]
        and sizes[2] == sizes[3]
        and sizes[0] != sizes[2]
    ):
        pred = "SMALL" if sizes[0] == "BIG" else "BIG"
        return pred, f"L{lvl}/{cap}"

    weights = list(range(min(len(vals), 12), 0, -1))
    w_avg = sum(v * w for v, w in zip(vals[:len(weights)], weights)) / sum(weights)

    if abs(w_avg - w_pivot) >= w_margin:
        pred = "BIG" if w_avg < w_pivot else "SMALL"
    else:
        p_tail = sum(int(ch) for ch in str(live_period)[-6:] if ch.isdigit())
        mod_val = (vals[0] * 2 + sum(vals[:3]) + p_tail) % mod_div
        pred = "BIG" if mod_val >= mod_big_from else "SMALL"

    return pred, f"L{lvl}/{cap}"

# ==========================================
# 🔑 KEY & PERSISTENT SESSION FUNCTIONS
# ==========================================
def generate_key(days):
    rand_str = ''.join(secrets.choice(string.ascii_uppercase + string.digits) for _ in range(10))
    key = f"VHXM-{days}D-{rand_str}"
    with db_lock:
        cursor.execute("INSERT INTO license_keys (key_code, days) VALUES (?, ?)", (key, days))
        conn.commit()
    return key

def check_and_refresh_session(user_id):
    with db_lock:
        cursor.execute("SELECT expiry_date, is_logged_in FROM users WHERE user_id=?", (user_id,))
        row = cursor.fetchone()

    if not row:
        return False, None

    expiry_str, is_logged_in = row
    if expiry_str:
        try:
            expiry_dt = datetime.strptime(expiry_str, "%Y-%m-%d %H:%M:%S")
            if datetime.now() < expiry_dt:
                if not is_logged_in:
                    with db_lock:
                        cursor.execute("UPDATE users SET is_logged_in=1 WHERE user_id=?", (user_id,))
                        conn.commit()
                return True, expiry_str
            else:
                if is_logged_in:
                    with db_lock:
                        cursor.execute("UPDATE users SET is_logged_in=0, active_mode='NONE' WHERE user_id=?", (user_id,))
                        conn.commit()
                return False, expiry_str
        except ValueError:
            return False, None

    return False, None

def is_user_premium(user_id):
    active, _ = check_and_refresh_session(user_id)
    if active:
        return True
    if user_id == ADMIN_ID:
        return True
    return False

def get_user_stats(user_id):
    check_and_refresh_session(user_id)
    with db_lock:
        cursor.execute("SELECT expiry_date, active_mode, wins, losses, is_logged_in FROM users WHERE user_id=?", (user_id,))
        return cursor.fetchone()

def process_user_key_login(user_id, key_text):
    clean_key = key_text.strip().upper()
    with db_lock:
        cursor.execute("SELECT days, is_used FROM license_keys WHERE key_code=?", (clean_key,))
        key_data = cursor.fetchone()

        if not key_data:
            return False, f"<b>✖️ INVALID LICENSE KEY</b>\n<b>SAHI KEY PASTE KAREIN YA {BUY_KEY_USERNAME} SE SAMPARK KAREIN.</b>"
        if key_data[1] == 1:
            return False, "<b>⚠️ KEY ALREADY USED</b>\n<b>YEH KEY PEHLE HI KISI ACCOUNT MEIN ACTIVE HO CHUKI HAI.</b>"

        days = int(key_data[0])
        new_expiry = (datetime.now() + timedelta(days=days)).strftime("%Y-%m-%d %H:%M:%S")

        cursor.execute("UPDATE license_keys SET is_used=1, used_by=? WHERE key_code=?", (user_id, clean_key))
        cursor.execute(
            "UPDATE users SET expiry_date=?, is_logged_in=1 WHERE user_id=?",
            (new_expiry, user_id)
        )
        conn.commit()

    msg = (
        f"<b>✦ PREDICTOR AUTOBET • VIP ACTIVATED ✦</b>\n"
        f"<b>◈ PLAN: <code>{days} DAYS</code></b>\n"
        f"<b>◈ VALID TILL: <code>{new_expiry}</code></b>\n"
        f"<b>◈ SESSION: <code>ACTIVE UNTIL EXPIRY</code></b>"
    )
    return True, msg

# ==========================================
# 🔐 ADMIN RATE-LIMIT / BRUTE-FORCE PROTECTION
# ==========================================
def check_admin_lockout(user_id):
    with security_lock:
        lock_until = admin_locked_until.get(user_id, 0.0)
        now = time.time()
        if now < lock_until:
            return True, int(lock_until - now)
        return False, 0

def verify_admin_password(user_id, password_input):
    if user_id != ADMIN_ID:
        return False, "<b>✖️ ACCESS DENIED • UNAUTHORIZED USER.</b>"

    locked, rem = check_admin_lockout(user_id)
    if locked:
        return False, f"<b>🔒 TOO MANY ATTEMPTS • {rem}S BAAD TRY KAREIN.</b>"

    if secrets.compare_digest(password_input.encode("utf-8"), ADMIN_PASSWORD.encode("utf-8")):
        with security_lock:
            admin_failed_attempts.pop(user_id, None)
            admin_locked_until.pop(user_id, None)
            admin_logged_in.add(user_id)
        return True, "OK"

    with security_lock:
        fails = admin_failed_attempts.get(user_id, 0) + 1
        admin_failed_attempts[user_id] = fails
        if fails >= MAX_ADMIN_FAILED_ATTEMPTS:
            admin_locked_until[user_id] = time.time() + ADMIN_LOCKOUT_SECONDS
            admin_failed_attempts[user_id] = 0
            return False, f"<b>🔒 LOCKED FOR {ADMIN_LOCKOUT_SECONDS}S.</b>"
        left = MAX_ADMIN_FAILED_ATTEMPTS - fails
    return False, f"<b>✖️ INVALID PASSWORD • {left} ATTEMPTS LEFT.</b>"

# ==========================================
# 🎨 PREMIUM KEYBOARDS
# ==========================================
def main_menu_keyboard(user_id):
    markup = ReplyKeyboardMarkup(resize_keyboard=True, row_width=2)
    btn_30s = KeyboardButton("⚡ WINGO 30 SECOND")
    btn_1m = KeyboardButton("🔥 WINGO 1 MINUTE")
    btn_k3 = KeyboardButton("🎲 K3 WINGO PREDICTION")

    btn_user_login = KeyboardButton("🔐 USER LOGIN")
    btn_buy_key = KeyboardButton("🔑 BUY KEY")
    btn_tg = KeyboardButton("📢 JOIN TELEGRAM")

    markup.add(btn_30s, btn_1m)
    markup.add(btn_k3)
    markup.add(btn_user_login, btn_buy_key, btn_tg)

    if user_id == ADMIN_ID:
        markup.add(KeyboardButton("🛡️ ADMIN LOGIN"), KeyboardButton("👑 ADMIN PANEL"))
    return markup

def admin_inline_keyboard():
    cur_ch_mode = get_channel_mode()
    markup = InlineKeyboardMarkup(row_width=2)
    markup.add(
        InlineKeyboardButton("🎫 1 DAY KEY", callback_data="gen_1"),
        InlineKeyboardButton("🎫 3 DAYS KEY", callback_data="gen_3"),
        InlineKeyboardButton("🎫 7 DAYS KEY", callback_data="gen_7"),
        InlineKeyboardButton("🎫 15 DAYS KEY", callback_data="gen_15"),
        InlineKeyboardButton("🎫 30 DAYS KEY", callback_data="gen_30")
    )
    markup.add(
        InlineKeyboardButton(f"{'✅ ' if cur_ch_mode == '30S' else ''}CH: 30S", callback_data="ch_mode_30S"),
        InlineKeyboardButton(f"{'✅ ' if cur_ch_mode == '1M' else ''}CH: 1M", callback_data="ch_mode_1M"),
        InlineKeyboardButton(f"{'✅ ' if cur_ch_mode == 'K3_1M' else ''}CH: K3", callback_data="ch_mode_K3_1M"),
        InlineKeyboardButton(f"{'✅ ' if cur_ch_mode == 'OFF' else ''}CH: OFF", callback_data="ch_mode_OFF")
    )
    markup.add(
        InlineKeyboardButton("⚡ SEND 30S NOW", callback_data="push_ch_30S"),
        InlineKeyboardButton("🔥 SEND 1M NOW", callback_data="push_ch_1M"),
        InlineKeyboardButton("🎲 SEND K3 NOW", callback_data="push_ch_K3_1M")
    )
    markup.add(
        InlineKeyboardButton("📊 LIVE STATS", callback_data="admin_stats"),
        InlineKeyboardButton("🚪 LOGOUT ADMIN", callback_data="admin_logout")
    )
    return markup

# ==========================================
# 🚀 BOT COMMANDS, PHOTO SETTER & HANDLERS
# ==========================================
@bot.message_handler(content_types=['photo'])
def handle_photo_upload(message):
    user_id = message.from_user.id
    if user_id == ADMIN_ID and message.photo:
        best_photo = message.photo[-1]
        set_cached_photo_id(best_photo.file_id)
        safe_send_message(
            user_id,
            f"<b>✦ SIGNAL PHOTO CACHED ✦</b>\n"
            f"<b>◈ STATUS: <code>READY</code></b>\n"
            f"<b>◈ FILE ID: <code>{best_photo.file_id}</code></b>"
        )

@bot.message_handler(commands=['start'])
def send_welcome(message):
    user_id = message.from_user.id
    username = (message.from_user.username or "TRADER").upper()

    with db_lock:
        cursor.execute("INSERT OR IGNORE INTO users (user_id, username) VALUES (?, ?)", (user_id, username))
        cursor.execute("UPDATE users SET username=? WHERE user_id=?", (username, user_id))
        conn.commit()

    stats = get_user_stats(user_id)
    active_session, expiry_from_check = check_and_refresh_session(user_id)

    if active_session:
        status = "<code>VIP ACTIVE</code>"
        expiry_text = expiry_from_check
    elif user_id == ADMIN_ID:
        status = "<code>OWNER VIP</code>"
        expiry_text = stats[0] if (stats and stats[0]) else "LIFETIME OWNER"
    else:
        status = "<code>LOCKED / EXPIRED</code>"
        expiry_text = stats[0] if (stats and stats[0]) else "NO ACTIVE KEY"

    welcome_msg = (
        f"<b>✦ PREDICTOR AUTOBET ✦</b>\n"
        f"<b>◈ MEMBER: @{username} (<code>{user_id}</code>)</b>\n"
        f"<b>◈ ACCESS: {status}</b>\n"
        f"<b>◈ EXPIRES: <code>{expiry_text}</code></b>"
    )
    safe_send_message(user_id, welcome_msg, reply_markup=main_menu_keyboard(user_id))

@bot.message_handler(func=lambda msg: True)
def handle_buttons(message):
    user_id = message.from_user.id
    username = (message.from_user.username or "TRADER").upper()
    text = (message.text or "").strip()

    with db_lock:
        cursor.execute("INSERT OR IGNORE INTO users (user_id, username) VALUES (?, ?)", (user_id, username))
        conn.commit()

    if user_id in user_states:
        state = user_states.pop(user_id)

        if state == "WAITING_USER_LOGIN_KEY":
            _, reply_text = process_user_key_login(user_id, text)
            safe_send_message(user_id, reply_text, reply_markup=main_menu_keyboard(user_id))
            return

        elif state == "WAITING_ADMIN_PASS":
            ok, auth_msg = verify_admin_password(user_id, text)
            if ok:
                safe_send_message(
                    user_id,
                    f"<b>✦ PREDICTOR AUTOBET • ADMIN CONSOLE ✦</b>\n"
                    f"<b>◈ CHANNEL MODE: <code>{get_channel_mode()}</code></b>",
                    reply_markup=admin_inline_keyboard()
                )
            else:
                safe_send_message(user_id, auth_msg)
            return

    def activate_mode(mode_code, title_label):
        if not is_user_premium(user_id):
            safe_send_message(
                user_id,
                f"<b>✦ ACCESS LOCKED ✦</b>\n"
                f"<b>LOGIN KE LIYE <code>🔐 USER LOGIN</code> DABAYEIN YA {BUY_KEY_USERNAME} SE SAMPARK KAREIN.</b>"
            )
            return
        with db_lock:
            cursor.execute("UPDATE users SET active_mode=? WHERE user_id=?", (mode_code, user_id))
            conn.commit()
        _, exp = check_and_refresh_session(user_id)
        exp_line = f"\n<b>◈ VALID TILL: <code>{exp}</code></b>" if exp else ""
        safe_send_message(
            user_id,
            f"<b>✦ {title_label} • LIVE ON ✦</b>{exp_line}\n"
            f"<b>PAUSE KE LIYE <code>/stop</code> BHEJEIN.</b>"
        )

    if text == "⚡ WINGO 30 SECOND":
        activate_mode("30S", "WINGO 30 SECOND")

    elif text == "🔥 WINGO 1 MINUTE":
        activate_mode("1M", "WINGO 1 MINUTE")

    elif text == "🎲 K3 WINGO PREDICTION":
        activate_mode("K3_1M", "K3 WINGO PREDICTION")

    elif text == "/stop":
        with db_lock:
            cursor.execute("UPDATE users SET active_mode='NONE' WHERE user_id=?", (user_id,))
            conn.commit()
        safe_send_message(
            user_id,
            "<b>✦ AUTO-SIGNALS PAUSED ✦</b>"
        )

    elif text == "🔐 USER LOGIN":
        active_session, exp = check_and_refresh_session(user_id)
        if active_session:
            safe_send_message(
                user_id,
                f"<b>✦ ALREADY LOGGED IN ✦</b>\n"
                f"<b>◈ VALID TILL: <code>{exp}</code></b>"
            )
            return

        user_states[user_id] = "WAITING_USER_LOGIN_KEY"
        safe_send_message(
            user_id,
            "<b>✦ APNI LICENSE KEY PASTE KAREIN ✦</b>"
        )

    elif text == "🔑 BUY KEY":
        markup = InlineKeyboardMarkup()
        markup.add(InlineKeyboardButton("✦ BUY VIP KEY", url="https://t.me/PromoterVijayOfficial"))
        safe_send_message(
            user_id,
            f"<b>✦ VIP PLANS: <code>1D • 3D • 7D • 15D • 30D</code> ✦</b>\n"
            f"<b>◈ SELLER: {BUY_KEY_USERNAME}</b>",
            reply_markup=markup
        )

    elif text == "📢 JOIN TELEGRAM":
        markup = InlineKeyboardMarkup()
        markup.add(InlineKeyboardButton("✦ OPEN CHANNEL", url=TELEGRAM_CHANNEL_LINK))
        safe_send_message(
            user_id,
            f"<b>✦ CHANNEL ID: <code>{TELEGRAM_CHANNEL_ID}</code> ✦</b>\n"
            f"<b>◈ MODE: <code>{get_channel_mode()}</code></b>",
            reply_markup=markup
        )

    elif text == "🛡️ ADMIN LOGIN":
        if user_id != ADMIN_ID:
            safe_send_message(user_id, "<b>✖️ OWNER ONLY</b>")
            return
        locked, rem = check_admin_lockout(user_id)
        if locked:
            safe_send_message(user_id, f"<b>🔒 LOCKED FOR {rem}S</b>")
            return
        user_states[user_id] = "WAITING_ADMIN_PASS"
        safe_send_message(user_id, "<b>✦ ADMIN PASSWORD ENTER KAREIN: ✦</b>")

    elif text == "👑 ADMIN PANEL":
        if user_id != ADMIN_ID:
            safe_send_message(user_id, "<b>✖️ UNAUTHORIZED</b>")
            return
        if user_id not in admin_logged_in:
            locked, rem = check_admin_lockout(user_id)
            if locked:
                safe_send_message(user_id, f"<b>🔒 LOCKED FOR {rem}S</b>")
                return
            user_states[user_id] = "WAITING_ADMIN_PASS"
            safe_send_message(user_id, "<b>✦ ADMIN PASSWORD ENTER KAREIN: ✦</b>")
        else:
            safe_send_message(
                user_id,
                f"<b>✦ ADMIN CONSOLE • MODE: <code>{get_channel_mode()}</code> ✦</b>",
                reply_markup=admin_inline_keyboard()
            )

# ==========================================
# ⚡ LIVE API POLLING, WIN STICKER & CLEAN PREDICTION CARD
# ==========================================
last_processed_period = {m: None for m in MODES}
pending_predictions = {m: None for m in MODES}

def fetch_api_result(mode):
    ts = int(time.time() * 1000)
    rule_key = CODE_TO_RULE_KEY.get(mode, "WINGO 30 SECOND CALCULATION")
    big_cut = int(CALCULATION_RULES[rule_key].get("big_threshold", 5 if mode != "K3_1M" else 11))

    try:
        if mode == "30S":
            res = api_session.get(f"{API_30S}?ts={ts}", timeout=3.5).json()
            latest = res["data"]["list"][0]
            period = str(latest["issueNumber"])
            number = int(latest["number"])
            actual_size = "BIG" if number >= big_cut else "SMALL"
            return mode, period, number, actual_size, ""

        elif mode == "1M":
            res = api_session.get(f"{API_1M}?ts={ts}", timeout=3.5).json()
            latest = res["data"]["list"][0]
            period = str(latest["issueNumber"])
            number = int(latest["number"])
            actual_size = "BIG" if number >= big_cut else "SMALL"
            return mode, period, number, actual_size, ""

        elif mode == "K3_1M":
            res = api_session.get(f"{API_K3_1M}?ts={ts}", timeout=3.5).json()
            latest = res["data"]["list"][0]
            period = str(latest["issueNumber"])

            raw_dice = latest.get("number") or latest.get("dice") or latest.get("result") or ""
            if isinstance(raw_dice, (list, tuple)):
                dice_digits = [int(x) for x in raw_dice if str(x).isdigit()]
            else:
                dice_digits = [int(ch) for ch in str(raw_dice) if ch.isdigit()]

            if len(dice_digits) >= 3:
                dice_three = dice_digits[:3]
                total_sum = sum(dice_three)
                dice_str = ",".join(str(d) for d in dice_three)
            else:
                total_sum = int(latest.get("sum") or latest.get("number") or 0)
                dice_str = str(raw_dice)

            actual_size = "BIG" if total_sum >= big_cut else "SMALL"
            return mode, period, total_sum, actual_size, dice_str

    except Exception:
        return mode, None, None, None, ""

    return mode, None, None, None, ""

def build_clean_prediction_caption(mode, latest_period=None, latest_number=0, latest_dice=""):
    rule_key = CODE_TO_RULE_KEY.get(mode, "WINGO 30 SECOND CALCULATION")
    mode_label = CALCULATION_RULES[rule_key]["title"].upper()

    next_pred, level_tag = run_unified_calculation(
        mode,
        live_period=latest_period or "",
        live_number=latest_number or 0,
        live_dice=latest_dice or "",
    )

    ref_period = latest_period or last_processed_period.get(mode)
    if ref_period and str(ref_period).isdigit():
        next_period = str(int(ref_period) + 1)
    else:
        _, p_fetch, _, _, _ = fetch_api_result(mode)
        next_period = str(int(p_fetch) + 1) if (p_fetch and str(p_fetch).isdigit()) else (p_fetch or "LIVE")

    pending_predictions[mode] = {
        "target_period": next_period,
        "prediction": next_pred.upper(),
    }

    return (
        f"<b>❖ {mode_label} • VIP SIGNAL ❖</b>\n"
        f"<b>◈ PERIOD : <code>{next_period}</code></b>\n"
        f"<b>◈ PREDICTION : <code>{next_pred.upper()}</code></b>\n"
        f"<b>◈ LEVEL : <code>{level_tag.upper()}</code></b>"
    )

def push_mode_to_channel_now(target_mode):
    _, p_fetch, num_fetch, size_fetch, dice_fetch = fetch_api_result(target_mode)
    if p_fetch and size_fetch:
        with db_lock:
            cursor.execute(
                "INSERT OR IGNORE INTO history (mode, period, number, size, dice_info) VALUES (?, ?, ?, ?, ?)",
                (target_mode, p_fetch, int(num_fetch or 0), size_fetch, dice_fetch)
            )
            conn.commit()
    caption = build_clean_prediction_caption(
        target_mode,
        latest_period=p_fetch,
        latest_number=num_fetch or 0,
        latest_dice=dice_fetch or "",
    )
    sent = safe_send_photo_caption(TELEGRAM_CHANNEL_ID, caption, is_channel=True, force_channel=True)
    return sent is not None

@bot.callback_query_handler(func=lambda call: True)
def handle_admin_callbacks(call):
    user_id = call.from_user.id
    if user_id != ADMIN_ID or user_id not in admin_logged_in:
        bot.answer_callback_query(call.id, "PEHLE ADMIN PASSWORD SE LOGIN KAREIN!", show_alert=True)
        return

    if call.data.startswith("gen_"):
        days = int(call.data.split("_")[1])
        new_key = generate_key(days)
        safe_send_message(
            user_id,
            f"<b>✦ NEW KEY ({days}D) ✦</b>\n"
            f"<b>◈ KEY: <code>{new_key}</code></b>"
        )
        bot.answer_callback_query(call.id, f"{days}D KEY GENERATED")

    elif call.data.startswith("ch_mode_"):
        chosen_mode = call.data.replace("ch_mode_", "")
        set_channel_mode(chosen_mode)
        try:
            bot.edit_message_reply_markup(user_id, call.message.message_id, reply_markup=admin_inline_keyboard())
        except Exception:
            pass
        safe_send_message(
            user_id,
            f"<b>✦ CHANNEL MODE: <code>{chosen_mode}</code> ✦</b>"
        )
        bot.answer_callback_query(call.id, f"MODE: {chosen_mode}")

    elif call.data.startswith("push_ch_"):
        chosen_mode = call.data.replace("push_ch_", "")
        set_channel_mode(chosen_mode)
        try:
            bot.edit_message_reply_markup(user_id, call.message.message_id, reply_markup=admin_inline_keyboard())
        except Exception:
            pass
        ok = push_mode_to_channel_now(chosen_mode)
        bot.answer_callback_query(call.id, "SENT!" if ok else "CHECK CHANNEL ADMIN")

    elif call.data == "admin_stats":
        with db_lock:
            cursor.execute("SELECT COUNT(*) FROM users")
            total_users = cursor.fetchone()[0]
            cursor.execute("SELECT COUNT(*) FROM users WHERE is_logged_in=1")
            active_logged_in = cursor.fetchone()[0]
            cursor.execute("SELECT COUNT(*) FROM history")
            total_history = cursor.fetchone()[0]
        photo_state = "CACHED" if get_cached_photo_id() else ("FILE READY" if find_local_photo() else "SEND PHOTO TO BOT")
        safe_send_message(
            user_id,
            f"<b>✦ SYSTEM STATS ✦</b>\n"
            f"<b>◈ USERS: <code>{total_users}</code></b>\n"
            f"<b>◈ ACTIVE: <code>{active_logged_in}</code></b>\n"
            f"<b>◈ DB ROWS: <code>{total_history}</code></b>\n"
            f"<b>◈ CH MODE: <code>{get_channel_mode()}</code></b>\n"
            f"<b>◈ PHOTO: <code>{photo_state}</code></b>"
        )
        bot.answer_callback_query(call.id)

    elif call.data == "admin_logout":
        with security_lock:
            admin_logged_in.discard(user_id)
        try:
            bot.edit_message_text("<b>⏻ ADMIN LOGGED OUT</b>", user_id, call.message.message_id)
        except Exception:
            safe_send_message(user_id, "<b>⏻ ADMIN LOGGED OUT</b>")

def process_mode_update(mode, period, number, actual_size, dice_str):
    if not (period and actual_size and period != last_processed_period[mode]):
        return

    last_processed_period[mode] = period
    current_ch_mode = get_channel_mode()
    send_to_channel = (current_ch_mode == mode) and is_channel_ready()

    with db_lock:
        cursor.execute(
            "INSERT OR IGNORE INTO history (mode, period, number, size, dice_info) VALUES (?, ?, ?, ?, ?)",
            (mode, period, int(number), actual_size, dice_str)
        )
        conn.commit()

        cursor.execute("SELECT user_id, wins FROM users WHERE active_mode=?", (mode,))
        subscribers = cursor.fetchall()

    prev_pred = pending_predictions.get(mode)
    if prev_pred and prev_pred["target_period"] == period and prev_pred["prediction"] == actual_size:
        if send_to_channel:
            safe_send_sticker(TELEGRAM_CHANNEL_ID, WIN_STICKER_ID, is_channel=True)

        for sub_id, wins in subscribers:
            if not is_user_premium(sub_id):
                continue
            new_wins = int(wins or 0) + 1
            with db_lock:
                cursor.execute("UPDATE users SET wins=? WHERE user_id=?", (new_wins, sub_id))
                conn.commit()
            safe_send_sticker(sub_id, WIN_STICKER_ID)

    caption = build_clean_prediction_caption(
        mode,
        latest_period=period,
        latest_number=number,
        latest_dice=dice_str,
    )

    if send_to_channel:
        safe_send_photo_caption(TELEGRAM_CHANNEL_ID, caption, is_channel=True)

    for sub_id, _ in subscribers:
        if not is_user_premium(sub_id):
            continue
        safe_send_photo_caption(sub_id, caption)

def auto_prediction_worker():
    with ThreadPoolExecutor(max_workers=3) as pool:
        while True:
            try:
                futures = [pool.submit(fetch_api_result, m) for m in MODES]
                for fut in futures:
                    mode, period, number, actual_size, dice_str = fut.result()
                    process_mode_update(mode, period, number, actual_size, dice_str)
            except Exception:
                pass
            time.sleep(0.8)

threading.Thread(target=auto_prediction_worker, daemon=True).start()

try:
    bot.remove_webhook()
except Exception:
    pass

find_local_photo(SIGNAL_PHOTO_PATH)

print("✦ PREDICTOR AUTOBET (WIN STICKER + CLEAN CARD + RENDER PORT READY) RUNNING...")

while True:
    try:
        bot.infinity_polling(skip_pending=True, timeout=30, long_polling_timeout=20, logger_level=logging.CRITICAL)
    except ApiTelegramException as e:
        if e.error_code == 409:
            print("⚠️ 409 CONFLICT: DUSRA INSTANCE CHAL RAHA HAI. 5S BAAD RETRY...")
            time.sleep(5)
        else:
            print(f"⚠️ TELEGRAM API CODE {e.error_code}. RETRY IN 3S...")
            time.sleep(3)
    except requests.exceptions.RequestException:
        print("⏳ NETWORK RETRY IN 3S...")
        time.sleep(3)
    except Exception:
        print("⏳ TEMPORARY RETRY IN 3S...")
        time.sleep(3)
