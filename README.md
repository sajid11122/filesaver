# Discord Community Bot — Premium Configurable Edition

## What this build does

- Creates the configured **COMMUNITY**, **SERVER-SYSTEM**, and **TICKETS** categories automatically.
- Creates Welcome, Leave Log, Verification, Verification Logs, Ticket Panel, Bot Logs, and YouTube Announcements channels automatically.
- Creates a hoisted `Verified` role, adds it when a member clicks Verify, and logs verification.
- Restores managed categories/channels/role after deletion while the bot is online (subject to Discord permissions and API limits).
- Uses a per-guild/per-member async lock and rechecks for an existing ticket before creating a private ticket, preventing duplicate ticket channels when users double-click.
- Supports a configurable support ZIP URL, Ticket GIF path, Welcome/Leave GIF URLs, rotating Welcome/Leave text, and embed colors.
- Monitors YouTube channel URLs configured in `.env` and posts new uploads in the auto-created YouTube announcement channel (or a configured channel ID).
- Keeps the existing optional Telegram archive integration and music commands.

## Installation

1. Extract the ZIP.
2. Install Python 3.10+ and FFmpeg (FFmpeg is required for voice playback).
3. From the project directory run `pip install -r requirements.txt`.
4. Copy `.env.example` to `.env` and fill in `DISCORD_BOT_TOKEN` and the settings you want.
5. In Discord Developer Portal, enable **Server Members Intent**. Enable **Message Content Intent** if you use the message archiver/anti-spam features.
6. Invite the bot with `Manage Channels`, `Manage Roles`, `View Channels`, `Send Messages`, `Embed Links`, `Attach Files`, and `Read Message History`. Move the bot's highest role above the `Verified` role.
7. Run `python main.py`.

## YouTube setup in `.env`

Set one or more channel URLs, separated by commas or semicolons:

```env
YOUTUBE_MONITOR_ENABLED=true
YOUTUBE_CHANNEL_URLS=https://www.youtube.com/@YourChannel/videos,https://www.youtube.com/@AnotherChannel/videos
YOUTUBE_CHECK_INTERVAL_SECONDS=60
YOUTUBE_ANNOUNCEMENT_TEXT=A new video is live! Watch it now.
```

By default announcements go to the automatically-created `YOUTUBE_ANNOUNCEMENT_CHANNEL_NAME` channel. To send them to a specific existing channel, set its numeric ID in `YOUTUBE_ANNOUNCEMENT_CHANNEL_ID`. On the first successful scan, the bot stores the current latest video ID without announcing an old upload. Videos uploaded after that are announced. The monitor requires `yt-dlp` and a reachable YouTube feed/page; YouTube may change its page format or rate-limit requests.

## `.env` configuration reference

- Core: `DISCORD_BOT_TOKEN`
- Optional Telegram: `TELEGRAM_BOT_TOKEN`, `TELEGRAM_CHAT_ID`, `TELEGRAM_ARCHIVER_ENABLED`
- Auto structure: `AUTO_SETUP_ENABLED`, `AUTO_RESTORE_ENABLED`, `AUTO_RESTORE_INTERVAL_MINUTES`
- Category names: `COMMUNITY_CATEGORY_NAME`, `SYSTEM_CATEGORY_NAME`, `TICKET_CATEGORY_NAME`
- Channel names: `WELCOME_CHANNEL_NAME`, `LEAVE_CHANNEL_NAME`, `VERIFICATION_CHANNEL_NAME`, `VERIFICATION_LOGS_CHANNEL_NAME`, `TICKET_PANEL_CHANNEL_NAME`, `BOT_LOGS_CHANNEL_NAME`, `YOUTUBE_ANNOUNCEMENT_CHANNEL_NAME`
- Role: `VERIFIED_ROLE_NAME`
- YouTube: `YOUTUBE_MONITOR_ENABLED`, `YOUTUBE_CHANNEL_URLS`, `YOUTUBE_ANNOUNCEMENT_CHANNEL_ID`, `YOUTUBE_CHECK_INTERVAL_SECONDS`, `YOUTUBE_ANNOUNCEMENT_TEXT`
- Ticket: `TICKET_RESOURCE_ZIP_URL`, `TICKET_GIF_PATH`, `TICKET_PANEL_TITLE`, `TICKET_PANEL_DESCRIPTION`, `TICKET_NAME_PREFIX`
- Welcome/Leave: `WELCOME_GIF_URL`, `LEAVE_GIF_URL`, `WELCOME_EMBED_COLOR`, `LEAVE_EMBED_COLOR`, `WELCOME_MESSAGES`, `LEAVE_MESSAGES`

For multiple custom Welcome/Leave messages, separate each message with `||`. Welcome placeholders are `{server}`, `{mention}`, `{count}`; Leave placeholder is `{name}`.

## Important notes

- Do not share your `.env` file or bot token. Keep `.env` private and out of source control.
- `TICKET_RESOURCE_ZIP_URL` should be a publicly reachable direct HTTPS download URL. A cloud-drive preview page may not download as a ZIP directly.
- GIF settings should be direct image URLs. `TICKET_GIF_PATH` can point to a local GIF file.
- Discord does not support arbitrary installed fonts in channel names; use Unicode characters.
- Deleted channel history cannot be recovered. Auto-restore recreates the channel structure, not old messages.
- Restoration works only while the bot is online and has the required permissions. Discord API rate limits can delay restoration.
- `Verified` is a hoisted role, not a Discord category.
- Run one bot process per token. Multiple processes can race and create duplicate resources.

## V5 updates

- Ticket channels now grant `View Channel` only to the ticket creator and the bot. The bot no longer adds staff-role overwrites. Discord server members with the **Administrator** permission can always bypass channel overwrites; this is a Discord platform rule and cannot be disabled by a bot.
- Private ticket channels are excluded from the automatic `Verified` role visibility pass.
- Existing managed channel and category IDs are reused from `data/config.json` before name lookup, preventing duplicate creation when a managed channel is renamed.
- Verification, welcome, leave, and ticket messages use refreshed English premium-style embeds.
- `/font <font_url>` downloads and validates a direct HTTPS TTF/OTF/WOFF/WOFF2 file (maximum 5 MB). Discord does not load custom font files for channel names, so the command applies a compatible Unicode-bold channel/category name style instead. It requires Administrator or Manage Server permission.

## Required Discord permissions and intents

Give the bot `Manage Channels`, `Manage Roles`, `View Channels`, `Send Messages`, `Embed Links`, `Read Message History`, and `Attach Files`. Put the bot's role above the `Verified` role. Enable **Server Members Intent** in the Discord Developer Portal. Administrators can always see private ticket channels because Discord's Administrator permission bypasses channel overwrites.
