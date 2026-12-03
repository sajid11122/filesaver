import os
import html
import asyncio
import datetime
import aiohttp
import discord
from aiohttp import web
from discord.ext import commands
from dotenv import load_dotenv

load_dotenv()

DISCORD_TOKEN = os.getenv("DISCORD_BOT_TOKEN")
TELEGRAM_TOKEN = os.getenv("TELEGRAM_BOT_TOKEN")
TELEGRAM_CHAT_ID = os.getenv("TELEGRAM_CHAT_ID")
TELEGRAM_ARCHIVER_ENABLED = os.getenv("TELEGRAM_ARCHIVER_ENABLED", "true").strip().lower() in {
    "1", "true", "yes", "on"
}

TEMP_DIR = "temp_backups"
os.makedirs(TEMP_DIR, exist_ok=True)
LOG_FILE_NAME = "Discord_Master_Chat_Log.txt"

intents = discord.Intents.default()
intents.message_content = True
intents.voice_states = True
intents.guilds = True
intents.members = True


class ArchiverBot(commands.Bot):
    def __init__(self):
        super().__init__(command_prefix="!", intents=intents)
        self.last_master_log_message_id = None
        self.voice_logging_enabled = True
        self.telegram_lock = asyncio.Lock()
        self.http_session: aiohttp.ClientSession | None = None
        self.web_runner: web.AppRunner | None = None

    @staticmethod
    def telegram_configured() -> bool:
        return bool(TELEGRAM_ARCHIVER_ENABLED and TELEGRAM_TOKEN and TELEGRAM_CHAT_ID)

    async def get_session(self) -> aiohttp.ClientSession:
        if self.http_session is None or self.http_session.closed:
            self.http_session = aiohttp.ClientSession()
        return self.http_session

    async def health_check(self, request: web.Request) -> web.Response:
        return web.Response(text="OK", status=200)

    async def start_web_server(self):
        port = int(os.environ.get("PORT", 10000))
        app = web.Application()
        app.router.add_get("/", self.health_check)
        app.router.add_get("/health", self.health_check)

        runner = web.AppRunner(app)
        await runner.setup()
        site = web.TCPSite(runner, "0.0.0.0", port)
        await site.start()
        self.web_runner = runner
        print(f"[Web Server] Listening on 0.0.0.0:{port}")

    async def send_telegram_message(self, text: str):
        if not self.telegram_configured():
            return
        url = f"https://api.telegram.org/bot{TELEGRAM_TOKEN}/sendMessage"
        timeout = aiohttp.ClientTimeout(total=15)
        session = await self.get_session()

        for _ in range(3):
            try:
                async with session.post(
                    url,
                    data={
                        "chat_id": str(TELEGRAM_CHAT_ID),
                        "text": text[:4096],
                        "parse_mode": "HTML",
                    },
                    timeout=timeout,
                ) as resp:
                    if resp.status == 200:
                        return
                    if resp.status == 429:
                        data = await resp.json(content_type=None)
                        await asyncio.sleep(float(data.get("parameters", {}).get("retry_after", 5)))
                    else:
                        print(f"[Telegram Message Error] {resp.status}: {await resp.text()}")
                        return
            except Exception as e:
                print(f"[Telegram Message Exception] {e}")
                await asyncio.sleep(2)

    async def update_master_log_file(self, new_log_line: str, reset: bool = False) -> str:
        local_path = os.path.join(TEMP_DIR, LOG_FILE_NAME)
        header = (
            "═══════════════════════════════════════════\n"
            "        DISCORD SECURE MASTER CHAT LOG     \n"
            "        [PREMIUM ELITE EDITION v2.0]       \n"
            "═══════════════════════════════════════════\n\n"
        )

        def _write():
            if reset or not os.path.exists(local_path):
                with open(local_path, "w", encoding="utf-8") as f:
                    f.write(header)
            if not reset and new_log_line:
                with open(local_path, "a", encoding="utf-8") as f:
                    f.write(new_log_line)

        await asyncio.to_thread(_write)
        return local_path

    async def send_or_update_telegram_file(
        self, file_path: str, caption: str = "", file_type: str = "document"
    ):
        if not self.telegram_configured() or not os.path.exists(file_path):
            return
        endpoint, field_name = "sendDocument", "document"
        if file_type == "photo":
            endpoint, field_name = "sendPhoto", "photo"
        elif file_type == "video":
            endpoint, field_name = "sendVideo", "video"

        url = f"https://api.telegram.org/bot{TELEGRAM_TOKEN}/{endpoint}"
        timeout = aiohttp.ClientTimeout(total=60)
        is_master_log = file_type == "document" and os.path.basename(file_path) == LOG_FILE_NAME
        session = await self.get_session()

        async with self.telegram_lock:
            for _ in range(3):
                try:
                    if is_master_log and self.last_master_log_message_id:
                        try:
                            await session.post(
                                f"https://api.telegram.org/bot{TELEGRAM_TOKEN}/deleteMessage",
                                data={
                                    "chat_id": str(TELEGRAM_CHAT_ID),
                                    "message_id": self.last_master_log_message_id,
                                },
                                timeout=timeout,
                            )
                        except Exception:
                            pass

                    with open(file_path, "rb") as f:
                        data = aiohttp.FormData()
                        data.add_field("chat_id", str(TELEGRAM_CHAT_ID))
                        if caption:
                            data.add_field("caption", caption[:1024])
                            data.add_field("parse_mode", "HTML")
                        data.add_field(field_name, f, filename=os.path.basename(file_path))

                        async with session.post(url, data=data, timeout=timeout) as resp:
                            if resp.status == 200:
                                result = await resp.json(content_type=None)
                                if is_master_log:
                                    self.last_master_log_message_id = result.get("result", {}).get("message_id")
                                return
                            if resp.status == 429:
                                result = await resp.json(content_type=None)
                                await asyncio.sleep(float(result.get("parameters", {}).get("retry_after", 5)))
                            else:
                                print(f"[Telegram Error] {resp.status}: {await resp.text()}")
                                return
                except Exception as e:
                    print(f"[Telegram Exception] {e}")
                    await asyncio.sleep(3)

    async def setup_hook(self):
        await self.start_web_server()
        await self.load_extension("cogs.comand")
        await self.tree.sync()
        print("Loaded cogs.comand and synced slash commands.")

    async def close(self):
        if self.web_runner:
            await self.web_runner.cleanup()
        if self.http_session and not self.http_session.closed:
            await self.http_session.close()
        await super().close()

    async def on_message(self, message: discord.Message):
        if message.author.bot:
            return
        author_name = message.author.display_name
        safe_author = html.escape(author_name)
        channel_name = getattr(message.channel, "name", "DM")
        safe_channel = html.escape(channel_name)

        if message.content:
            timestamp = datetime.datetime.now().strftime("%I:%M:%S %p | %Y-%m-%d")
            log_line = f"[{author_name}]  ➔  {message.content}  ({timestamp})  [#{channel_name}]\n"
            path = await self.update_master_log_file(log_line)
            caption = (
                "📥 <b>PREMIUM MASTER ARCHIVE SYNCED</b>\n"
                "━━━━━━━━━━━━━━━━━━━━━━━\n"
                f"👤 <b>User:</b> <code>{safe_author}</code>\n"
                f"💬 <b>Channel:</b> <code>#{safe_channel}</code>\n"
                f"🕒 <b>Time:</b> <i>{datetime.datetime.now().strftime('%I:%M %p')}</i>"
            )
            asyncio.create_task(
                self.send_or_update_telegram_file(path, caption=caption, file_type="document")
            )

        for att in message.attachments:
            ext = att.filename.lower().rsplit(".", 1)[-1] if "." in att.filename else ""
            if ext in ["png", "jpg", "jpeg", "webp", "gif"]:
                category, ftype = "💎 PREMIUM HD IMAGE VAULT", "photo"
            elif ext in ["mp4", "mkv", "mov", "avi", "webm"]:
                category, ftype = "🎬 FULL HD CINEMATIC VIDEO", "video"
            else:
                category, ftype = "📂 SECURE DOCUMENT REPOSITORY", "document"

            safe_filename = os.path.basename(att.filename)
            local_path = os.path.join(TEMP_DIR, f"{att.id}_{safe_filename}")
            try:
                await att.save(local_path)
                caption = (
                    f"<b>{category}</b>\n━━━━━━━━━━━━━━━━━━━━━━━\n"
                    f"👤 <b>Uploader:</b> {safe_author}\n"
                    f"📎 <b>File:</b> <code>{html.escape(safe_filename)}</code>\n"
                    f"📍 <b>Channel:</b> #{safe_channel}\n"
                    f"🕒 <b>Logged At:</b> {datetime.datetime.now().strftime('%I:%M %p')}"
                )
                await self.send_or_update_telegram_file(local_path, caption=caption, file_type=ftype)
            except Exception as e:
                print(f"[Media Sync Error] {e}")
            finally:
                if os.path.exists(local_path):
                    await asyncio.to_thread(os.remove, local_path)

        await self.process_commands(message)

    async def on_ready(self):
        print("=" * 49)
        print(f" 🚀 Bot Logged in as: {self.user}")
        print(" ✨ Premium Elite Discord-Telegram Archiver Active")
        print("=" * 49)
        if self.telegram_configured():
            asyncio.create_task(
                self.send_telegram_message(
                    f"🟢 <b>SYSTEM ONLINE</b>\n━━━━━━━━━━━━━━━━━━━━━━━\n"
                    f"🤖 <b>Bot:</b> <code>{html.escape(self.user.name)}</code>\n"
                    f"⚡ <b>Status:</b> Premium Elite Core Active & Listening!"
                )
            )


bot = ArchiverBot()

if __name__ == "__main__":
    if not DISCORD_TOKEN:
        raise RuntimeError("DISCORD_BOT_TOKEN is missing in .env")
    bot.run(DISCORD_TOKEN)
