import os
import re
import asyncio
import time
import aiohttp

from telethon import TelegramClient
from telethon.sessions import StringSession
from telethon.errors import FloodWaitError, RPCError
from telegram import Update
from telegram.ext import Application, CommandHandler, MessageHandler, filters, ContextTypes

# ==========================================
# 🛠️ CONFIGURATION
# ==========================================
BOT_TOKEN = "9273527108:AAEsE8CUnJUdvwHBhQOIbT_-GDLjwnMD9Ew"
ADMIN_CHAT_ID = 7896737520

# ✅ Sirf MP3 Channel
MP3_CHANNEL = -1006098116015

API_ID = 30739551
API_HASH = "275fc5794aa002123b405b27aa74afbe"

# ✅ NAYA STRING SESSION
STRING_SESSION = "1AZWarzsBu7nmaw1ZSZcrM9xyj-pzUPry-SNYE3PuujZwt2DJgi1Mj3VCXemjr6NhcKm_uH8bbkxzhK-V6MNbExvijYGLxCJYyIX9KEaIw7fywIV_rWJa5-TVbfmPL256dWGbTECbyioQ93PE7cCHN7fmSWynfsjBtxgG7HCWXdC3EZdiO8OxjHfTbOOE4Cg8SQgWR2MtNQtDsfkX2G31scxBMt8mYTKaXItFF4zXjHuoYeX3H37Hd0q914cu6ImQH1yqgI1AEpRjsobQHlEosFA3GhluCyZL4ITtwmTBgy56OAfqsz4FxpT-VpvV5UR_8H3LoRqmmkWKnVY5ZpPLhH_CotG5CRI="

# ✅ NAYI FAST API
API_BASE = "https://api.shrutibots.in/download"

# ✅ DONO API KEYS YAHAN ADD KI HAIN
API_KEYS = [
    "ShrutiBotsEpvZq74aeatZJUTr5qmH",
    "ShrutiBotsvnbmPhokrTnecORc4gNh"
]

# ✅ API KEY INDEX (Fallback ke liye)
current_key_index = 0

MONGODB_URI = "mongodb+srv://nikilsaxena843_db_user:3gF2wyT4IjsFt0cY@vipbot.puv6gfk.mongodb.net/?appName=vipbot"

if not os.path.exists("downloads"):
    os.makedirs("downloads")

client = None
uploaded_col = None

# ==========================================
# 📥 QUEUE SYSTEM
# ==========================================
task_queue = asyncio.Queue()

def extract_video_id(url):
    pattern = r"(?:v=|youtu\.be/|/embed/|/shorts/)([0-9A-Za-z_-]{11})"
    match = re.search(pattern, url)
    return match.group(1) if match else None

# ==========================================
# 🔧 HELPER FUNCTIONS
# ==========================================
async def download_file_to_disk(url, filepath):
    global current_key_index
    
    # ✅ Fallback System: Dono keys try karega
    keys_to_try = [API_KEYS[current_key_index], API_KEYS[(current_key_index + 1) % len(API_KEYS)]]
    
    last_error = None
    for key in keys_to_try:
        api_url = f"{API_BASE}?url={url}&type=audio&api_key={key}"
        headers = {"User-Agent": "Mozilla/5.0"}
        
        try:
            async with aiohttp.ClientSession() as session:
                async with session.get(api_url, headers=headers, timeout=120) as resp:
                    if resp.status == 429 or resp.status == 403:
                        # Limit khatam, next key try karo
                        print(f"⚠️ Key limit reached ({key[-4:]}), trying next key...")
                        last_error = f"Limit reached for key ending {key[-4:]}"
                        continue
                    
                    if resp.status != 200:
                        raise Exception(f"API Error: HTTP {resp.status}")

                    content_type = resp.headers.get("Content-Type", "").lower()

                    if "application/json" in content_type:
                        data = await resp.json()
                        dl_url = data.get("download_url") or data.get("link") or data.get("url")
                        if not dl_url:
                            raise Exception("API se download link nahi mila.")
                        
                        async with session.get(dl_url, headers=headers) as file_resp:
                            if file_resp.status != 200:
                                raise Exception(f"File Download Failed: {file_resp.status}")
                            with open(filepath, "wb") as f:
                                while True:
                                    chunk = await file_resp.content.read(2 * 1024 * 1024)
                                    if not chunk: break
                                    f.write(chunk)
                    else:
                        with open(filepath, "wb") as f:
                            while True:
                                chunk = await resp.content.read(2 * 1024 * 1024)
                                if not chunk: break
                                f.write(chunk)
                    
                    # Success: Current key index ko update karo (Round Robin)
                    current_key_index = (current_key_index + 1) % len(API_KEYS)
                    return  # ✅ Success, exit function
                    
        except Exception as e:
            last_error = str(e)
            print(f"❌ Key {key[-4:]} failed: {e}")
            continue
    
    # Agar dono keys fail ho gayi
    raise Exception(f"Both API keys failed. Last error: {last_error}")

async def is_already_uploaded(video_id):
    if uploaded_col is None: return False
    try:
        doc = await uploaded_col.find_one({"video_id": video_id})
        return doc is not None
    except:
        return False

async def mark_uploaded(video_id, meta):
    if uploaded_col is None: return
    try:
        await uploaded_col.update_one(
            {"video_id": video_id},
            {"$set": {"video_id": video_id, "uploaded_at": time.time(), "audio_mb": meta.get("audio_mb")}},
            upsert=True,
        )
    except:
        pass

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
        print(f"⚠️ MongoDB Failed (Running without Duplicate Check): {e}")

# ==========================================
# ⚙️ BACKGROUND WORKER (Queue Processor)
# ==========================================
async def process_queue():
    print("⚙️ Queue Worker Started...")
    while True:
        try:
            update, context, url, video_id, status_msg = await task_queue.get()
            
            print(f"🔄 Processing: {video_id}")
            audio_path = f"downloads/{video_id}.m4a"
            
            try:
                # 1. Duplicate Check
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

                # 2. Download Status
                try:
                    await status_msg.edit_text(
                        f"⬇️ **DOWNLOADING...**\n\n"
                        f"🆔 **ID:** `{video_id}`\n"
                        f"⏳ Kripya pratiksha karein...", 
                        parse_mode="Markdown"
                    )
                except: pass
                
                t0 = time.time()
                await download_file_to_disk(url, audio_path)
                t_dl = time.time() - t0
                mb_audio = os.path.getsize(audio_path) / (1024 * 1024)

                # 3. Upload Status
                try:
                    await status_msg.edit_text(
                        f"📤 **UPLOADING...**\n\n"
                        f"🆔 **ID:** `{video_id}`\n"
                        f"📦 **Size:** {mb_audio:.1f} MB", 
                        parse_mode="Markdown"
                    )
                except: pass
                
                t1 = time.time()
                
                # ✅ RECONNECT & FLOOD WAIT HANDLER
                retries = 3
                while retries > 0:
                    try:
                        if not client.is_connected():
                            print("🔄 Reconnecting to Telegram...")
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
                        break # Success, exit loop
                    except FloodWaitError as e:
                        print(f"FloodWait: Waiting for {e.seconds}s")
                        await asyncio.sleep(e.seconds + 2)
                    except Exception as e:
                        print(f"Upload Error: {e}. Retries left: {retries-1}")
                        retries -= 1
                        if retries == 0:
                            raise e
                        await asyncio.sleep(3)
                
                t_up = time.time() - t1

                # 4. Mark in DB
                await mark_uploaded(video_id, {"audio_mb": mb_audio})

                # 5. Premium Success Message
                try:
                    await status_msg.edit_text(
                        f"✅ **SUCCESSFULLY UPLOADED!**\n\n"
                        f"🆔 **Video ID:** `{video_id}`\n"
                        f"📦 **Size:** {mb_audio:.1f} MB\n"
                        f"⚡ **DL Speed:** {t_dl:.1f}s\n"
                        f"📤 **UP Speed:** {t_up:.1f}s\n\n"
                        f"🎵 **Audio channel par upload ho gaya hai!**",
                        parse_mode="Markdown",
                    )
                except: pass

            except Exception as e:
                if os.path.exists(audio_path):
                    os.remove(audio_path)
                try:
                    await status_msg.edit_text(
                        f"❌ **FAILED!**\n\n"
                        f"🆔 **ID:** `{video_id}`\n"
                        f"⚠️ **Reason:**\n`{str(e)[:50]}`", 
                        parse_mode="Markdown"
                    )
                except: pass
            
            finally:
                if os.path.exists(audio_path):
                    os.remove(audio_path)
                task_queue.task_done()
                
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
    
    if not urls:
        urls = [text]

    valid_links_added = False
    added_count = 0

    for url in urls:
        video_id = extract_video_id(url)
        if not video_id:
            continue
            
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

    print("🚀 Bot is Running (Queue Mode Active)...")
    await asyncio.Event().wait()

if __name__ == "__main__":
    asyncio.run(main())