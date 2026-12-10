import os
import re
import asyncio
import time
import aiohttp
from datetime import datetime, timedelta

from telethon import TelegramClient
from telethon.sessions import StringSession
from telethon.errors import FloodWaitError
from telegram import Update
from telegram.ext import Application, CommandHandler, MessageHandler, filters, ContextTypes

# ==========================================
# 🛠️ CONFIGURATION
# ==========================================
BOT_TOKEN = "9273527108:AAEsE8CUnJUdvwHBhQOIbT_-GDLjwnMD9Ew"
ADMIN_CHAT_ID = 7896737520
MP3_CHANNEL = -1006098116015

API_ID = 30739551
API_HASH = "275fc5794aa002123b405b27aa74afbe"
STRING_SESSION = "1AZWarzsBu7nmaw1ZSZcrM9xyj-pzUPry-SNYE3PuujZwt2DJgi1Mj3VCXemjr6NhcKm_uH8bbkxzhK-V6MNbExvijYGLxCJYyIX9KEaIw7fywIV_rWJa5-TVbfmPL256dWGbTECbyioQ93PE7cCHN7fmSWynfsjBtxgG7HCWXdC3EZdiO8OxjHfTbOOE4Cg8SQgWR2MtNQtDsfkX2G31scxBMt8mYTKaXItFF4zXjHuoYeX3H37Hd0q914cu6ImQH1yqgI1AEpRjsobQHlEosFA3GhluCyZL4ITtwmTBgy56OAfqsz4FxpT-VpvV5UR_8H3LoRqmmkWKnVY5ZpPLhH_CotG5CRI="

# ✅ MAIN API (ShrutiBots)
MAIN_API_BASE = "https://api.shrutibots.in/download"
MAIN_API_KEYS = [
    "ShrutiBotsEpvZq74aeatZJUTr5qmH",  # Key 1
    "ShrutiBotsvnbmPhokrTnecORc4gNh"   # Key 2
]

# ✅ BACKUP API (Sparrow)
BACKUP_API_BASE = "https://apisparrow.site/download"
BACKUP_API_KEY = "sparrowKiSVHxY2M1ygAzOgEmjajKcd"

# API State Tracking
key1_failed = False
key2_failed = False
backup_active = False
reset_time = None

MONGODB_URI = "mongodb+srv://nikilsaxena843_db_user:3gF2wyT4IjsFt0cY@vipbot.puv6gfk.mongodb.net/?appName=vipbot"

if not os.path.exists("downloads"):
    os.makedirs("downloads")

client = None
uploaded_col = None
task_queue = asyncio.Queue()

# ==========================================
# 📥 HELPERS & MIDNIGHT RESET LOGIC
# ==========================================
def extract_video_id(url):
    pattern = r"(?:v=|youtu\.be/|/embed/|/shorts/)([0-9A-Za-z_-]{11})"
    match = re.search(pattern, url)
    return match.group(1) if match else None

def check_midnight_reset():
    """Midnight IST ke baad sab reset kar dega"""
    global key1_failed, key2_failed, backup_active, reset_time
    
    if not backup_active:
        return
        
    now_ist = datetime.utcnow() + timedelta(hours=5, minutes=30)
    if reset_time and now_ist >= reset_time:
        print("🌅 Midnight IST reached! Resetting all API limits...")
        key1_failed = False
        key2_failed = False
        backup_active = False
        reset_time = None
        print("✅ All APIs reset to Main Key 1")

def set_backup_mode():
    """Backup mode activate karta hai aur reset time set karta hai"""
    global backup_active, reset_time
    backup_active = True
    now_ist = datetime.utcnow() + timedelta(hours=5, minutes=30)
    reset_time = now_ist.replace(hour=0, minute=0, second=0, microsecond=0) + timedelta(days=1)
    print(f"🚨 Backup API Activated! Will reset at {reset_time.strftime('%Y-%m-%d %H:%M')} IST")

# ==========================================
# 🔧 DOWNLOADER (Strict Priority Order)
# ==========================================
async def download_file(url, filepath):
    global key1_failed, key2_failed, backup_active
    
    # Check midnight reset before anything
    check_midnight_reset()
    
    headers = {"User-Agent": "Mozilla/5.0"}
    last_error = "No API responded"
    
    # Build exact priority list based on current state
    keys_to_try = []
    
    if not key1_failed:
        keys_to_try.append(("Main Key 1", MAIN_API_BASE, MAIN_API_KEYS[0], 1))
    if not key2_failed:
        keys_to_try.append(("Main Key 2", MAIN_API_BASE, MAIN_API_KEYS[1], 2))
    if not backup_active or key1_failed and key2_failed:
        keys_to_try.append(("Backup API", BACKUP_API_BASE, BACKUP_API_KEY, 3))
    
    # Ensure Backup is always the last fallback if we haven't tried it yet
    if not any(k[3] == 3 for k in keys_to_try):
        keys_to_try.append(("Backup API", BACKUP_API_BASE, BACKUP_API_KEY, 3))

    for api_name, api_base, api_key, level in keys_to_try:
        api_url = f"{api_base}?url={url}&type=audio&api_key={api_key}"
        
        try:
            print(f"🔄 Trying {api_name}: ...{api_key[-4:]}")
            
            async with aiohttp.ClientSession() as session:
                async with session.get(api_url, headers=headers, timeout=120) as resp:
                    # Limit ya Auth error (Key dead)
                    if resp.status in [429, 403, 401]:
                        print(f"⚠️ {api_name} limit reached ({api_key[-4:]})")
                        last_error = f"{api_name} limit reached"
                        
                        if level == 1: key1_failed = True
                        elif level == 2: key2_failed = True
                        elif level == 3: backup_active = True
                        continue
                    
                    if resp.status != 200:
                        raise Exception(f"HTTP {resp.status}")

                    content_type = resp.headers.get("Content-Type", "").lower()

                    # JSON link handling
                    if "application/json" in content_type:
                        data = await resp.json()
                        dl_url = data.get("download_url") or data.get("link") or data.get("url")
                        if not dl_url:
                            raise Exception("Link nahi mila.")
                        
                        async with session.get(dl_url, headers=headers) as file_resp:
                            if file_resp.status != 200:
                                raise Exception(f"File Download Failed: {file_resp.status}")
                            with open(filepath, "wb") as f:
                                while True:
                                    chunk = await file_resp.content.read(2 * 1024 * 1024)
                                    if not chunk: break
                                    f.write(chunk)
                    else:
                        # Direct file
                        with open(filepath, "wb") as f:
                            while True:
                                chunk = await resp.content.read(2 * 1024 * 1024)
                                if not chunk: break
                                f.write(chunk)
                    
                    # ✅ Success
                    print(f"✅ Download Success via {api_name} ({api_key[-4:]})")
                    
                    # Agar Backup pe aagaye hain to backup mode set karo
                    if level == 3:
                        set_backup_mode()
                        
                    return {
                        "type": api_name,
                        "key_suffix": api_key[-4:],
                        "is_backup": level == 3
                    }
                    
        except Exception as e:
            last_error = str(e)
            print(f"❌ {api_name} Error: {e}")
            if level == 1: key1_failed = True
            elif level == 2: key2_failed = True
            continue
    
    # Agar yahan aaye matlab sab fail ho gaye
    # (Agar backup bhi fail hua toh backup mode set kardo taaki next time seedha wahi try ho)
    set_backup_mode()
    raise Exception(f"All APIs failed. Last: {last_error}")

# ==========================================
# 🗄️ MONGODB
# ==========================================
async def is_already_uploaded(video_id):
    if uploaded_col is None: return False
    try:
        doc = await uploaded_col.find_one({"video_id": video_id})
        return doc is not None
    except: return False

async def mark_uploaded(video_id, meta):
    if uploaded_col is None: return
    try:
        await uploaded_col.update_one(
            {"video_id": video_id},
            {"$set": {"video_id": video_id, "uploaded_at": time.time(), "audio_mb": meta.get("audio_mb")}},
            upsert=True,
        )
    except: pass

async def init_mongo():
    global uploaded_col
    from motor.motor_asyncio import AsyncIOMotorClient
    try:
        mongo = AsyncIOMotorClient(MONGODB_URI, serverSelectionTimeoutMS=5000)
        await mongo.admin.command("ping")
        db = mongo["VIP_SONG_STORAGE"]
        uploaded_col = db["uploaded_videos"]
        await uploaded_col.create_index("video_id", unique=True)
        print("✅ MongoDB Connected")
    except Exception as e:
        print(f"⚠️ MongoDB Failed: {e}")

# ==========================================
# ⚙️ QUEUE PROCESSOR
# ==========================================
async def process_queue():
    print("⚙️ Queue Worker Started...")
    while True:
        try:
            update, context, url, video_id, status_msg = await task_queue.get()
            print(f"\n🔄 Processing: {video_id}")
            audio_path = f"downloads/{video_id}.m4a"
            
            try:
                if await is_already_uploaded(video_id):
                    try:
                        await status_msg.edit_text(
                            f"⚠️ **ALREADY EXISTS**\n\n"
                            f"🆔 **ID:** `{video_id}`\n"
                            f"ℹ️ Ye gaana pehle hi upload ho chuka hai.", 
                            parse_mode="Markdown"
                        )
                    except: pass
                    task_queue.task_done()
                    continue

                # Download Status
                try:
                    await status_msg.edit_text(
                        f"⬇️ **DOWNLOADING...**\n\n"
                        f"🆔 **ID:** `{video_id}`\n"
                        f"⏳ Kripya pratiksha karein...", 
                        parse_mode="Markdown"
                    )
                except: pass
                
                t0 = time.time()
                api_info = await download_file(url, audio_path)
                t_dl = time.time() - t0
                mb_audio = os.path.getsize(audio_path) / (1024 * 1024)

                # Upload Status
                try:
                    await status_msg.edit_text(
                        f"📤 **UPLOADING...**\n\n"
                        f"🆔 **ID:** `{video_id}`\n"
                        f"📦 **Size:** {mb_audio:.1f} MB", 
                        parse_mode="Markdown"
                    )
                except: pass
                
                t1 = time.time()
                
                # Upload with Retries
                retries = 3
                while retries > 0:
                    try:
                        if not client.is_connected():
                            print("🔄 Reconnecting...")
                            await client.connect()
                            await asyncio.sleep(2)
                            
                        await client.send_file(
                            entity=MP3_CHANNEL,
                            file=audio_path,
                            caption=f"`{video_id}`",
                            parse_mode="markdown",
                            force_document=False,
                            supports_streaming=True,
                        )
                        break
                    except FloodWaitError as e:
                        print(f"FloodWait: {e.seconds}s")
                        await asyncio.sleep(e.seconds + 2)
                    except Exception as e:
                        print(f"Upload Error: {e}. Retries left: {retries-1}")
                        retries -= 1
                        if retries == 0: raise e
                        await asyncio.sleep(3)
                
                t_up = time.time() - t1

                await mark_uploaded(video_id, {"audio_mb": mb_audio})

                # ✅ Success Message with API Info
                api_icon = "⚡" if api_info["is_backup"] else "🔥"
                api_text = f"{api_icon} **API:** {api_info['type']} (`...{api_info['key_suffix']}`)"
                
                try:
                    await status_msg.edit_text(
                        f"✅ **SUCCESSFULLY UPLOADED!**\n\n"
                        f"🆔 **Video ID:** `{video_id}`\n"
                        f"📦 **Size:** {mb_audio:.1f} MB\n"
                        f"⚡ **DL Speed:** {t_dl:.1f}s\n"
                        f"📤 **UP Speed:** {t_up:.1f}s\n"
                        f"{api_text}\n\n"
                        f"🎵 **Audio channel par upload ho gaya hai!**",
                        parse_mode="Markdown",
                    )
                except: pass

            except Exception as e:
                print(f"❌ Final Failure: {e}")
                if os.path.exists(audio_path): os.remove(audio_path)
                try:
                    await status_msg.edit_text(
                        f"❌ **FAILED!**\n\n"
                        f"🆔 **ID:** `{video_id}`\n"
                        f"⚠️ **Reason:**\n`{str(e)[:60]}`", 
                        parse_mode="Markdown"
                    )
                except: pass
            
            finally:
                if os.path.exists(audio_path): os.remove(audio_path)
                task_queue.task_done()
                print("✅ Task Done. Waiting for next...\n")
                
        except asyncio.CancelledError:
            break
        except Exception as e:
            print(f"Queue Worker Error: {e}")
            await asyncio.sleep(1)

# ==========================================
# 🤖 BOT HANDLERS
# ==========================================
async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text(
        "👋 **Welcome to VIP Song Storage!**\n\n"
        "Mujhe YouTube ka koi bhi link bhejo, main uska Audio download karke MP3 Channel par upload kar dunga.\n\n"
        "💡 **Pro Tip:** Aap ek sath 10 links bhi bhej sakte ho, main ek-ek karke sabko line by line process karunga!",
        parse_mode="Markdown"
    )

async def handle_message(update: Update, context: ContextTypes.DEFAULT_TYPE):
    text = update.message.text.strip()
    urls = re.findall(r'https?://\S+', text)
    if not urls: urls = [text]

    valid_links_added = False
    added_count = 0

    for url in urls:
        video_id = extract_video_id(url)
        if not video_id: continue
            
        valid_links_added = True
        added_count += 1
        
        try:
            status_msg = await update.message.reply_text(
                f"⏳ **ADDED TO QUEUE**\n\n"
                f"🆔 **ID:** `{video_id}`\n"
                f"📍 **Queue Number:** #{added_count}\n"
                f"⏱️ Jald hi download shuru hoga...", 
                parse_mode="Markdown"
            )
            await task_queue.put((update, context, url, video_id, status_msg))
        except Exception as e:
            print(f"Error adding to queue: {e}")

    if not valid_links_added:
        await update.message.reply_text(
            "❌ **INVALID LINK!**\n\n"
            "Kripya YouTube ka sahi link bhejein.\n"
            "Example: `https://youtu.be/CEbB9kdu8ng`",
            parse_mode="Markdown"
        )

# ==========================================
# ▶️ MAIN RUNNER
# ==========================================
async def main():
    global client

    print("Connecting MongoDB...")
    await init_mongo()

    print("Starting Assistant Account (Telethon)...")
    client = TelegramClient(StringSession(STRING_SESSION), API_ID, API_HASH)
    await client.connect()
    if not await client.is_user_authorized():
        print("❌ Invalid String Session!")
        return
    print("✅ Assistant Account Connected!")

    asyncio.create_task(process_queue())

    print("Starting Main Bot...")
    app = Application.builder().token(BOT_TOKEN).build()
    app.add_handler(CommandHandler("start", start))
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, handle_message))

    await app.initialize()
    await app.start()
    await app.updater.start_polling(drop_pending_updates=True)

    print("🚀 Bot is Running (Strict Priority + Midnight Reset)...")
    await asyncio.Event().wait()

if __name__ == "__main__":
    asyncio.run(main())