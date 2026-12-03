import os
import re
import json
import asyncio
import datetime
import random
import io
import zipfile
import shutil
import subprocess
from pathlib import Path
from dotenv import load_dotenv
from urllib.parse import urlparse

import discord
from discord.ext import commands, tasks
from discord import app_commands

try:
    import yt_dlp
except ImportError:
    yt_dlp = None

BASE_DIR = Path(__file__).resolve().parent.parent
load_dotenv(BASE_DIR / ".env")
DATA_DIR = BASE_DIR / "data"
DATA_DIR.mkdir(exist_ok=True)
CONFIG_FILE = DATA_DIR / "config.json"
DOWNLOAD_DIR = BASE_DIR / "downloads"
DOWNLOAD_DIR.mkdir(exist_ok=True)
FFMPEG_EXECUTABLE = os.getenv("FFMPEG_PATH", "ffmpeg").strip() or "ffmpeg"
TICKET_GIF = Path(os.getenv("TICKET_GIF_PATH", str(BASE_DIR / "assets" / "ticket.gif"))).expanduser()
if not TICKET_GIF.is_absolute():
    TICKET_GIF = BASE_DIR / TICKET_GIF

# All operator-editable settings live in .env. IDs are optional; when omitted,
# the bot uses the channels it creates during automatic server setup.
def env_bool(name, default=False):
    return os.getenv(name, str(default)).strip().lower() in {"1", "true", "yes", "on"}

def env_int(name, default, minimum=1):
    try:
        return max(minimum, int(os.getenv(name, str(default)).strip()))
    except (TypeError, ValueError):
        return default


def env_messages(name, defaults):
    raw = os.getenv(name, "").strip()
    if not raw:
        return defaults
    values = [part.strip() for part in raw.split("||") if part.strip()]
    return values or defaults

def env_list(name):
    raw = os.getenv(name, "")
    return [item.strip() for item in raw.replace("\n", ",").replace(";", ",").split(",") if item.strip()]

TICKET_RESOURCE_ZIP_URL = os.getenv("TICKET_RESOURCE_ZIP_URL", "").strip()
TICKET_PANEL_TITLE = os.getenv("TICKET_PANEL_TITLE", "🎫 Support Ticket").strip()
TICKET_PANEL_DESCRIPTION = os.getenv("TICKET_PANEL_DESCRIPTION", "Need a hand? Open a private support ticket below. Our team will be with you as soon as possible.").strip()
TICKET_NAME_PREFIX = os.getenv("TICKET_NAME_PREFIX", "ticket").strip().lower() or "ticket"
WELCOME_GIF_URL = os.getenv("WELCOME_GIF_URL", "").strip()
LEAVE_GIF_URL = os.getenv("LEAVE_GIF_URL", "").strip()
WELCOME_CHANNEL_NAME = os.getenv("WELCOME_CHANNEL_NAME", "👋・welcome").strip()
LEAVE_CHANNEL_NAME = os.getenv("LEAVE_CHANNEL_NAME", "🚪・leave-log").strip()
VERIFICATION_CHANNEL_NAME = os.getenv("VERIFICATION_CHANNEL_NAME", "🛡️・verification").strip()
VERIFICATION_LOGS_CHANNEL_NAME = os.getenv("VERIFICATION_LOGS_CHANNEL_NAME", "📋・verification-logs").strip()
TICKET_PANEL_CHANNEL_NAME = os.getenv("TICKET_PANEL_CHANNEL_NAME", "🎫・ticket-panel").strip()
BOT_LOGS_CHANNEL_NAME = os.getenv("BOT_LOGS_CHANNEL_NAME", "🤖・bot-logs").strip()
YOUTUBE_ANNOUNCEMENT_CHANNEL_NAME = os.getenv("YOUTUBE_ANNOUNCEMENT_CHANNEL_NAME", "📺・youtube-announcements").strip()
TICKET_CATEGORY_NAME = os.getenv("TICKET_CATEGORY_NAME", "🎫・TICKETS").strip()
SYSTEM_CATEGORY_NAME = os.getenv("SYSTEM_CATEGORY_NAME", "⚙️・SERVER-SYSTEM").strip()
COMMUNITY_CATEGORY_NAME = os.getenv("COMMUNITY_CATEGORY_NAME", "🌐・COMMUNITY").strip()
VERIFIED_ROLE_NAME = os.getenv("VERIFIED_ROLE_NAME", "Verified").strip()
AUTO_SETUP_ENABLED = env_bool("AUTO_SETUP_ENABLED", True)
AUTO_RESTORE_ENABLED = env_bool("AUTO_RESTORE_ENABLED", True)
AUTO_RESTORE_INTERVAL_MINUTES = env_int("AUTO_RESTORE_INTERVAL_MINUTES", 3)
YOUTUBE_MONITOR_ENABLED = env_bool("YOUTUBE_MONITOR_ENABLED", True)
YOUTUBE_CHANNEL_URLS = env_list("YOUTUBE_CHANNEL_URLS")
YOUTUBE_ANNOUNCEMENT_CHANNEL_ID = os.getenv("YOUTUBE_ANNOUNCEMENT_CHANNEL_ID", "").strip()
YOUTUBE_CHECK_INTERVAL_SECONDS = env_int("YOUTUBE_CHECK_INTERVAL_SECONDS", 60, minimum=30)
YOUTUBE_ANNOUNCEMENT_TEXT = os.getenv("YOUTUBE_ANNOUNCEMENT_TEXT", "A new video is live on the channel!").strip()
WELCOME_EMBED_COLOR = os.getenv("WELCOME_EMBED_COLOR", "58BE96").strip().lstrip("#")
LEAVE_EMBED_COLOR = os.getenv("LEAVE_EMBED_COLOR", "E19B55").strip().lstrip("#")

WELCOME_MESSAGES = env_messages("WELCOME_MESSAGES", [
    "A new adventure begins! Welcome to **{server}**, {mention}. You are member **#{count}**. Make yourself at home!",
    "The community just got brighter. Welcome aboard, {mention}! You are our **#{count}** member.",
    "Fresh energy has arrived! Please give {mention} a warm welcome to **{server}**.",
    "Hey {mention}, we're glad you're here. Explore the channels, meet the community, and enjoy your stay!",
    "One more reason to celebrate — {mention} has joined us. Welcome to the family!",
    "Your next great connection might be here. Welcome to **{server}**, {mention}!",
])
LEAVE_MESSAGES = env_messages("LEAVE_MESSAGES", [
    "**{name}** has left the server. We wish them well wherever they go.",
    "One chapter closes: **{name}** has departed from the community.",
    "**{name}** has left the building. They will always be part of our story.",
    "A member has moved on — **{name}** has left the server. Take care!",
    "The community says goodbye to **{name}**. Wishing them all the best.",
])

DEFAULT_CONFIG = {
    "welcome_channel": None,
    "leave_channel": None,
    "verification_channel": None,
    "verification_logs_channel": None,
    "ticket_panel_channel": None,
    "ticket_category": None,
    "system_category": None,
    "community_category": None,
    "youtube_channel": None,
    "bot_logs_channel": None,
    "verified_role": None,
    "channel_name_style": "normal",
    "font_url": None,
    "font_file": None,
    "youtube_feeds": {}
}

def load_config():
    if not CONFIG_FILE.exists():
        return {}
    try:
        with open(CONFIG_FILE, "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return {}

def save_config(data):
    tmp = CONFIG_FILE.with_suffix(".tmp")
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
    os.replace(tmp, CONFIG_FILE)

def guild_cfg(guild_id):
    data = load_config()
    gid = str(guild_id)
    cfg = dict(DEFAULT_CONFIG)
    cfg.update(data.get(gid, {}))
    return data, gid, cfg

async def is_admin(interaction: discord.Interaction) -> bool:
    """Allow the server owner or members with the required server/channel permissions."""
    if interaction.guild is None:
        return False

    # The guild owner should always be allowed to use administrative commands.
    if interaction.user.id == interaction.guild.owner_id:
        return True

    member = interaction.user
    guild_perms = getattr(member, "guild_permissions", None)
    channel_perms = getattr(interaction, "permissions", None)

    return any(
        perms is not None and (
            perms.administrator
            or perms.manage_guild
            or perms.manage_channels
        )
        for perms in (guild_perms, channel_perms)
    )

def clean_channel_name(name):
    return re.sub(r"[^a-z0-9\-]", "-", name.lower()).strip("-")[:90] or "channel"


def unicode_bold_name(value: str) -> str:
    """Discord cannot load custom fonts; use Unicode bold glyphs for channel labels."""
    normal = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789"
    bold = ("𝐀𝐁𝐂𝐃𝐄𝐅𝐆𝐇𝐈𝐉𝐊𝐋𝐌𝐍𝐎𝐏𝐐𝐑𝐒𝐓𝐔𝐕𝐖𝐗𝐘𝐙"
            "𝐚𝐛𝐜𝐝𝐞𝐟𝐠𝐡𝐢𝐣𝐤𝐥𝐦𝐧𝐨𝐩𝐪𝐫𝐬𝐭𝐮𝐯𝐰𝐱𝐲𝐳"
            "𝟎𝟏𝟐𝟑𝟒𝟓𝟔𝟕𝟖𝟗")
    return value.translate(str.maketrans(normal, bold))[:100]


def styled_resource_name(name: str, cfg: dict) -> str:
    return unicode_bold_name(name) if cfg.get("channel_name_style") == "bold_unicode" else name

class TicketView(discord.ui.View):
    def __init__(self, cog):
        super().__init__(timeout=None)
        self.cog = cog

    @discord.ui.button(label="Create Ticket", style=discord.ButtonStyle.primary,
                       emoji="🎫", custom_id="auto_ticket_create")
    async def create_ticket(self, interaction: discord.Interaction, button: discord.ui.Button):
        await self.cog.create_ticket(interaction)

class CloseTicketView(discord.ui.View):
    def __init__(self, cog):
        super().__init__(timeout=None)
        self.cog = cog

    @discord.ui.button(label="Close Ticket", style=discord.ButtonStyle.danger,
                       emoji="🔒", custom_id="auto_ticket_close")
    async def close_ticket(self, interaction: discord.Interaction, button: discord.ui.Button):
        channel = interaction.channel
        if not isinstance(channel, discord.TextChannel) or not channel.name.startswith(f"{TICKET_NAME_PREFIX}-"):
            return await interaction.response.send_message("This is not a ticket channel.", ephemeral=True)
        owner_id = None
        if channel.topic:
            match = re.search(r"ticket_owner_id=(\d+)", channel.topic)
            owner_id = int(match.group(1)) if match else None
        is_admin_user = isinstance(interaction.user, discord.Member) and (
            interaction.user.guild_permissions.administrator or interaction.user.guild_permissions.manage_guild
        )
        if interaction.user.id != owner_id and not is_admin_user:
            return await interaction.response.send_message("Only the ticket creator or a server administrator can close this ticket.", ephemeral=True)
        await interaction.response.send_message("🔒 **Ticket closure confirmed.** This channel will be removed in 3 seconds.", ephemeral=True)
        await asyncio.sleep(3)
        try:
            await interaction.channel.delete(reason=f"Ticket closed by {interaction.user}")
        except Exception as e:
            print(f"[Ticket Delete Error] {e}")

class VerifyView(discord.ui.View):
    def __init__(self, cog):
        super().__init__(timeout=None)
        self.cog = cog

    @discord.ui.button(label="Verify My Account", style=discord.ButtonStyle.success,
                       emoji="✅", custom_id="auto_verify_user")
    async def verify(self, interaction: discord.Interaction, button: discord.ui.Button):
        await self.cog.verify_user(interaction)

class CommandCog(commands.Cog):
    def __init__(self, bot):
        self.bot = bot
        self.spam_cache = {}
        self._startup_auto_setup_done = False
        self._guild_setup_locks = {}
        self._ticket_locks = {}
        self._panel_locks = {}
        self._music_locks = {}
        self.youtube_loop.start()
        self.restore_guard.start()

    async def cog_load(self):
        self.bot.add_view(TicketView(self))
        self.bot.add_view(CloseTicketView(self))
        self.bot.add_view(VerifyView(self))

    def cog_unload(self):
        self.youtube_loop.cancel()
        self.restore_guard.cancel()

    @commands.Cog.listener()
    async def on_ready(self):
        # Run setup for servers the bot was ALREADY in before this process started.
        # on_guild_join alone does not run for existing servers.
        if self._startup_auto_setup_done:
            return
        self._startup_auto_setup_done = True
        await self.bot.wait_until_ready()
        print(f"[Auto Setup] Startup scan: {len(self.bot.guilds)} server(s)")
        await self.auto_setup_all_guilds()

    @commands.Cog.listener()
    async def on_guild_join(self, guild: discord.Guild):
        # Create the server structure immediately after the bot joins.
        try:
            await self.setup_server(guild, announce=True)
        except Exception as e:
            print(f"[Auto Setup / New Guild] {guild.name}: {e}")

    @commands.Cog.listener()
    async def on_guild_channel_delete(self, channel: discord.abc.GuildChannel):
        # Restore managed structure if a managed category/channel is deleted.
        managed = {WELCOME_CHANNEL_NAME, LEAVE_CHANNEL_NAME, VERIFICATION_CHANNEL_NAME,
                   VERIFICATION_LOGS_CHANNEL_NAME, TICKET_PANEL_CHANNEL_NAME,
                   BOT_LOGS_CHANNEL_NAME, YOUTUBE_ANNOUNCEMENT_CHANNEL_NAME,
                   TICKET_CATEGORY_NAME, SYSTEM_CATEGORY_NAME, COMMUNITY_CATEGORY_NAME}
        if channel.name in managed:
            await asyncio.sleep(2)
            try:
                await self.setup_server(channel.guild, announce=False)
                print(f"[Auto Restore] Restored deleted resource: {channel.name} ({channel.guild.name})")
            except Exception as e:
                print(f"[Auto Restore ERROR] {channel.guild.name}: {type(e).__name__}: {e}")

    @commands.Cog.listener()
    async def on_guild_role_delete(self, role: discord.Role):
        if role.name == VERIFIED_ROLE_NAME:
            await asyncio.sleep(2)
            try:
                await self.setup_server(role.guild, announce=False)
                print(f"[Auto Restore] Recreated deleted Verified role in {role.guild.name}")
            except Exception as e:
                print(f"[Auto Restore ROLE ERROR] {role.guild.name}: {e}")

    @tasks.loop(minutes=AUTO_RESTORE_INTERVAL_MINUTES)
    async def restore_guard(self):
        if not AUTO_SETUP_ENABLED or not AUTO_RESTORE_ENABLED or not self.bot.is_ready():
            return
        for guild in list(self.bot.guilds):
            try:
                await self.setup_server(guild, announce=False)
            except Exception as e:
                print(f"[Restore Watchdog ERROR] {guild.name}: {type(e).__name__}: {e}")

    @restore_guard.before_loop
    async def before_restore_guard(self):
        await self.bot.wait_until_ready()

    async def auto_setup_all_guilds(self):
        for guild in self.bot.guilds:
            try:
                await self.setup_server(guild, announce=False)
            except discord.Forbidden as e:
                print(f"[Auto Setup PERMISSION ERROR] {guild.name}: {e}. Check Manage Channels/Manage Roles and bot role position.")
            except Exception as e:
                print(f"[Auto Setup ERROR] {guild.name}: {type(e).__name__}: {e}")

    async def get_or_create_category(self, guild, name, reason, existing_id=None):
        cat = guild.get_channel(existing_id) if existing_id else None
        if not isinstance(cat, discord.CategoryChannel):
            cat = discord.utils.get(guild.categories, name=name)
        if cat is None:
            cat = await guild.create_category(name, reason=reason)
        elif cat.name != name:
            await cat.edit(name=name, reason="Restore managed category name")
        return cat

    async def get_or_create_text(self, guild, name, category=None, reason="Auto setup", existing_id=None):
        # Reuse the saved channel ID first, even if someone renamed the channel.
        channel = guild.get_channel(existing_id) if existing_id else None
        if not isinstance(channel, discord.TextChannel):
            channel = discord.utils.get(guild.text_channels, name=name)
        if channel:
            edits = {}
            if category is not None and channel.category_id != category.id:
                edits["category"] = category
            if channel.name != name:
                edits["name"] = name
            if edits:
                await channel.edit(reason="Restore managed channel settings", **edits)
            return channel
        return await guild.create_text_channel(name, category=category, reason=reason)

    async def get_or_create_role(self, guild, name, existing_id=None):
        role = guild.get_role(existing_id) if existing_id else None
        if role is None:
            role = discord.utils.get(guild.roles, name=name)
        if not role:
            role = await guild.create_role(name=name, reason="Auto setup")
        return role

    async def setup_server(self, guild, announce=True):
        if not AUTO_SETUP_ENABLED:
            print(f"[Auto Setup] Disabled by AUTO_SETUP_ENABLED in .env; skipped {guild.name}")
            return
        lock = self._guild_setup_locks.setdefault(guild.id, asyncio.Lock())
        async with lock:
            return await self._setup_server_unlocked(guild, announce=announce)

    async def _setup_server_unlocked(self, guild, announce=True):
        me = guild.me
        if me is None:
            print(f"[Auto Setup] Bot member unavailable in {guild.name}")
            return
        if not me.guild_permissions.manage_channels:
            print(
                f"[Auto Setup BLOCKED] {guild.name}: bot is missing Manage Channels. "
                "Re-invite the bot with Manage Channels permission."
            )
            return

        data, gid, cfg = guild_cfg(guild.id)
        # Apply a Discord-compatible Unicode name style if /font was configured.
        names = {
            "welcome": styled_resource_name(WELCOME_CHANNEL_NAME, cfg),
            "leave": styled_resource_name(LEAVE_CHANNEL_NAME, cfg),
            "verification": styled_resource_name(VERIFICATION_CHANNEL_NAME, cfg),
            "verification_logs": styled_resource_name(VERIFICATION_LOGS_CHANNEL_NAME, cfg),
            "ticket_panel": styled_resource_name(TICKET_PANEL_CHANNEL_NAME, cfg),
            "bot_logs": styled_resource_name(BOT_LOGS_CHANNEL_NAME, cfg),
            "youtube": styled_resource_name(YOUTUBE_ANNOUNCEMENT_CHANNEL_NAME, cfg),
            "ticket_category": styled_resource_name(TICKET_CATEGORY_NAME, cfg),
            "system_category": styled_resource_name(SYSTEM_CATEGORY_NAME, cfg),
            "community_category": styled_resource_name(COMMUNITY_CATEGORY_NAME, cfg),
        }

        # Role creation is attempted separately. A role-permission problem should
        # not prevent the bot from creating the categories and text channels.
        verified = None
        if me.guild_permissions.manage_roles:
            try:
                verified = guild.get_role(cfg.get("verified_role")) if cfg.get("verified_role") else None
                if verified is None:
                    verified = discord.utils.get(guild.roles, name=VERIFIED_ROLE_NAME)
                if verified is None:
                    verified = await guild.create_role(name=VERIFIED_ROLE_NAME, hoist=True, mentionable=False,
                                                       reason="Auto setup: verified member role")
                elif not verified.hoist:
                    await verified.edit(hoist=True, reason="Display verified members separately")
            except discord.Forbidden:
                print(f"[Auto Setup] Cannot create Verified role in {guild.name}; continuing with channels.")
        else:
            print(f"[Auto Setup] Missing Manage Roles in {guild.name}; creating channels without Verified role.")
        ticket_cat = await self.get_or_create_category(guild, names["ticket_category"], "Auto ticket setup", cfg.get("ticket_category"))
        system_cat = await self.get_or_create_category(guild, names["system_category"], "Auto system setup", cfg.get("system_category"))
        public_cat = await self.get_or_create_category(guild, names["community_category"], "Auto community setup", cfg.get("community_category"))

        everyone = guild.default_role

        welcome = await self.get_or_create_text(guild, names["welcome"], public_cat, existing_id=cfg.get("welcome_channel"))
        leave = await self.get_or_create_text(guild, names["leave"], public_cat, existing_id=cfg.get("leave_channel"))
        verify = await self.get_or_create_text(guild, names["verification"], public_cat, existing_id=cfg.get("verification_channel"))
        vlogs = await self.get_or_create_text(guild, names["verification_logs"], system_cat, existing_id=cfg.get("verification_logs_channel"))
        ticket_panel = await self.get_or_create_text(guild, names["ticket_panel"], ticket_cat, existing_id=cfg.get("ticket_panel_channel"))
        youtube = await self.get_or_create_text(guild, names["youtube"], public_cat, existing_id=cfg.get("youtube_channel"))
        botlogs = await self.get_or_create_text(guild, names["bot_logs"], system_cat, existing_id=cfg.get("bot_logs_channel"))

        # --------------------------------------------------
        # ROLE-BASED VISIBILITY
        # Unverified members see ONLY the four COMMUNITY channels:
        # welcome, leave, verification, and YouTube announcements.
        # --------------------------------------------------
        public_channels = (welcome, leave, verify, youtube)

        # Community category is visible to everyone so its four public
        # channels can be browsed. Other categories are verified-only.
        await public_cat.set_permissions(
            everyone,
            view_channel=True,
            reason="Public community category"
        )
        await public_cat.set_permissions(
            me,
            view_channel=True, send_messages=True, read_message_history=True,
            reason="Bot access to community category"
        )

        for category in (system_cat, ticket_cat):
            await category.set_permissions(
                everyone, view_channel=False,
                reason="Hide non-community categories from unverified members"
            )
            await category.set_permissions(
                me, view_channel=True, send_messages=True,
                read_message_history=True,
                reason="Bot access to managed category"
            )
            if verified is not None:
                await category.set_permissions(
                    verified, view_channel=True,
                    reason="Verified member category access"
                )

        # Exactly four channels remain visible before verification.
        for ch in public_channels:
            await ch.set_permissions(
                everyone,
                view_channel=True,
                send_messages=False,
                add_reactions=False,
                reason="Public read-only community channel"
            )
            await ch.set_permissions(
                me, view_channel=True, send_messages=True,
                read_message_history=True,
                reason="Bot posting access"
            )
            if verified is not None:
                await ch.set_permissions(
                    verified, view_channel=True, send_messages=False,
                    reason="Verified read-only access to community channel"
                )

        # All other ordinary channels are hidden from @everyone and
        # visible to Verified. Audit/log channels remain staff-only.
        staff_only_channels = (vlogs, botlogs)
        for ch in list(guild.text_channels):
            if ch in public_channels:
                continue

            is_private_ticket = bool(
                ch.topic and re.search(r"ticket_owner_id=\d+", ch.topic)
            ) or ch.name.startswith(f"{TICKET_NAME_PREFIX}-")

            if is_private_ticket:
                # Do not grant Verified visibility to any private ticket.
                await ch.set_permissions(
                    everyone, view_channel=False,
                    reason="Private ticket isolation"
                )
                if verified is not None:
                    await ch.set_permissions(
                        verified, view_channel=False,
                        reason="Keep private tickets hidden from other verified members"
                    )
                continue

            if ch in staff_only_channels:
                await ch.set_permissions(
                    everyone, view_channel=False,
                    reason="Private staff log channel"
                )
                if verified is not None:
                    await ch.set_permissions(
                        verified, view_channel=False,
                        reason="Keep staff logs private"
                    )
                await ch.set_permissions(
                    me, view_channel=True, send_messages=True,
                    read_message_history=True,
                    reason="Bot log access"
                )
                continue

            await ch.set_permissions(
                everyone, view_channel=False,
                reason="Hide channel until member verification"
            )
            if verified is not None:
                await ch.set_permissions(
                    verified, view_channel=True,
                    reason="Verified member channel access"
                )

        cfg.update({
            "welcome_channel": welcome.id,
            "leave_channel": leave.id,
            "verification_channel": verify.id,
            "verification_logs_channel": vlogs.id,
            "ticket_panel_channel": ticket_panel.id,
            "ticket_category": ticket_cat.id,
            "system_category": system_cat.id,
            "community_category": public_cat.id,
            "youtube_channel": youtube.id,
            "bot_logs_channel": botlogs.id,
            "verified_role": verified.id if verified else None
        })
        data[gid] = cfg
        save_config(data)

        await self.ensure_panels(verify, ticket_panel)
        if announce:
            await guild.system_channel.send("⚙️ Server auto-setup complete.") if guild.system_channel else None

    async def ensure_panels(self, verify_channel, ticket_channel):
        lock = self._panel_locks.setdefault(ticket_channel.guild.id, asyncio.Lock())
        async with lock:
            return await self._ensure_panels_unlocked(verify_channel, ticket_channel)

    async def _ensure_panels_unlocked(self, verify_channel, ticket_channel):
        # Update an existing panel instead of posting a second one on every startup.
        try:
            verify_message = None
            async for msg in verify_channel.history(limit=50):
                if msg.author == self.bot.user and msg.embeds and msg.embeds[0].title in {"🔐 Server Verification", "🛡️  COMMUNITY ACCESS • VERIFICATION"}:
                    verify_message = msg
                    break
            verify_embed = discord.Embed(
                title="🛡️  COMMUNITY ACCESS • VERIFICATION",
                description=(
                    "**WELCOME TO THE COMMUNITY**\n"
                    "━━━━━━━━━━━━━━━━━━━━━━━━\n"
                    "To unlock the member channels, confirm your access below.\n\n"
                    "**HOW IT WORKS**\n"
                    "1. Select **Verify My Account**.\n"
                    "2. The system securely checks your membership.\n"
                    "3. Your **Verified** role is assigned automatically.\n\n"
                    "✨ *One click. Full community access.*"
                ),
                color=discord.Color.from_rgb(76, 190, 145),
                timestamp=datetime.datetime.now(datetime.timezone.utc),
            )
            verify_embed.set_footer(text="COMMUNITY SECURITY • Automated Verification")
            if verify_message:
                await verify_message.edit(embed=verify_embed, view=VerifyView(self))
            else:
                await verify_channel.send(embed=verify_embed, view=VerifyView(self))
        except Exception as e:
            print(f"[Verification Panel Error] {verify_channel.guild.name}: {type(e).__name__}: {e}")

        try:
            ticket_message = None
            async for msg in ticket_channel.history(limit=50):
                if msg.author == self.bot.user and msg.embeds and msg.embeds[0].title == TICKET_PANEL_TITLE:
                    ticket_message = msg
                    break
            ticket_embed = discord.Embed(
                title=TICKET_PANEL_TITLE,
                description=TICKET_PANEL_DESCRIPTION,
                color=discord.Color.blurple(),
            )
            if TICKET_RESOURCE_ZIP_URL.startswith(("https://", "http://")):
                ticket_embed.add_field(name="📦 Support Resource", value=f"[Download the support pack]({TICKET_RESOURCE_ZIP_URL})", inline=False)
            if ticket_message:
                # Preserve an already-attached panel GIF while refreshing the text and link.
                if ticket_message.embeds and ticket_message.embeds[0].image:
                    ticket_embed.set_image(url=ticket_message.embeds[0].image.url)
                await ticket_message.edit(embed=ticket_embed, view=TicketView(self))
            elif TICKET_GIF.exists():
                file = discord.File(str(TICKET_GIF), filename="ticket.gif")
                ticket_embed.set_image(url="attachment://ticket.gif")
                await ticket_channel.send(embed=ticket_embed, file=file, view=TicketView(self))
            else:
                await ticket_channel.send(embed=ticket_embed, view=TicketView(self))
        except Exception as e:
            print(f"[Ticket Panel Error] {ticket_channel.guild.name}: {type(e).__name__}: {e}")

    async def verify_user(self, interaction):
        guild = interaction.guild
        if not guild:
            return await interaction.response.send_message("Please use verification inside a server.", ephemeral=True)
        data, gid, cfg = guild_cfg(guild.id)
        role_id = cfg.get("verified_role")
        log_id = cfg.get("verification_logs_channel")
        role = guild.get_role(role_id) if role_id else None
        if not role:
            await self.setup_server(guild, announce=False)
            _, _, cfg = guild_cfg(guild.id)
            role = guild.get_role(cfg.get("verified_role"))
            log_id = cfg.get("verification_logs_channel")

        if role and role in interaction.user.roles:
            return await interaction.response.send_message("You are already verified. Welcome to the community!", ephemeral=True)
        if role is None:
            return await interaction.response.send_message(
                "⚠️ **VERIFICATION UNAVAILABLE**\nThe Verified role is not configured. Please contact a server administrator.",
                ephemeral=True
            )
        if role not in interaction.user.roles:
            try:
                await interaction.user.add_roles(role, reason="User verification")
            except discord.Forbidden:
                return await interaction.response.send_message(
                    "⚠️ **ROLE ASSIGNMENT FAILED**\nPlease ask an administrator to move the bot role above the Verified role.", ephemeral=True
                )

        log_channel = guild.get_channel(log_id) if log_id else None
        if log_channel:
            now = datetime.datetime.now(datetime.timezone.utc)
            embed = discord.Embed(
                title="✅  VERIFICATION SUCCESSFUL",
                description=(
                    f"**{interaction.user.mention} has successfully passed community verification.**\n"
                    "━━━━━━━━━━━━━━━━━━━━━━━━\n"
                    "🔓 **Access Status:** Granted\n"
                    f"🏷️ **Role Assigned:** {role.mention if role else '`Verified`'}\n"
                    "🛡️ **Security Check:** Completed"
                ),
                color=discord.Color.from_rgb(58, 190, 150),
                timestamp=now,
            )
            embed.add_field(name="👤 MEMBER", value=f"**{discord.utils.escape_markdown(interaction.user.display_name)}**\n`{interaction.user.id}`", inline=True)
            embed.add_field(name="📅 JOINED", value=discord.utils.format_dt(interaction.user.joined_at, "R") if interaction.user.joined_at else "Unknown", inline=True)
            embed.add_field(name="⏱️ VERIFIED", value=discord.utils.format_dt(now, "F"), inline=False)
            embed.set_thumbnail(url=interaction.user.display_avatar.url)
            if guild.icon:
                embed.set_footer(text=f"{guild.name} • Verification Audit Log", icon_url=guild.icon.url)
            else:
                embed.set_footer(text=f"{guild.name} • Verification Audit Log")
            await log_channel.send(embed=embed)

        await interaction.response.send_message(
            "✅ **VERIFICATION COMPLETE**\nYour account is confirmed and your **Verified** role has been assigned. Welcome aboard!",
            ephemeral=True
        )

    async def create_ticket(self, interaction):
        guild = interaction.guild
        if not guild:
            return await interaction.response.send_message("Tickets can only be opened inside a server.", ephemeral=True)
        await interaction.response.defer(ephemeral=True, thinking=True)
        lock = self._ticket_locks.setdefault((guild.id, interaction.user.id), asyncio.Lock())
        async with lock:
            ticket_name = f"{TICKET_NAME_PREFIX}-{interaction.user.id}"
            existing = next((ch for ch in guild.text_channels if (
                ch.name == ticket_name or (ch.topic and f"ticket_owner_id={interaction.user.id}" in ch.topic)
            )), None)
            if existing:
                return await interaction.followup.send(f"🔒 **You already have an open ticket:** {existing.mention}", ephemeral=True)

            _, _, cfg = guild_cfg(guild.id)
            cat = guild.get_channel(cfg.get("ticket_category"))
            if not isinstance(cat, discord.CategoryChannel):
                await self.setup_server(guild, announce=False)
                _, _, cfg = guild_cfg(guild.id)
                cat = guild.get_channel(cfg.get("ticket_category"))
            if not isinstance(cat, discord.CategoryChannel):
                return await interaction.followup.send("Ticket setup is unavailable. Please contact a server administrator.", ephemeral=True)

            # Re-check after setup and immediately before creating the channel.
            existing = next((ch for ch in guild.text_channels if (
                ch.name == ticket_name or (ch.topic and f"ticket_owner_id={interaction.user.id}" in ch.topic)
            )), None)
            if existing:
                return await interaction.followup.send(f"🔒 **You already have an open ticket:** {existing.mention}", ephemeral=True)

            # Only the ticket creator and the bot receive explicit view permission.
            # Administrator permission always bypasses Discord channel overwrites.
            overwrites = {
                guild.default_role: discord.PermissionOverwrite(view_channel=False),
                interaction.user: discord.PermissionOverwrite(
                    view_channel=True, send_messages=True,
                    read_message_history=True, attach_files=True, embed_links=True
                ),
                guild.me: discord.PermissionOverwrite(
                    view_channel=True, send_messages=True,
                    read_message_history=True, manage_channels=True
                ),
            }
            # Explicitly deny the Verified role too, so category permissions
            # can never make another verified member see this private ticket.
            verified_role = guild.get_role(cfg.get("verified_role")) if cfg.get("verified_role") else None
            if verified_role is not None:
                overwrites[verified_role] = discord.PermissionOverwrite(view_channel=False)
            try:
                channel = await guild.create_text_channel(
                    ticket_name, category=cat, overwrites=overwrites,
                    topic=f"Private support ticket | ticket_owner_id={interaction.user.id}",
                    reason=f"Private support ticket created by {interaction.user}"
                )
                embed = discord.Embed(
                    title="🎫  PRIVATE SUPPORT • TICKET OPENED",
                    description=(
                        f"**Welcome, {interaction.user.mention}.**\n"
                        "━━━━━━━━━━━━━━━━━━━━━━━━\n"
                        "Your private support space is ready. Share the details below and our team will review your request as soon as possible.\n\n"
                        "**TO HELP US ASSIST YOU FASTER**\n"
                        "• Describe the issue clearly.\n"
                        "• Include relevant screenshots or files.\n"
                        "• Please keep all updates in this ticket."
                    ),
                    color=discord.Color.from_rgb(88, 126, 230),
                    timestamp=datetime.datetime.now(datetime.timezone.utc),
                )
                embed.add_field(name="🔒 PRIVACY", value="Only you and the bot can view this ticket. Server Administrators can always bypass Discord channel privacy permissions.", inline=False)
                if TICKET_RESOURCE_ZIP_URL.startswith(("https://", "http://")):
                    embed.add_field(name="📦 Helpful Resource", value=f"[Download the support ZIP]({TICKET_RESOURCE_ZIP_URL})", inline=False)
                embed.set_footer(text=f"Ticket owner ID: {interaction.user.id}")
                await channel.send(content=f"🔐 **PRIVATE TICKET OWNER:** {interaction.user.mention}", embed=embed, view=CloseTicketView(self))
                await interaction.followup.send(f"✅ **Your private ticket is ready:** {channel.mention}", ephemeral=True)
            except discord.Forbidden:
                await interaction.followup.send("I cannot create the ticket. Please grant me Manage Channels permission.", ephemeral=True)
            except Exception as e:
                print(f"[Ticket Create Error] {guild.name}: {type(e).__name__}: {e}")
                await interaction.followup.send("Something went wrong while creating your ticket. Please try again or contact staff.", ephemeral=True)

    @app_commands.command(name="font", description="Upload a font file or provide a direct font URL, then style managed channel names")
    @app_commands.describe(
        font_url="Optional direct HTTPS URL to a .ttf/.otf/.woff/.woff2 file",
        font_file="Upload the font file or the ZIP downloaded from FontSpace"
    )
    @app_commands.check(is_admin)
    async def font(
        self,
        interaction: discord.Interaction,
        font_url: str | None = None,
        font_file: discord.Attachment | None = None,
    ):
        if not interaction.guild:
            return await interaction.response.send_message("Use this command inside your server.", ephemeral=True)
        if bool(font_url) == bool(font_file):
            return await interaction.response.send_message(
                "Provide exactly one option: `font_url` (a direct font-file URL) OR `font_file` (upload the font/FontSpace ZIP).",
                ephemeral=True,
            )

        await interaction.response.defer(ephemeral=True, thinking=True)
        try:
            content = b""
            source_name = "uploaded-font"
            if font_file is not None:
                if font_file.size > 10 * 1024 * 1024:
                    return await interaction.followup.send("Font upload is too large. Maximum size is 10 MB.", ephemeral=True)
                source_name = font_file.filename
                content = await font_file.read()
            else:
                parsed = urlparse(font_url)
                if parsed.scheme != "https" or not parsed.netloc:
                    return await interaction.followup.send("Please provide a valid HTTPS direct font-file URL.", ephemeral=True)
                import aiohttp
                timeout = aiohttp.ClientTimeout(total=30)
                headers = {"User-Agent": "Mozilla/5.0 (compatible; DiscordFontBot/1.0)"}
                async with aiohttp.ClientSession(timeout=timeout, headers=headers) as session:
                    async with session.get(font_url, allow_redirects=True) as response:
                        if response.status != 200:
                            hint = " FontSpace page links are not direct font files; download the ZIP in your browser and upload it with `font_file`." if "fontspace.com" in parsed.netloc.lower() else ""
                            return await interaction.followup.send(f"Font download failed (HTTP {response.status}).{hint}", ephemeral=True)
                        content = await response.content.read(10 * 1024 * 1024 + 1)
                        if len(content) > 10 * 1024 * 1024:
                            return await interaction.followup.send("Font file is too large. Maximum size is 10 MB.", ephemeral=True)
                source_name = parsed.path.rsplit("/", 1)[-1] or "downloaded-font"

            signatures = {
                b"\x00\x01\x00\x00": ".ttf",
                b"OTTO": ".otf",
                b"true": ".ttf",
                b"wOFF": ".woff",
                b"wOF2": ".woff2",
            }
            font_bytes = content
            ext = next((suffix for sig, suffix in signatures.items() if content.startswith(sig)), None)

            # FontSpace normally supplies a ZIP archive. Extract the first valid font safely.
            if ext is None and (content.startswith(b"PK\x03\x04") or source_name.lower().endswith(".zip")):
                try:
                    with zipfile.ZipFile(io.BytesIO(content)) as archive:
                        for info in archive.infolist():
                            if info.is_dir() or info.file_size > 10 * 1024 * 1024:
                                continue
                            candidate = archive.read(info)
                            candidate_ext = next((suffix for sig, suffix in signatures.items() if candidate.startswith(sig)), None)
                            if candidate_ext:
                                font_bytes, ext = candidate, candidate_ext
                                break
                except zipfile.BadZipFile:
                    pass

            if not ext:
                return await interaction.followup.send(
                    "No supported TTF/OTF/WOFF/WOFF2 font was found. Upload the actual font file or the ZIP downloaded from FontSpace.",
                    ephemeral=True,
                )

            assets = BASE_DIR / "assets"
            assets.mkdir(exist_ok=True)
            font_path = assets / f"server_custom_font{ext}"
            font_path.write_bytes(font_bytes)
            data, gid, cfg = guild_cfg(interaction.guild.id)
            cfg["font_url"] = font_url or f"discord-attachment://{source_name}"
            cfg["font_file"] = str(font_path.relative_to(BASE_DIR))
            cfg["channel_name_style"] = "bold_unicode"
            data[gid] = cfg
            save_config(data)
            await self.setup_server(interaction.guild, announce=False)
            await interaction.followup.send(
                "✨ **CHANNEL NAME STYLE UPDATED**\n"
                "The font file was saved in `assets`. Discord does not apply uploaded font files to channel names, "
                "so the bot applied the supported Unicode bold style to its managed categories and channels.\n\n"
                "Tip: for FontSpace, download its ZIP in your browser, then run `/font` and upload that ZIP in `font_file`.",
                ephemeral=True,
            )
        except Exception as exc:
            print(f"[Font Download Error] {interaction.guild.name}: {type(exc).__name__}: {exc}")
            await interaction.followup.send("Unable to save or apply the font. Try uploading the downloaded FontSpace ZIP or a valid font file.", ephemeral=True)

    @app_commands.command(name="ytadd", description="YouTube channel monitor যোগ করে")
    @app_commands.describe(channel_url="YouTube channel URL", discord_channel="কোথায় announcement যাবে")
    @app_commands.check(is_admin)
    async def ytadd(self, interaction: discord.Interaction, channel_url: str, discord_channel: discord.TextChannel):
        await interaction.response.defer(ephemeral=True)
        data, gid, cfg = guild_cfg(interaction.guild.id)
        feeds = cfg.get("youtube_feeds") or {}
        key = channel_url.strip().rstrip("/")
        feeds[key] = {"discord_channel_id": discord_channel.id, "last_video_id": None}
        cfg["youtube_feeds"] = feeds
        data[gid] = cfg
        save_config(data)
        await interaction.followup.send("✅ YouTube monitor added. নতুন upload এ announcement হবে।", ephemeral=True)

    @app_commands.command(name="ytlist", description="YouTube monitors দেখায়")
    @app_commands.check(is_admin)
    async def ytlist(self, interaction: discord.Interaction):
        _, _, cfg = guild_cfg(interaction.guild.id)
        feeds = cfg.get("youtube_feeds") or {}
        if not feeds:
            return await interaction.response.send_message("কোনো YouTube monitor নেই।", ephemeral=True)
        lines = [f"`{url}` → <#{v.get('discord_channel_id')}>" for url, v in feeds.items()]
        await interaction.response.send_message("\n".join(lines), ephemeral=True)

    @app_commands.command(name="play", description="গানের নাম দিয়ে MP3 cache থেকে play বা নতুন গান download করে")
    @app_commands.describe(query="গানের নাম বা YouTube URL")
    async def play(self, interaction: discord.Interaction, query: str):
        if yt_dlp is None:
            return await interaction.response.send_message(
                '❌ yt-dlp install করা নেই। `python -m pip install -U "yt-dlp[default]"` চালাও।',
                ephemeral=True,
            )
        if not interaction.guild:
            return await interaction.response.send_message("এই কমান্ডটি সার্ভারের ভিতরে ব্যবহার করো।", ephemeral=True)

        voice_state = getattr(interaction.user, "voice", None)
        voice_channel = voice_state.channel if voice_state else None
        if voice_channel is None:
            return await interaction.response.send_message("আগে একটি Voice Channel-এ Join করো।", ephemeral=True)

        ffmpeg_path = shutil.which(FFMPEG_EXECUTABLE)
        if not ffmpeg_path and Path(FFMPEG_EXECUTABLE).is_file():
            ffmpeg_path = str(Path(FFMPEG_EXECUTABLE).resolve())
        if not ffmpeg_path:
            return await interaction.response.send_message(
                "❌ FFmpeg পাওয়া যায়নি। PATH ঠিক করো অথবা `.env`-এ `FFMPEG_PATH=C:/ffmpeg/bin/ffmpeg.exe` দাও।",
                ephemeral=True,
            )

        # Discord may allow the bot to connect while denying its Speak permission.
        bot_member = interaction.guild.me
        channel_perms = voice_channel.permissions_for(bot_member) if bot_member else None
        if channel_perms and (not channel_perms.connect or not channel_perms.speak):
            missing = []
            if not channel_perms.connect:
                missing.append("Connect")
            if not channel_perms.speak:
                missing.append("Speak")
            return await interaction.response.send_message(
                "❌ Voice Channel-এ বটের এই Permission নেই: **" + ", ".join(missing) +
                "**. Channel Settings → Permissions থেকে বটকে অনুমতি দাও।",
                ephemeral=True,
            )

        search_term = query.strip()
        if not search_term:
            return await interaction.response.send_message("গানের নাম বা YouTube URL দাও।", ephemeral=True)

        await interaction.response.defer(thinking=True)
        DOWNLOAD_DIR.mkdir(parents=True, exist_ok=True)
        lock = self._music_locks.setdefault(interaction.guild.id, asyncio.Lock())

        def safe_song_filename(value: str) -> str:
            # Windows-safe, readable filename; do not allow path traversal.
            value = re.sub(r'[<>:"/\\|?*\x00-\x1f]', " ", value)
            value = re.sub(r"\s+", " ", value).strip(" .")
            value = value[:110].rstrip(" .")
            if not value or value.upper() in {"CON", "PRN", "AUX", "NUL", *(f"COM{i}" for i in range(1, 10)), *(f"LPT{i}" for i in range(1, 10))}:
                value = "downloaded_song"
            return value

        def find_result(info):
            if info and info.get("entries") is not None:
                info = next((entry for entry in info.get("entries") or [] if entry), None)
            return info

        def get_or_download_mp3():
            cache_file = DOWNLOAD_DIR / ".music_cache.json"
            try:
                cache = json.loads(cache_file.read_text(encoding="utf-8")) if cache_file.exists() else {}
                if not isinstance(cache, dict):
                    cache = {}
            except (OSError, json.JSONDecodeError):
                cache = {}

            is_url = search_term.startswith(("https://", "http://"))
            target = search_term if is_url else f"ytsearch1:{search_term}"
            common_opts = {
                "quiet": True,
                "no_warnings": True,
                "noplaylist": True,
                "playlist_items": "1",
                "socket_timeout": 30,
                "retries": 3,
                "fragment_retries": 3,
            }

            # First resolve the video ID without downloading. That ID is the
            # unique cache key, so the same video is never downloaded twice.
            with yt_dlp.YoutubeDL(common_opts) as ydl:
                info = find_result(ydl.extract_info(target, download=False))
            if not info or not info.get("id"):
                raise RuntimeError("YouTube search থেকে কোনো গান পাওয়া যায়নি।")

            video_id = str(info["id"])
            title = str(info.get("title") or search_term)
            requested_name = title if is_url else search_term
            filename_stem = safe_song_filename(requested_name)

            cached_name = cache.get(video_id)
            if cached_name:
                cached_path = DOWNLOAD_DIR / str(cached_name)
                if cached_path.is_file() and cached_path.stat().st_size > 0:
                    return info, cached_path, True

            # Backward compatibility: reuse an MP3 previously saved by video ID.
            id_mp3 = DOWNLOAD_DIR / f"{video_id}.mp3"
            if id_mp3.is_file() and id_mp3.stat().st_size > 0:
                source_mp3 = id_mp3
            else:
                video_url = info.get("webpage_url") or (search_term if is_url else None)
                if not video_url:
                    video_url = f"https://www.youtube.com/watch?v={video_id}"
                download_opts = {
                    **common_opts,
                    "format": "bestaudio/best",
                    "overwrites": False,
                    "outtmpl": str(DOWNLOAD_DIR / "%(id)s.%(ext)s"),
                    "ffmpeg_location": ffmpeg_path,
                    "postprocessors": [{
                        "key": "FFmpegExtractAudio",
                        "preferredcodec": "mp3",
                        "preferredquality": "192",
                    }],
                }
                with yt_dlp.YoutubeDL(download_opts) as ydl:
                    downloaded = find_result(ydl.extract_info(video_url, download=True))
                if not downloaded:
                    raise RuntimeError("YouTube MP3 download সম্পন্ন হয়নি।")
                # yt-dlp postprocessor normally writes <video_id>.mp3.
                candidates = [id_mp3]
                for item in downloaded.get("requested_downloads") or []:
                    fp = item.get("filepath")
                    if fp:
                        candidates.insert(0, Path(fp).with_suffix(".mp3"))
                source_mp3 = next((f for f in candidates if f.is_file() and f.stat().st_size > 0), None)
                if source_mp3 is None:
                    raise FileNotFoundError(f"MP3 তৈরি হয়নি: {id_mp3}")
                info = downloaded

            # Store the file under the song name supplied by the user.
            final_path = DOWNLOAD_DIR / f"{filename_stem}.mp3"
            if final_path.exists() and final_path.resolve() != source_mp3.resolve():
                # Never overwrite another song with the same requested name.
                final_path = DOWNLOAD_DIR / f"{filename_stem} [{video_id[:8]}].mp3"
            if source_mp3.resolve() != final_path.resolve():
                if final_path.exists() and final_path.stat().st_size > 0:
                    source_mp3.unlink(missing_ok=True)
                else:
                    source_mp3.replace(final_path)
            if not final_path.is_file() or final_path.stat().st_size <= 0:
                raise FileNotFoundError("ডাউনলোড করা MP3 ফাইলটি খালি বা পাওয়া যাচ্ছে না।")

            cache[video_id] = final_path.name
            temp_cache = cache_file.with_suffix(".tmp")
            temp_cache.write_text(json.dumps(cache, ensure_ascii=False, indent=2), encoding="utf-8")
            temp_cache.replace(cache_file)
            return info, final_path, False

        try:
            async with lock:
                loop = asyncio.get_running_loop()
                info, mp3_path, cache_hit = await loop.run_in_executor(None, get_or_download_mp3)

                voice_client = interaction.guild.voice_client
                if voice_client is None:
                    voice_client = await voice_channel.connect()
                elif voice_client.channel != voice_channel:
                    await voice_client.move_to(voice_channel)

                if voice_client.is_playing() or voice_client.is_paused():
                    voice_client.stop()

                # Decode the complete local MP3 first. This catches corrupt/empty
                # downloads before Discord reports a misleading Now Playing card.
                probe = subprocess.run(
                    [ffmpeg_path, "-nostdin", "-hide_banner", "-v", "error",
                     "-i", str(mp3_path.resolve()), "-f", "null", "-"],
                    capture_output=True, text=True, timeout=60,
                )
                if probe.returncode != 0:
                    details = (probe.stderr or probe.stdout or "Unknown FFmpeg decode error").strip()
                    raise RuntimeError("MP3 decode failed: " + details[-1200:])

                # Discord voice expects 48 kHz stereo PCM; FFmpegPCMAudio emits
                # that format by default. Keep local playback gain at 100%.
                pcm_source = discord.FFmpegPCMAudio(
                    source=str(mp3_path.resolve()),
                    executable=ffmpeg_path,
                    before_options="-nostdin -hide_banner -loglevel error",
                    options="-vn -ac 2 -ar 48000 -f s16le",
                )
                audio_source = discord.PCMVolumeTransformer(pcm_source, volume=1.0)

                def after_play(error):
                    process = getattr(pcm_source, "_process", None)
                    return_code = getattr(process, "returncode", None)
                    if error:
                        print(f"[Music Playback Error] {type(error).__name__}: {error}; ffmpeg_exit={return_code}")
                    elif return_code not in (0, None):
                        print(f"[Music FFmpeg Error] exited with code {return_code}: {mp3_path.name}")
                    else:
                        print(f"[Music] Finished successfully: {mp3_path.name}; ffmpeg_exit={return_code}")

                voice_client.play(audio_source, after=after_play)

                embed = discord.Embed(
                    title="🎵 Now Playing — Local MP3",
                    description=f"**{info.get('title', mp3_path.stem)}**",
                    url=info.get("webpage_url") or info.get("original_url"),
                    color=discord.Color.blurple(),
                )
                if info.get("thumbnail"):
                    embed.set_thumbnail(url=info["thumbnail"])
                embed.add_field(name="Saved file", value=f"`downloads/{mp3_path.name}`", inline=False)
                embed.add_field(name="Cache", value="আগে থেকেই সেভ ছিল — নতুন করে download হয়নি।" if cache_hit else "নতুন MP3 download করে save করা হয়েছে।", inline=False)
                embed.set_footer(text="Local MP3 playback • Volume 100%")
                await interaction.followup.send(embed=embed)

        except Exception as exc:
            print(f"[Music Play Error] {type(exc).__name__}: {exc}")
            await interaction.followup.send(f"❌ Play error: `{type(exc).__name__}: {exc}`", ephemeral=True)

    @app_commands.command(name="stop", description="গান বন্ধ করে")
    async def stop(self, interaction):
        vc = interaction.guild.voice_client
        if vc and vc.is_playing():
            vc.stop()
            return await interaction.response.send_message("⏹️ গান বন্ধ।")
        await interaction.response.send_message("কিছু play হচ্ছে না।", ephemeral=True)

    @app_commands.command(name="pause", description="গান pause করে")
    async def pause(self, interaction):
        vc = interaction.guild.voice_client
        if vc and vc.is_playing():
            vc.pause()
            return await interaction.response.send_message("⏸️ Paused.")
        await interaction.response.send_message("কিছু play হচ্ছে না।", ephemeral=True)

    @app_commands.command(name="resume", description="গান resume করে")
    async def resume(self, interaction):
        vc = interaction.guild.voice_client
        if vc and vc.is_paused():
            vc.resume()
            return await interaction.response.send_message("▶️ Resumed.")
        await interaction.response.send_message("কিছু paused নেই।", ephemeral=True)

    @commands.Cog.listener()
    async def on_member_join(self, member: discord.Member):
        if member.bot:
            return
        _, _, cfg = guild_cfg(member.guild.id)
        ch = member.guild.get_channel(cfg.get("welcome_channel"))
        if ch:
            message = random.choice(WELCOME_MESSAGES).format(
                server=discord.utils.escape_markdown(member.guild.name),
                mention=member.mention,
                count=member.guild.member_count or "—",
            )
            embed = discord.Embed(
                title="✨  YOU'RE OFFICIALLY HOME",
                description=(
                    "**A NEW FACE. A NEW STORY. A STRONGER COMMUNITY.**\n"
                    "━━━━━━━━━━━━━━━━━━━━━━━━\n" + message +
                    "\n\n🌟 **MAKE YOURSELF AT HOME**\nExplore the community, meet amazing people, and let the next chapter begin."
                ),
                color=discord.Color(int(WELCOME_EMBED_COLOR, 16)) if re.fullmatch(r"[0-9a-fA-F]{6}", WELCOME_EMBED_COLOR) else discord.Color.green(),
                timestamp=datetime.datetime.now(datetime.timezone.utc),
            )
            embed.set_thumbnail(url=member.display_avatar.url)
            if WELCOME_GIF_URL.startswith(("https://", "http://")):
                embed.set_image(url=WELCOME_GIF_URL)
            embed.add_field(name="👥 COMMUNITY MEMBER", value=f"**#{member.guild.member_count or '—'}**", inline=True)
            embed.add_field(name="🛡️ YOUR NEXT STEP", value="Visit the **Verification** channel to unlock member access.", inline=True)
            embed.set_footer(text=f"WELCOME TO THE FAMILY • MEMBER ID: {member.id}")
            try:
                await ch.send(content=f"Welcome, {member.mention}!", embed=embed)
            except discord.Forbidden:
                print(f"[Welcome] Missing Send Messages permission in {member.guild.name}")

    @commands.Cog.listener()
    async def on_member_remove(self, member: discord.Member):
        _, _, cfg = guild_cfg(member.guild.id)
        ch = member.guild.get_channel(cfg.get("leave_channel"))
        if ch:
            display_name = discord.utils.escape_markdown(str(member))
            embed = discord.Embed(
                title="🌙  A CHAPTER CLOSES, MEMORIES REMAIN",
                description=(
                    "**THE COMMUNITY IS SAYING GOODBYE**\n"
                    "━━━━━━━━━━━━━━━━━━━━━━━━\n" + random.choice(LEAVE_MESSAGES).format(name=display_name) +
                    "\n\n💫 **UNTIL OUR PATHS CROSS AGAIN.**\nThank you for being part of our story. We wish you nothing but the best."
                ),
                color=discord.Color(int(LEAVE_EMBED_COLOR, 16)) if re.fullmatch(r"[0-9a-fA-F]{6}", LEAVE_EMBED_COLOR) else discord.Color.orange(),
                timestamp=datetime.datetime.now(datetime.timezone.utc),
            )
            embed.add_field(name="🆔 MEMBER REFERENCE", value=f"`{member.id}`", inline=True)
            embed.add_field(name="👥 COMMUNITY SIZE", value=f"**{member.guild.member_count or '—'}**", inline=True)
            embed.set_thumbnail(url=member.display_avatar.url)
            if LEAVE_GIF_URL.startswith(("https://", "http://")):
                embed.set_image(url=LEAVE_GIF_URL)
            embed.set_footer(text="COMMUNITY DEPARTURE LOG • WISHING YOU WELL")
            try:
                await ch.send(embed=embed)
            except discord.Forbidden:
                print(f"[Leave] Missing Send Messages permission in {member.guild.name}")

    @commands.Cog.listener()
    async def on_message(self, message):
        if message.author.bot or not message.guild:
            return
        now = asyncio.get_running_loop().time()
        key = (message.guild.id, message.author.id)
        bucket = self.spam_cache.setdefault(key, [])
        bucket[:] = [t for t in bucket if now - t < 6]
        bucket.append(now)
        if len(bucket) >= 5:
            try:
                recent = [m async for m in message.channel.history(limit=20) if m.author.id == message.author.id][:10]
                if recent:
                    await message.channel.delete_messages(recent[:10], reason="Anti-spam")
            except Exception:
                try:
                    await message.delete()
                except Exception:
                    pass
            try:
                await message.author.send("Bhai Tumi Ki Bokachoda ? Spam Koro Kn?.")
            except Exception:
                pass
            bucket.clear()

    @tasks.loop(seconds=YOUTUBE_CHECK_INTERVAL_SECONDS)
    async def youtube_loop(self):
        if not YOUTUBE_MONITOR_ENABLED or not self.bot.is_ready():
            return
        for guild in self.bot.guilds:
            _, gid, cfg = guild_cfg(guild.id)
            feeds = dict(cfg.get("youtube_feeds") or {})
            # URLs configured in .env are monitored in every connected guild.
            # They post to YOUTUBE_ANNOUNCEMENT_CHANNEL_ID when set, otherwise
            # to the automatically-created YouTube announcement channel.
            for env_url in YOUTUBE_CHANNEL_URLS:
                feeds.setdefault(env_url, {
                    "discord_channel_id": int(YOUTUBE_ANNOUNCEMENT_CHANNEL_ID) if YOUTUBE_ANNOUNCEMENT_CHANNEL_ID.isdigit() else cfg.get("youtube_channel"),
                    "last_video_id": cfg.get("youtube_env_last_video_ids", {}).get(env_url),
                    "source": "env",
                })
            changed = False
            for url, feed in list(feeds.items()):
                try:
                    info = await self.fetch_youtube(url)
                    if not info:
                        continue
                    video_id = info["id"]
                    if not feed.get("last_video_id"):
                        # First run stores the current latest video without
                        # announcing an old upload as if it were new.
                        feed["last_video_id"] = video_id
                        if feed.get("source") == "env":
                            cfg.setdefault("youtube_env_last_video_ids", {})[url] = video_id
                        changed = True
                        continue
                    if feed["last_video_id"] == video_id:
                        continue
                    feed["last_video_id"] = video_id
                    changed = True
                    if feed.get("source") == "env":
                        env_last = cfg.setdefault("youtube_env_last_video_ids", {})
                        env_last[url] = video_id
                    target_id = feed.get("discord_channel_id")
                    ch = guild.get_channel(int(target_id)) if target_id else None
                    if ch is None and feed.get("source") == "env":
                        # If a configured override ID is invalid for this guild,
                        # fall back to the automatically-created announcement channel.
                        fallback_id = cfg.get("youtube_channel")
                        ch = guild.get_channel(int(fallback_id)) if fallback_id else None
                    if not ch:
                        continue
                    embed = discord.Embed(title=f"📺 {info['title']}", url=info["url"],
                                          description=YOUTUBE_ANNOUNCEMENT_TEXT,
                                          color=discord.Color.red())
                    if info.get("thumbnail"):
                        embed.set_image(url=info["thumbnail"])
                    embed.add_field(name="Published", value=info.get("published", "Unknown"))
                    await ch.send(embed=embed)
                except Exception as e:
                    print(f"[YouTube] {guild.name}: {e}")
            if changed:
                # Persist only the dynamic /ytadd feed records and the last IDs
                # for .env feeds; the .env file remains the source of URL config.
                cfg["youtube_feeds"] = {u: v for u, v in feeds.items() if v.get("source") != "env"}
                data[gid] = cfg
                save_config(data)

    @youtube_loop.before_loop
    async def before_youtube_loop(self):
        await self.bot.wait_until_ready()

    async def fetch_youtube(self, url):
        if yt_dlp is None:
            return None
        opts = {"quiet": True, "no_warnings": True, "extract_flat": True, "playlistend": 1}
        loop = asyncio.get_running_loop()
        def fetch():
            with yt_dlp.YoutubeDL(opts) as ydl:
                info = ydl.extract_info(url, download=False)
                entries = info.get("entries") if info else None
                if entries:
                    info = next((x for x in entries if x), None)
                return info
        info = await loop.run_in_executor(None, fetch)
        if not info or not info.get("id"):
            return None
        return {
            "id": info["id"],
            "title": info.get("title", "New video"),
            "url": info.get("webpage_url") or f"https://www.youtube.com/watch?v={info['id']}",
            "thumbnail": info.get("thumbnail"),
            "published": str(info.get("upload_date") or "Unknown")
        }

    async def cog_command_error(self, interaction, error):
        if isinstance(error, app_commands.errors.CheckFailure):
            msg = "❌ **Permission denied.** This command is available to Server Administrators and members with Manage Server permission."
            if not interaction.response.is_done():
                await interaction.response.send_message(msg, ephemeral=True)
            else:
                await interaction.followup.send(msg, ephemeral=True)

async def setup(bot):
    await bot.add_cog(CommandCog(bot))
