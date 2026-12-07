import asyncio
from datetime import datetime, timezone
from io import BytesIO
import json
import os
import time
import aiohttp
from PIL import Image, ImageDraw, ImageFont
from telegram import (
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    InputMediaPhoto,
    Update,
)
from telegram.ext import (
    ApplicationBuilder,
    CallbackQueryHandler,
    CommandHandler,
    ContextTypes,
    MessageHandler,
    filters,
)

# ==========================================================
# 🔧 MASTER CONFIGURATION — ALL INPUTS PRE-FED
# ==========================================================
BOT_TOKEN = "9109011994:AAELphOy5OTB0EPsnoO9k12s5di576cOKxE"
OWNER_ID = 8838838354
LOG_CHAT_ID = 8838838354
OWNER_USERNAME = "@W0LF0WN"

CUSTOM_BANNER_URL = ""  # Blank = Auto-generated high-res Cyber Wolf Banner
DB_FILE = "w0lf0wn_osint_db.json"
START_TIME = time.time()

# ==========================================================
# 🔗 MULTI-API FAILOVER CHAIN (API 1 -> API 2 -> API 3 -> ...)
# Agar ek API limit reach kare ya data na de toh agla automatic chalega
# ==========================================================
API_PROVIDERS = [
    {
        "name": "API_1_Custom",
        "enabled": True,
        "type": "generic_json",
        "url": "https://api.example-provider-1.com/v1/lookup",
        "method": "GET",
        "headers": {
            "Authorization": "Bearer f06491f8d78b84a9604f4b96b753c16c",
            "Accept": "application/json",
        },
        "params": {"phone": "{phone}"},
        "cooldown_sec": 120,
    },
    {
        "name": "NumLookupAPI_1",
        "enabled": True,
        "type": "numlookup",
        "url": "https://api.numlookupapi.com/v1/validate/{phone}",
        "method": "GET",
        "headers": {
            "apikey": "num_live_KQh8UwLWiPFNN8DT0sn84sfcHalQ4DIaEDD0oPF3",
            "Accept": "application/json",
        },
        "params": {},
        "cooldown_sec": 120,
    },
    {
        "name": "NumLookupAPI_2",
        "enabled": True,
        "type": "numlookup",
        "url": "https://api.numlookupapi.com/v1/validate/{phone}",
        "method": "GET",
        "headers": {
            "apikey": "num_live_pyBJ3LNlnKVMIVQpp1zS3dBHfVeoGB5afnZac3bO",
            "Accept": "application/json",
        },
        "params": {},
        "cooldown_sec": 120,
    },
        {
        "name": "NumLookupAPI_2",
        "enabled": True,
        "type": "numlookup",
        "url": "https://api.numlookupapi.com/v1/validate/{phone}",
        "method": "GET",
        "headers": {
            "apikey": "num_live_pyBJ3LNlnKVMIVQpp1zS3dBHfVeoGB5afnZac3bO",
            "Accept": "application/json",
        },
        "params": {},
        "cooldown_sec": 120,
    },

]
"cooldown_sec": 120,
    },
]

# ==========================================================

DEFAULT_STICKERS = {
    "welcome": "CAACAgIAAxkBAAEL_81mX9vX8x9X_welcome_fallback",
    "scan": "CAACAgIAAxkBAAEL_89mX9vY2x9Y_scan_fallback",
    "success": "CAACAgIAAxkBAAEL_9BmX9vZ4x9Z_success_fallback",
    "error": "CAACAgIAAxkBAAEL_9FmX9va6x9A_error_fallback",
}

BANNER_CACHE: dict[str, bytes] = {}
USER_HISTORY: dict[int, list[dict]] = {}
LAST_RESULTS: dict[int, dict] = {}
API_RUNTIME_STATS: dict[str, dict] = {}


def init_api_stats() -> None:
  for p in API_PROVIDERS:
    pname = p["name"]
    API_RUNTIME_STATS.setdefault(
        pname,
        {
            "ok": 0,
            "fail": 0,
            "limit_hits": 0,
            "cooldown_until": 0.0,
            "last_error": "",
        },
    )


init_api_stats()


# ----------------------------------------------------------
# 💾 PERSISTENT JSON DATABASE
# ----------------------------------------------------------
def load_db() -> dict:
  default_data = {
      "sudo_users": [OWNER_ID],
      "banned_users": [],
      "known_users": [OWNER_ID],
      "known_chats": [],
      "gc_locked": False,
      "total_lookups": 0,
      "stickers": dict(DEFAULT_STICKERS),
  }
  if not os.path.exists(DB_FILE):
    return default_data
  try:
    with open(DB_FILE, "r", encoding="utf-8") as f:
      loaded = json.load(f)
      for k, v in default_data.items():
        if k not in loaded:
          loaded[k] = v
      if OWNER_ID not in loaded["sudo_users"]:
        loaded["sudo_users"].append(OWNER_ID)
      return loaded
  except (OSError, ValueError, TypeError):
    return default_data


def save_db(db: dict) -> None:
  if OWNER_ID not in db["sudo_users"]:
    db["sudo_users"].append(OWNER_ID)
  with open(DB_FILE, "w", encoding="utf-8") as f:
    json.dump(db, f, indent=2, ensure_ascii=False)


DB = load_db()


def is_owner(user_id: int) -> bool:
  return user_id == OWNER_ID


def is_sudo(user_id: int) -> bool:
  return user_id == OWNER_ID or user_id in DB["sudo_users"]


def is_banned(user_id: int) -> bool:
  return user_id != OWNER_ID and user_id in DB["banned_users"]


def track_entity(update: Update) -> None:
  changed = False
  user = update.effective_user
  chat = update.effective_chat
  if user and user.id not in DB["known_users"]:
    DB["known_users"].append(user.id)
    changed = True
  if chat and chat.id not in DB["known_chats"]:
    DB["known_chats"].append(chat.id)
    changed = True
  if changed:
    save_db(DB)


def format_uptime() -> str:
  elapsed = int(time.time() - START_TIME)
  days, rem = divmod(elapsed, 86400)
  hours, rem = divmod(rem, 3600)
  minutes, seconds = divmod(rem, 60)
  parts = []
  if days:
    parts.append(f"{days}d")
  if hours:
    parts.append(f"{hours}h")
  if minutes:
    parts.append(f"{minutes}m")
  parts.append(f"{seconds}s")
  return " ".join(parts)


# ----------------------------------------------------------
# 🎭 STICKER ANIMATION HELPER
# ----------------------------------------------------------
async def play_sticker_animation(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE,
    sticker_key: str = "scan",
    hold_seconds: float = 1.4,
    auto_delete: bool = True,
):
  chat_id = update.effective_chat.id
  sticker_id = DB.get("stickers", {}).get(sticker_key, "")
  if not sticker_id:
    return None

  try:
    sent_sticker = await context.bot.send_sticker(
        chat_id=chat_id, sticker=sticker_id
    )
    if hold_seconds > 0:
      await asyncio.sleep(hold_seconds)
    if auto_delete:
      try:
        await sent_sticker.delete()
      except Exception:
        pass
      return None
    return sent_sticker
  except Exception:
    return None


# ----------------------------------------------------------
# 🎨 HIGH-RES GRAPHIC BANNER GENERATOR (PIL / Pillow)
# ----------------------------------------------------------
def build_wolf_banner(
    title: str = "W0LF0WN GC OSINT",
    subtitle: str = "MULTI-API FAILOVER ENGINE",
    accent_hex: str = "#00F0FF",
) -> BytesIO:
  cache_key = f"{title}|{subtitle}|{accent_hex}"
  if cache_key in BANNER_CACHE:
    buf = BytesIO(BANNER_CACHE[cache_key])
    buf.seek(0)
    return buf

  width, height = 1280, 520
  img = Image.new("RGB", (width, height), "#070B14")
  draw = ImageDraw.Draw(img)

  for x in range(0, width, 40):
    draw.line([(x, 0), (x, height)], fill="#0F172A", width=1)
  for y in range(0, height, 40):
    draw.line([(0, y), (width, y)], fill="#0F172A", width=1)

  draw.polygon([(0, 0), (380, 0), (200, height), (0, height)], fill="#0B1324")
  draw.polygon(
      [(width - 300, 0), (width, 0), (width, height), (width - 140, height)],
      fill="#0D182E",
  )

  draw.rectangle([18, 18, width - 18, height - 18], outline=accent_hex, width=3)
  draw.rectangle([32, 32, width - 32, height - 32], outline="#1E293B", width=1)

  b_len = 42
  for cx, cy, dx, dy in [
      (44, 44, 1, 1),
      (width - 44, 44, -1, 1),
      (44, height - 44, 1, -1),
      (width - 44, height - 44, -1, -1),
  ]:
    draw.line([(cx, cy), (cx + dx * b_len, cy)], fill=accent_hex, width=4)
    draw.line([(cx, cy), (cx, cy + dy * b_len)], fill=accent_hex, width=4)

  try:
    font_big = ImageFont.truetype("DejaVuSans-Bold.ttf", 66)
    font_mid = ImageFont.truetype("DejaVuSans-Bold.ttf", 28)
    font_sm = ImageFont.truetype("DejaVuSans.ttf", 22)
  except OSError:
    font_big = ImageFont.load_default()
    font_mid = ImageFont.load_default()
    font_sm = ImageFont.load_default()

  draw.rounded_rectangle(
      [74, 64, 530, 108], radius=12, fill="#0D2538", outline=accent_hex, width=2
  )
  draw.text(
      (96, 74),
      "● MULTI-API CHAIN  |  AUTO-FAILOVER",
      fill=accent_hex,
      font=font_sm,
  )

  draw.text((74, 165), title.upper()[:24], fill="#FFFFFF", font=font_big)
  draw.text((76, 255), subtitle.upper()[:42], fill="#38BDF8", font=font_mid)

  bars = [55, 110, 160, 90, 185, 130, 75, 170, 115, 145, 85, 125]
  bar_x = 850
  for i, bh in enumerate(bars):
    color = accent_hex if i % 2 == 0 else "#2563EB"
    draw.rounded_rectangle(
        [bar_x + i * 28, 320 - bh, bar_x + i * 28 + 18, 320],
        radius=4,
        fill=color,
    )

  draw.line([(74, 395), (width - 74, 395)], fill="#1E293B", width=2)
  draw.text(
      (76, 420),
      f"OWNER: {OWNER_USERNAME}   •   CHAIN FAILOVER ACTIVE",
      fill="#94A3B8",
      font=font_sm,
  )
  draw.text(
      (width - 340, 420), "[ W0LF0WN OSINT ]", fill=accent_hex, font=font_sm
  )

  out = BytesIO()
  img.save(out, format="PNG")
  raw_bytes = out.getvalue()
  BANNER_CACHE[cache_key] = raw_bytes

  buf = BytesIO(raw_bytes)
  buf.seek(0)
  return buf


def get_banner_media(
    title: str, subtitle: str, accent_hex: str = "#00F0FF"
):
  if CUSTOM_BANNER_URL.strip():
    return CUSTOM_BANNER_URL.strip()
  return build_wolf_banner(title, subtitle, accent_hex)


# ----------------------------------------------------------
# 📦 EXACT JSON FORMATTER & MULTI-API FAILOVER ENGINE
# ----------------------------------------------------------
def format_output(status: bool, raw_data: dict | None = None) -> dict:
  """Response ko exact target JSON schema mein normalize karta hai."""
  src = raw_data or {}

  def clean_str(val, default: str = "") -> str:
    return default if val is None else str(val)

  return {
      "status": bool(status),
      "data": {
          "name": clean_str(src.get("name"), " "),
          "phone": clean_str(src.get("phone"), " "),
          "country": clean_str(src.get("country"), ""),
          "address": clean_str(src.get("address"), " "),
          "job": clean_str(src.get("job"), ""),
          "email": clean_str(src.get("email"), ""),
          "facebook": clean_str(src.get("facebook"), ""),
          "avatar": clean_str(src.get("avatar"), ""),
      },
  }


def normalize_phone_for_url(phone_number: str) -> str:
  cleaned = phone_number.strip().replace(" ", "").replace("-", "")
  if not cleaned.startswith("+") and cleaned.isdigit():
    cleaned = f"+{cleaned}"
  return cleaned


def _format_placeholders(obj, phone: str):
  if isinstance(obj, str):
    return obj.replace("{phone}", phone)
  if isinstance(obj, list):
    return [_format_placeholders(item, phone) for item in obj]
  if isinstance(obj, dict):
    return {k: _format_placeholders(v, phone) for k, v in obj.items()}
  return obj


def _extract_mapped_fields(
    provider_type: str, api_json: dict, formatted_phone: str
) -> tuple[bool, dict, bool]:
  """
    Returns (is_valid_result, mapped_dict, has_meaningful_data).
    Agar koi API limit/error ya khali data de toh has_meaningful_data False hota hai
    taaki chain agle API par ja sake.
    """
  if not isinstance(api_json, dict) or not api_json:
    return False, {}, False

  if provider_type == "numlookup":
    is_valid = bool(api_json.get("valid", False))
    carrier_or_loc = " - ".join(
        part
        for part in [
            str(api_json.get("location") or "").strip(),
            str(api_json.get("carrier") or "").strip(),
            str(api_json.get("line_type") or "").strip(),
        ]
        if part
    )
    country_val = str(
        api_json.get("country_code") or api_json.get("country_name") or ""
    ).strip()
    phone_val = str(
        api_json.get("international_format")
        or api_json.get("number")
        or formatted_phone
    ).strip()

    has_data = bool(is_valid and (country_val or carrier_or_loc))
    mapped = {
        "name": str(api_json.get("name") or " "),
        "phone": phone_val,
        "country": country_val,
        "address": carrier_or_loc if carrier_or_loc else " ",
        "job": str(api_json.get("job") or ""),
        "email": str(api_json.get("email") or ""),
        "facebook": str(api_json.get("facebook") or ""),
        "avatar": str(api_json.get("avatar") or ""),
    }
    return is_valid, mapped, has_data

  # Generic JSON provider mapping (supports nested 'data' or root keys)
  src = api_json.get("data") if isinstance(api_json.get("data"), dict) else api_json
  mapped = {
      "name": str(src.get("name") or src.get("full_name") or " "),
      "phone": str(
          src.get("phone")
          or src.get("number")
          or src.get("international_format")
          or formatted_phone
      ),
      "country": str(
          src.get("country")
          or src.get("country_code")
          or src.get("country_name")
          or ""
      ),
      "address": str(
          src.get("address") or src.get("location") or src.get("carrier") or " "
      ),
      "job": str(src.get("job") or src.get("occupation") or ""),
      "email": str(src.get("email") or ""),
      "facebook": str(src.get("facebook") or ""),
      "avatar": str(src.get("avatar") or src.get("photo") or ""),
  }
  meaningful = any(
      val.strip()
      for val in [
          mapped["name"],
          mapped["country"],
          mapped["address"],
          mapped["job"],
          mapped["email"],
          mapped["facebook"],
          mapped["avatar"],
      ]
  )
  status_flag = bool(api_json.get("status", meaningful))
  return status_flag, mapped, meaningful


async def lookup_phone_with_failover(
    phone_number: str,
) -> tuple[dict, dict]:
  """
    API #1 -> API #2 -> API #3... sequential failover chalaata hai.
    Returns (exact_target_json_dict, meta_info_dict).
    """
  formatted_phone = normalize_phone_for_url(phone_number)
  now = time.time()
  attempted = []
  last_meta = {"used_api": "None", "attempts": [], "raw": {}}

  for provider in API_PROVIDERS:
    pname = provider["name"]
    stats = API_RUNTIME_STATS.setdefault(
        pname,
        {
            "ok": 0,
            "fail": 0,
            "limit_hits": 0,
            "cooldown_until": 0.0,
            "last_error": "",
        },
    )

    if not provider.get("enabled", True):
      continue

    if stats["cooldown_until"] > now:
      attempted.append(f"{pname}:cooldown")
      continue

    url = _format_placeholders(provider["url"], formatted_phone)
    method = provider.get("method", "GET").upper()
    headers = _format_placeholders(provider.get("headers", {}), formatted_phone)
    params = _format_placeholders(provider.get("params", {}), formatted_phone)
    cooldown_sec = int(provider.get("cooldown_sec", 120))

    try:
      timeout = aiohttp.ClientTimeout(total=12)
      async with aiohttp.ClientSession(timeout=timeout) as session:
        if method == "POST":
          async with session.post(url, headers=headers, json=params) as resp:
            status_code = resp.status
            body_text = await resp.text()
        else:
          async with session.get(url, headers=headers, params=params) as resp:
            status_code = resp.status
            body_text = await resp.text()

      # Quota / Limit / Auth errors -> agle API par failover + temporary cooldown
      if status_code in (401, 402, 403, 429):
        stats["fail"] += 1
        stats["limit_hits"] += 1
        stats["cooldown_until"] = time.time() + cooldown_sec
        stats["last_error"] = f"HTTP {status_code} (Limit/Auth)"
        attempted.append(f"{pname}:HTTP_{status_code}->next")
        continue

      if status_code >= 500:
        stats["fail"] += 1
        stats["cooldown_until"] = time.time() + min(cooldown_sec, 60)
        stats["last_error"] = f"HTTP {status_code} (Server Error)"
        attempted.append(f"{pname}:HTTP_{status_code}->next")
        continue

      if status_code >= 400:
        stats["fail"] += 1
        stats["last_error"] = f"HTTP {status_code}"
        attempted.append(f"{pname}:HTTP_{status_code}->next")
        continue

      api_json = json.loads(body_text)
      is_valid, mapped, has_data = _extract_mapped_fields(
          provider.get("type", "generic_json"), api_json, formatted_phone
      )

      if has_data:
        stats["ok"] += 1
        stats["last_error"] = ""
        attempted.append(f"{pname}:OK")
        last_meta = {
            "used_api": pname,
            "attempts": attempted,
            "raw": api_json,
        }
        return format_output(status=is_valid, raw_data=mapped), last_meta

      # API ne 200 diya par useful data nahi diya -> next API try karein
      stats["fail"] += 1
      stats["last_error"] = "Empty / No details returned"
      attempted.append(f"{pname}:no_data->next")

    except (aiohttp.ClientError, asyncio.TimeoutError, ValueError) as exc:
      stats["fail"] += 1
      stats["cooldown_until"] = time.time() + min(cooldown_sec, 45)
      stats["last_error"] = str(exc)[:60]
      attempted.append(f"{pname}:err->next")
      continue

  last_meta["attempts"] = attempted
  return format_output(status=False, raw_data={"phone": formatted_phone}), last_meta


# ----------------------------------------------------------
# 🎞️ 8-PAGE SLIDE DECK & MULTI-BUTTON KEYBOARDS
# ----------------------------------------------------------
SLIDE_ORDER = [
    "home",
    "info",
    "carrier",
    "format",
    "history",
    "status",
    "owner",
    "help",
]


def build_slide_keyboard(
    current_slide: str, phone: str = "+12069220880"
) -> InlineKeyboardMarkup:
  idx = SLIDE_ORDER.index(current_slide) if current_slide in SLIDE_ORDER else 0
  prev_slide = SLIDE_ORDER[(idx - 1) % len(SLIDE_ORDER)]
  next_slide = SLIDE_ORDER[(idx + 1) % len(SLIDE_ORDER)]

  rows = [
      [
          InlineKeyboardButton(
              "◀️ Prev", callback_data=f"slide:{prev_slide}"
          ),
          InlineKeyboardButton(
              f"📑 Slide {idx + 1}/{len(SLIDE_ORDER)}", callback_data="noop"
          ),
          InlineKeyboardButton(
              "Next ▶️", callback_data=f"slide:{next_slide}"
          ),
      ],
      [
          InlineKeyboardButton("🔍 /info", callback_data="slide:info"),
          InlineKeyboardButton("📡 /carrier", callback_data="slide:carrier"),
          InlineKeyboardButton("📄 /format", callback_data="slide:format"),
      ],
      [
          InlineKeyboardButton("📜 /history", callback_data="slide:history"),
          InlineKeyboardButton("⚡ /status", callback_data="slide:status"),
          InlineKeyboardButton("🛡️ Admin", callback_data="slide:owner"),
      ],
      [
          InlineKeyboardButton(
              "🧪 Scan +12069220880", callback_data=f"run:{phone}"
          ),
          InlineKeyboardButton("❓ /help", callback_data="slide:help"),
      ],
      [
          InlineKeyboardButton("🏠 Home", callback_data="slide:home"),
          InlineKeyboardButton("👑 Owner: W0LF0WN", url="https://t.me/W0LF0WN"),
      ],
  ]
  return InlineKeyboardMarkup(rows)


def get_slide_content(slide_name: str, user_id: int) -> tuple[str, str, str, str]:
  last_res = LAST_RESULTS.get(user_id)

  if slide_name == "info":
    if last_res:
      d = last_res["data"]
      cap = (
          "╔════════════════════════╗\n"
          "   🔍 <b>LAST OSINT RESULT</b>\n"
          "╚════════════════════════╝\n\n"
          f"◈ <b>Status:</b> <code>{last_res['status']}</code>\n"
          f"◈ <b>Phone:</b> <code>{d['phone']}</code>\n"
          f"◈ <b>Name:</b> <code>{d['name'].strip() or 'N/A'}</code>\n"
          f"◈ <b>Country:</b> <code>{d['country'] or 'N/A'}</code>\n"
          f"◈ <b>Location / Carrier:</b> <code>{d['address'].strip() or 'N/A'}</code>\n"
          f"◈ <b>Job:</b> <code>{d['job'] or 'N/A'}</code>\n"
          f"◈ <b>Email:</b> <code>{d['email'] or 'N/A'}</code>\n"
          f"◈ <b>Facebook:</b> <code>{d['facebook'] or 'N/A'}</code>\n\n"
          f"👑 <i>Owner: {OWNER_USERNAME}</i>"
      )
    else:
      cap = (
          "╔════════════════════════╗\n"
          "   🔍 <b>NUMBER INFO LOOKUP</b>\n"
          "╚════════════════════════╝\n\n"
          "• Command: <code>/info +12069220880</code>\n"
          "• Multi-Scan: <code>/bulk +12069220880, +919876543210</code>\n"
          "• Multi-API failover active hai!\n\n"
          f"👑 <i>Owner: {OWNER_USERNAME}</i>"
      )
    return "INFO LOOKUP ENGINE", "MULTI-API FAILOVER SCANNER", "#00F0FF", cap

  if slide_name == "carrier":
    cap = (
        "╔════════════════════════╗\n"
        "   📡 <b>CARRIER & LINE TRACE</b>\n"
        "╚════════════════════════╝\n\n"
        "Telecom operator, line type aur country prefix check karne ke liye:\n\n"
        "▸ <code>/carrier +12069220880</code>\n"
        "▸ <code>/check +12069220880</code>\n\n"
        f"👑 <i>Owner: {OWNER_USERNAME}</i>"
    )
    return "CARRIER TELEMETRY", "OPERATOR & LINE TYPE INSPECTOR", "#38BDF8", cap

  if slide_name == "format":
    sample = last_res or format_output(
        status=True,
        raw_data={
            "name": " ",
            "phone": " ",
            "country": "IQ",
            "address": " ",
            "job": "",
            "email": "",
            "facebook": "",
            "avatar": "",
        },
    )
    pretty_json = json.dumps(sample, indent=4, ensure_ascii=False)
    cap = (
        "╔════════════════════════╗\n"
        "   📄 <b>EXACT JSON SCHEMA</b>\n"
        "╚════════════════════════╝\n\n"
        f"<pre>{pretty_json}</pre>\n"
        f"👑 <i>Owner: {OWNER_USERNAME}</i>"
    )
    return "JSON SCHEMA VIEW", "NORMALIZED PAYLOAD FORMAT", "#22D3EE", cap

  if slide_name == "history":
    items = USER_HISTORY.get(user_id, [])
    if items:
      lines = "\n".join(
          f"{i + 1}. <code>{entry['phone']}</code> • <b>{entry['country'] or 'N/A'}</b> ({entry['time']})"
          for i, entry in enumerate(items[-5:])
      )
    else:
      lines = "<i>Abhi tak koi lookup history record nahi hai.</i>"
    cap = (
        "╔════════════════════════╗\n"
        "   📜 <b>YOUR SCAN HISTORY</b>\n"
        "╚════════════════════════╝\n\n"
        f"{lines}\n\n"
        f"👑 <i>Owner: {OWNER_USERNAME}</i>"
    )
    return "QUERY HISTORY", "RECENT NUMBER SCANS", "#A855F7", cap

  if slide_name == "status":
    gc_state = (
        "LOCKED (SUDO ONLY)" if DB.get("gc_locked") else "OPEN (ALL GC MEMBERS)"
    )
    active_apis = sum(1 for p in API_PROVIDERS if p.get("enabled"))
    cap = (
        "╔════════════════════════╗\n"
        "   ⚡ <b>SYSTEM TELEMETRY</b>\n"
        "╚════════════════════════╝\n\n"
        f"🟢 <b>Uptime:</b> <code>{format_uptime()}</code>\n"
        f"🔗 <b>Active APIs in Chain:</b> <code>{active_apis}/{len(API_PROVIDERS)}</code>\n"
        f"👥 <b>GC Mode:</b> <code>{gc_state}</code>\n"
        f"📊 <b>Total Lookups:</b> <code>{DB.get('total_lookups', 0)}</code>\n"
        f"👑 <b>Owner:</b> <code>{OWNER_USERNAME}</code>"
    )
    return "SYSTEM TELEMETRY", "LIVE SERVER & API CHAIN METRICS", "#10B981", cap

  if slide_name == "owner":
    cap = (
        "╔════════════════════════╗\n"
        "   🛡️ <b>OWNER CONTROL PANEL</b>\n"
        "╚════════════════════════╝\n\n"
        "▸ <code>/apilist</code> — View API Chain & Cooldowns\n"
        "▸ <code>/resetapi</code> — Reset API Cooldowns\n"
        "▸ <code>/addsudo &lt;id|reply&gt;</code> / <code>/rmsudo</code> / <code>/sudolist</code>\n"
        "▸ <code>/ban &lt;id|reply&gt;</code> / <code>/unban</code> / <code>/banlist</code>\n"
        "▸ <code>/setsticker &lt;scan|welcome|success|error&gt;</code>\n"
        "▸ <code>/gclock</code> / <code>/gcunlock</code> / <code>/gcstats</code>\n"
        "▸ <code>/broadcast &lt;text|reply&gt;</code> / <code>/clearhistory</code>"
    )
    return "OWNER MANAGEMENT", "RESTRICTED ADMIN CONTROLS", "#F59E0B", cap

  if slide_name == "help":
    cap = (
        "╔════════════════════════╗\n"
        "   ❓ <b>ALL COMMANDS GUIDE</b>\n"
        "╚════════════════════════╝\n\n"
        "<b>Public GC OSINT Commands:</b>\n"
        "▸ <code>/start</code> • <code>/info &lt;num&gt;</code> • <code>/check &lt;num&gt;</code>\n"
        "▸ <code>/carrier &lt;num&gt;</code> • <code>/bulk &lt;n1, n2&gt;</code>\n"
        "▸ <code>/format</code> • <code>/history</code> • <code>/status</code>\n"
        "▸ <code>/myid</code> • <code>/ping</code> • <code>/help</code>\n\n"
        f"👑 <i>Owner: {OWNER_USERNAME}</i>"
    )
    return "COMMAND MANUAL", "FULL GC OSINT REFERENCE", "#00F0FF", cap

  cap = (
      "╔════════════════════════╗\n"
      "   🐺 <b>W0LF0WN GC OSINT BOT</b>\n"
      "╚════════════════════════╝\n\n"
      "Multi-API Failover GC OSINT Engine online hai! Ek API limit hit kare toh agla automatic chalega.\n\n"
      "▸ <code>/info +12069220880</code>\n"
      "▸ <code>/carrier</code> • <code>/bulk</code> • <code>/format</code> • <code>/help</code>\n\n"
      f"👑 <i>Owner: {OWNER_USERNAME}</i>"
  )
  return "W0LF0WN GC OSINT", "MULTI-API FAILOVER • OWNER MANAGED", "#00F0FF", cap


# ----------------------------------------------------------
# ✨ ACCESS GUARD, SLIDE RENDERER & STICKER ANIMATION ENGINE
# ----------------------------------------------------------
async def check_gc_access(update: Update) -> bool:
  track_entity(update)
  user = update.effective_user
  if not user:
    return False
  if is_banned(user.id):
    if update.callback_query:
      await update.callback_query.answer(
          "🚫 You are banned from using this bot.", show_alert=True
      )
    return False
  if DB.get("gc_locked") and not is_sudo(user.id):
    if update.callback_query:
      await update.callback_query.answer(
          "🔒 Bot is currently locked by Owner.", show_alert=True
      )
    else:
      await update.effective_message.reply_text(
          f"🔒 GC OSINT abhi Owner ({OWNER_USERNAME}) dwara temporarily lock kiya gaya hai.",
          parse_mode="HTML",
      )
    return False
  return True


async def owner_guard(update: Update) -> bool:
  track_entity(update)
  user = update.effective_user
  if user and is_owner(user.id):
    return True
  if update.callback_query:
    await update.callback_query.answer(
        "🔒 Owner-only management control!", show_alert=True
    )
  else:
    await update.effective_message.reply_text(
        f"🔒 Ye bot management command sirf <b>Bot Owner</b> ({OWNER_USERNAME}) ke liye hai.",
        parse_mode="HTML",
    )
  return False


async def send_or_slide_banner(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE,
    slide_name: str,
    edit_existing: bool = False,
    with_intro_sticker: bool = False,
) -> None:
  user_id = update.effective_user.id
  b_title, b_sub, accent, caption = get_slide_content(slide_name, user_id)
  last_phone = (
      LAST_RESULTS.get(user_id, {}).get("data", {}).get("phone", "").strip()
      or "+12069220880"
  )
  kb = build_slide_keyboard(slide_name, phone=last_phone)
  banner = get_banner_media(b_title, b_sub, accent)

  if edit_existing and update.callback_query and update.callback_query.message:
    msg = update.callback_query.message
    try:
      await msg.edit_media(
          media=InputMediaPhoto(
              media=banner, caption=caption, parse_mode="HTML"
          ),
          reply_markup=kb,
      )
      return
    except Exception:
      pass

  if with_intro_sticker:
    await play_sticker_animation(
        update, context, sticker_key="welcome", hold_seconds=1.1, auto_delete=True
    )

  await update.effective_message.reply_photo(
      photo=banner,
      caption=caption,
      parse_mode="HTML",
      reply_markup=kb,
  )


async def run_sticker_animated_lookup(
    update: Update, context: ContextTypes.DEFAULT_TYPE, phone: str
) -> None:
  user = update.effective_user
  chat = update.effective_chat
  target_msg = update.effective_message
  norm_phone = normalize_phone_for_url(phone)

  scan_sticker = await play_sticker_animation(
      update, context, sticker_key="scan", hold_seconds=0.0, auto_delete=False
  )

  status_msg = await target_msg.reply_photo(
      photo=get_banner_media("SCANNING TARGET", f"QUERY: {norm_phone}", "#38BDF8"),
      caption=(
          "╔════════════════════════╗\n"
          "   🛰 <b>MULTI-API SCAN ACTIVE...</b>\n"
          "╚════════════════════════╝\n\n"
          f"👤 <b>User:</b> {user.mention_html()}\n"
          f"🎯 <b>Target:</b> <code>{norm_phone}</code>\n"
          "⏳ <code>[▰▱▱▱▱] 20%</code> • Trying API Chain..."
      ),
      parse_mode="HTML",
  )

  frames = [
      (
          "⏳ <code>[▰▰▱▱▱] 50%</code> • Failover Checking Providers...",
          "CHAIN ROUTING",
      ),
      (
          "⏳ <code>[▰▰▰▰▱] 85%</code> • Normalizing Target JSON...",
          "SCHEMA BUILD",
      ),
      (
          "✅ <code>[▰▰▰▰▰] 100%</code> • Scan Completed!",
          "SCAN COMPLETE",
      ),
  ]

  lookup_task = asyncio.create_task(lookup_phone_with_failover(norm_phone))

  for frame_text, sub_tag in frames:
    await asyncio.sleep(0.45)
    try:
      await status_msg.edit_caption(
          caption=(
              "╔════════════════════════╗\n"
              f"   ⚡ <b>{sub_tag}</b>\n"
              "╚════════════════════════╝\n\n"
              f"👤 <b>User:</b> {user.mention_html()}\n"
              f"🎯 <b>Target:</b> <code>{norm_phone}</code>\n"
              f"{frame_text}"
          ),
          parse_mode="HTML",
      )
    except Exception:
      pass

  result, meta = await lookup_task

  if scan_sticker:
    try:
      await scan_sticker.delete()
    except Exception:
      pass

  outcome_sticker = "success" if result["status"] else "error"
  await play_sticker_animation(
      update, context, sticker_key=outcome_sticker, hold_seconds=0.9, auto_delete=True
  )

  LAST_RESULTS[user.id] = result
  DB["total_lookups"] = DB.get("total_lookups", 0) + 1
  save_db(DB)

  USER_HISTORY.setdefault(user.id, []).append({
      "phone": result["data"]["phone"],
      "country": result["data"]["country"],
      "time": datetime.now(timezone.utc).strftime("%H:%M UTC"),
  })

  d = result["data"]
  raw_json = json.dumps(result, indent=4, ensure_ascii=False)
  accent_color = "#10B981" if result["status"] else "#EF4444"
  header_badge = (
      "✅ <b>LOOKUP COMPLETED</b>"
      if result["status"]
      else "⚠️ <b>NO DATA / LIMIT REACHED</b>"
  )

  final_caption = (
      "╔════════════════════════╗\n"
      f"   {header_badge}\n"
      "╚════════════════════════╝\n\n"
      f"👤 <b>By:</b> {user.mention_html()}\n"
      f"🔌 <b>API Used:</b> <code>{meta.get('used_api', 'None')}</code>\n"
      f"◈ <b>Status:</b> <code>{result['status']}</code>\n"
      f"◈ <b>Phone:</b> <code>{d['phone']}</code>\n"
      f"◈ <b>Country:</b> <code>{d['country'] or 'N/A'}</code>\n"
      f"◈ <b>Location / Carrier:</b> <code>{d['address'].strip() or 'N/A'}</code>\n\n"
      f"<b>JSON Output:</b>\n<pre>{raw_json}</pre>\n"
      f"👑 <b>Owner:</b> <code>{OWNER_USERNAME}</code>"
  )

  final_media = (
      d["avatar"].strip()
      if d["avatar"].strip()
      else get_banner_media(
          "LOOKUP RESULT", f"TARGET: {norm_phone}", accent_color
      )
  )

  try:
    await status_msg.edit_media(
        media=InputMediaPhoto(
            media=final_media, caption=final_caption, parse_mode="HTML"
        ),
        reply_markup=build_slide_keyboard("info", phone=norm_phone),
    )
  except Exception:
    await status_msg.edit_caption(
        caption=final_caption,
        parse_mode="HTML",
        reply_markup=build_slide_keyboard("info", phone=norm_phone),
    )

  if LOG_CHAT_ID:
    try:
      chat_title = chat.title or "Private DM"
      await context.bot.send_message(
          chat_id=LOG_CHAT_ID,
          text=(
              "📡 <b>GC OSINT Failover Log</b>\n"
              f"• <b>Chat:</b> <code>{chat_title}</code> (<code>{chat.id}</code>)\n"
              f"• <b>User:</b> {user.mention_html()} (<code>{user.id}</code>)\n"
              f"• <b>Target:</b> <code>{norm_phone}</code>\n"
              f"• <b>API Used:</b> <code>{meta.get('used_api')}</code>\n"
              f"• <b>Chain:</b> <code>{', '.join(meta.get('attempts', [])) or 'N/A'}</code>"
          ),
          parse_mode="HTML",
      )
    except Exception:
      pass


# ----------------------------------------------------------
# 🎮 PUBLIC GC OSINT COMMANDS
# ----------------------------------------------------------
async def start_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
  if not await check_gc_access(update):
    return
  await send_or_slide_banner(
      update, context, "home", edit_existing=False, with_intro_sticker=True
  )


async def info_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
  if not await check_gc_access(update):
    return
  if not context.args:
    context.user_data["awaiting_phone"] = True
    await send_or_slide_banner(update, context, "info", edit_existing=False)
    return
  phone = " ".join(context.args).strip()
  await run_sticker_animated_lookup(update, context, phone)


async def check_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
  if not await check_gc_access(update):
    return
  if not context.args:
    await update.effective_message.reply_text(
        "⚠️ Usage: <code>/check +12069220880</code>", parse_mode="HTML"
    )
    return
  phone = normalize_phone_for_url(context.args[0])
  await play_sticker_animation(update, context, "scan", hold_seconds=0.8)
  res, meta = await lookup_phone_with_failover(phone)
  raw = meta.get("raw", {})
  await update.effective_message.reply_text(
      f"🔎 <b>Quick Validation Check</b>\n"
      f"• <b>API Used:</b> <code>{meta.get('used_api')}</code>\n"
      f"• <b>Number:</b> <code>{res['data']['phone']}</code>\n"
      f"• <b>Valid/Status:</b> <code>{res['status']}</code>\n"
      f"• <b>Country:</b> <code>{res['data']['country'] or 'N/A'}</code>\n"
      f"• <b>Line Type:</b> <code>{raw.get('line_type', 'N/A')}</code>",
      parse_mode="HTML",
  )


async def carrier_cmd(
    update: Update, context: ContextTypes.DEFAULT_TYPE
) -> None:
  if not await check_gc_access(update):
    return
  if not context.args:
    await send_or_slide_banner(update, context, "carrier", edit_existing=False)
    return
  phone = normalize_phone_for_url(context.args[0])
  await play_sticker_animation(update, context, "scan", hold_seconds=0.8)
  res, meta = await lookup_phone_with_failover(phone)
  raw = meta.get("raw", {})
  await update.effective_message.reply_text(
      f"📡 <b>Carrier & Telecom Telemetry</b>\n"
      f"• <b>API Used:</b> <code>{meta.get('used_api')}</code>\n"
      f"• <b>Number:</b> <code>{res['data']['phone']}</code>\n"
      f"• <b>Country:</b> <code>{raw.get('country_name', res['data']['country'] or 'N/A')}</code>\n"
      f"• <b>Prefix:</b> <code>{raw.get('country_prefix', 'N/A')}</code>\n"
      f"• <b>Location:</b> <code>{raw.get('location') or 'N/A'}</code>\n"
      f"• <b>Carrier:</b> <code>{raw.get('carrier') or 'N/A'}</code>\n"
      f"• <b>Line Type:</b> <code>{raw.get('line_type') or 'N/A'}</code>",
      parse_mode="HTML",
  )


async def bulk_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
  if not await check_gc_access(update):
    return
  if not context.args:
    await update.effective_message.reply_text(
        "⚠️ Usage (Max 5 numbers): <code>/bulk +12069220880, +919876543210</code>",
        parse_mode="HTML",
    )
    return

  raw_joined = " ".join(context.args)
  numbers = [
      n.strip() for n in raw_joined.replace("\n", ",").split(",") if n.strip()
  ][:5]

  await play_sticker_animation(update, context, "scan", hold_seconds=1.0)
  tasks = [lookup_phone_with_failover(num) for num in numbers]
  results = await asyncio.gather(*tasks)

  DB["total_lookups"] = DB.get("total_lookups", 0) + len(results)
  save_db(DB)

  lines = ["📦 <b>BULK MULTI-API OSINT REPORT</b>\n"]
  for idx, (res, meta) in enumerate(results, start=1):
    d = res["data"]
    lines.append(
        f"<b>{idx}.</b> <code>{d['phone']}</code> | "
        f"Status: <code>{res['status']}</code> | "
        f"Country: <code>{d['country'] or 'N/A'}</code> | "
        f"API: <code>{meta.get('used_api')}</code>"
    )
  lines.append(f"\n👑 <i>Owner: {OWNER_USERNAME}</i>")
  await update.effective_message.reply_text("\n".join(lines), parse_mode="HTML")


async def format_cmd(
    update: Update, context: ContextTypes.DEFAULT_TYPE
) -> None:
  if not await check_gc_access(update):
    return
  await send_or_slide_banner(update, context, "format", edit_existing=False)


async def history_cmd(
    update: Update, context: ContextTypes.DEFAULT_TYPE
) -> None:
  if not await check_gc_access(update):
    return
  await send_or_slide_banner(update, context, "history", edit_existing=False)


async def status_cmd(
    update: Update, context: ContextTypes.DEFAULT_TYPE
) -> None:
  if not await check_gc_access(update):
    return
  await send_or_slide_banner(update, context, "status", edit_existing=False)


async def help_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
  if not await check_gc_access(update):
    return
  await send_or_slide_banner(update, context, "help", edit_existing=False)


async def myid_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
  if not await check_gc_access(update):
    return
  user = update.effective_user
  chat = update.effective_chat
  role = (
      "👑 OWNER"
      if is_owner(user.id)
      else ("🛡️ SUDO" if is_sudo(user.id) else "👤 GC MEMBER")
  )
  await update.effective_message.reply_text(
      f"🪪 <b>Identity Card</b>\n"
      f"• <b>Name:</b> {user.mention_html()}\n"
      f"• <b>User ID:</b> <code>{user.id}</code>\n"
      f"• <b>Chat ID:</b> <code>{chat.id}</code>\n"
      f"• <b>Role:</b> <code>{role}</code>",
      parse_mode="HTML",
  )


async def ping_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
  if not await check_gc_access(update):
    return
  t0 = time.perf_counter()
  msg = await update.effective_message.reply_text("🏓 Pinging...")
  latency_ms = int((time.perf_counter() - t0) * 1000)
  await msg.edit_text(
      f"🏓 <b>Pong!</b>\n• <b>Bot Latency:</b> <code>{latency_ms} ms</code>\n• <b>Uptime:</b> <code>{format_uptime()}</code>",
      parse_mode="HTML",
  )


# ----------------------------------------------------------
# 🛡️ OWNER-ONLY BOT MANAGEMENT COMMANDS
# ----------------------------------------------------------
def extract_target_id(
    update: Update, context: ContextTypes.DEFAULT_TYPE
) -> int | None:
  msg = update.effective_message
  if msg and msg.reply_to_message and msg.reply_to_message.from_user:
    return msg.reply_to_message.from_user.id
  if context.args and context.args[0].strip().lstrip("-").isdigit():
    return int(context.args[0].strip())
  return None


async def apilist_cmd(
    update: Update, context: ContextTypes.DEFAULT_TYPE
) -> None:
  if not await owner_guard(update):
    return
  now = time.time()
  lines = ["🔗 <b>MULTI-API FAILOVER CHAIN STATUS</b>\n"]
  for i, p in enumerate(API_PROVIDERS, start=1):
    pname = p["name"]
    st = API_RUNTIME_STATS.get(pname, {})
    cd_rem = max(0, int(st.get("cooldown_until", 0) - now))
    state = (
        "🔴 DISABLED"
        if not p.get("enabled")
        else (f"⏸ COOLDOWN ({cd_rem}s)" if cd_rem > 0 else "🟢 READY")
    )
    lines.append(
        f"<b>{i}. {pname}</b> [{state}]\n"
        f"   OK: <code>{st.get('ok', 0)}</code> | Fail: <code>{st.get('fail', 0)}</code> | LimitHits: <code>{st.get('limit_hits', 0)}</code>\n"
        f"   LastErr: <code>{st.get('last_error') or 'None'}</code>"
    )
  await update.effective_message.reply_text("\n".join(lines), parse_mode="HTML")


async def resetapi_cmd(
    update: Update, context: ContextTypes.DEFAULT_TYPE
) -> None:
  if not await owner_guard(update):
    return
  for st in API_RUNTIME_STATS.values():
    st["cooldown_until"] = 0.0
    st["last_error"] = ""
  await update.effective_message.reply_text(
      "🔄 Sabhi APIs ka cooldown aur error state reset kar diya gaya hai."
  )


async def addsudo_cmd(
    update: Update, context: ContextTypes.DEFAULT_TYPE
) -> None:
  if not await owner_guard(update):
    return
  tid = extract_target_id(update, context)
  if not tid:
    await update.effective_message.reply_text(
        "⚠️ Usage: <code>/addsudo 123456789</code> ya user ke message par reply karein.",
        parse_mode="HTML",
    )
    return
  if tid not in DB["sudo_users"]:
    DB["sudo_users"].append(tid)
    save_db(DB)
  await update.effective_message.reply_text(
      f"✅ User <code>{tid}</code> ko Sudo list mein add kar diya gaya hai.",
      parse_mode="HTML",
  )


async def rmsudo_cmd(
    update: Update, context: ContextTypes.DEFAULT_TYPE
) -> None:
  if not await owner_guard(update):
    return
  tid = extract_target_id(update, context)
  if not tid or tid == OWNER_ID:
    await update.effective_message.reply_text(
        "⚠️ Valid non-owner User ID dein.", parse_mode="HTML"
    )
    return
  if tid in DB["sudo_users"]:
    DB["sudo_users"].remove(tid)
    save_db(DB)
  await update.effective_message.reply_text(
      f"🗑️ User <code>{tid}</code> ko Sudo list se remove kar diya gaya hai.",
      parse_mode="HTML",
  )


async def sudolist_cmd(
    update: Update, context: ContextTypes.DEFAULT_TYPE
) -> None:
  if not await owner_guard(update):
    return
  lines = "\n".join(
      f"• <code>{uid}</code> {'👑 (OWNER)' if uid == OWNER_ID else '🛡️ (SUDO)'}"
      for uid in sorted(set(DB["sudo_users"]))
  )
  await update.effective_message.reply_text(
      f"🛡️ <b>Authorized Sudo Users:</b>\n\n{lines}", parse_mode="HTML"
  )


async def ban_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
  if not await owner_guard(update):
    return
  tid = extract_target_id(update, context)
  if not tid or tid == OWNER_ID:
    await update.effective_message.reply_text(
        "⚠️ Valid non-owner User ID ya reply dein.", parse_mode="HTML"
    )
    return
  if tid not in DB["banned_users"]:
    DB["banned_users"].append(tid)
    save_db(DB)
  await update.effective_message.reply_text(
      f"🚫 User <code>{tid}</code> ko OSINT bot use karne se ban kar diya gaya hai.",
      parse_mode="HTML",
  )


async def unban_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
  if not await owner_guard(update):
    return
  tid = extract_target_id(update, context)
  if not tid:
    await update.effective_message.reply_text(
        "⚠️ Usage: <code>/unban 123456789</code> ya reply karein.",
        parse_mode="HTML",
    )
    return
  if tid in DB["banned_users"]:
    DB["banned_users"].remove(tid)
    save_db(DB)
  await update.effective_message.reply_text(
      f"✅ User <code>{tid}</code> ka ban hata diya gaya hai.",
      parse_mode="HTML",
  )


async def banlist_cmd(
    update: Update, context: ContextTypes.DEFAULT_TYPE
) -> None:
  if not await owner_guard(update):
    return
  banned = DB.get("banned_users", [])
  text = (
      "\n".join(f"• <code>{uid}</code>" for uid in banned)
      if banned
      else "<i>Koi user banned nahi hai.</i>"
  )
  await update.effective_message.reply_text(
      f"🚫 <b>Banned Users List:</b>\n\n{text}", parse_mode="HTML"
  )


async def setsticker_cmd(
    update: Update, context: ContextTypes.DEFAULT_TYPE
) -> None:
  if not await owner_guard(update):
    return
  msg = update.effective_message
  valid_slots = ("welcome", "scan", "success", "error")
  slot = context.args[0].lower().strip() if context.args else ""

  if (
      slot not in valid_slots
      or not msg.reply_to_message
      or not msg.reply_to_message.sticker
  ):
    await msg.reply_text(
        "🎭 <b>Custom Sticker Set Karein:</b>\n"
        "Kisi bhi animated sticker par reply karke likhein:\n"
        "• <code>/setsticker welcome</code>\n"
        "• <code>/setsticker scan</code>\n"
        "• <code>/setsticker success</code>\n"
        "• <code>/setsticker error</code>",
        parse_mode="HTML",
    )
    return

  file_id = msg.reply_to_message.sticker.file_id
  DB["stickers"][slot] = file_id
  save_db(DB)
  await msg.reply_text(
      f"✅ Sticker slot <code>{slot}</code> updated!\n<code>{file_id}</code>",
      parse_mode="HTML",
  )


async def gclock_cmd(
    update: Update, context: ContextTypes.DEFAULT_TYPE
) -> None:
  if not await owner_guard(update):
    return
  DB["gc_locked"] = True
  save_db(DB)
  await update.effective_message.reply_text(
      "🔒 <b>GC Lock Enabled:</b> Ab sirf Owner aur Sudo users bot use kar payenge.",
      parse_mode="HTML",
  )


async def gcunlock_cmd(
    update: Update, context: ContextTypes.DEFAULT_TYPE
) -> None:
  if not await owner_guard(update):
    return
  DB["gc_locked"] = False
  save_db(DB)
  await update.effective_message.reply_text(
      "🔓 <b>GC Unlocked:</b> Ab sabhi GC members OSINT commands use kar sakte hain.",
      parse_mode="HTML",
  )


async def gcstats_cmd(
    update: Update, context: ContextTypes.DEFAULT_TYPE
) -> None:
  if not await owner_guard(update):
    return
  await update.effective_message.reply_text(
      "📊 <b>W0LF0WN GC OSINT Analytics</b>\n\n"
      f"• <b>Uptime:</b> <code>{format_uptime()}</code>\n"
      f"• <b>Total Lookups:</b> <code>{DB.get('total_lookups', 0)}</code>\n"
      f"• <b>Registered Users:</b> <code>{len(DB.get('known_users', []))}</code>\n"
      f"• <b>Active Chats/GCs:</b> <code>{len(DB.get('known_chats', []))}</code>\n"
      f"• <b>Sudo Count:</b> <code>{len(DB.get('sudo_users', []))}</code>\n"
      f"• <b>Banned Count:</b> <code>{len(DB.get('banned_users', []))}</code>\n"
      f"• <b>GC Locked:</b> <code>{DB.get('gc_locked', False)}</code>",
      parse_mode="HTML",
  )


async def broadcast_cmd(
    update: Update, context: ContextTypes.DEFAULT_TYPE
) -> None:
  if not await owner_guard(update):
    return
  msg = update.effective_message
  text_to_send = " ".join(context.args).strip()

  if not text_to_send and not msg.reply_to_message:
    await msg.reply_text(
        "⚠️ Usage: <code>/broadcast Hello GC!</code> ya kisi message par reply karke <code>/broadcast</code> likhein.",
        parse_mode="HTML",
    )
    return

  targets = set(DB.get("known_chats", []) + DB.get("known_users", []))
  sent_ok = 0
  sent_fail = 0

  progress = await msg.reply_text(
      f"📣 Broadcasting to {len(targets)} targets..."
  )
  for chat_id in targets:
    try:
      if msg.reply_to_message:
        await msg.reply_to_message.copy(chat_id=chat_id)
      else:
        await context.bot.send_message(
            chat_id=chat_id,
            text=f"📣 <b>Announcement ({OWNER_USERNAME})</b>\n\n{text_to_send}",
            parse_mode="HTML",
        )
      sent_ok += 1
      await asyncio.sleep(0.05)
    except Exception:
      sent_fail += 1

  await progress.edit_text(
      f"✅ <b>Broadcast Complete</b>\n• Delivered: <code>{sent_ok}</code>\n• Failed: <code>{sent_fail}</code>",
      parse_mode="HTML",
  )


async def clearhistory_cmd(
    update: Update, context: ContextTypes.DEFAULT_TYPE
) -> None:
  if not await owner_guard(update):
    return
  USER_HISTORY.clear()
  LAST_RESULTS.clear()
  await update.effective_message.reply_text(
      "🧹 Local session history aur result cache clear kar diya gaya hai."
  )


# ----------------------------------------------------------
# 🎛️ CALLBACK ROUTER & PLAIN PHONE MESSAGE HANDLER
# ----------------------------------------------------------
async def callback_router(
    update: Update, context: ContextTypes.DEFAULT_TYPE
) -> None:
  if not await check_gc_access(update):
    return

  query = update.callback_query
  data = query.data or ""

  if data == "noop":
    await query.answer("Slide Position")
    return

  if data.startswith("slide:"):
    target_slide = data.split(":", 1)[1]
    if target_slide == "owner" and not is_owner(update.effective_user.id):
      await query.answer("🔒 Owner-only admin panel!", show_alert=True)
      return
    await query.answer(f"Slide → {target_slide.upper()}")
    if target_slide == "info":
      context.user_data["awaiting_phone"] = True
    await send_or_slide_banner(update, context, target_slide, edit_existing=True)
    return

  if data.startswith("run:"):
    phone = data.split(":", 1)[1]
    await query.answer(f"Scanning {phone}...")
    await run_sticker_animated_lookup(update, context, phone)
    return


async def text_input_handler(
    update: Update, context: ContextTypes.DEFAULT_TYPE
) -> None:
  if not await check_gc_access(update):
    return

  msg_text = (update.effective_message.text or "").strip()
  if not msg_text:
    return

  cleaned = msg_text.replace(" ", "").replace("-", "")
  is_explicit_phone = cleaned.startswith("+") and cleaned[1:].isdigit()

  if context.user_data.get("awaiting_phone") or is_explicit_phone:
    context.user_data["awaiting_phone"] = False
    await run_sticker_animated_lookup(update, context, msg_text)


# ----------------------------------------------------------
# 🚀 BOOTSTRAP
# ----------------------------------------------------------
def main() -> None:
  app = ApplicationBuilder().token(BOT_TOKEN).build()

  # Public GC OSINT & Utility Commands
  app.add_handler(CommandHandler("start", start_cmd))
  app.add_handler(CommandHandler("info", info_cmd))
  app.add_handler(CommandHandler("check", check_cmd))
  app.add_handler(CommandHandler("carrier", carrier_cmd))
  app.add_handler(CommandHandler("bulk", bulk_cmd))
  app.add_handler(CommandHandler("format", format_cmd))
  app.add_handler(CommandHandler("history", history_cmd))
  app.add_handler(CommandHandler("status", status_cmd))
  app.add_handler(CommandHandler("help", help_cmd))
  app.add_handler(CommandHandler("myid", myid_cmd))
  app.add_handler(CommandHandler("ping", ping_cmd))

  # Owner-Only Bot Management & Multi-API Commands
  app.add_handler(CommandHandler("apilist", apilist_cmd))
  app.add_handler(CommandHandler("resetapi", resetapi_cmd))
  app.add_handler(CommandHandler("addsudo", addsudo_cmd))
  app.add_handler(CommandHandler("rmsudo", rmsudo_cmd))
  app.add_handler(CommandHandler("sudolist", sudolist_cmd))
  app.add_handler(CommandHandler("ban", ban_cmd))
  app.add_handler(CommandHandler("unban", unban_cmd))
  app.add_handler(CommandHandler("banlist", banlist_cmd))
  app.add_handler(CommandHandler("setsticker", setsticker_cmd))
  app.add_handler(CommandHandler("gclock", gclock_cmd))
  app.add_handler(CommandHandler("gcunlock", gcunlock_cmd))
  app.add_handler(CommandHandler("gcstats", gcstats_cmd))
  app.add_handler(CommandHandler("broadcast", broadcast_cmd))
  app.add_handler(CommandHandler("clearhistory", clearhistory_cmd))

  app.add_handler(CallbackQueryHandler(callback_router))
  app.add_handler(
      MessageHandler(filters.TEXT & ~filters.COMMAND, text_input_handler)
  )

  print(
      f"W0LF0WN Multi-API GC OSINT Bot Online | Owner: {OWNER_ID} ({OWNER_USERNAME})"
  )
  app.run_polling()


if __name__ == "__main__":
  main()
