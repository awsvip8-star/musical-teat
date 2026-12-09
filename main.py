import os
import re
import asyncio
import time
import aiohttp

from telethon import TelegramClient
from telethon.sessions import StringSession
from telegram import Update
from telegram.ext import Application, CommandHandler, MessageHandler, filters, ContextTypes

BOT_TOKEN = "9273527108:AAEsE8CUnJUdvwHBhQOIbT_-GDLjwnMD9Ew"
ADMIN_CHAT_ID = 7896737520

# ✅ Sirf MP3 Channel
MP3_CHANNEL = -1006098116015

API_ID = 30739551
API_HASH = "275fc5794aa002123b405b27aa74afbe"
STRING_SESSION = "1AZWarzcBuwtWDx6DHgtjIrpCXgYAEvIG46g4zr2qjsNIV51aeOuVL5iNd4ImS6Vrsyk9Oi3hwGcJ5GL1RPpxibVWtP4qneqrg2vtD1PQ9dPIDi06HedzJ5LJ_k5tBgQs6mHspkT3NkeFOz7F9VT2u86vFPyJtaF60z37x-IKGc7TPjMDZHD9O9bxQKvScl3IrnFAa2aLU5fBL54Zur3euQgmCpofBx-tD0e1oMurDXpE4MUtta6iTU_WObLaTxPT3bDKxSndncTbzvqpaKZgYtGQTmJBY7m8V9lYjSrnHpp-Hu64Vy6jEVsNvItybGprkJhyhNZSdSY6CiQJa-ijbGGoNFllx7M="

# ✅ NAYI FAST API
API_BASE = "https://api.shrutibots.in/download"
API_KEY = "ShrutiBotsEpvZq74aeatZJUTr5qmH"

MONGODB_URI = "mongodb+srv://nikilsaxena843_db_user:3gF2wyT4IjsFt0cY@vipbot.puv6gfk.mongodb.net/?appName=vipbot"

if not os.path.exists("downloads"):
    os.makedirs("downloads")

client = None
uploaded_col = None

def extract_video_id(url):
    pattern = r"(?:v=|youtu\.be/|/embed/|/shorts/)([0-9A-Za-z_-]{11})"
    match = re.search(pattern, url)
    return match.group(1) if match else None

async def download_file_to_disk(url, filepath):
    # API URL format
    api_url = f"{API_BASE}?url={url}&type=audio&api_key={API_KEY}"
    headers = {"User-Agent": "Mozilla/5.0"}
    
    async with aiohttp.ClientSession() as session:
        async with session.get(api_url, headers=headers, timeout=120) as resp:
            if resp.status != 200:
                raise Exception(f"API Error: HTTP {resp.status}")

            content_type = resp.headers.get("Content-Type", "").lower()

            # Agar API JSON de rahi hai (link ke sath)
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
                            chunk = await file_resp.content.read(2 * 1024 * 1024) # 2MB chunks (Fast)
                            if not chunk:
                                break
                            f.write(chunk)
            # Agar API direct file de rahi hai
            else:
                with open(filepath, "wb") as f:
                    while True:
                        chunk = await resp.content.read(2 * 1024 * 1024)
                        if not chunk:
                            break
                        f.write(chunk)

async def is_already_uploaded(video_id):
    if uploaded_col is None: return False
    doc = await uploaded_col.find_one({"video_id": video_id})
    return doc is not None

async def mark_uploaded(video_id, meta):
    if uploaded_col is None: return
    await uploaded_col.update_one(
        {"video_id": video_id},
        {"$set": {"video_id": video_id, "uploaded_at": time.time(), "audio_mb": meta.get("audio_mb")}},
        upsert=True,
    )

async def init_mongo():
    global uploaded_col
    from motor.motor_asyncio import AsyncIOMotorClient
    mongo = AsyncIOMotorClient(MONGODB_URI, serverSelectionTimeoutMS=20000)
    await mongo.admin.command("ping")
    db = mongo["VIP_SONG_STORAGE"]
    uploaded_col = db["uploaded_videos"]
    await uploaded_col.create_index("video_id", unique=True)
    print("MongoDB connected")

async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text(
        "Welcome!\n\n"
        "Mujhe YouTube ka koi bhi link bhejo. Main uska Audio download karke MP3 Channel par upload kar dunga."
    )

async def handle_message(update: Update, context: ContextTypes.DEFAULT_TYPE):
    url = update.message.text.strip()
    video_id = extract_video_id(url)

    if not video_id:
        await update.message.reply_text("Invalid YouTube Link! Sahi link bhejein.")
        return

    status_msg = await update.message.reply_text(f"Processing started for ID: `{video_id}`...", parse_mode="Markdown")

    try:
        if await is_already_uploaded(video_id):
            await status_msg.edit_text(
                f"Already uploaded earlier.\nVideo ID: `{video_id}`\nDuplicate download/upload skipped.",
                parse_mode="Markdown",
            )
            return
    except Exception:
        pass

    audio_path = f"downloads/{video_id}.m4a"

    try:
        await status_msg.edit_text(f"⬇️ Downloading Audio via Fast API...")
        
        t0 = time.time()
        await download_file_to_disk(url, audio_path)
        t_audio = time.time() - t0
        mb_audio = os.path.getsize(audio_path) / (1024 * 1024)

        await status_msg.edit_text("📤 Uploading to MP3 Channel...")
        t_a0 = time.time()
        await client.send_file(
            entity=MP3_CHANNEL,
            file=audio_path,
            caption=f"`{video_id}`",
            parse_mode="markdown",
            force_document=False,
            supports_streaming=True,
        )
        t_a = time.time() - t_a0

        await mark_uploaded(video_id, {"audio_mb": mb_audio})

        if os.path.exists(audio_path):
            os.remove(audio_path)

        await status_msg.edit_text(
            f"✅ Success!\n\n"
            f"🆔 Video ID: `{video_id}`\n"
            f"⚡ API: ShrutiBots (Fast)\n"
            f"Audio DL: {mb_audio:.1f}MB / {t_audio:.1f}s\n"
            f"Audio UP: {t_a:.1f}s\n"
            f"🎵 Audio uploaded to MP3 Channel",
            parse_mode="Markdown",
        )
    except Exception as e:
        if os.path.exists(audio_path):
            os.remove(audio_path)
        await status_msg.edit_text(f"❌ Error Occurred\n\nReason:\n`{e}`", parse_mode="Markdown")

async def main():
    global client

    print("Connecting MongoDB...")
    try:
        await init_mongo()
    except Exception as e:
        print("MongoDB failed:", e)

    print("Starting Assistant Account (Telethon)...")
    client = TelegramClient(StringSession(STRING_SESSION), API_ID, API_HASH)
    await client.connect()
    if not await client.is_user_authorized():
        print("Invalid String Session! Please check the session.")
        return
    print("Assistant Account Connected Successfully!")

    print("Starting Main Bot...")
    app = Application.builder().token(BOT_TOKEN).build()
    app.add_handler(CommandHandler("start", start))
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, handle_message))

    await app.initialize()
    await app.start()
    await app.updater.start_polling(drop_pending_updates=True)

    print("Bot is Running (New Fast API Mode)...")
    await asyncio.Event().wait()

if __name__ == "__main__":
    asyncio.run(main())