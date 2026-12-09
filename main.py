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

MP3_CHANNEL = -1006098116015
MP4_CHANNEL = -1005821854292

API_ID = 30739551
API_HASH = "275fc5794aa002123b405b27aa74afbe"
STRING_SESSION = "1AZWarzcBuwtWDx6DHgtjIrpCXgYAEvIG46g4zr2qjsNIV51aeOuVL5iNd4ImS6Vrsyk9Oi3hwGcJ5GL1RPpxibVWtP4qneqrg2vtD1PQ9dPIDi06HedzJ5LJ_k5tBgQs6mHspkT3NkeFOz7F9VT2u86vFPyJtaF60z37x-IKGc7TPjMDZHD9O9bxQKvScl3IrnFAa2aLU5fBL54Zur3euQgmCpofBx-tD0e1oMurDXpE4MUtta6iTU_WObLaTxPT3bDKxSndncTbzvqpaKZgYtGQTmJBY7m8V9lYjSrnHpp-Hu64Vy6jEVsNvItybGprkJhyhNZSdSY6CiQJa-ijbGGoNFllx7M="

API_KEYS = [
    "sparrow7od73GSArJumh8VV27l0bYmB",
    "sparrowR5mK4A4QlSDtTZIgYuatvXMM",
    "sparrow2g29p8YKSrbVsWCN6vvdSZkY",
    "sparrowdFpBPHyJPz3k7gqD49N30p4o",
    "sparrowKiSVHxY2M1ygAzOgEmjajKcd",
]
API_BASE = "https://apisparrow.site/download"
MONGODB_URI = "mongodb+srv://nikilsaxena843_db_user:3gF2wyT4IjsFt0cY@vipbot.puv6gfk.mongodb.net/?appName=vipbot"

if not os.path.exists("downloads"):
    os.makedirs("downloads")

client = None
uploaded_col = None
_request_key_index = 0
_request_key_lock = asyncio.Lock()


def extract_video_id(url):
    pattern = r"(?:v=|youtu\.be/|/embed/|/shorts/)([0-9A-Za-z_-]{11})"
    match = re.search(pattern, url)
    return match.group(1) if match else None


async def pick_key_for_request():
    global _request_key_index
    async with _request_key_lock:
        key = API_KEYS[_request_key_index % len(API_KEYS)]
        _request_key_index += 1
        return key


async def download_file_to_disk(url, filepath, api_key, file_type):
    api_url = f"{API_BASE}?url={url}&type={file_type}&api_key={api_key}"
    async with aiohttp.ClientSession() as session:
        async with session.get(api_url) as resp:
            if resp.status != 200:
                raise Exception(f"HTTP Error {resp.status}")

            content_type = resp.headers.get("Content-Type", "").lower()

            if "application/json" in content_type:
                data = await resp.json()
                dl_url = data.get("download_url") or data.get("link")
                if not dl_url:
                    raise Exception("API JSON mein download link nahi mila.")

                async with session.get(dl_url) as file_resp:
                    if file_resp.status != 200:
                        raise Exception(f"File Download Failed: {file_resp.status}")
                    with open(filepath, "wb") as f:
                        while True:
                            chunk = await file_resp.content.read(1024 * 1024)
                            if not chunk:
                                break
                            f.write(chunk)
            else:
                with open(filepath, "wb") as f:
                    while True:
                        chunk = await resp.content.read(1024 * 1024)
                        if not chunk:
                            break
                        f.write(chunk)


async def download_pair_same_key(url, audio_path, video_path):
    start_key = await pick_key_for_request()
    start_i = API_KEYS.index(start_key)
    order = API_KEYS[start_i:] + API_KEYS[:start_i]
    errors = []

    for key in order:
        for p in (audio_path, video_path):
            if os.path.exists(p):
                try:
                    os.remove(p)
                except Exception:
                    pass
        try:
            t0 = time.time()
            await download_file_to_disk(url, audio_path, key, "audio")
            t_audio = time.time() - t0
            mb_audio = os.path.getsize(audio_path) / (1024 * 1024)

            t1 = time.time()
            await download_file_to_disk(url, video_path, key, "video")
            t_video = time.time() - t1
            mb_video = os.path.getsize(video_path) / (1024 * 1024)

            return {
                "key": key,
                "audio_mb": mb_audio,
                "audio_t": t_audio,
                "video_mb": mb_video,
                "video_t": t_video,
            }
        except Exception as e:
            errors.append(str(e))
            for p in (audio_path, video_path):
                if os.path.exists(p):
                    try:
                        os.remove(p)
                    except Exception:
                        pass
            continue

    raise Exception("All keys failed: " + " | ".join(errors[:3]))


async def is_already_uploaded(video_id):
    if uploaded_col is None:
        return False
    doc = await uploaded_col.find_one({"video_id": video_id})
    return doc is not None


async def mark_uploaded(video_id, meta):
    if uploaded_col is None:
        return
    await uploaded_col.update_one(
        {"video_id": video_id},
        {
            "$set": {
                "video_id": video_id,
                "uploaded_at": time.time(),
                "key_used": meta.get("key_suffix"),
                "audio_mb": meta.get("audio_mb"),
                "video_mb": meta.get("video_mb"),
            }
        },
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
        "Mujhe YouTube ka koi bhi link bhejo. Main uska Audio aur Video download karke "
        "dono channels par upload kar dunga."
    )


async def handle_message(update: Update, context: ContextTypes.DEFAULT_TYPE):
    url = update.message.text.strip()
    video_id = extract_video_id(url)

    if not video_id:
        await update.message.reply_text("Invalid YouTube Link! Sahi link bhejein.")
        return

    status_msg = await update.message.reply_text(
        f"Processing started for ID: `{video_id}`...", parse_mode="Markdown"
    )

    try:
        if await is_already_uploaded(video_id):
            await status_msg.edit_text(
                f"Already uploaded earlier.\nVideo ID: `{video_id}`\n"
                "Duplicate download/upload skipped.",
                parse_mode="Markdown",
            )
            return
    except Exception:
        pass

    audio_path = f"downloads/{video_id}.m4a"
    video_path = f"downloads/{video_id}.mp4"

    try:
        info = await download_pair_same_key(url, audio_path, video_path)
        key = info["key"]

        await status_msg.edit_text("Uploading to MP3 Channel...")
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

        await status_msg.edit_text("Uploading to MP4 Channel...")
        t_v0 = time.time()
        await client.send_file(
            entity=MP4_CHANNEL,
            file=video_path,
            caption=f"`{video_id}`",
            parse_mode="markdown",
            force_document=False,
            supports_streaming=True,
        )
        t_v = time.time() - t_v0

        await mark_uploaded(
            video_id,
            {
                "key_suffix": key[-4:],
                "audio_mb": info["audio_mb"],
                "video_mb": info["video_mb"],
            },
        )

        if os.path.exists(audio_path):
            os.remove(audio_path)
        if os.path.exists(video_path):
            os.remove(video_path)

        await status_msg.edit_text(
            f"Success!\n\n"
            f"Video ID: `{video_id}`\n"
            f"Key: ...{key[-4:]} (same for audio+video)\n"
            f"Audio DL: {info['audio_mb']:.1f}MB / {info['audio_t']:.1f}s\n"
            f"Video DL: {info['video_mb']:.1f}MB / {info['video_t']:.1f}s\n"
            f"Audio UP: {t_a:.1f}s\n"
            f"Video UP: {t_v:.1f}s\n"
            f"Audio uploaded to MP3 Channel\n"
            f"Video uploaded to MP4 Channel",
            parse_mode="Markdown",
        )
    except Exception as e:
        if os.path.exists(audio_path):
            os.remove(audio_path)
        if os.path.exists(video_path):
            os.remove(video_path)
        await status_msg.edit_text(
            f"Error Occurred\n\nReason:\n`{e}`",
            parse_mode="Markdown",
        )


async def main():
    global client

    print("Connecting MongoDB...")
    try:
        await init_mongo()
    except Exception as e:
        print("MongoDB failed:", e)
        print("Running without duplicate protection")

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

    print("Bot is Running...")
    await asyncio.Event().wait()


if __name__ == "__main__":
    asyncio.run(main())
